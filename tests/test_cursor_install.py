"""COMMS-15: .cursor/install-deps.sh syncs once, then skips until uv.lock or pyproject.toml changes."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".cursor" / "install-deps.sh"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


@pytest.fixture
def repo(tmp_path: Path) -> dict[str, Path]:
    work = tmp_path / "repo"
    (work / ".cursor").mkdir(parents=True)
    shutil.copy2(SCRIPT, work / ".cursor" / "install-deps.sh")
    shutil.copy2(ROOT / "pyproject.toml", work / "pyproject.toml")
    shutil.copy2(ROOT / "uv.lock", work / "uv.lock")

    home = tmp_path / "home"
    home.mkdir()
    stub_bin = tmp_path / "stub-bin"
    stub_bin.mkdir()
    log = tmp_path / "uv-calls.log"
    stub = stub_bin / "uv"
    stub.write_text(
        f'#!/usr/bin/env bash\necho "$*" >> "{log}"\nif [[ "$1" == sync ]]; then mkdir -p .venv; fi\n'
    )
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return {"work": work, "home": home, "stub_bin": stub_bin, "log": log}


def _run(repo: dict[str, Path]) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": f"{repo['stub_bin']}{os.pathsep}/usr/bin{os.pathsep}/bin",
        "HOME": str(repo["home"]),
    }
    return subprocess.run(
        ["bash", str(repo["work"] / ".cursor" / "install-deps.sh")],
        cwd=repo["work"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )


def _calls(repo: dict[str, Path]) -> list[str]:
    log = repo["log"]
    return log.read_text().splitlines() if log.exists() else []


def _files(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def test_environment_json_points_at_script():
    env = json.loads((ROOT / ".cursor" / "environment.json").read_text())
    assert env == {"name": "agent-harness", "install": "bash .cursor/install-deps.sh"}


def test_hash_file_is_gitignored():
    assert ".cursor/.install-lock-hash" in (ROOT / ".gitignore").read_text().splitlines()


def test_first_run_syncs_second_run_skips(repo):
    before = _files(repo["work"])

    first = _run(repo)
    assert _calls(repo) == ["sync --locked --group dev"]
    assert "synced" in first.stdout

    second = _run(repo)
    assert _calls(repo) == ["sync --locked --group dev"], "second run must not call uv sync"
    assert "skipped" in second.stdout

    added = _files(repo["work"]) - before
    assert all(p == ".cursor/.install-lock-hash" or p.startswith(".venv/") for p in added), added
    assert ".cursor/.install-lock-hash" in added


def test_changing_pyproject_syncs_again(repo):
    _run(repo)
    _run(repo)
    with (repo["work"] / "pyproject.toml").open("a") as fh:
        fh.write("\n# changed\n")
    third = _run(repo)
    assert _calls(repo) == ["sync --locked --group dev"] * 2
    assert "synced" in third.stdout


def test_changing_uv_lock_syncs_again(repo):
    _run(repo)
    with (repo["work"] / "uv.lock").open("a") as fh:
        fh.write("\n# changed\n")
    _run(repo)
    assert _calls(repo) == ["sync --locked --group dev"] * 2


def test_missing_venv_syncs_again(repo):
    _run(repo)
    shutil.rmtree(repo["work"] / ".venv")
    again = _run(repo)
    assert _calls(repo) == ["sync --locked --group dev"] * 2
    assert "synced" in again.stdout
