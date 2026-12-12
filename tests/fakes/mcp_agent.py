"""A fake CLI agent: reads its MCP config, edits its worktree, posts via stdio MCP.

argv: <mcp_config.json> <recipient> <intent>
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters


async def main() -> None:
    cfg_path, recipient, intent = sys.argv[1:4]
    prompt = sys.stdin.read()
    server = json.loads(Path(cfg_path).read_text())["mcpServers"]["harness"]
    params = StdioServerParameters(command=server["command"], args=server["args"])
    thread = os.environ["HARNESS_THREAD_ID"]
    async with Client(params) as c:
        turn = await c.call_tool("get_my_turn", {"thread_id": thread})
        data = turn.structured_content or json.loads(turn.content[0].text)
        data = data.get("result", data)
        Path(os.getcwd(), f"{os.environ['HARNESS_AGENT_ID']}.txt").write_text("work\n")
        assert "lease_token" in prompt
        await c.call_tool(
            "post_message",
            {
                "thread_id": thread,
                "recipient": recipient,
                "intent": intent,
                "payload": f"done by {os.environ['HARNESS_AGENT_ID']}",
                "lease_token": data["lease_token"],
            },
        )
    print(json.dumps({"result": "posted", "total_cost_usd": 0}))


asyncio.run(main())
