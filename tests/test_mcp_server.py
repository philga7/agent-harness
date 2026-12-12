from __future__ import annotations

import json

import httpx
from mcp import Client

from agent_harness.mcp_server import build_server, http_app, issue_token


def data(result) -> dict:
    if result.structured_content is not None:
        sc = result.structured_content
        return sc.get("result", sc) if isinstance(sc, dict) else sc
    return json.loads(result.content[0].text)


async def test_stdio_identity_drives_turns(bus):
    t = await bus.start_thread(to="alpha", message="write hello.py")
    from agent_harness.models import LeaseMode

    await bus.db.claim_next(mode_for=lambda a: LeaseMode.SYNC, ttl_for=lambda a, m: 60)

    async with Client(build_server(bus, default_agent="beta")) as beta:
        turn = data(await beta.call_tool("get_my_turn", {"thread_id": t.id}))
        assert turn["your_turn"] is False and turn["holder"] == "alpha"
        r = data(
            await beta.call_tool(
                "post_message",
                {"thread_id": t.id, "recipient": "human", "intent": "answer", "payload": "hijack"},
            )
        )
        assert "does not hold the turn" in r["error"]

    async with Client(build_server(bus, default_agent="alpha")) as alpha:
        turn = data(await alpha.call_tool("get_my_turn", {"thread_id": t.id}))
        assert turn["your_turn"] and turn["task"]["payload"] == "write hello.py"
        wt = turn["worktree"]["path"]
        from pathlib import Path

        (Path(wt) / "hello.py").write_text("print('hello')\n")
        r = data(
            await alpha.call_tool(
                "post_message",
                {
                    "thread_id": t.id,
                    "recipient": "beta",
                    "intent": "review",
                    "payload": "please review",
                    "lease_token": turn["lease_token"],
                },
            )
        )
        assert r["next"] == "beta"
        diff = await alpha.call_tool("inspect_agent_diff", {"thread_id": t.id, "target_agent_id": "alpha"})
        assert "hello.py" in diff.content[0].text
        hist = data(await alpha.call_tool("get_thread_history", {"thread_id": t.id}))
        last = hist["messages"][-1]
        assert last["branch"] == f"harness/{t.id}/alpha" and len(last["artifacts"]) == 1


async def test_http_requires_token_and_ignores_spoofed_identity(bus):
    app = http_app(bus)
    await issue_token(bus.db, "remote")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8765") as c:
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        r = await c.post("/mcp", json=body, headers={"x-harness-agent": "alpha"})
        assert r.status_code == 401
        r = await c.post("/mcp", json=body, headers={"authorization": "Bearer wrong"})
        assert r.status_code == 401


async def test_http_token_maps_to_agent(bus):
    """Exercise the middleware directly: the verified id replaces any client header."""
    from agent_harness.mcp_server import AGENT_HEADER, BearerAgentMiddleware

    token = await issue_token(bus.db, "remote")
    seen = {}

    async def inner(scope, receive, send):
        seen["headers"] = dict(scope["headers"])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    app = BearerAgentMiddleware(inner, bus.db)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x") as c:
        r = await c.post("/mcp", headers={"authorization": f"Bearer {token}", "x-harness-agent": "alpha"})
    assert r.status_code == 200
    assert seen["headers"][AGENT_HEADER] == b"remote"


async def test_http_end_to_end_with_real_server(bus):
    """Grok Bot's path: Streamable HTTP + bearer token, through uvicorn."""
    import asyncio
    import socket

    import httpx2
    import uvicorn
    from mcp.client.streamable_http import streamable_http_client

    from agent_harness.models import LeaseMode

    t = await bus.start_thread(to="remote", message="draft a plan")
    await bus.db.claim_next(mode_for=lambda a: LeaseMode.ASYNC, ttl_for=lambda a, m: 300)
    token = await issue_token(bus.db, "remote")

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(http_app(bus), host="127.0.0.1", port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.05)
        url = f"http://127.0.0.1:{port}/mcp"
        headers = {"authorization": f"Bearer {token}", "x-harness-agent": "alpha"}
        async with httpx2.AsyncClient(headers=headers) as http:
            async with Client(streamable_http_client(url, http_client=http)) as c:
                turn = data(await c.call_tool("get_my_turn", {"thread_id": t.id}))
                assert turn["your_turn"] is True  # identity is 'remote' from the token
                r = data(
                    await c.call_tool(
                        "post_message",
                        {
                            "thread_id": t.id,
                            "recipient": "alpha",
                            "intent": "delegate",
                            "payload": "plan: ...",
                            "lease_token": turn["lease_token"],
                        },
                    )
                )
                assert r["next"] == "alpha"
    finally:
        server.should_exit = True
        await task
