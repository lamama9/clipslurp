const SERVER_HTTP = "http://127.0.0.1:5000";
const SERVER_WS = "ws://127.0.0.1:5000/ws";

const listEl = document.getElementById("downloads");
const emptyState = document.getElementById("empty-state");
const serverWarning = document.getElementById("server-warning");
const urlInput = document.getElementById("url-input");
const addBtn = document.getElementById("add-btn");
const grabTabBtn = document.getElementById("grab-tab-btn");
const grabPlayingBtn = document.getElementById("grab-playing-btn");
const grabAllBtn = document.getElementById("grab-all-btn");
const pasteNowBtn = document.getElementById("paste-now-btn");
const clipboardWatchBtn = document.getElementById("clipboard-watch-btn");
const settingsToggleBtn = document.getElementById("settings-toggle-btn");
const settingsPanel = document.getElementById("settings-panel");
const downloadDirInput = document.getElementById("download-dir-input");
const browseDirBtn = document.getElementById("browse-dir-btn");
const saveDirBtn = document.getElementById("save-dir-btn");
const settingsStatus = document.getElementById("settings-status");
const useCookiesCheckbox = document.getElementById("use-cookies-checkbox");
const cookiesBrowserRow = document.getElementById("cookies-browser-row");
const cookiesBrowserSelect = document.getElementById("cookies-browser-select");
const saveCookiesBtn = document.getElementById("save-cookies-btn");
const serverDot = document.getElementById("server-dot");
const serverStatusText = document.getElementById("server-status-text");
const startServerBtn = document.getElementById("start-server-btn");

const NATIVE_HOST_NAME = "com.clipslurp.host";

const URL_REGEX = /^https?:\/\/\S+$/i;

let downloadsById = {};
let socket = null;

function connect() {
  socket = new WebSocket(SERVER_WS);

  socket.onopen = () => {
    serverWarning.hidden = true;
  };

  socket.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "state") {
      // A full snapshot, sent on every (re)connect: drop cards the server no
      // longer knows about, keeping placeholders that exist only in this panel.
      downloadsById = Object.fromEntries(
        Object.entries(downloadsById).filter(([id]) => id.startsWith("pending-"))
      );
      for (const d of msg.downloads) downloadsById[d.id] = d;
    } else if (msg.type === "progress") {
      downloadsById[msg.download.id] = msg.download;
    } else if (msg.type === "removed") {
      delete downloadsById[msg.id];
    }
    render();
  };

  socket.onclose = () => {
    serverWarning.hidden = false;
    setTimeout(connect, 1500);
  };

  socket.onerror = () => socket.close();
}
connect();

function formatSpeed(bytesPerSec) {
  if (!bytesPerSec) return "";
  const kb = bytesPerSec / 1024;
  return kb < 1024 ? `${kb.toFixed(0)} KB/s` : `${(kb / 1024).toFixed(1)} MB/s`;
}

