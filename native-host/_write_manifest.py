"""
Run automatically by install_windows.bat / install_mac_linux.sh.
Writes com.reelgrabber.host.json with the launcher's real absolute path
baked in, since Chrome needs an absolute path there — it won't resolve
relative paths itself.
"""

import json
import os
import platform

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LAUNCHER_NAME = "host_launcher.bat" if platform.system() == "Windows" else "host_launcher.sh"
LAUNCHER_PATH = os.path.join(SCRIPT_DIR, LAUNCHER_NAME)

manifest = {
    "name": "com.reelgrabber.host",
    "description": "Launches the Reel Grabber local Python server",
    "path": LAUNCHER_PATH,
    "type": "stdio",
    "allowed_origins": ["chrome-extension://ppmllafmnnophlcabgphmnhfommacefp/"],
}

out_path = os.path.join(SCRIPT_DIR, "com.reelgrabber.host.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump(manifest, f, indent=2)

print(f"Wrote {out_path}")
print(f"  path -> {LAUNCHER_PATH}")
