from __future__ import annotations

from pathlib import Path

import pytest

from agent_harness.config import SetupStep
from agent_harness.worktree import UnsafeCleanup, WorktreeManager, branch_name

from .conftest import git


async def test_create_is_idempotent_and_on_branch(repo: Path):
    wm = WorktreeManager(repo)
    sha = await wm.resolve("HEAD")
    info = await wm.ensure("t-1", "alpha", sha)
    again = await wm.ensure("t-1", "alpha", sha)
    assert info == again
    path = Path(info.path)
    assert path == repo / ".harness" / "worktrees" / "t-1" / "alpha"
    assert git(path, "rev-parse", "--abbrev-ref", "HEAD") == "harness/t-1/alpha"
    assert wm.list_agents("t-1") == ["alpha"]


async def test_recreate_after_remove_reuses_branch(repo: Path):
    wm = WorktreeManager(repo)
    sha = await wm.resolve("HEAD")
    info = await wm.ensure("t-1", "alpha", sha)
    (Path(info.path) / "a.txt").write_text("a\n")
    await wm.commit_all("t-1", "alpha", "work")
    await wm.remove("t-1", "alpha")
    info = await wm.ensure("t-1", "alpha", sha)
    assert (Path(info.path) / "a.txt").exists()


async def test_commit_and_diff(repo: Path):
    wm = WorktreeManager(repo)
    sha = await wm.resolve("HEAD")
    info = await wm.ensure("t-1", "alpha", sha)
    assert await wm.commit_all("t-1", "alpha", "nothing") is None
    (Path(info.path) / "feature.py").write_text("print('hi')\n")
    new = await wm.commit_all("t-1", "alpha", "add feature")
    assert new and len(new) == 40
    d = await wm.diff("t-1", "alpha", sha)
    assert "feature.py" in d and "+print('hi')" in d
    # Main checkout is untouched.
    assert not (repo / "feature.py").exists()


async def test_cleanup_refuses_dirty_unless_forced(repo: Path):
    wm = WorktreeManager(repo)
    sha = await wm.resolve("HEAD")
    info = await wm.ensure("t-1", "alpha", sha)
    (Path(info.path) / "wip.txt").write_text("wip\n")
    with pytest.raises(UnsafeCleanup):
        await wm.remove("t-1", "alpha")
    await wm.remove("t-1", "alpha", force=True)
    assert not Path(info.path).exists()
    # Branch survives cleanup.
    assert git(repo, "branch", "--list", "harness/t-1/alpha")


async def test_setup_hooks_copy_and_symlink_are_excluded(repo: Path):
    (repo / ".env").write_text("SECRET=1\n")
    (repo / "cache").mkdir()
    wm = WorktreeManager(
        repo,
        [
            SetupStep.model_validate({"copy": ".env"}),
            SetupStep.model_validate({"symlink": "cache"}),
        ],
    )
    info = await wm.ensure("t-1", "alpha", await wm.resolve("HEAD"))
    p = Path(info.path)
    assert (p / ".env").read_text() == "SECRET=1\n"
    assert (p / "cache").is_symlink()
    assert not await wm.is_dirty("t-1", "alpha")


@pytest.mark.parametrize("bad", ["../x", "A", "-rf", "a/b", ""])
def test_unsafe_ids_rejected(bad: str):
    with pytest.raises(ValueError):
        branch_name(bad, "alpha")


def test_setup_step_rejects_escape():
    with pytest.raises(ValueError):
        SetupStep.model_validate({"copy": "../secrets"})


async def test_resolve_rejects_option_like_ref(repo: Path):
    with pytest.raises(ValueError):
        await WorktreeManager(repo).resolve("--upload-pack=x")