function formatEta(seconds) {
  if (seconds === null || seconds === undefined) return "";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

const STATUS_LABEL = {
  checking: "Checking link…",
  queued: "Waiting its turn",
  starting: "Starting…",
  downloading: "Downloading",
  processing: "Finishing up",
  cancelling: "Stopping…",
  cancelled: "Stopped",
  done: "Saved",
  exists: "Already downloaded",
  error: "Failed",
};

const ACTIVE_STATUSES = ["queued", "starting", "downloading", "processing", "cancelling"];

function render() {
  const items = Object.values(downloadsById).sort(
    (a, b) => (b.startedAt || 0) - (a.startedAt || 0)
  );

  emptyState.style.display = items.length ? "none" : "block";
  listEl.innerHTML = "";

  for (const d of items) {
    const card = document.createElement("div");
    card.className = "card";

    const statusLabel = STATUS_LABEL[d.status] || d.status;
    const percentText =
      d.status === "downloading" ? ` · ${Math.round(d.percent || 0)}%` : "";

    const metaHtml =
      d.status === "downloading"
        ? `<span>${formatSpeed(d.speed)}</span><span>ETA ${formatEta(d.eta)}</span>`
        : d.status === "error"
        ? `<span class="error-text">${escapeHtml(d.error || "Unknown error")}</span>`
        : "";

    const isOpenable = (d.status === "done" || d.status === "exists") && d.filepath;
    const isActive = ACTIVE_STATUSES.includes(d.status);

    card.innerHTML = `
      <div class="card-top">
        ${isActive ? `<button class="stop-btn" data-id="${d.id}" title="Stop and delete this download">■ Stop</button>` : ""}
        <button class="remove-btn" data-id="${d.id}" title="Remove from list">✕</button>
      </div>
      <div class="card-body${isOpenable ? " clickable" : ""}" data-id="${d.id}" title="${isOpenable ? "Click to open" : ""}">
        <img class="thumb" src="${d.thumbnail || ""}" alt="" />
        <div class="info">
          <div class="title" title="${escapeHtml(d.title || d.url)}">${escapeHtml(d.title || d.url)}</div>
          <div class="status ${d.status}">${statusLabel}${percentText}</div>
          <div class="bar-track">
            <div class="bar-fill" style="width:${Math.min(d.percent || 0, 100)}%"></div>
          </div>
          <div class="meta">${metaHtml}</div>
        </div>
      </div>
      <div class="sprockets"></div>
    `;
    listEl.appendChild(card);
  }

  listEl.querySelectorAll(".thumb").forEach((img) => {
    img.addEventListener("error", () => {
      img.style.visibility = "hidden";
    });
  });

  listEl.querySelectorAll(".stop-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      stopDownload(btn.dataset.id);
    });
  });

  listEl.querySelectorAll(".remove-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      removeDownload(btn.dataset.id);
    });
  });

  listEl.querySelectorAll(".card-body.clickable").forEach((el) => {
    el.addEventListener("click", () => openDownload(el.dataset.id));
  });
}

async function stopDownload(id) {
  if (id.startsWith("pending-")) return; // local-only placeholder, nothing to stop server-side
  try {
    const res = await fetch(`${SERVER_HTTP}/api/cancel/${id}`, { method: "POST" });
    if (!res.ok) {
      let message = `Could not stop that download (HTTP ${res.status}).`;
      try {
        const err = await res.json();
        if (err.error) message = err.error;
      } catch (e) {
        // Response wasn't JSON at all — almost always means the server
        // running is an older version that doesn't have this endpoint yet.
        message += " The local server may need to be restarted to pick up recent updates.";
      }
      alert(message);
    }
  } catch (e) {
    alert("Could not reach the local server.");
  }
}

async function removeDownload(id) {
  delete downloadsById[id]; // optimistic — feels instant
  render();
  if (id.startsWith("pending-")) return; // local-only placeholder, nothing on the server yet
  try {
    await fetch(`${SERVER_HTTP}/api/download/${id}`, { method: "DELETE" });
  } catch (e) {
    // server will resync via websocket state on reconnect
  }
}

async function openDownload(id) {
  try {
    const res = await fetch(`${SERVER_HTTP}/api/open/${id}`, { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      alert(err.error || "Could not open the file.");
    }
  } catch (e) {
    alert("Could not reach the local server.");
  }
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

async function submitUrl(url, media) {
  if (!url) return;

  // Show something instantly instead of waiting on the server round-trip
  // (metadata lookup can take a second or two on some sites).
  const tempId = `pending-${Math.random().toString(36).slice(2)}`;
  downloadsById[tempId] = {
    id: tempId,
    url,
    title: (media && media.title) || url,
    thumbnail: null,
    status: "checking",
    percent: 0,
    startedAt: Date.now() / 1000,
  };
  render();

  try {
    const res = await fetch(`${SERVER_HTTP}/api/download`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, media }),
    });
    const data = await res.json().catch(() => ({}));
    delete downloadsById[tempId];

    if (!res.ok) {
      alert(data.error || "Could not start that download.");
    } else if (data.duplicate) {
      // A near-identical request already in flight is handling this one —
      // nothing to add, and no need to bother the user about it.
    } else if (data.id) {
      // Add it now in case the websocket update hasn't arrived yet.
      downloadsById[data.id] = data;
    }
    serverWarning.hidden = true;
  } catch (e) {
    downloadsById[tempId].status = "error";
    downloadsById[tempId].error = "Could not reach the local server.";
    serverWarning.hidden = false;
  }
  render();
}

