#!/bin/bash
# Starts Mochi with a clean environment so Anaconda & co. can't interfere.
cd "$(dirname "$0")"
VENV="$HOME/.mochi/venv"
if [ ! -x "$VENV/bin/python" ]; then
  echo "Mochi isn't set up yet. Run ./setup.sh first."
  exit 1
fi
open -ga Ollama 2>/dev/null || true   # wake up the local AI if it's installed
exec env -i HOME="$HOME" USER="$USER" TMPDIR="${TMPDIR:-/tmp}" LANG=en_US.UTF-8 \
  PATH="/usr/bin:/bin:/usr/sbin:/sbin" "$VENV/bin/python" "$(pwd)/main.py"
