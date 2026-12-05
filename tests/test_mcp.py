"""The MCP server, exercised by the official MCP Python SDK client (protocol conformance)."""
import asyncio
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

mcp = pytest.importorskip("mcp")
from mcp import ClientSession, StdioServerParameters  # noqa: E402
from mcp.client.stdio import stdio_client  # noqa: E402

from mochi.db import DB  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


def _get(obj, camel, snake):
    """SDK versions differ: serverInfo/server_info, isError/is_error."""
    return getattr(obj, snake) if hasattr(obj, snake) else getattr(obj, camel)


def err(result):
    return _get(result, "isError", "is_error")


def _make_db():
    home = Path(tempfile.mkdtemp())
    db = DB(home / "mochi.db")
    start = time.time() - 2 * 3600
    for i in range(400):
        db.add_sample(start + i * 5, 5, "Code", "router.py - CMPT471-VLAN-lab", "", None)
    db.add_activity(start, start + 2000, "Configuring VLAN trunk ports", "Deep work", "CMPT 471 lab", 4)
    db.add_deadline("MATH 309 final", time.time() + 3 * 86400)
    db.add_job("Shopify", "Backend Intern", "Greenhouse")
    return home


async def _session(home: Path):
    env = {"MOCHI_HOME": str(home), "MOCHI_NO_AI": "1", "PATH": os.environ.get("PATH", "")}
    env.update({k: os.environ[k] for k in ("MOCHI_KEY", "MOCHI_NO_KEYCHAIN") if k in os.environ})
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server.py"),
                                                                 "--db", str(home / "mochi.db")], env=env)
    return params


def test_official_client_can_use_every_tool():
    home = _make_db()

    async def run():
        async with stdio_client(await _session(home)) as (r, w), ClientSession(r, w) as s:
            init = await s.initialize()
            assert _get(init, "serverInfo", "server_info").name == "mochi"
            tools = {t.name for t in (await s.list_tools()).tools}
            assert {"get_day_summary", "search_history", "add_deadline", "complete_task"} <= tools

            day = await s.call_tool("get_day_summary", {})
            assert not err(day) and "Focused work" in day.content[0].text

            hist = await s.call_tool("search_history", {"query": "vlan trunk"})
            assert "VLAN" in hist.content[0].text
            assert "router.py" not in hist.content[0].text     # summaries only by default, no window titles

            added = await s.call_tool("add_deadline", {"text": "CMPT 471 report due in 2 days"})
            assert not err(added), added.content[0].text
            assert "CMPT 471 report" in (await s.call_tool("list_tasks", {})).content[0].text

            done = await s.call_tool("complete_task", {"description": "finished the math 309 final"})
            assert not err(done) and "MATH 309" in done.content[0].text

            bad = await s.call_tool("add_reminder", {"text": "call mom"})      # no time -> tool error, not crash
            assert err(bad)

            jobs = await s.call_tool("list_job_applications", {})
            assert "Shopify" in jobs.content[0].text
            for name in ("get_week_summary", "get_standup", "get_study_time"):
                assert not err(await s.call_tool(name, {})), name

    asyncio.run(run())
