"""The orchestrator loop: expire stale turns, claim pending ones, wake agents."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable
from typing import Any

from .adapters.base import AgentAdapter, TurnContext
from .bus import Bus
from .db import TurnError
from .models import HUMAN, Intent, Lease, LeaseMode, Message


class Orchestrator:
    def __init__(
        self,
        bus: Bus,
        adapters: dict[str, AgentAdapter] | None = None,
        *,
        poll_interval: float = 1.0,
        log: Callable[[str], Any] = print,
    ):
        self.bus = bus
        self.adapters = adapters if adapters is not None else {}
        self.poll_interval = poll_interval
        self.log = log
        self._running: set[asyncio.Task[None]] = set()

    def _mode(self, agent_id: str) -> LeaseMode | None:
        if agent_id not in self.adapters:
            return None
        return LeaseMode.ASYNC if self.adapters[agent_id].is_async else LeaseMode.SYNC

    async def tick(self) -> list[asyncio.Task[None]]:
        """One pass: expire leases, then start every claimable turn. Returns started tasks."""
        for lease in await self.bus.db.expire_leases():
            self.log(f"[{lease.thread_id}] {lease.agent_id} timed out; paused for a human")
        started = []
        while True:
            claimed = await self.bus.db.claim_next(
                mode_for=self._mode, ttl_for=self.bus.lease_ttl, recipients=self.adapters.keys()
            )
            if claimed is None:
                break
            lease, msg = claimed
            self.log(f"[{lease.thread_id}] turn {lease.turn} → {lease.agent_id}")
            task = asyncio.create_task(self._run_turn(lease, msg))
            self._running.add(task)
            task.add_done_callback(self._running.discard)
            started.append(task)
        return started

    async def run(self) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(self.poll_interval)

    async def _heartbeat(self, lease: Lease, ttl: float) -> None:
        while True:
            await asyncio.sleep(max(1.0, ttl / 3))
            if not await self.bus.db.heartbeat(lease.thread_id, lease.token, ttl):
                return

    async def _run_turn(self, lease: Lease, msg: Message) -> None:
        adapter = self.adapters[lease.agent_id]
        thread = await self.bus.db.get_thread(lease.thread_id)
        wt = await self.bus.worktrees.ensure(lease.thread_id, lease.agent_id, thread.base_sha)
        ctx = TurnContext(
            thread=thread,
            lease=lease,
            task=msg,
            worktree=wt,
            agents=sorted(self.bus.config.agents),
            mcp_url=self.bus.config.server.public_url,
        )
        hb = None
        if lease.mode is LeaseMode.SYNC:
            ttl = self.bus.lease_ttl(lease.agent_id, lease.mode)
            hb = asyncio.create_task(self._heartbeat(lease, ttl))
        try:
            output = await adapter.wake(ctx)
        except Exception as e:  # adapter crash: give the thread back to the human
            self.log(f"[{lease.thread_id}] {lease.agent_id} failed: {e}")
            await self._fallback(lease, Intent.ESCALATE, HUMAN, f"adapter error: {e!r}", quiet=True)
            return
        finally:
            if hb:
                hb.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await hb
        if lease.mode is LeaseMode.SYNC:
            # The agent may have ended its turn via post_message; if not, post for it.
            text = (output or "").strip() or "(agent finished without output)"
            await self._fallback(lease, Intent.ESCALATE, HUMAN, text, quiet=True)

    async def _fallback(
        self, lease: Lease, intent: Intent, recipient: str, payload: str, quiet: bool = False
    ) -> None:
        """Close a turn the agent left open. Escalates to the human, who routes it on.

        A finished process that never named a next agent cannot be routed safely, so the
        human decides. ``quiet`` skips the post if the turn was already closed.
        """
        try:
            await self.bus.post(
                lease.agent_id,
                thread_id=lease.thread_id,
                recipient=recipient,
                intent=intent,
                payload=payload,
                lease_token=lease.token,
            )
        except TurnError:
            if not quiet:
                raise
