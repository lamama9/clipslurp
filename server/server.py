"""
Clipslurp — local download server
-------------------------------------
Runs on your own machine at http://127.0.0.1:5000 and talks to the
Chrome extension. It uses yt-dlp to fetch a video's info (title,
thumbnail) instantly, then downloads it in the background while
streaming progress to any connected extension over a WebSocket.

Start it with:
    python server.py

Videos are saved to ~/Downloads/clipslurp by default. Change it
from the extension's Settings, or edit settings.json next to this file.
"""

import hashlib
import json
import os
import platform
import subprocess
import threading
import time
import urllib.request
import uuid
from urllib.parse import urlsplit

import yt_dlp
from yt_dlp.networking import Request
from yt_dlp.utils import DownloadCancelled, mimetype2ext, sanitize_filename
from flask import Flask, jsonify, request
from flask_cors import CORS
from flask_sock import Sock

app = Flask(__name__)
# flask-sock 1.x rejects cross-origin WebSockets unless the origin is listed.
# The ID is fixed by "key" in extension/manifest.json.
EXTENSION_ORIGIN = "chrome-extension://ppmllafmnnophlcabgphmnhfommacefp"
app.config["SOCK_SERVER_OPTIONS"] = {"cors_allowed_origins": [EXTENSION_ORIGIN]}
CORS(app, origins=[EXTENSION_ORIGIN])
sock = Sock(app)

ALLOWED_HOSTS = ("127.0.0.1:5000", "localhost:5000")


@app.before_request
def reject_other_sites():
    """Only the extension may drive this server, not any open web page.

    CORS headers alone just hide the response; the request would still run.
    The Host check blocks DNS rebinding.
    """
    origin = request.headers.get("Origin")
    if request.host not in ALLOWED_HOSTS or (origin and origin != EXTENSION_ORIGIN):
        return jsonify({"error": "Forbidden."}), 403


# YouTube needs a JavaScript runtime to expose every format. yt-dlp only
# enables deno by default; it uses whichever of these is installed.
JS_RUNTIMES = {"deno": {}, "node": {}}

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SETTINGS_PATH = os.path.join(SCRIPT_DIR, "settings.json")
DEFAULT_DOWNLOAD_DIR = os.path.join(os.path.expanduser("~"), "Downloads", "clipslurp")

# Mutable at runtime (via /api/settings), so it's kept in a dict rather
# than a plain module-level constant.
CONFIG = {
    "download_dir": DEFAULT_DOWNLOAD_DIR,
    "use_browser_cookies": False,
    "cookies_browser": "chrome",  # chrome | edge | firefox | brave | chromium | opera | vivaldi | safari
}


