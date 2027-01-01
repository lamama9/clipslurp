# Changelog

## 1.4.0 - 2027-01-01

- New **Grab all videos on page** button. It opens each video on the page in
  turn, skips intros, asks once, then downloads them two at a time. Videos you
  already have are skipped, so you can press it again after an interruption.
- Cards for grabbed players now show a thumbnail: the picture from the page, or
  a frame of the video.

## 1.3.1 - 2027-01-01

- Fixed: "Grab playing video" failed with "HTTP Error 416" on sites that send
  the video only in small pieces.
- Long error messages wrap inside the card and no longer show color codes.

## 1.3.0 - 2027-01-01

- New **Grab playing video** button. It saves the file the page's own player is
  using, with your login on that site. Use it where "Grab current tab" finds no
  video, such as members' areas that hand out a link only after you press play.
  Chrome asks for access once per site.
- Fixed: ticking "Use browser cookies" did nothing until you also clicked Save.
- Fixed: browser cookies were used for the download but not for reading the
  page first, so login-only pages still failed.

## 1.2.0 - 2027-01-01

- Added optional **browser cookies** support (Settings → Use browser cookies).
  Lets yt-dlp use your Chrome / Edge / Firefox / … login session so protected
  or members-only videos (e.g. Wix / academy sites) can be downloaded.
  Close the browser completely if yt-dlp says the cookie database is locked
  (common on Windows with Chrome).

## 1.1.1 - 2026-12-26

- New icon to match the name: a film frame being slurped up a straw.

## 1.1.0 - 2026-12-26

- Renamed from Reel Grabber to Clipslurp. If you used an earlier version, run
  the setup in `native-host` again and reload the extension.
- The default download folder is now `Downloads/clipslurp`. A folder you chose
  yourself is kept.

## 1.0.4 - 2026-12-26

- Fixed: several downloads running at once could garble progress messages,
  logging "Uncaught SyntaxError ... in JSON" and freezing cards.

## 1.0.3 - 2026-12-26

- Fixed: cards from before a server restart stayed in the panel, some stuck
  mid-download. The list now matches the server on every reconnect.

## 1.0.2 - 2026-12-26

- Fixed: with flask-sock 1.x the server refused the panel's WebSocket, so
  the red "Can't reach the local server" box stayed up and live progress
  never arrived. The extension's origin is now allowed explicitly.
- yt-dlp can now use Node.js (or deno) for YouTube, and setup installs its
  JavaScript solver package.
- Security: the local server now refuses requests from web pages. Before,
  any open site could start downloads or change the download folder.
- Machine-specific generated files are no longer tracked in git.

## 1.0.1 - 2026-12-26

- Fixed: "Start local server" reported success even when the server crashed
  on launch. It now waits for the server to answer, and names any missing
  Python packages with the command that installs them.
- `install_windows.bat` now installs the server's Python packages.
