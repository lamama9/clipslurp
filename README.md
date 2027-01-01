# <img src="extension/icons/icon128.png" width="40" alt=""> Clipslurp

A Chrome extension that downloads the video on your current tab with one
shortcut, using [yt-dlp](https://github.com/yt-dlp/yt-dlp) on your own
computer. It works with YouTube, Instagram, Facebook and the many other sites
yt-dlp supports.

![Clipslurp side panel with a finished download](docs/screenshot.png)

## Features

- **One shortcut.** Press `Ctrl+Shift+S` (`Command+Shift+S` on Mac) on a video page.
- **Other ways to grab.** Paste a link, grab the current tab, or let the panel
  pick up links from your clipboard while it has focus.
- **Grab playing video** saves what the page's player is using, for sites that
  need a login or that yt-dlp can't read.
- **Grab all videos on page** opens each one in turn and queues them all.
- **Live progress** with thumbnail, speed and time left, and a Stop button.
- **No duplicates.** A video already in your download folder isn't fetched again.
- **Click to open** a finished video in your default player.
- **Runs locally.** There is no cloud service and no account. Your computer
  connects directly to the video site.

## Requirements

- Google Chrome
- [Python](https://www.python.org/downloads/) 3.10 or newer, on your PATH
- [ffmpeg](https://ffmpeg.org/download.html) on your PATH, to merge video and audio
- Recommended for YouTube: [Node.js](https://nodejs.org/) 22 or newer, or
  [Deno](https://deno.com/). Without one, some formats may be missing.

## Install

### 1. Get the files

Download the ZIP from the green **Code** button and extract it, or clone it:

```bash
git clone https://github.com/lamama9/clipslurp.git
```

Keep the folder somewhere permanent, because Chrome runs the extension from it.

### 2. Run the one-time setup

**Windows:** double-click `native-host/install_windows.bat`.

**macOS / Linux:**

```bash
python3 -m pip install -r server/requirements.txt
bash native-host/install_mac_linux.sh
```

This installs the Python packages and lets Chrome start the server for you. If
you move the folder or switch to another user account, run it again.

### 3. Load the extension

1. Open `chrome://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and choose the `extension` folder.

## Use

1. Click the Clipslurp icon to open the side panel.
2. If the status dot is red, click **Start local server**. On Windows a console
   window opens; closing it stops the server.
3. Go to a video and press `Ctrl+Shift+S`, or paste a link and click **Grab**.

Videos are saved to `Downloads/clipslurp` in your home folder. Click ⚙ to
choose another folder or turn on **Use browser cookies** (for sites that
require login). To change the shortcut, open `chrome://extensions/shortcuts`.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| "Couldn't reach the native messaging host" | Run the setup in step 2 again, then reload the extension. |
| "Missing Python packages" | Run the command shown in the message. |
| The server window closes immediately | Run `python server/server.py` in a terminal to see the error. |
| A site stopped working | Update yt-dlp: `python -m pip install -U "yt-dlp[default]"`, then restart the server. |
| Video and audio aren't merged | Check that `ffmpeg -version` works in a terminal. |
| A private / members-only video fails | Start the video (skip any intro) and click **Grab playing video**. **Use browser cookies** in Settings (⚙) also helps on sites yt-dlp supports, but on Windows it usually works only with Firefox. |

## How it works

Chrome extensions can't run Python, so there are three parts:

| Folder | Role |
| --- | --- |
| `extension/` | The side panel and shortcut. |
| `server/` | A Flask server on `127.0.0.1:5000` that runs yt-dlp and sends progress over a WebSocket. |
| `native-host/` | A small helper Chrome starts to launch the server or open the folder picker. |

The server listens only on your own computer and refuses requests from web
pages; only this extension's ID is accepted. If you fork the project and change
the `key` in `extension/manifest.json`, update the ID in `server/server.py` and
`native-host/_write_manifest.py` too.

## Legal

Download only content you have the right to save, and respect copyright and each
site's terms. This project is not affiliated with yt-dlp or any video site.

## License

[MIT](LICENSE)
