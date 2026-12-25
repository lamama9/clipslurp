"""
Reel Grabber — native messaging host
-------------------------------------
This is the small bridge that lets the Chrome extension launch the
Python server. Chrome extensions can't start native programs directly;
"native messaging" is Chrome's sanctioned mechanism for it, and this
script is what Chrome actually runs on the other end of that pipe.

You never run this file yourself — Chrome starts it automatically
whenever the extension calls chrome.runtime.connectNative(), and stops
it after each exchange. See install_windows.bat for the one-time setup
that tells Chrome this host exists.
"""

import importlib.util
import json
import os
import platform
import struct
import subprocess
import sys
import time
import urllib.request

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SERVER_SCRIPT = os.path.join(os.path.dirname(SCRIPT_DIR), "server", "server.py")
HEALTH_URL = "http://127.0.0.1:5000/api/health"
REQUIREMENTS = os.path.join(os.path.dirname(SERVER_SCRIPT), "requirements.txt")
SERVER_MODULES = ("flask", "flask_cors", "flask_sock", "yt_dlp")
STARTUP_TIMEOUT = 15  # seconds


def read_message():
    raw_length = sys.stdin.buffer.read(4)
    if not raw_length:
        return None
    length = struct.unpack("<I", raw_length)[0]
    return json.loads(sys.stdin.buffer.read(length).decode("utf-8"))


def send_message(message):
    encoded = json.dumps(message).encode("utf-8")
    sys.stdout.buffer.write(struct.pack("<I", len(encoded)))
    sys.stdout.buffer.write(encoded)
    sys.stdout.buffer.flush()


def server_already_running():
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=1) as resp:
            return resp.status == 200
    except Exception:
        return False


def wait_until_up(proc):
    """Report "started" only once the server answers, not merely once spawned."""
    deadline = time.monotonic() + STARTUP_TIMEOUT
    while time.monotonic() < deadline:
        if server_already_running():
            return {"status": "started"}
        if proc.poll() is not None:
            return {
                "status": "error",
                "error": f"The server exited right away (code {proc.returncode}). "
                         f'Run this in a terminal to see why:\n\n"{sys.executable}" "{SERVER_SCRIPT}"',
            }
        time.sleep(0.3)
    return {"status": "error", "error": f"The server did not answer within {STARTUP_TIMEOUT} seconds."}


def start_server():
    if server_already_running():
        return {"status": "already_running"}

    if not os.path.isfile(SERVER_SCRIPT):
        return {"status": "error", "error": f"Can't find server.py at {SERVER_SCRIPT}"}

    missing = [m for m in SERVER_MODULES if importlib.util.find_spec(m) is None]
    if missing:
        return {
            "status": "error",
            "error": f"Missing Python packages: {', '.join(missing)}.\n\nRun this in a terminal, "
                     f'then try again:\n\n"{sys.executable}" -m pip install -r "{REQUIREMENTS}"',
        }

    try:
        if platform.system() == "Windows":
            # A visible console window, same as running "python server.py"
            # yourself — you can see its log output and close it to stop it.
            proc = subprocess.Popen(
                [sys.executable, SERVER_SCRIPT],
                cwd=os.path.dirname(SERVER_SCRIPT),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
        else:
            proc = subprocess.Popen(
                [sys.executable, SERVER_SCRIPT],
                cwd=os.path.dirname(SERVER_SCRIPT),
                start_new_session=True,
            )
        return wait_until_up(proc)
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def browse_folder():
    """Open a real, native "choose a folder" dialog and return the path.

    A web page (which is all a Chrome extension's UI really is) can't do
    this itself — browsers deliberately withhold real file-system paths
    from folder pickers for security. But this script is a genuine
    desktop process, so it can just ask the OS for its native dialog.
    """
    system = platform.system()
    try:
        if system == "Windows":
            # Shells out to PowerShell's WinForms folder dialog rather than
            # requiring a Python GUI toolkit (some Python installs — e.g.
            # portable/embeddable ones — don't ship tkinter).
            ps_script = (
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$f = New-Object System.Windows.Forms.FolderBrowserDialog;"
                "$f.Description = 'Choose a folder for Reel Grabber downloads';"
                "if ($f.ShowDialog() -eq 'OK') { Write-Output $f.SelectedPath }"
            )
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True, text=True, timeout=120,
            )
            path = result.stdout.strip()
        elif system == "Darwin":
            script = 'POSIX path of (choose folder with prompt "Choose a folder for Reel Grabber downloads")'
            result = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True, text=True, timeout=120,
            )
            path = result.stdout.strip()
        else:
            # Linux: try zenity, then kdialog — whichever is installed.
            path = ""
            for cmd in (
                ["zenity", "--file-selection", "--directory", "--title=Choose a folder for Reel Grabber downloads"],
                ["kdialog", "--getexistingdirectory"],
            ):
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                    path = result.stdout.strip()
                    break
                except FileNotFoundError:
                    continue
            if not path:
                return {"status": "error", "error": "No folder-picker tool found (tried zenity, kdialog)."}

        if not path:
            return {"status": "cancelled"}
        return {"status": "picked", "path": path}
    except Exception as exc:
        return {"status": "error", "error": str(exc)}


def main():
    message = read_message()
    if message is None:
        return
    action = message.get("action")
    if action == "start":
        send_message(start_server())
    elif action == "status":
        send_message({"status": "running" if server_already_running() else "stopped"})
    elif action == "browse_folder":
        send_message(browse_folder())
    else:
        send_message({"status": "error", "error": f"Unknown action: {action}"})


if __name__ == "__main__":
    main()
