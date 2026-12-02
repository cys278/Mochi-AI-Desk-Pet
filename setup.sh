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
echo "🍡 Installing Mochi's libraries (1-2 minutes)..."
rm -rf "$VENV" .venv
clean $PY -m venv "$VENV"
clean "$VENV/bin/pip" install -q --upgrade pip
clean "$VENV/bin/pip" install -q -r requirements.txt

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

echo "📦 Creating the Mochi app..."
chmod +x run.sh
mkdir -p "$HOME/Applications"
APP="$HOME/Applications/Mochi.app"
rm -rf "$APP"
cat > "$APPDIR/launcher.applescript" <<EOF
do shell script quoted form of "$HERE/run.sh" & " >> " & quoted form of "$APPDIR/mochi.log" & " 2>&1 &"
EOF
osacompile -o "$APP" "$APPDIR/launcher.applescript"

echo ""
echo "✅ All set! Start Mochi any of these ways:"
echo "   • Press ⌘+Space, type 'Mochi', press Enter"
echo "   • Open ~/Applications and double-click Mochi"
echo "   • Or in Terminal: ./run.sh"
open -R "$APP" 2>/dev/null || true