addBtn.addEventListener("click", () => {
  submitUrl(urlInput.value.trim());
  urlInput.value = "";
});

urlInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") addBtn.click();
});

grabTabBtn.addEventListener("click", async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (tab && tab.url) submitUrl(tab.url);
});

// --- Grab the file the page's player is using right now ---
// For players yt-dlp can't find from the page URL, such as ones that receive
// a short-lived link only after you log in and press play.

// Runs inside the page first, so the two functions below can use it.
// Order: the player's own poster, the picture on the video's card in the
// page, then a frame of the video itself.
function installThumbnailFinder() {
  globalThis.clipslurpThumbnail = (media, title, card) => {
    if (media.poster) return media.poster;
    if (!card) {
      const heading = [...document.querySelectorAll("h1, h2, h3, h4")].find(
        (h) => h.innerText.trim() === title && h.closest("li, article")?.querySelector("img")
      );
      card = heading?.closest("li, article");
    }
    const img = card?.querySelector("img");
    if (img && /^https?:/.test(img.currentSrc || img.src)) return img.currentSrc || img.src;
    try {
      const canvas = document.createElement("canvas");
      canvas.width = 320;
      canvas.height = Math.round((320 * media.videoHeight) / media.videoWidth);
      canvas.getContext("2d").drawImage(media, 0, 0, canvas.width, canvas.height);
      return canvas.toDataURL("image/jpeg", 0.7);
    } catch (e) {
      return null; // audio, nothing decoded yet, or a video from another site
    }
  };
}

// Runs inside the page.
function findPlayingMedia() {
  const players = [...document.querySelectorAll("video, audio")].filter((m) => m.currentSrc);
  const area = (m) => m.clientWidth * m.clientHeight;
  players.sort((a, b) => a.paused - b.paused || area(b) - area(a));
  const m = players[0];
  if (!m) return null;
  const title = m.getAttribute("aria-label") || m.title || document.title;
  return {
    url: m.currentSrc,
    title,
    thumbnail: clipslurpThumbnail(m, title),
    user_agent: navigator.userAgent,
  };
}

