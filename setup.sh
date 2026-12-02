#!/bin/bash
# One-time setup for Mochi. Everything here is free.
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null; then
  echo "Python 3 is missing. Run: xcode-select --install   (then run this script again)"
  exit 1
fi

echo "🍡 Creating a private Python environment..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt

if command -v ollama >/dev/null; then
  echo "🧠 Downloading the local AI model (about 2 GB, one time)..."
  ollama pull llama3.2:3b
else
  echo ""
  echo "⚠️  Ollama (the free local AI) isn't installed yet."
  echo "    Get it from https://ollama.com/download  (or: brew install ollama)"
  echo "    then run:  ollama pull llama3.2:3b"
  echo "    Mochi still works without it, in simple mode."
fi

chmod +x run.sh
echo ""
echo "✅ Done! Start Mochi with:  ./run.sh"
