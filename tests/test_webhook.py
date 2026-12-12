from __future__ import annotations

import asyncio
import json
import subprocess
from pathlib import Path

import httpx
import pytest

from agent_harness.adapters.base import AgentAdapter, TurnContext
from agent_harness.adapters.webhook import WebhookAdapter
from agent_harness.bus import BusError
from agent_harness.models import ThreadStatus
from agent_harness.orchestrator import Orchestrator

from .conftest import git


class Recorder:
    def __init__(self, status: int = 200):
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, text="ok" if self.status == 200 else "nope")


@pytest.fixture
def grok_env(monkeypatch):
    monkeypatch.setenv("U", "https://grok.example/routines/abc")
    monkeypatch.setenv("K", "routine-key")


def webhook(bus, rec: Recorder) -> WebhookAdapter:
    return WebhookAdapter(
        "remote",
        bus.config.agents["remote"],
        bus.worktrees,
        client=httpx.AsyncClient(transport=httpx.MockTransport(rec)),
    )


class Reviewer(AgentAdapter):
    """Local agent: merges the remote agent's branch, checks the file, answers the human."""

    def __init__(self, bus):
        self.bus = bus

    async def wake(self, ctx: TurnContext) -> str | None:
        await self.bus.merge_agent_branch("alpha", ctx.thread.id, "remote")
        content = (Path(ctx.worktree.path) / "plan.md").read_text()
        await self.bus.post(
            "alpha",
            thread_id=ctx.thread.id,
            recipient="human",
            intent="answer",
            payload=f"reviewed: {content.strip()}",
            lease_token=ctx.lease.token,
        )
        return None


async def drain(orch: Orchestrator) -> None:
    while tasks := await orch.tick():
        await asyncio.gather(*tasks)


def grok_pushes(tmp: Path, origin: str, branch: str, filename: str, content: str) -> None:
    """What Grok Bot does on its cloud computer: clone, commit on the branch, push."""
    work = tmp / "grok-checkout"
    if not work.exists():
        subprocess.run(["git", "clone", "-q", origin, str(work)], check=True)
    git(work, "fetch", "-q", "origin")
    git(work, "checkout", "-q", "-B", branch, f"origin/{branch}")
    (work / filename).write_text(content)
    git(work, "add", ".")
    git(work, "-c", "user.email=g@x", "-c", "user.name=grok", "commit", "-q", "-m", "grok work")
    git(work, "push", "-q", "origin", branch)


async def test_grok_bot_round_trip(bus, repo, tmp_path, grok_env):
    bus.config.server.public_url = "https://harness.example.com/mcp"
    rec = Recorder()
    orch = Orchestrator(bus, {"remote": webhook(bus, rec), "alpha": Reviewer(bus)}, log=lambda s: None)
    t = await bus.start_thread(to="remote", message="draft plan.md")
    await drain(orch)

    # The webhook carried what Grok needs, with the routine key as a bearer token.
    assert len(rec.requests) == 1
    req = rec.requests[0]
    assert req.headers["authorization"] == "Bearer routine-key"
    body = json.loads(req.content)
    branch = f"harness/{t.id}/remote"
    assert body["thread_id"] == t.id and body["branch"] == branch
    assert body["mcp_url"] == "https://harness.example.com/mcp" and body["lease_token"]
    assert str(tmp_path / "repo") not in body["instructions"]  # no local paths leak
    # Its branch was pushed so it can fetch it.
    origin = git(repo, "remote", "get-url", "origin")
    assert git(repo, "ls-remote", origin, branch)
    assert (await bus.db.get_lease(t.id)).mode.value == "async"

    # Grok works remotely, pushes, then calls post_message over MCP.
    grok_pushes(tmp_path, origin, branch, "plan.md", "1. build it\n")
    await bus.post(
        "remote",
        thread_id=t.id,
        recipient="alpha",
        intent="review",
        payload="plan pushed",
        lease_token=body["lease_token"],
    )
    assert "plan.md" in await bus.inspect_diff(t.id, "remote")

    # Claude (alpha) merges Grok's branch into its worktree and finishes.
    await drain(orch)
    thread = await bus.db.get_thread(t.id)
    assert thread.status is ThreadStatus.COMPLETED
    assert (await bus.db.history(t.id))[-1].payload == "reviewed: 1. build it"


async def test_diverged_remote_branch_is_refused(bus, repo, tmp_path, grok_env):
    bus.config.server.public_url = "https://h.example/mcp"
    rec = Recorder()
    orch = Orchestrator(bus, {"remote": webhook(bus, rec)}, log=lambda s: None)
    t = await bus.start_thread(to="remote", message="x")
    await drain(orch)
    token = json.loads(rec.requests[0].content)["lease_token"]
    branch = f"harness/{t.id}/remote"
    # Local branch gets a commit the remote agent never saw...
    wt = Path(bus.worktrees.path_for(t.id, "remote"))
    (wt / "local.txt").write_text("x\n")
    await bus.worktrees.commit_all(t.id, "remote", "local")
    # ...and the agent pushes an unrelated commit to the remote branch.
    grok_pushes(tmp_path, git(repo, "remote", "get-url", "origin"), branch, "remote.txt", "y\n")
    with pytest.raises(BusError, match="Push your work"):
        await bus.post(
            "remote", thread_id=t.id, recipient="alpha", intent="review", payload="x", lease_token=token
        )
    assert (await bus.db.get_lease(t.id)).agent_id == "remote"  # still its turn


async def test_post_without_push_is_fine(bus, grok_env):
    bus.config.server.public_url = "https://h.example/mcp"
    rec = Recorder()
    t = await bus.start_thread(to="remote", message="just answer")
    await drain(Orchestrator(bus, {"remote": webhook(bus, rec)}, log=lambda s: None))
    token = json.loads(rec.requests[0].content)["lease_token"]
    r = await bus.post(
        "remote", thread_id=t.id, recipient="human", intent="answer", payload="42", lease_token=token
    )
    assert r["thread_status"] == "completed"


async def test_webhook_failure_pauses_thread(bus, grok_env):
    bus.config.server.public_url = "https://h.example/mcp"
    t = await bus.start_thread(to="remote", message="x")
    await drain(Orchestrator(bus, {"remote": webhook(bus, Recorder(status=429))}, log=lambda s: None))
    assert (await bus.db.get_thread(t.id)).status is ThreadStatus.PAUSED_HUMAN
    assert "429" in (await bus.db.history(t.id))[-1].payload


async def test_missing_public_url_or_env_pauses(bus, monkeypatch):
    monkeypatch.delenv("U", raising=False)
    t = await bus.start_thread(to="remote", message="x")
    await drain(Orchestrator(bus, {"remote": webhook(bus, Recorder())}, log=lambda s: None))
    assert "is not set" in (await bus.db.history(t.id))[-1].payload


async def test_remote_agent_cannot_use_local_merge_tool(bus, grok_env):
    from agent_harness.models import LeaseMode

    t = await bus.start_thread(to="remote", message="x")
    await bus.db.claim_next(mode_for=lambda a: LeaseMode.ASYNC, ttl_for=lambda a, m: 60)
    with pytest.raises(BusError, match="remote agents merge with git"):
        await bus.merge_agent_branch("remote", t.id, "alpha")