// Runs inside the page. Opens every video the way a person would, and notes
// the file each one plays. Only real buttons with a "watch" label are clicked.
async function collectAllVideos() {
  const WATCH = /^[\s▶►⏵]*(play|watch|play video|watch video|watch now|לצפייה|צפייה|צפו|נגן|הפעלה)[\s▶►⏵]*$/i;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const buttons = () =>
    [...document.querySelectorAll("button, [role=button]")].filter((b) => {
      const label = b.innerText.trim() || b.getAttribute("aria-label") || "";
      return WATCH.test(label) && b.getClientRects().length && !b.disabled && !b.closest("form");
    });
  const srcOf = (v) => v.currentSrc || v.src;
  const found = new Map();
  const add = (v, heading, card) => {
    const url = new URL(srcOf(v));
    const title = v.getAttribute("aria-label") || v.title || heading || document.title;
    // Signed links differ on every request, so the query isn't part of the key.
    const key = `${url.origin}${url.pathname}|${title}`;
    found.set(key, {
      url: url.href,
      title,
      thumbnail: clipslurpThumbnail(v, title, card),
      user_agent: navigator.userAgent,
    });
  };

  for (const v of document.querySelectorAll("video")) {
    if (/^https?:/.test(srcOf(v))) add(v);
  }

  let missed = 0;
  const total = buttons().length;
  for (let i = 0; i < total; i++) {
    const button = buttons()[i]; // looked up again: the page may have redrawn
    if (!button) break;
    const card = button.closest("li, article, section");
    const heading = card?.querySelector("h1, h2, h3, h4")?.innerText.trim();
    const before = new Map([...document.querySelectorAll("video")].map((v) => [v, srcOf(v)]));
    const skipped = new Set();
    button.click();

    let video = null;
    for (const end = Date.now() + 12000; !video && Date.now() < end; ) {
      await sleep(150);
      for (const v of document.querySelectorAll("video")) {
        const src = srcOf(v);
        if (!src || before.get(v) === src) continue;
        if (/^https?:/.test(src)) {
          video = v;
          break;
        }
        // An intro held in memory: tell the page it ended, so it moves on.
        if (src.startsWith("blob:") && !skipped.has(v)) {
          skipped.add(v);
          v.dispatchEvent(new Event("ended"));
        }
      }
    }
    if (video) {
      video.pause();
      add(video, heading, card);
    } else {
      missed++;
    }
  }
  return { videos: [...found.values()], missed };
}

// The active tab, once Chrome has let us read its site. Null if it can't be used.
async function openableTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab || !/^https?:/.test(tab.url || "")) {
    alert("Open the page with the video first.");
    return null;
  }
  const { hostname, protocol } = new URL(tab.url);
  // Match patterns have no port. Chrome asks once per site.
  const granted = await chrome.permissions.request({ origins: [`${protocol}//${hostname}/*`] });
  return granted ? tab : null;
}

async function runInTab(tab, func) {
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: installThumbnailFinder });
  const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func });
  return result;
}

async function submitMedia(tab, media) {
  // Only the site you're on gets its own cookies back, never another host.
  if (new URL(media.url).origin === new URL(tab.url).origin) {
    const cookies = await chrome.cookies.getAll({ url: media.url });
    media.cookie = cookies.map((c) => `${c.name}=${c.value}`).join("; ");
  }
  await submitUrl(tab.url, media);
}

grabAllBtn.addEventListener("click", async () => {
  const label = grabAllBtn.textContent;
  try {
    const tab = await openableTab();
    if (!tab) return;
    grabAllBtn.disabled = true;
    grabAllBtn.textContent = "Opening each video… leave the tab open";
    const { videos, missed } = await runInTab(tab, collectAllVideos);
    if (!videos.length) {
      alert("No videos found on this page. If it needs a login, log in first.");
      return;
    }
    const note = missed ? `\n\n${missed} more didn't open and will be skipped.` : "";
    if (!confirm(`Found ${videos.length} video(s). Download them all?${note}`)) return;
    for (const media of videos) await submitMedia(tab, media);
  } catch (e) {
    alert(`Could not read the videos on this page: ${e.message}`);
  } finally {
    grabAllBtn.disabled = false;
    grabAllBtn.textContent = label;
  }
});

grabPlayingBtn.addEventListener("click", async () => {
  try {
    const tab = await openableTab();
    if (!tab) return;
    const media = await runInTab(tab, findPlayingMedia);
    if (!media) {
      alert("No video has started on this page. Press play, then try again.");
      return;
    }
    if (!/^https?:/.test(media.url)) {
      alert(
        "This player isn't showing a downloadable file right now.\n\n" +
        "If an intro is playing, skip it and try again once the video itself starts. " +
        "Otherwise try \"Grab current tab\"."
      );
      return;
    }
    await submitMedia(tab, media);
  } catch (e) {
    alert(`Could not read the player on this page: ${e.message}`);
  }
});

