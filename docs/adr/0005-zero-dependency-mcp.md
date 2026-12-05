# 5. A zero-dependency MCP server

**Context.** Mochi runs on Apple's bundled Python 3.9 (no Homebrew, no Anaconda conflicts). The official MCP SDK
requires Python 3.10+.

**Decision.** Implement the stdio transport and the methods we need (`initialize`, `ping`, `tools/list`,
`tools/call`) directly over JSON-RPC 2.0 in ~250 lines, and verify conformance in CI by driving it with the
**official SDK client** (`tests/test_mcp.py`).

**Privacy.** The server has no network code, but tool results enter the calling assistant's conversation, and a
cloud assistant sends them to its provider. So the default `mcp_detail: "summaries"` shares summaries and
stats only (no window titles, URLs or screen text); `"full"` is opt-in.
