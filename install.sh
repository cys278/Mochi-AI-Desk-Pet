#!/bin/bash
# One-line install:
#   curl -fsSL https://raw.githubusercontent.com/cys278/Mochi-AI-Desk-Pet/main/install.sh | bash
# Installs to ~/.mochi/src (outside iCloud), sets everything up, and creates ~/Applications/Mochi.app.
# Run it again any time to update.
set -e
REPO="https://github.com/cys278/Mochi-AI-Desk-Pet.git"
DEST="$HOME/.mochi/src"

if [ "$(uname)" != "Darwin" ]; then echo "Mochi runs on macOS."; exit 1; fi
if ! xcode-select -p >/dev/null 2>&1; then
  echo "Installing Apple's command line tools (git + Python). Click Install in the popup, then run this again."
  xcode-select --install || true
  exit 1
fi
mkdir -p "$HOME/.mochi" && chmod 700 "$HOME/.mochi"
if [ -d "$DEST/.git" ]; then
  echo "🍡 Updating Mochi…"
  git -C "$DEST" pull --ff-only
else
  echo "🍡 Downloading Mochi…"
  git clone --depth 1 "$REPO" "$DEST"
fi
cd "$DEST" && ./setup.sh
