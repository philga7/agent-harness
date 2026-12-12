from __future__ import annotations

import asyncio

from agent_harness.adapters.base import AgentAdapter, TurnContext
from agent_harness.models import ThreadStatus
from agent_harness.orchestrator import Orchestrator


class PostingAgent(AgentAdapter):
    """A sync agent that ends its turn through the bus, like an MCP call would."""

    def __init__(self, bus, next_agent: str, intent: str = "review"):
        self.bus, self.next, self.intent = bus, next_agent, intent
        self.calls: list[TurnContext] = []

    async def wake(self, ctx: TurnContext) -> str | None:
        self.calls.append(ctx)
        await self.bus.post(
            ctx.lease.agent_id,
            thread_id=ctx.thread.id,
            recipient=self.next,
            intent=self.intent,
            payload=f"from {ctx.lease.agent_id}",
            lease_token=ctx.lease.token,
        )
        return "final output that must not be double-posted"


class SilentAgent(AgentAdapter):
    async def wake(self, ctx: TurnContext) -> str | None:
        return "I finished but never called post_message"


class CrashingAgent(AgentAdapter):
    async def wake(self, ctx: TurnContext) -> str | None:
        raise RuntimeError("boom")


class RemoteAgent(AgentAdapter):
    is_async = True

    def __init__(self):
        self.woken: list[TurnContext] = []

    async def wake(self, ctx: TurnContext) -> str | None:
        self.woken.append(ctx)
        return None


async def drain(orch: Orchestrator) -> None:
    while True:
        tasks = await orch.tick()
        if not tasks:
            return
        await asyncio.gather(*tasks)


async def test_handoff_chain_completes_without_double_posts(bus):
    t = await bus.start_thread(to="alpha", message="build it")
    orch = Orchestrator(
        bus,
        {
            "alpha": PostingAgent(bus, "beta"),
            "beta": PostingAgent(bus, "human", intent="answer"),
        },
        log=lambda s: None,
    )
    await drain(orch)
    thread = await bus.db.get_thread(t.id)
    assert thread.status is ThreadStatus.COMPLETED
    msgs = await bus.db.history(t.id)
    assert [(m.sender, m.recipient) for m in msgs] == [
        ("human", "alpha"),
        ("alpha", "beta"),
        ("beta", "human"),
    ]


async def test_silent_sync_agent_output_goes_to_human(bus):
    t = await bus.start_thread(to="alpha", message="x")
    await drain(Orchestrator(bus, {"alpha": SilentAgent()}, log=lambda s: None))
    thread = await bus.db.get_thread(t.id)
    assert thread.status is ThreadStatus.PAUSED_HUMAN
    last = (await bus.db.history(t.id))[-1]
    assert last.sender == "alpha" and "never called post_message" in last.payload


async def test_adapter_crash_pauses_thread(bus):
    t = await bus.start_thread(to="alpha", message="x")
    await drain(Orchestrator(bus, {"alpha": CrashingAgent()}, log=lambda s: None))
    assert (await bus.db.get_thread(t.id)).status is ThreadStatus.PAUSED_HUMAN
    assert "boom" in (await bus.db.history(t.id))[-1].payload


async def test_async_callback_resumes_loop(bus):
    remote = RemoteAgent()
    t = await bus.start_thread(to="remote", message="draft a plan")
    orch = Orchestrator(
        bus, {"remote": remote, "alpha": PostingAgent(bus, "human", "answer")}, log=lambda s: None
    )
    await drain(orch)
    assert len(remote.woken) == 1
    lease = await bus.db.get_lease(t.id)
    assert lease and lease.mode.value == "async"
    # Nothing else happens while waiting for the callback.
    await drain(orch)
    assert len(remote.woken) == 1
    # Grok Bot calls post_message over MCP: the loop resumes with alpha.
    ctx = remote.woken[0]
    await bus.post(
        "remote",
        thread_id=t.id,
        recipient="alpha",
        intent="delegate",
        payload="plan ready",
        lease_token=ctx.lease.token,
    )
    await drain(orch)
    assert (await bus.db.get_thread(t.id)).status is ThreadStatus.COMPLETED


async def test_async_callback_timeout_pauses(bus, clock):
    remote = RemoteAgent()
    t = await bus.start_thread(to="remote", message="x")
    orch = Orchestrator(bus, {"remote": remote}, log=lambda s: None)
    await drain(orch)
    clock.advance(301)
    await drain(orch)
    thread = await bus.db.get_thread(t.id)
    assert thread.status is ThreadStatus.PAUSED_HUMAN
    assert "callback timed out" in (await bus.db.history(t.id))[-1].payload


async def test_turn_for_agent_without_adapter_stays_pending(bus):
    t = await bus.start_thread(to="beta", message="x")
    await drain(Orchestrator(bus, {"alpha": SilentAgent()}, log=lambda s: None))
    assert (await bus.db.get_thread(t.id)).status is ThreadStatus.ACTIVE
    assert await bus.db.get_lease(t.id) is None
    assert (await bus.db.history(t.id))[-1].status.value == "pending"


async def test_max_hops_escalation_in_loop(bus):
    t = await bus.start_thread(to="alpha", message="ping", max_hops=3)
    await drain(
        Orchestrator(
            bus,
            {
                "alpha": PostingAgent(bus, "beta", "delegate"),
                "beta": PostingAgent(bus, "alpha", "delegate"),
            },
            log=lambda s: None,
        )
    )
    thread = await bus.db.get_thread(t.id)
    assert thread.status is ThreadStatus.PAUSED_HUMAN and thread.hop_count == 3
