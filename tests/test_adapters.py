from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from agent_harness.adapters import build_adapters
from agent_harness.adapters.subprocess import extract_text
from agent_harness.bus import Bus
from agent_harness.config import HarnessConfig
from agent_harness.db import Database
from agent_harness.models import ThreadStatus
from agent_harness.orchestrator import Orchestrator
from agent_harness.worktree import WorktreeManager

from .conftest import git

FAKE = str(Path(__file__).parent / "fakes" / "mcp_agent.py")


async def make_bus(repo: Path, agents: dict) -> Bus:
    cfg = HarnessConfig.model_validate({"limits": {"turn_timeout": 60}, "agents": agents})
    (repo / "harness.yaml").write_text("")  # stdio servers load config from the repo
    import yaml

    (repo / "harness.yaml").write_text(yaml.safe_dump(cfg.model_dump(mode="json", by_alias=True)))
    db = await Database.open(repo / ".harness" / "state.db")
    return Bus(db, WorktreeManager(repo), cfg)


async def drain(orch: Orchestrator) -> None:
    while tasks := await orch.tick():
        await asyncio.gather(*tasks)


@pytest.mark.parametrize(
    ("out", "want"),
    [
        ('{"type":"result","result":"hi","session_id":"x"}', "hi"),
        ('{"a":1}\n{"type":"result","result":"last"}', "last"),
        ("plain text", "plain text"),
    ],
)
def test_extract_text(out, want):
    assert extract_text(out) == want


async def test_real_cli_agents_hand_off_over_stdio_mcp(repo: Path):
    py = sys.executable
    bus = await make_bus(
        repo,
        {
            "writer": {"adapter": "subprocess", "command": [py, FAKE, "{mcp_config}", "reviewer", "review"]},
            "reviewer": {"adapter": "subprocess", "command": [py, FAKE, "{mcp_config}", "human", "answer"]},
        },
    )
    try:
        t = await bus.start_thread(to="writer", message="write a file")
        await drain(Orchestrator(bus, build_adapters(bus.config, repo), log=lambda s: None))
        thread = await bus.db.get_thread(t.id)
        msgs = await bus.db.history(t.id)
        assert thread.status is ThreadStatus.COMPLETED, [m.payload for m in msgs]
        assert [(m.sender, m.recipient) for m in msgs] == [
            ("human", "writer"),
            ("writer", "reviewer"),
            ("reviewer", "human"),
        ]
        assert "writer.txt" in await bus.inspect_diff(t.id, "writer")
        assert len(msgs[1].artifacts) == 1  # the auto-commit SHA
    finally:
        await bus.close()


async def test_failing_cli_pauses_with_stderr(repo: Path):
    py = sys.executable
    bus = await make_bus(
        repo, {"bad": {"adapter": "subprocess", "command": [py, "-c", "import sys; sys.exit('kaboom')"]}}
    )
    try:
        t = await bus.start_thread(to="bad", message="x")
        await drain(Orchestrator(bus, build_adapters(bus.config, repo), log=lambda s: None))
        assert (await bus.db.get_thread(t.id)).status is ThreadStatus.PAUSED_HUMAN
        assert "kaboom" in (await bus.db.history(t.id))[-1].payload
    finally:
        await bus.close()


async def test_timeout_kills_process(repo: Path):
    py = sys.executable
    bus = await make_bus(
        repo,
        {
            "slow": {
                "adapter": "subprocess",
                "timeout": 0.5,
                "command": [py, "-c", "import time; time.sleep(30)"],
            }
        },
    )
    try:
        t = await bus.start_thread(to="slow", message="x")
        await asyncio.wait_for(
            drain(Orchestrator(bus, build_adapters(bus.config, repo), log=lambda s: None)), 15
        )
        assert (await bus.db.get_thread(t.id)).status is ThreadStatus.PAUSED_HUMAN
        assert "timed out after 0.5s" in (await bus.db.history(t.id))[-1].payload
    finally:
        await bus.close()


async def test_prompt_via_file_and_placeholders(repo: Path):
    py = sys.executable
    script = "import sys; print(open(sys.argv[1]).read().splitlines()[0])"
    bus = await make_bus(
        repo,
        {
            "filer": {
                "adapter": "subprocess",
                "prompt_via": "file",
                "command": [py, "-c", script, "{prompt_file}"],
            }
        },
    )
    try:
        t = await bus.start_thread(to="filer", message="x")
        await drain(Orchestrator(bus, build_adapters(bus.config, repo), log=lambda s: None))
        last = (await bus.db.history(t.id))[-1]
        assert last.sender == "filer" and "You are agent `filer`" in last.payload
    finally:
        await bus.close()


async def test_merge_into_base_branch(repo: Path):
    wm = WorktreeManager(repo)
    sha = await wm.resolve("main")
    info = await wm.ensure("t-1", "alpha", sha)
    (Path(info.path) / "new.txt").write_text("x\n")
    await wm.commit_all("t-1", "alpha", "add new")
    # main is checked out in the repo itself and clean: fast-forward there.
    merged = await wm.merge("t-1", "alpha", "main")
    assert git(repo, "rev-parse", "main") == merged
    assert (repo / "new.txt").exists()


async def test_merge_into_branch_not_checked_out(repo: Path):
    git(repo, "branch", "review")
    wm = WorktreeManager(repo)
    info = await wm.ensure("t-1", "alpha", await wm.resolve("main"))
    (Path(info.path) / "r.txt").write_text("x\n")
    await wm.commit_all("t-1", "alpha", "add r")
    merged = await wm.merge("t-1", "alpha", "review")
    assert git(repo, "rev-parse", "review") == merged
    assert not (repo / "r.txt").exists()  # user's checkout untouched
