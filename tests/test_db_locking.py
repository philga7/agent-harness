from __future__ import annotations

import asyncio

import pytest

from agent_harness.db import Database, TurnError
from agent_harness.models import Intent, LeaseMode, ThreadStatus


def modes(agent: str):
    return {"alpha": LeaseMode.SYNC, "beta": LeaseMode.SYNC, "remote": LeaseMode.ASYNC}.get(agent)


def ttl(agent: str, mode: LeaseMode) -> float:
    return 300 if mode is LeaseMode.ASYNC else 60


async def claim(db: Database):
    return await db.claim_next(mode_for=modes, ttl_for=ttl)


async def test_only_one_claim_wins_across_connections(bus, repo):
    t = await bus.start_thread(to="alpha", message="do it")
    # Five independent connections (as separate processes would have) race for the turn.
    dbs = [await Database.open(repo / ".harness" / "state.db") for _ in range(5)]
    try:
        results = await asyncio.gather(*(claim(d) for d in dbs))
    finally:
        for d in dbs:
            await d.close()
    winners = [r for r in results if r is not None]
    assert len(winners) == 1
    lease, _msg = winners[0]
    assert lease.thread_id == t.id and lease.agent_id == "alpha" and lease.turn == 1


async def test_only_lease_holder_can_post(bus):
    t = await bus.start_thread(to="alpha", message="do it")
    lease, _ = await claim(bus.db)
    with pytest.raises(TurnError):
        await bus.post("beta", thread_id=t.id, recipient="alpha", intent="answer", payload="x")
    with pytest.raises(TurnError):  # human cannot barge in while a turn is live
        await bus.db.post(
            thread_id=t.id, sender="human", recipient="beta", intent=Intent.DELEGATE, payload="x"
        )
    r = await bus.post(
        "alpha",
        thread_id=t.id,
        recipient="beta",
        intent="review",
        payload="please review",
        lease_token=lease.token,
    )
    assert r["thread_status"] == "active" and r["next"] == "beta"
    assert await bus.db.get_lease(t.id) is None


async def test_stale_token_rejected_after_expiry_and_reassign(bus, clock):
    t = await bus.start_thread(to="remote", message="draft a plan")
    old, _ = await claim(bus.db)
    clock.advance(301)
    expired = await bus.db.expire_leases()
    assert [e.thread_id for e in expired] == [t.id]
    assert (await bus.db.get_thread(t.id)).status is ThreadStatus.PAUSED_HUMAN
    # Human resumes; remote gets a fresh turn and token.
    await bus.approve(t.id, to="remote", message="try again")
    new, _ = await claim(bus.db)
    assert new.token != old.token
    # The late callback from the first turn is rejected.
    with pytest.raises(TurnError):
        await bus.post(
            "remote",
            thread_id=t.id,
            recipient="alpha",
            intent="delegate",
            payload="late",
            lease_token=old.token,
        )
    # The current turn still works.
    await bus.post(
        "remote",
        thread_id=t.id,
        recipient="alpha",
        intent="delegate",
        payload="plan",
        lease_token=new.token,
    )


async def test_expired_lease_cannot_post(bus, clock):
    t = await bus.start_thread(to="alpha", message="x")
    lease, _ = await claim(bus.db)
    clock.advance(61)
    with pytest.raises(TurnError):
        await bus.post(
            "alpha",
            thread_id=t.id,
            recipient="beta",
            intent="review",
            payload="x",
            lease_token=lease.token,
        )


async def test_heartbeat_extends_and_fails_when_stale(bus, clock):
    t = await bus.start_thread(to="alpha", message="x")
    lease, _ = await claim(bus.db)
    clock.advance(50)
    assert await bus.db.heartbeat(t.id, lease.token, 60)
    clock.advance(50)
    assert await bus.db.expire_leases() == []
    assert not await bus.db.heartbeat(t.id, "wrong", 60)


async def test_max_hops_pauses_thread(bus):
    t = await bus.start_thread(to="alpha", message="ping-pong", max_hops=3)
    agents = ["alpha", "beta"]
    for i in range(3):
        lease, _ = await claim(bus.db)
        await bus.post(
            lease.agent_id,
            thread_id=t.id,
            recipient=agents[(i + 1) % 2],
            intent="delegate",
            payload=f"hop {i}",
            lease_token=lease.token,
        )
    assert await claim(bus.db) is None
    thread = await bus.db.get_thread(t.id)
    assert thread.status is ThreadStatus.PAUSED_HUMAN and thread.hop_count == 3
    last = (await bus.db.history(t.id))[-1]
    assert last.sender == "harness" and "max_hops" in last.payload
    # Approval grants a fresh budget.
    await bus.approve(t.id, to=None, message="keep going")
    lease, _ = await claim(bus.db)
    assert lease.turn == 4


async def test_answer_to_human_completes(bus):
    t = await bus.start_thread(to="alpha", message="x")
    lease, _ = await claim(bus.db)
    r = await bus.post(
        "alpha",
        thread_id=t.id,
        recipient="human",
        intent="answer",
        payload="done",
        lease_token=lease.token,
    )
    assert r["thread_status"] == "completed"
    assert await claim(bus.db) is None


async def test_unknown_recipient_and_self_handoff_rejected(bus):
    from agent_harness.bus import BusError

    t = await bus.start_thread(to="alpha", message="x")
    lease, _ = await claim(bus.db)
    for bad in ("nobody", "alpha"):
        with pytest.raises(BusError):
            await bus.post(
                "alpha",
                thread_id=t.id,
                recipient=bad,
                intent="delegate",
                payload="x",
                lease_token=lease.token,
            )
