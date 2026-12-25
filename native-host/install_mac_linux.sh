#!/bin/bash
# One-time setup so Chrome can launch the Reel Grabber server for you.
set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "Reel Grabber - native messaging host setup"
echo "============================================"

echo "Creating launcher..."
cat > "$SCRIPT_DIR/host_launcher.sh" << EOF
#!/bin/bash
exec python3 "$SCRIPT_DIR/host.py"
EOF
chmod +x "$SCRIPT_DIR/host_launcher.sh"

echo "Writing native messaging manifest..."
python3 "$SCRIPT_DIR/_write_manifest.py"

if [[ "$OSTYPE" == "darwin"* ]]; then
  TARGET_DIR="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"
else
  TARGET_DIR="$HOME/.config/google-chrome/NativeMessagingHosts"
fi
mkdir -p "$TARGET_DIR"
cp "$SCRIPT_DIR/com.reelgrabber.host.json" "$TARGET_DIR/com.reelgrabber.host.json"

echo
echo "Done. Reload the extension at chrome://extensions, then try"
echo "\"Start local server\" in the side panel."
