"""COMMS-20: scripts/live_smoke.py against a real local HTTP app the test starts itself.

No live harness run: the server is the in-process app on 127.0.0.1 with the test fixtures, and the token
is issued by the test. Nothing here reaches a tunnel, a real agent or a webhook.
"""

from __future__ import annotations

import asyncio
import importlib.util
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from agent_harness.mcp_server import http_app, issue_token

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "live_smoke.py"


def _load() -> Any:
    spec = importlib.util.spec_from_file_location("live_smoke", SCRIPT)
    assert spec and spec.loader, f"missing {SCRIPT}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@asynccontextmanager
async def _serve(app: Any) -> AsyncIterator[str]:
    import uvicorn

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    task = asyncio.create_task(server.serve())
    try:
        while not server.started:
            await asyncio.sleep(0.05)
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        await task


async def _run(main: Callable[..., int], argv: list[str], env: dict[str, str]) -> int:
    # The script uses a blocking client; run it off the event loop that serves the app.
    return await asyncio.to_thread(main, argv, env)


async def test_rejects_missing_and_wrong_token_and_accepts_a_valid_one(bus, capsys):
    smoke = _load()
    token = await issue_token(bus.db, "remote")
    async with _serve(http_app(bus)) as url:
        code = await _run(smoke.main, ["--url", url], {"HARNESS_SMOKE_TOKEN": token})
    out = capsys.readouterr()
    text = out.out + out.err
    assert code == 0, text
    lines = text.splitlines()
    assert any("no token" in line and "PASS" in line and "401" in line for line in lines), text
    assert any("wrong token" in line and "PASS" in line and "401" in line for line in lines), text
    assert any("valid token" in line and "PASS" in line for line in lines), text
    assert "FAIL" not in text
    assert token not in text
    assert "hns_" not in text
    assert "Bearer" not in text and "authorization" not in text.lower()


async def test_valid_token_check_reads_the_env_var_named_by_token_env(bus, capsys):
    smoke = _load()
    token = await issue_token(bus.db, "remote")
    async with _serve(http_app(bus)) as url:
        code = await _run(smoke.main, ["--url", url, "--token-env", "MY_TOKEN"], {"MY_TOKEN": token})
    text = capsys.readouterr().out
    assert code == 0, text
    assert any("valid token" in line and "PASS" in line for line in text.splitlines()), text
    assert token not in text


async def test_valid_token_check_is_skipped_when_the_env_var_is_unset(bus, capsys):
    smoke = _load()
    async with _serve(http_app(bus)) as url:
        code = await _run(smoke.main, ["--url", url], {})
    text = capsys.readouterr().out
    assert code == 0, text
    assert any("valid token" in line and "SKIP" in line for line in text.splitlines()), text
    assert "HARNESS_SMOKE_TOKEN" in text  # names the variable, never a value


async def test_a_revoked_token_fails_the_valid_check_and_exits_non_zero(bus, capsys):
    smoke = _load()
    token = await issue_token(bus.db, "remote")
    await bus.db.revoke_tokens("remote")
    async with _serve(http_app(bus)) as url:
        code = await _run(smoke.main, ["--url", url], {"HARNESS_SMOKE_TOKEN": token})
    text = capsys.readouterr().out
    assert code != 0
    assert any("valid token" in line and "FAIL" in line and "401" in line for line in text.splitlines()), text
    assert token not in text


async def test_an_endpoint_without_auth_fails_and_exits_non_zero(capsys):
    smoke = _load()

    async def open_app(scope: dict, receive: Any, send: Any) -> None:  # accepts anyone: the bug to catch
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"{}"})

    async with _serve(open_app) as url:
        code = await _run(smoke.main, ["--url", url], {})
    text = capsys.readouterr().out
    assert code != 0
    assert any("no token" in line and "FAIL" in line and "200" in line for line in text.splitlines()), text


async def test_an_unreachable_endpoint_fails_and_exits_non_zero(capsys):
    smoke = _load()
    url = f"http://127.0.0.1:{_free_port()}/mcp"
    code = await _run(smoke.main, ["--url", url, "--timeout", "2"], {})
    text = capsys.readouterr().out
    assert code != 0
    assert "FAIL" in text


@pytest.mark.parametrize(
    "url",
    [
        "https://user:secret@example.com/mcp",
        "ftp://example.com/mcp",
        "example.com/mcp",
        "http://127.0.0.1:99999/secret",
    ],
)
def test_refuses_urls_with_credentials_a_bad_port_or_a_non_http_scheme(url, capsys):
    smoke = _load()
    with pytest.raises(SystemExit) as exc:
        smoke.main(["--url", url], {})
    assert exc.value.code != 0
    out = capsys.readouterr()
    assert "secret" not in out.out + out.err


def test_script_starts_no_thread_and_sends_no_webhook():
    source = SCRIPT.read_text(encoding="utf-8")
    for forbidden in ("agent_harness", "post_message", "start_thread", "WEBHOOK", "subprocess"):
        assert forbidden not in source, forbidden


async def test_valid_token_check_closes_the_mcp_session_it_opened(bus, capsys):
    smoke = _load()
    token = await issue_token(bus.db, "remote")
    inner = http_app(bus)
    seen: list[tuple[str, int]] = []

    async def recording(scope: dict, receive: Any, send: Any) -> None:
        async def send_and_record(message: dict) -> None:
            if message["type"] == "http.response.start":
                seen.append((scope["method"], message["status"]))
            await send(message)

        await inner(scope, receive, send_and_record if scope["type"] == "http" else send)

    async with _serve(recording) as url:
        code = await _run(smoke.main, ["--url", url], {"HARNESS_SMOKE_TOKEN": token})
    assert code == 0, capsys.readouterr().out
    deletes = [status for method, status in seen if method == "DELETE"]
    assert deletes and all(200 <= s < 300 for s in deletes), seen


async def test_a_failed_session_close_does_not_fail_the_valid_token_check(capsys):
    smoke = _load()

    async def slow_delete_app(scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return
        auth = dict(scope["headers"]).get(b"authorization", b"")
        if auth != b"Bearer good":
            await send({"type": "http.response.start", "status": 401, "headers": []})
        elif scope["method"] == "DELETE":
            await asyncio.sleep(3)  # longer than --timeout: the close times out
            await send({"type": "http.response.start", "status": 200, "headers": []})
        else:
            headers = [(b"mcp-session-id", b"s1")]
            await send({"type": "http.response.start", "status": 200, "headers": headers})
        await send({"type": "http.response.body", "body": b"{}"})

    async with _serve(slow_delete_app) as url:
        code = await _run(smoke.main, ["--url", url, "--timeout", "1"], {"HARNESS_SMOKE_TOKEN": "good"})
    text = capsys.readouterr().out
    assert code == 0, text
    assert any("valid token" in line and "PASS" in line and "200" in line for line in text.splitlines()), text


async def test_a_whitespace_only_token_is_skipped_not_sent(bus, capsys):
    smoke = _load()
    async with _serve(http_app(bus)) as url:
        code = await _run(smoke.main, ["--url", url], {"HARNESS_SMOKE_TOKEN": " \n"})
    text = capsys.readouterr().out
    assert code == 0, text
    assert any("valid token" in line and "SKIP" in line for line in text.splitlines()), text