def load_settings():
    if os.path.isfile(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
                saved = json.load(f)
            if saved.get("download_dir"):
                CONFIG["download_dir"] = saved["download_dir"]
            if "use_browser_cookies" in saved:
                CONFIG["use_browser_cookies"] = bool(saved["use_browser_cookies"])
            if saved.get("cookies_browser"):
                CONFIG["cookies_browser"] = str(saved["cookies_browser"]).lower()
        except Exception:
            pass  # fall back to the default silently
    os.makedirs(CONFIG["download_dir"], exist_ok=True)


def save_settings():
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(
            {
                "download_dir": CONFIG["download_dir"],
                "use_browser_cookies": CONFIG["use_browser_cookies"],
                "cookies_browser": CONFIG["cookies_browser"],
            },
            f,
            indent=2,
        )


load_settings()

# In-memory state: dl_id -> download record
downloads = {}
ws_clients = set()
state_lock = threading.Lock()

# A WebSocket connection has one shared compressor and isn't thread-safe:
# parallel downloads sending at once garble each other's messages. Every
# send must hold this lock. Take it before state_lock, never after.
send_lock = threading.Lock()

# Serializes the entire "look up this video, check for a duplicate,
# register a new entry" sequence so two near-simultaneous requests
# (e.g. the keyboard shortcut and a clipboard auto-grab both firing on
# the same link) can never both slip past the duplicate check — the
# second one always sees the first one's finished registration.
download_request_lock = threading.Lock()

# dl_id -> threading.Event(). Set to signal "stop this download" — the
# progress/postprocessor hooks check it and raise DownloadCancelled,
# which yt-dlp handles as a clean abort rather than a crash.
cancel_events = {}


def broadcast(payload):
    """Send a JSON payload to every connected side-panel WebSocket."""
    dead_clients = []
    with send_lock:
        message = json.dumps(payload)
        with state_lock:
            clients = list(ws_clients)
        for ws in clients:
            try:
                ws.send(message)
            except Exception:
                dead_clients.append(ws)
    if dead_clients:
        with state_lock:
            for ws in dead_clients:
                ws_clients.discard(ws)


@sock.route("/ws")
def ws_handler(ws):
    try:
        with send_lock:
            with state_lock:
                ws_clients.add(ws)
                current_state = list(downloads.values())
            ws.send(json.dumps({"type": "state", "downloads": current_state}))
        while True:
            if ws.receive() is None:
                break
    finally:
        with state_lock:
            ws_clients.discard(ws)


def find_existing_file(video_id):
    """Look for a file already saved for this exact video ID.

    The output template embeds "[<video_id>]" literally in every
    filename, so a previous successful download can be recognized on
    disk even after a server restart, without a separate database.

    Uses a plain substring check rather than glob: glob treats `[...]`
    as a character class, not literal brackets, so a glob pattern like
    `*[abc123]*` does NOT mean "contains the text [abc123]" — it means
    "contains any one of the characters a,b,c,1,2,3", which can match
    a completely unrelated file. A substring check avoids that trap.
    """
    if not video_id:
        return None
    marker = f"[{video_id}]"
    download_dir = CONFIG["download_dir"]
    if not os.path.isdir(download_dir):
        return None
    for name in os.listdir(download_dir):
        if marker in name and not name.endswith((".part", ".ytdl")):
            full_path = os.path.join(download_dir, name)
            if os.path.isfile(full_path):
                return full_path
    return None


def find_active_duplicate(video_id, extractor, url):
    """If this exact video is already mid-download, return that entry.

    Must be called while holding download_request_lock.
    """
    for entry in downloads.values():
        if entry.get("status") not in ("queued", "starting", "downloading", "processing"):
            continue
        same_video = video_id and entry.get("video_id") == video_id and entry.get("site") == extractor
        same_url = entry.get("url") == url
        if same_video or same_url:
            return entry
    return None


def cleanup_partial_files(video_id):
    """Delete every file for a video ID — used after a stopped download so
    a half-written video (and yt-dlp's .part/.ytdl fragments) don't linger.
    """
    if not video_id:
        return
    marker = f"[{video_id}]"
    download_dir = CONFIG["download_dir"]
    if not os.path.isdir(download_dir):
        return
    for name in os.listdir(download_dir):
        if marker in name:
            try:
                os.remove(os.path.join(download_dir, name))
            except OSError:
                pass


def open_with_default_app(path):
    system = platform.system()
    if system == "Windows":
        os.startfile(path)  # noqa: F821 (Windows-only builtin)
    elif system == "Darwin":
        subprocess.run(["open", path], check=True)
    else:
        subprocess.run(["xdg-open", path], check=True)


def make_progress_hook(dl_id):
    def hook(d):
        event = cancel_events.get(dl_id)
        if event and event.is_set():
            raise DownloadCancelled("Stopped by user")

        entry = downloads.get(dl_id)
        if entry is None:
            return
        status = d.get("status")
        if status == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            done = d.get("downloaded_bytes") or 0
            percent = (done / total * 100) if total else entry.get("percent", 0)
            entry.update(
                status="downloading",
                percent=round(percent, 1),
                speed=d.get("speed"),
                eta=d.get("eta"),
            )
        elif status == "finished":
            entry.update(status="processing", percent=100, speed=None, eta=None)
        broadcast({"type": "progress", "download": entry})

    return hook


def make_postprocessor_hook(dl_id):
    def hook(d):
        event = cancel_events.get(dl_id)
        if event and event.is_set():
            raise DownloadCancelled("Stopped by user")

        entry = downloads.get(dl_id)
        if entry is None:
            return
        if d.get("status") == "finished":
            info = d.get("info_dict") or {}
            filepath = info.get("filepath") or info.get("_filename")
            if filepath:
                entry["filepath"] = filepath

    return hook


def cookie_options():
    """yt-dlp options for the "Use browser cookies" setting."""
    if not CONFIG.get("use_browser_cookies"):
        return {}
    return {"cookiesfrombrowser": ((CONFIG.get("cookies_browser") or "chrome").lower(),)}


def media_entry(media, page_url):
    """Describe a file the page's own player is already using.

    The ID can't come from the file name (many sites call every file the same
    thing) nor from the query string (signed links change it every time).
    """
    title = (media.get("title") or "").strip() or "video"
    parts = urlsplit(media["url"])
    key = f"{parts.netloc}{parts.path}|{title}"
    return {
        "url": page_url,
        "title": title,
        "thumbnail": media.get("thumbnail"),
        "site": parts.hostname,
        "video_id": hashlib.sha1(key.encode("utf-8")).hexdigest()[:12],
        "startedAt": time.time(),
    }


# Some media servers answer only range requests, a few MB at a time, the way a
# browser's player asks. Plain servers that ignore ranges still work.
MEDIA_CHUNK = 4 * 1024 * 1024

# "Grab all videos" can add dozens at once. The rest wait their turn, which is
# kinder to the site and to your connection.
media_slots = threading.Semaphore(2)


def wait_for_slot(dl_id):
    while not media_slots.acquire(timeout=0.5):
        event = cancel_events.get(dl_id)
        if event and event.is_set():
            raise DownloadCancelled("Stopped by user")


def download_media(ydl, url, entry):
    """Fetch a player's file directly, in ranges, without yt-dlp's page probe
    (that probe asks for the whole file, which such servers refuse with 416).
    """
    ydl._apply_header_cookies(url)  # normally done by extract_info
    with ydl.urlopen(Request(url, headers={"Range": "bytes=0-1023"})) as resp:
        mime = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if not mime.startswith(("video/", "audio/")) and mime != "application/octet-stream":
        ydl.download([url])  # a playlist or something else yt-dlp must read
        return
    ext = mimetype2ext(mime) if mime != "application/octet-stream" else None
    ydl.process_ie_result({
        "id": entry["video_id"],
        "title": entry["title"],
        "url": url,
        "ext": ext or "mp4",
        "extractor": "clipslurp",
        "extractor_key": "Clipslurp",
    })


def run_download(dl_id, url, media=None):
    """Download a page URL, or with `media` the exact file its player uses.

    `media` can hold session cookies, so it must never be put in the entry:
    entries are broadcast to the panel.
    """
    entry = downloads[dl_id]
    ydl_opts = {
        "outtmpl": os.path.join(CONFIG["download_dir"], "%(title).150B [%(id)s].%(ext)s"),
        "progress_hooks": [make_progress_hook(dl_id)],
        "postprocessor_hooks": [make_postprocessor_hook(dl_id)],
        "format": "bestvideo+bestaudio/best",
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "restrictfilenames": False,
        "js_runtimes": JS_RUNTIMES,
        "color": "no_color",  # errors are shown in the panel
    }
    if media:
        ydl_opts["http_chunk_size"] = MEDIA_CHUNK
        url = media["url"]
        name = sanitize_filename(entry["title"])[:150].replace("%", "%%")
        ydl_opts["outtmpl"] = os.path.join(
            CONFIG["download_dir"].replace("%", "%%"), f"{name} [{entry['video_id']}].%(ext)s"
        )
        headers = {
            "Referer": entry["url"],
            "User-Agent": media.get("user_agent"),
            "Cookie": media.get("cookie"),  # yt-dlp scopes this to the media host
        }
        ydl_opts["http_headers"] = {k: v for k, v in headers.items() if v}
    else:
        ydl_opts.update(cookie_options())
    has_slot = False
    try:
        if media:
            wait_for_slot(dl_id)
            has_slot = True
            if entry["status"] == "queued":
                entry["status"] = "starting"
                broadcast({"type": "progress", "download": entry})
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            if media:
                download_media(ydl, url, entry)
            else:
                ydl.download([url])
        entry.update(status="done", percent=100, speed=None, eta=None)
        if not entry.get("filepath"):
            found = find_existing_file(entry.get("video_id"))
            if found:
                entry["filepath"] = found
    except DownloadCancelled:
        entry.update(status="cancelled", speed=None, eta=None, filepath=None)
        cleanup_partial_files(entry.get("video_id"))
    except Exception as exc:  # yt-dlp raises many custom exception types
        entry.update(status="error", error=str(exc))
    finally:
        if has_slot:
            media_slots.release()
        cancel_events.pop(dl_id, None)
    broadcast({"type": "progress", "download": entry})


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({"status": "ok"})


@app.route("/api/settings", methods=["GET"])
def get_settings():
    return jsonify(
        {
            "download_dir": CONFIG["download_dir"],
            "use_browser_cookies": CONFIG["use_browser_cookies"],
            "cookies_browser": CONFIG["cookies_browser"],
        }
    )


@app.route("/api/settings", methods=["POST"])
def update_settings():
    data = request.get_json(force=True, silent=True) or {}

    # Download folder (optional in this request — may only be updating cookies)
    new_dir = (data.get("download_dir") or "").strip()
    if new_dir:
        try:
            os.makedirs(new_dir, exist_ok=True)
            # Make sure we can actually write here before committing to it.
            probe = os.path.join(new_dir, ".clipslurp-write-test")
            with open(probe, "w") as f:
                f.write("ok")
            os.remove(probe)
        except Exception as exc:
            return jsonify({"error": f"Can't use that folder: {exc}"}), 400
        CONFIG["download_dir"] = new_dir

    if "use_browser_cookies" in data:
        CONFIG["use_browser_cookies"] = bool(data["use_browser_cookies"])

    if data.get("cookies_browser"):
        browser = str(data["cookies_browser"]).lower().strip()
        allowed = {
            "chrome", "chromium", "edge", "firefox", "brave",
            "opera", "vivaldi", "safari",
        }
        if browser not in allowed:
            return jsonify({"error": f"Unknown browser: {browser}"}), 400
        CONFIG["cookies_browser"] = browser

    save_settings()
    return jsonify(
        {
            "download_dir": CONFIG["download_dir"],
            "use_browser_cookies": CONFIG["use_browser_cookies"],
            "cookies_browser": CONFIG["cookies_browser"],
        }
    )


@app.route("/api/download", methods=["POST"])
def start_download():
    data = request.get_json(force=True, silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "No URL provided."}), 400
    media = data.get("media") or None
    if media and not str(media.get("url") or "").startswith(("http://", "https://")):
        return jsonify({"error": "That player has no downloadable file."}), 400

    # Everything that decides whether this is a duplicate happens inside
    # one lock, held from before metadata extraction until after the new
    # entry (if any) is registered. That's what makes it impossible for
    # a second, near-simultaneous request to sneak past the check.
    with download_request_lock:
        if media:
            base_entry = media_entry(media, url)
        else:
            try:
                with yt_dlp.YoutubeDL(
                    {
                        "quiet": True,
                        "no_warnings": True,
                        "skip_download": True,
                        "noplaylist": True,
                        "js_runtimes": JS_RUNTIMES,
                        **cookie_options(),
                    }
                ) as ydl:
                    meta = ydl.extract_info(url, download=False)
            except Exception as exc:
                return jsonify({"error": f"Could not read that URL: {exc}"}), 400
            base_entry = {
                "url": url,
                "title": meta.get("title") or url,
                "thumbnail": meta.get("thumbnail"),
                "site": meta.get("extractor_key"),
                "video_id": meta.get("id"),
                "startedAt": time.time(),
            }

        video_id = base_entry["video_id"]
        # One page can hold many players, so its URL doesn't identify a media grab.
        active = find_active_duplicate(video_id, base_entry["site"], None if media else url)
        if active:
            return jsonify(active)

        existing_path = find_existing_file(video_id)
        if existing_path:
            dl_id = str(uuid.uuid4())
            entry = {
                **base_entry,
                "id": dl_id,
                "status": "exists",
                "percent": 100,
                "speed": None,
                "eta": None,
                "filepath": existing_path,
            }
        else:
            dl_id = str(uuid.uuid4())
            entry = {
                **base_entry,
                "id": dl_id,
                "status": "queued" if media else "starting",
                "percent": 0,
                "speed": None,
                "eta": None,
            }

        with state_lock:
            downloads[dl_id] = entry

    # Broadcasting and starting the thread happen after releasing the
    # lock — broadcast() takes state_lock itself, and there's no reason
    # to keep the request lock held any longer than the check+register
    # step above.
    broadcast({"type": "progress", "download": entry})
    if entry["status"] in ("queued", "starting"):
        thread = threading.Thread(target=run_download, args=(dl_id, url, media), daemon=True)
        thread.start()

    return jsonify(entry)


