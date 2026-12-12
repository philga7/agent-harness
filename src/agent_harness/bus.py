"""The message bus: the one place that applies turn rules.

The MCP server, the CLI and the orchestrator all call into ``Bus``. Callers pass a
verified identity (``caller``); the bus never trusts a sender named in arguments.
See docs/turn-routing.md for the rules.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import HarnessConfig, WebhookAgent
from .db import SYSTEM, Database, TurnError
from .models import HUMAN, ID_PATTERN, Intent, LeaseMode, Message, Thread, ThreadStatus
from .worktree import GitError, UnsafeCleanup, WorktreeManager

MAX_PAYLOAD = 64_000
"""Characters. Put larger content in a commit and reference it in ``artifacts``."""


class BusError(Exception):
    pass


@dataclass
class Bus:
    db: Database
    worktrees: WorktreeManager
    config: HarnessConfig

    @classmethod
    async def open(cls, repo: Path, config: HarnessConfig, db_path: Path | None = None) -> Bus:
        from .config import STATE_DIR

        db = await Database.open(db_path or repo / STATE_DIR / "state.db")
        return cls(db, WorktreeManager(repo, config.worktree.setup), config)

    async def close(self) -> None:
        await self.db.close()

    # ---- helpers -----------------------------------------------------------------

    def lease_mode(self, agent_id: str) -> LeaseMode | None:
        agent = self.config.agents.get(agent_id)
        if agent is None:
            return None
        return LeaseMode.ASYNC if agent.adapter == "webhook" else LeaseMode.SYNC

    def lease_ttl(self, agent_id: str, mode: LeaseMode) -> float:
        agent = self.config.agents.get(agent_id)
        if mode is LeaseMode.ASYNC:
            own = getattr(agent, "callback_timeout", None)
            return own or self.config.limits.callback_timeout
        # Sync leases are renewed by heartbeat while the process runs; the process's own
        # wall-clock limit is SubprocessAgent.timeout, enforced by the adapter.
        return self.config.limits.turn_timeout

    def _check_recipient(self, recipient: str, sender: str) -> None:
        if recipient == HUMAN:
            return
        if recipient not in self.config.agents:
            known = ", ".join(sorted(self.config.agents)) or "none"
            raise BusError(f"unknown recipient {recipient!r}; known agents: {known}, or 'human'")
        if recipient == sender:
            raise BusError("an agent cannot hand the turn to itself")

    @staticmethod
    def _intent(value: str | Intent) -> Intent:
        try:
            return Intent(value)
        except ValueError:
            allowed = ", ".join(i.value for i in Intent)
            raise BusError(f"unknown intent {value!r}; use one of: {allowed}") from None

    # ---- operations --------------------------------------------------------------

    async def start_thread(
        self,
        *,
        to: str,
        message: str,
        title: str | None = None,
        base_ref: str | None = None,
        max_hops: int | None = None,
    ) -> Thread:
        self._check_recipient(to, HUMAN)
        if to == HUMAN:
            raise BusError("a new thread must be addressed to an agent")
        ref = base_ref or self.config.base_ref
        sha = await self.worktrees.resolve(ref)
        thread_id = "t-" + secrets.token_hex(4)
        await self.db.create_thread(
            thread_id,
            title or message.strip().splitlines()[0][:80],
            ref,
            sha,
            max_hops or self.config.limits.max_hops,
        )
        await self.worktrees.ensure(thread_id, to, sha)
        await self.db.post(
            thread_id=thread_id,
            sender=HUMAN,
            recipient=to,
            intent=Intent.DELEGATE,
            payload=message,
        )
        return await self.db.get_thread(thread_id)

    async def post(
        self,
        caller: str,
        *,
        thread_id: str,
        recipient: str,
        intent: str | Intent,
        payload: str,
        branch: str | None = None,
        artifacts: list[str] | None = None,
        lease_token: str | None = None,
    ) -> dict[str, Any]:
        intent_ = self._intent(intent)
        if len(payload) > MAX_PAYLOAD:
            raise BusError(
                f"payload is {len(payload)} chars (max {MAX_PAYLOAD}); commit large content"
                " and list it in artifacts"
            )
        if intent_ is Intent.ESCALATE:
            recipient = HUMAN
        self._check_recipient(recipient, caller)
        thread = await self.db.get_thread(thread_id)

        if caller != HUMAN:
            lease = await self.db.get_lease(thread_id)
            if lease is None or lease.agent_id != caller:
                raise TurnError(f"{caller} does not hold the turn in {thread_id}")
            agent_cfg = self.config.agents.get(caller)
            if isinstance(agent_cfg, WebhookAgent):
                # A remote agent's work arrives by git push; bring it into the local branch.
                try:
                    await self.worktrees.sync_from_remote(thread_id, caller, agent_cfg.git_remote)
                except (GitError, UnsafeCleanup) as e:
                    raise BusError(
                        f"could not take your branch from {agent_cfg.git_remote}: {e}."
                        " Push your work onto the branch you were given (no force-push), then post again."
                    ) from None
            wt = Path(self.worktrees.path_for(thread_id, caller))
            if wt.exists():
                sha = await self.worktrees.commit_all(
                    thread_id, caller, f"harness: {caller} turn {lease.turn} in {thread_id}"
                )
                branch = branch or self.worktrees.info(thread_id, caller, thread.base_sha).branch
                if sha:
                    artifacts = [*(artifacts or []), sha]

        msg, status = await self.db.post(
            thread_id=thread_id,
            sender=caller,
            recipient=recipient,
            intent=intent_,
            payload=payload,
            branch=branch,
            artifacts=artifacts,
            lease_token=lease_token,
        )
        if recipient != HUMAN and status is ThreadStatus.ACTIVE:
            await self.worktrees.ensure(thread_id, recipient, thread.base_sha)
        return {"message_id": msg.id, "thread_status": status.value, "next": recipient}

    async def approve(self, thread_id: str, *, to: str | None, message: str) -> dict[str, Any]:
        """Resume a paused thread by handing the turn to an agent."""
        thread = await self.db.get_thread(thread_id)
        if thread.status is ThreadStatus.ACTIVE and await self.db.get_lease(thread_id):
            raise BusError(f"{thread_id} is running; nothing to approve")
        target = to or await self._last_agent(thread_id)
        if target is None:
            raise BusError("cannot tell which agent to resume; pass --to")
        # Approval grants a fresh hop budget from here, so the guardrail can trip again.
        await self.db.extend_hops(thread_id, self.config.limits.max_hops)
        return await self.post(
            HUMAN, thread_id=thread_id, recipient=target, intent=Intent.DELEGATE, payload=message
        )

    async def _last_agent(self, thread_id: str) -> str | None:
        for m in reversed(await self.db.history(thread_id, limit=200)):
            for who in (m.recipient, m.sender):
                if who in self.config.agents:
                    return who
        return None

    async def escalate(self, caller: str, thread_id: str, reason: str) -> dict[str, Any]:
        if caller == HUMAN:
            await self.db.pause(thread_id, f"paused by human: {reason}")
            return {"thread_status": ThreadStatus.PAUSED_HUMAN.value}
        return await self.post(
            caller, thread_id=thread_id, recipient=HUMAN, intent=Intent.ESCALATE, payload=reason
        )

    async def current_turn(self, caller: str, thread_id: str) -> dict[str, Any]:
        """What an agent needs to act: its task message, lease token and worktree."""
        thread = await self.db.get_thread(thread_id)
        lease = await self.db.get_lease(thread_id)
        if lease is None or lease.agent_id != caller:
            holder = lease.agent_id if lease else None
            return {"your_turn": False, "thread_status": thread.status.value, "holder": holder}
        msg = await self.db.get_message(lease.message_id)
        wt = self.worktrees.info(thread_id, caller, thread.base_sha)
        return {
            "your_turn": True,
            "lease_token": lease.token,
            "turn": lease.turn,
            "expires_at": lease.expires_at,
            "task": _message_dict(msg),
            "worktree": wt.model_dump(),
            "agents": sorted(self.config.agents),
        }

    async def merge_agent_branch(self, caller: str, thread_id: str, source_agent: str) -> dict[str, Any]:
        """Merge another agent's branch into the caller's worktree, e.g. to test its work."""
        lease = await self.db.get_lease(thread_id)
        if lease is None or lease.agent_id != caller:
            raise TurnError(f"{caller} does not hold the turn in {thread_id}")
        if isinstance(self.config.agents.get(caller), WebhookAgent):
            raise BusError("remote agents merge with git: fetch the other agent's branch from the remote")
        if not ID_PATTERN.fullmatch(source_agent) or source_agent == caller:
            raise BusError(f"invalid source agent {source_agent!r}")
        try:
            sha = await self.worktrees.merge_into_worktree(thread_id, caller, source_agent)
        except GitError as e:
            raise BusError(str(e)) from None
        return {"merged": f"harness/{thread_id}/{source_agent}", "head": sha}

    async def history(self, thread_id: str, limit: int = 20) -> dict[str, Any]:
        thread = await self.db.get_thread(thread_id)
        limit = max(1, min(limit, 200))
        msgs = await self.db.history(thread_id, limit)
        lease = await self.db.get_lease(thread_id)
        worktrees = [
            self.worktrees.info(thread_id, a, thread.base_sha).model_dump()
            for a in self.worktrees.list_agents(thread_id)
        ]
        return {
            "thread": thread.model_dump(mode="json"),
            "turn_holder": lease.agent_id if lease else None,
            "lease_mode": lease.mode.value if lease else None,
            "worktrees": worktrees,
            "messages": [_message_dict(m) for m in msgs],
        }

    async def inspect_diff(self, thread_id: str, agent_id: str, stat: bool = False) -> str:
        if not ID_PATTERN.fullmatch(agent_id):
            raise BusError(f"invalid agent id {agent_id!r}")
        thread = await self.db.get_thread(thread_id)
        return await self.worktrees.diff(thread_id, agent_id, thread.base_sha, stat=stat)


def _message_dict(m: Message) -> dict[str, Any]:
    d = m.model_dump(mode="json")
    if m.sender == SYSTEM:
        d["note"] = "written by the harness"
    return d
