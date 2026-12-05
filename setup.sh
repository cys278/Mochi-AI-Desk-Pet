#!/bin/bash
# One-time setup for Mochi. Free, no accounts. Re-run any time to repair things.
set -e
cd "$(dirname "$0")"
HERE="$(pwd)"
APPDIR="$HOME/.mochi"
VENV="$APPDIR/venv"        # outside iCloud/Desktop on purpose: iCloud breaks Python libraries
PY=/usr/bin/python3        # Apple's Python, not Anaconda's

clean() {  # run a command without Anaconda/other tools' settings
  env -i HOME="$HOME" USER="$USER" TMPDIR="${TMPDIR:-/tmp}" LANG=en_US.UTF-8 \
    PATH="/usr/bin:/bin:/usr/sbin:/sbin" "$@"
}

if ! $PY -c "import sys" 2>/dev/null; then
  echo "Apple's Python is missing. Run:  xcode-select --install   then run ./setup.sh again."
  exit 1
fi

mkdir -p "$APPDIR"; chmod 700 "$APPDIR"
rm -rf .venv  # old location (inside iCloud-synced folders) no longer used
if [ "$1" = "--clean" ] || [ ! -x "$VENV/bin/python" ]; then
  echo "🍡 Installing Mochi's libraries (1-2 minutes)..."
  rm -rf "$VENV"
  clean $PY -m venv "$VENV"
  clean "$VENV/bin/pip" install -q --upgrade pip
else
  echo "🍡 Updating Mochi's libraries..."
fi
clean "$VENV/bin/pip" install -q -r requirements.txt

# Copy Mochi into its own private folder. The app runs from there, so it never needs
# permission to read your Desktop/Documents (macOS blocks that silently).
echo "📁 Copying Mochi to $APPDIR/app ..."
RUNDIR="$APPDIR/app"
rm -rf "$RUNDIR"; mkdir -p "$RUNDIR"
cp -R main.py mcp_server.py run.sh requirements.txt mochi assets tools eval "$RUNDIR/"
find "$RUNDIR" -name __pycache__ -prune -exec rm -rf {} +
chmod +x "$RUNDIR/run.sh"

echo "🔍 Checking the window system..."
if ! clean "$VENV/bin/python" -c "from PySide6.QtWidgets import QApplication; QApplication([])" 2>/dev/null; then
  echo "❌ Qt couldn't start. Send this to Claude:"
  clean env QT_DEBUG_PLUGINS=1 "$VENV/bin/python" -c "from PySide6.QtWidgets import QApplication; QApplication([])" 2>&1 \
    | grep -iE "cocoa|cannot|error|not loaded|reason" | head -20
  exit 1
fi

echo "🧠 Setting up the local AI..."
OLLAMA="$(command -v ollama || true)"
[ -z "$OLLAMA" ] && [ -x /Applications/Ollama.app/Contents/Resources/ollama ] && OLLAMA=/Applications/Ollama.app/Contents/Resources/ollama
if [ -n "$OLLAMA" ]; then
  open -ga Ollama 2>/dev/null || true
  for _ in $(seq 1 20); do curl -s http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 1; done
  "$OLLAMA" list 2>/dev/null | grep -q "llama3.2:3b" || "$OLLAMA" pull llama3.2:3b || echo "⚠️  Model download failed; Mochi will use simple mode."
else
  echo "⚠️  Ollama isn't installed (free: https://ollama.com/download). Mochi will use simple mode until it is."
fi

APP="$HOME/Applications/Mochi.app"
if [ -d "$APP" ] && [ "$1" != "--rebuild-app" ] && [ "$1" != "--clean" ]; then
  echo "📦 Mochi app already exists (kept, so your Mac permissions stay). Use ./setup.sh --rebuild-app to remake it."
else
echo "📦 Creating the Mochi app..."
mkdir -p "$HOME/Applications"
rm -rf "$APP"
# A tiny AppleScript launcher (this kind of app launches reliably on every Mac),
# then renamed to "Mochi" and given Mochi's icon.
osacompile -o "$APP" -e 'do shell script "\"$HOME/.mochi/app/run.sh\" >> \"$HOME/.mochi/mochi.log\" 2>&1 &"'
PL="$APP/Contents/Info.plist"
plutil -replace CFBundleName -string "Mochi" "$PL"
plutil -replace CFBundleDisplayName -string "Mochi" "$PL"
plutil -replace CFBundleIdentifier -string "com.mochi.deskpet" "$PL"
plutil -replace LSUIElement -bool true "$PL"
plutil -replace NSAppleEventsUsageDescription -string "Mochi reads the name of your active app, window and browser tab to understand what you are working on. Nothing leaves your Mac." "$PL"
plutil -remove CFBundleIconName "$PL" >/dev/null 2>&1 || true
rm -f "$APP/Contents/Resources/Assets.car"

ICONSET="$APPDIR/Mochi.iconset"
rm -rf "$ICONSET"; mkdir -p "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s assets/icon.png --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) assets/icon.png --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/applet.icns"
rm -rf "$ICONSET"

codesign --force --deep -s - "$APP" >/dev/null 2>&1 || true
touch "$APP"
/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -f "$APP" >/dev/null 2>&1 || true
fi

# Voice input (push-to-talk) needs these two descriptions in the app, or macOS refuses the mic.
PL="$APP/Contents/Info.plist"
if [ -f "$PL" ] && ! plutil -extract NSSpeechRecognitionUsageDescription raw "$PL" >/dev/null 2>&1; then
  plutil -replace NSMicrophoneUsageDescription -string "Mochi listens only while you hold the mic button in chat, using on-device speech recognition." "$PL"
  plutil -replace NSSpeechRecognitionUsageDescription -string "Mochi turns what you say into chat messages, on your Mac." "$PL"
  codesign --force --deep -s - "$APP" >/dev/null 2>&1 || true
  echo "🎙  Added voice support to the Mochi app."
  echo "    One-time: macOS may ask again for Screen Recording / Accessibility for Mochi. Turn them back on."
fi

echo ""
echo "✅ All set! (After changing Mochi's code, run ./setup.sh again to update the app.)"
echo "Start Mochi any of these ways:"
echo "   • Press ⌘+Space, type 'Mochi', press Enter"
echo "   • Open ~/Applications and double-click Mochi"
echo "   • Or in Terminal: ./run.sh"
open -R "$APP" 2>/dev/null || true
