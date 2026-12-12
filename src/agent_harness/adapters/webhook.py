"""Wake a remote, callback-driven agent (Grok Bot routines) over an HTTP webhook.

The remote agent cannot see this machine, so before waking it the harness pushes the
thread's branches to a shared git remote. The agent pushes its own branch back and
ends its turn by calling ``post_message`` on the public MCP endpoint; the bus then
fetches that branch into the local worktree (see ``Bus.post``).
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from ..config import WebhookAgent
from ..prompt import render
from ..worktree import WorktreeManager
from .base import AgentAdapter, TurnContext


class WebhookError(RuntimeError):
    pass


class WebhookAdapter(AgentAdapter):
    is_async = True

    def __init__(
        self,
        agent_id: str,
        cfg: WebhookAgent,
        worktrees: WorktreeManager,
        client: httpx.AsyncClient | None = None,
    ):
        self.agent_id = agent_id
        self.cfg = cfg
        self.worktrees = worktrees
        self._client = client

    def _secret(self, env: str) -> str:
        value = os.environ.get(env, "").strip()
        if not value:
            raise WebhookError(f"environment variable {env} is not set for agent {self.agent_id}")
        return value

    async def body(self, ctx: TurnContext, remote_url: str | None) -> dict[str, Any]:
        return {
            "event": "harness.turn",
            "thread_id": ctx.thread.id,
            "agent_id": self.agent_id,
            "turn": ctx.lease.turn,
            "lease_token": ctx.lease.token,
            "from": ctx.task.sender,
            "intent": ctx.task.intent.value,
            "payload": ctx.task.payload,
            "branch": ctx.worktree.branch,
            "base_sha": ctx.thread.base_sha,
            "git_remote": remote_url,
            "mcp_url": ctx.mcp_url,
            "instructions": render(ctx).replace(ctx.worktree.path, f"your checkout of {ctx.worktree.branch}")
            + (
                f"\nClone or fetch {remote_url}, check out {ctx.worktree.branch}, commit your work and"
                f" push it to that branch BEFORE calling post_message."
                if remote_url
                else ""
            ),
        }

    async def wake(self, ctx: TurnContext) -> str | None:
        url = self._secret(self.cfg.url_env)
        key = self._secret(self.cfg.key_env)
        if not ctx.mcp_url:
            raise WebhookError("server.public_url is not set; a remote agent cannot reach the bus")
        remote_url = await self.worktrees.push_thread_branches(ctx.thread.id, self.cfg.git_remote)
        body = await self.body(ctx, remote_url)
        client = self._client or httpx.AsyncClient(timeout=30)
        try:
            resp = await client.post(url, json=body, headers={"Authorization": f"Bearer {key}"})
        finally:
            if self._client is None:
                await client.aclose()
        if resp.status_code != 200:
            # Grok Bot: 200 means a run started; anything else means no run started.
            raise WebhookError(f"webhook returned {resp.status_code}: {resp.text[:300]}")
        return None