// --- Clipboard: manual "read now" button (always reliable, user gesture) ---
pasteNowBtn.addEventListener("click", async () => {
  try {
    const text = (await navigator.clipboard.readText()).trim();
    if (URL_REGEX.test(text)) {
      submitUrl(text);
    } else if (text) {
      urlInput.value = text;
      urlInput.focus();
    }
  } catch (e) {
    alert("Couldn't read the clipboard. Click into the panel and try again.");
  }
});

// --- Clipboard: optional auto-watch while this panel has focus ---
// Browsers only allow reading the clipboard from a focused, permitted
// document, so this can't truly react to a system-wide Ctrl+C — it
// polls while the panel itself is focused. Use the 📋 button above for
// a guaranteed one-click grab instead.
let clipboardWatchOn = false;
let lastClipboardText = "";

clipboardWatchBtn.addEventListener("click", async () => {
  clipboardWatchOn = !clipboardWatchOn;
  clipboardWatchBtn.textContent = `Auto-grab from clipboard: ${clipboardWatchOn ? "ON" : "OFF"}`;
  clipboardWatchBtn.classList.toggle("active", clipboardWatchOn);
  if (clipboardWatchOn) {
    try {
      lastClipboardText = (await navigator.clipboard.readText()).trim();
    } catch (e) {
      lastClipboardText = "";
    }
  }
});

setInterval(async () => {
  if (!clipboardWatchOn) return;
  try {
    const text = (await navigator.clipboard.readText()).trim();
    if (text && text !== lastClipboardText) {
      lastClipboardText = text;
      if (URL_REGEX.test(text)) submitUrl(text);
    }
  } catch (e) {
    // No clipboard permission right now (panel not focused) — try again later.
  }
}, 1000);

// --- Native messaging: shared helper ---
// Wraps chrome.runtime.connectNative in a promise so both "start server"
// and "browse for folder" can share the same connect/error-handling logic.
function callNativeHost(payload) {
  return new Promise((resolve, reject) => {
    let port;
    try {
      port = chrome.runtime.connectNative(NATIVE_HOST_NAME);
    } catch (e) {
      reject(new Error(
        "Native messaging host isn't installed yet. Run install_windows.bat " +
        "(or the mac/linux script) in the native-host folder once, then reload " +
        "the extension and try again."
      ));
      return;
    }

    let responded = false;
    port.onMessage.addListener((msg) => {
      responded = true;
      resolve(msg);
    });
    port.onDisconnect.addListener(() => {
      // The native host answers once and exits by design — that always
      // leaves a lastError on disconnect. Reading it here (even when we
      // already got our answer) is what "consumes" it, so Chrome doesn't
      // log a spurious "Unchecked runtime.lastError" warning.
      const lastError = chrome.runtime.lastError;
      if (!responded) {
        const detail = lastError && lastError.message
          ? lastError.message
          : "No details given by Chrome.";
        reject(new Error(
          `Couldn't reach the native messaging host.\n\nChrome said: ${detail}\n\n` +
          "Run install_windows.bat (or the mac/linux script) in the native-host " +
          "folder once, then reload this extension and try again."
        ));
      }
    });
    port.postMessage(payload);
  });
}

// --- Server status + "Start local server" ---
async function checkServerStatus() {
  try {
    const res = await fetch(`${SERVER_HTTP}/api/health`);
    if (res.ok) {
      serverDot.className = "status-dot up";
      serverStatusText.textContent = "Local server running";
      startServerBtn.hidden = true;
      serverWarning.hidden = true;
      return;
    }
  } catch (e) {
    // fall through to "down" state below
  }
  serverDot.className = "status-dot down";
  serverStatusText.textContent = "Local server not running";
  startServerBtn.hidden = false;
}
checkServerStatus();
setInterval(checkServerStatus, 3000);

