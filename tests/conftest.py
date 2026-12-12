from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from agent_harness.bus import Bus
from agent_harness.config import HarnessConfig
from agent_harness.db import Database


class Clock:
    def __init__(self, t: float = 1_000_000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    r = tmp_path / "repo"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.email", "t@example.com")
    git(r, "config", "user.name", "t")
    (r / "README.md").write_text("hello\n")
    (r / ".gitignore").write_text(".harness/\n")
    git(r, "add", ".")
    git(r, "commit", "-q", "-m", "init")
    # A bare "origin" stands in for GitHub: remote agents push and fetch through it.
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    git(r, "remote", "add", "origin", str(origin))
    git(r, "push", "-q", "origin", "main")
    return r


@pytest.fixture
def config() -> HarnessConfig:
    return HarnessConfig.model_validate(
        {
            "limits": {"max_hops": 4, "turn_timeout": 60, "callback_timeout": 300},
            "agents": {
                "alpha": {"adapter": "subprocess", "command": ["true"]},
                "beta": {"adapter": "subprocess", "command": ["true"]},
                "remote": {"adapter": "webhook", "url_env": "U", "key_env": "K"},
            },
        }
    )


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
async def bus(repo: Path, config: HarnessConfig, clock: Clock):
    from agent_harness.worktree import WorktreeManager

    db = await Database.open(repo / ".harness" / "state.db", clock=clock)
    b = Bus(db, WorktreeManager(repo, config.worktree.setup), config)
    yield b
    await b.close()