@app.route("/api/cancel/<dl_id>", methods=["POST"])
def cancel_download(dl_id):
    entry = downloads.get(dl_id)
    if not entry:
        return jsonify({"error": "Unknown download."}), 404
    if entry.get("status") not in ("queued", "starting", "downloading", "processing"):
        return jsonify({"error": "This download isn't active."}), 400

    event = cancel_events.setdefault(dl_id, threading.Event())
    event.set()
    entry.update(status="cancelling")
    broadcast({"type": "progress", "download": entry})
    return jsonify(entry)


@app.route("/api/download/<dl_id>", methods=["DELETE"])
def delete_download(dl_id):
    """Remove an entry from the visible log. Does NOT delete the file."""
    with state_lock:
        existed = downloads.pop(dl_id, None) is not None
    if existed:
        broadcast({"type": "removed", "id": dl_id})
    return jsonify({"removed": existed})


@app.route("/api/open/<dl_id>", methods=["POST"])
def open_download(dl_id):
    entry = downloads.get(dl_id)
    if not entry:
        return jsonify({"error": "Unknown download."}), 404
    filepath = entry.get("filepath")
    if not filepath or not os.path.isfile(filepath):
        return jsonify({"error": "File not found on disk."}), 404
    try:
        open_with_default_app(filepath)
    except Exception as exc:
        return jsonify({"error": f"Could not open file: {exc}"}), 500
    return jsonify({"opened": True})


if __name__ == "__main__":
    print(f"Clipslurp server running. Saving downloads to: {CONFIG['download_dir']}")
    app.run(host="127.0.0.1", port=5000, threaded=True)
