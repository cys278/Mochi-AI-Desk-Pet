#!/bin/bash
# Mochi checkup: diagnoses install problems and prints the exact fix for each.
cd "$(dirname "$0")"
PY="$HOME/.mochi/venv/bin/python"
[ -x "$PY" ] || { echo "❌ Mochi isn't installed yet. Run ./setup.sh"; exit 1; }
ARCH=""; [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = "1" ] && ARCH="arch -arm64"
exec $ARCH env -i HOME="$HOME" USER="$USER" TMPDIR="${TMPDIR:-/tmp}" LANG=en_US.UTF-8 \
  PATH="/usr/bin:/bin:/usr/sbin:/sbin" "$PY" -m mochi.doctor
