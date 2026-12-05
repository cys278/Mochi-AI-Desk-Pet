#!/usr/bin/env python3
"""Register Mochi's MCP server with Claude Desktop and/or Cursor.

    ~/.mochi/venv/bin/python tools/install_mcp.py            # both, if installed
    ~/.mochi/venv/bin/python tools/install_mcp.py --print    # just show the JSON

Existing MCP servers in those config files are kept; a .bak copy is written first.
"""
from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

HOME = Path.home()
ENTRY = {"command": str(HOME / ".mochi" / "venv" / "bin" / "python"),
         "args": [str(HOME / ".mochi" / "app" / "mcp_server.py")]}
TARGETS = {
    "Claude Desktop": HOME / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json",
    "Cursor": HOME / ".cursor" / "mcp.json",
}


def install(path: Path) -> str:
    data = {}
    if path.exists():
        shutil.copy2(path, path.with_suffix(path.suffix + ".bak"))
        try:
            data = json.loads(path.read_text() or "{}")
        except json.JSONDecodeError:
            return f"skipped: {path} isn't valid JSON (fix it, then run this again)"
    data.setdefault("mcpServers", {})["mochi"] = ENTRY
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return f"added to {path}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--print", action="store_true", help="only print the config entry")
    a = ap.parse_args()
    snippet = json.dumps({"mcpServers": {"mochi": ENTRY}}, indent=2)
    if a.print:
        print(snippet)
        return
    any_done = False
    for name, path in TARGETS.items():
        if path.parent.exists():
            print(f"✅ {name}: {install(path)}")
            any_done = True
    if not any_done:
        print("Neither Claude Desktop nor Cursor was found. Add this to your MCP client's config:\n" + snippet)
    else:
        print("\nRestart the app, then ask: “What did I work on this week? (use Mochi)”")
        print("Note: answers from a cloud AI app go to that provider. Mochi shares summaries only by default.")


if __name__ == "__main__":
    main()
