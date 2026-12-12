# Agent instructions for agent-harness

* Read `docs/turn-routing.md` before changing `bus.py`, `db.py` or `orchestrator.py`. Change the doc in
  the same PR as any rule change.
* Every multi-step DB change goes through `Database.tx()` (BEGIN IMMEDIATE). Never trust a sender from
  tool arguments; identity comes from the connection.
* Git and agent CLIs run via argv lists, never a shell. Validate ids with `SafeId` / `ID_PATTERN`.
* Target the `mcp` 2.x SDK (`mcp.server.mcpserver.MCPServer`), not `FastMCP`.
* Run `uv run ruff check src tests`, `uv run ruff format --check src tests` and `uv run pytest` before
  pushing. PR titles: Conventional Commits with `COMMS-<n>` keys (see CONTRIBUTING.md).