startServerBtn.addEventListener("click", async () => {
  startServerBtn.disabled = true;
  startServerBtn.textContent = "Starting…";
  try {
    const msg = await callNativeHost({ action: "start" });
    if (msg.status === "error") {
      alert(msg.error || "Could not start the server.");
    }
    // "started" or "already_running": let the status poll pick it up in a
    // couple of seconds — the server takes a moment to bind its port.
    setTimeout(checkServerStatus, 1500);
  } catch (e) {
    alert(e.message);
  }
  startServerBtn.disabled = false;
  startServerBtn.textContent = "Start local server";
});

// --- Settings: download folder ---
browseDirBtn.addEventListener("click", async () => {
  browseDirBtn.disabled = true;
  browseDirBtn.textContent = "Opening…";
  try {
    const msg = await callNativeHost({ action: "browse_folder" });
    if (msg.status === "picked" && msg.path) {
      downloadDirInput.value = msg.path;
      saveDirBtn.click();
    } else if (msg.status === "error") {
      alert(msg.error || "Could not open the folder picker.");
    }
    // "cancelled": user closed the dialog without picking — nothing to do.
  } catch (e) {
    alert(e.message);
  }
  browseDirBtn.disabled = false;
  browseDirBtn.textContent = "Browse…";
});

function applyCookiesUi(useCookies, browser) {
  useCookiesCheckbox.checked = !!useCookies;
  cookiesBrowserRow.hidden = !useCookies;
  if (browser) cookiesBrowserSelect.value = browser;
}

useCookiesCheckbox.addEventListener("change", () => {
  cookiesBrowserRow.hidden = !useCookiesCheckbox.checked;
  saveCookiesBtn.click(); // ticking the box alone used to change nothing
});

settingsToggleBtn.addEventListener("click", async () => {
  const opening = settingsPanel.hidden;
  settingsPanel.hidden = !opening;
  if (opening) {
    settingsStatus.textContent = "";
    settingsStatus.className = "hint";
    try {
      const res = await fetch(`${SERVER_HTTP}/api/settings`);
      const data = await res.json();
      downloadDirInput.value = data.download_dir || "";
      applyCookiesUi(data.use_browser_cookies, data.cookies_browser || "chrome");
    } catch (e) {
      settingsStatus.textContent = "Can't reach the server to load the current settings.";
      settingsStatus.className = "hint error";
    }
  }
});

saveDirBtn.addEventListener("click", async () => {
  const dir = downloadDirInput.value.trim();
  if (!dir) return;
  settingsStatus.textContent = "Saving…";
  settingsStatus.className = "hint";
  try {
    const res = await fetch(`${SERVER_HTTP}/api/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ download_dir: dir }),
    });
    const data = await res.json();
    if (!res.ok) {
      settingsStatus.textContent = data.error || "Could not save that folder.";
      settingsStatus.className = "hint error";
    } else {
      settingsStatus.textContent = `Saved. New downloads go to: ${data.download_dir}`;
      settingsStatus.className = "hint success";
    }
  } catch (e) {
    settingsStatus.textContent = "Can't reach the local server.";
    settingsStatus.className = "hint error";
  }
});

saveCookiesBtn.addEventListener("click", async () => {
  settingsStatus.textContent = "Saving…";
  settingsStatus.className = "hint";
  try {
    const res = await fetch(`${SERVER_HTTP}/api/settings`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        use_browser_cookies: useCookiesCheckbox.checked,
        cookies_browser: cookiesBrowserSelect.value,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      settingsStatus.textContent = data.error || "Could not save cookie settings.";
      settingsStatus.className = "hint error";
    } else {
      applyCookiesUi(data.use_browser_cookies, data.cookies_browser);
      const msg = data.use_browser_cookies
        ? `Cookies enabled (${data.cookies_browser}).`
        : "Browser cookies disabled.";
      settingsStatus.textContent = msg;
      settingsStatus.className = "hint success";
    }
  } catch (e) {
    settingsStatus.textContent = "Can't reach the local server.";
    settingsStatus.className = "hint error";
  }
});
