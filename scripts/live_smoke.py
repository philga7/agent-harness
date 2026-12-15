#!/usr/bin/env python3
"""Smoke-check a running agent-harness MCP endpoint's bearer auth (COMMS-20).

    uv run python scripts/live_smoke.py --url https://<tunnel-host>/mcp [--token-env HARNESS_SMOKE_TOKEN]

Checks, each one HTTP POST of an MCP ``initialize`` request:

1. no token: expect 401.
2. a random wrong token: expect 401.
3. valid token, read from the env var named by ``--token-env`` (default ``HARNESS_SMOKE_TOKEN``):
   expect a 2xx. Skipped when that variable is unset.

It prints one line per check with PASS, FAIL or SKIP and the HTTP status code only. It never prints a
header, a token, the URL or a response body, and exits 1 if any check fails. ``initialize`` opens an MCP
session, which the script closes again with a DELETE; it starts no thread, claims no turn and sends no
webhook. See docs/live-run.md.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

import httpx

DEFAULT_TOKEN_ENV = "HARNESS_SMOKE_TOKEN"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "agent-harness-live-smoke", "version": "1"},
    },
}


def _status(client: httpx.Client, url: str, token: str | None) -> int | str:
    """The response status, or the exception class name if the request failed (never its message)."""
    headers = {"accept": "application/json, text/event-stream", "content-type": "application/json"}
    if token is not None:
        headers["authorization"] = f"Bearer {token}"
    try:
        with client.stream("POST", url, json=INITIALIZE, headers=headers) as r:
            status = r.status_code  # the body is never read or printed
            session = r.headers.get("mcp-session-id")
    except (httpx.HTTPError, httpx.InvalidURL, httpx.StreamError) as exc:
        return type(exc).__name__  # never the message: it can quote the URL
    if session and token is not None:
        # Best effort: close the MCP session that initialize opened. Only initialize's status counts.
        try:
            client.delete(url, headers={**headers, "mcp-session-id": session})
        except (httpx.HTTPError, httpx.StreamError):
            pass
    return status


def _line(name: str, verdict: str, detail: str) -> None:
    print(f"{verdict:<4}  {name:<12} {detail}", flush=True)


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Check that an agent-harness MCP endpoint enforces bearer auth.")
    p.add_argument("--url", required=True, help="the MCP endpoint, e.g. https://<tunnel-host>/mcp")
    p.add_argument(
        "--token-env",
        default=DEFAULT_TOKEN_ENV,
        help=f"env var holding a valid token for the valid-token check (default {DEFAULT_TOKEN_ENV})",
    )
    p.add_argument("--timeout", type=float, default=15.0, help="seconds per request (default 15)")
    args = p.parse_args(argv)
    parts = urlsplit(args.url)
    # Never echo the URL back: it may carry credentials.
    try:
        _ = parts.port  # raises ValueError for a port out of range
    except ValueError:
        p.error("--url has an invalid port")
    if parts.scheme not in ("http", "https") or not parts.hostname:
        p.error("--url must be an http:// or https:// URL")
    if parts.username is not None or parts.password is not None:
        p.error("--url must not contain user:password; pass a token through --token-env")
    return args


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    args = _parse(argv)
    env = os.environ if env is None else env
    failed = False
    with httpx.Client(timeout=args.timeout, follow_redirects=False) as client:
        for name, token in (("no token", None), ("wrong token", f"hns_{secrets.token_urlsafe(32)}")):
            status = _status(client, args.url, token)
            ok = status == 401
            failed |= not ok
            _line(name, "PASS" if ok else "FAIL", f"status {status} (expected 401)")

        token = (env.get(args.token_env) or "").strip() or None
        if token is None:
            _line("valid token", "SKIP", f"{args.token_env} is not set")
        else:
            status = _status(client, args.url, token)
            ok = isinstance(status, int) and 200 <= status < 300
            failed |= not ok
            hint = ""
            if status == 421:
                hint = "; the Host is not allowed: set server.public_url to this endpoint"
            _line("valid token", "PASS" if ok else "FAIL", f"status {status} (expected 2xx){hint}")

    print("FAILED" if failed else "OK", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
