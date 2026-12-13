"""COMMS-8 (release part): python-semantic-release on merge to main.

Checks the release config in pyproject.toml, the two release workflows, the version rules (by a dry run in a
temporary git repo, no network), the uv.lock self version, and the CONTRIBUTING release section.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = ROOT / "pyproject.toml"
WORKFLOWS = ROOT / ".github" / "workflows"
RELEASE = WORKFLOWS / "release.yml"
VALIDATE = WORKFLOWS / "pre-release-validate.yml"


def _pyproject() -> dict:
    return tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))


def _sr() -> dict:
    return _pyproject()["tool"]["semantic_release"]


def _workflow(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    # PyYAML reads the bare key `on` as True.
    if True in data:
        data["on"] = data.pop(True)
    return data


# 1. pyproject [tool.semantic_release]


def test_release_config_basics():
    sr = _sr()
    assert sr["version_toml"] == ["pyproject.toml:project.version"]
    assert sr["allow_zero_version"] is True
    assert sr["major_on_zero"] is False
    assert sr["tag_format"] == "v{version}"
    assert sr["commit_message"].startswith("chore(release): {version} [skip ci]")
    assert sr["branches"]["main"]["match"] == "main"
    assert sr["branches"]["main"]["prerelease"] is False
    assert sr["changelog"]["default_templates"]["changelog_file"] == "CHANGELOG.md"


def test_release_commit_carries_changelog_pyproject_and_lock():
    sr = _sr()
    # version_toml stamps pyproject.toml and the changelog is committed by default. uv.lock is staged by the
    # build command, not listed in `assets`, because `assets` are also uploaded to the GitHub Release.
    assert sr.get("assets", []) == []
    assert sr["build_command"] == "uv lock && git add uv.lock"


def test_release_never_publishes_to_pypi_or_attaches_files():
    sr = _sr()
    assert sr.get("upload_to_pypi") in (None, False)
    assert sr["publish"]["upload_to_vcs_release"] is False
    assert sr["publish"]["dist_glob_patterns"] == []
    text = RELEASE.read_text(encoding="utf-8")
    for word in ("twine", "pypi", "semantic-release publish", "uv publish", "uv build"):
        assert word not in text.lower()


def test_release_pushes_over_ssh_not_with_the_token():
    remote = _sr()["remote"]
    assert remote["type"] == "github"
    assert remote["ignore_token_for_push"] is True


def test_squash_bodies_are_not_parsed_as_commits():
    # CONTRIBUTING: the release tool reads the squash subject, never feat: lines in the squash body.
    assert _sr()["commit_parser_options"]["parse_squash_commits"] is False


def test_release_tool_is_pinned_in_dev_group():
    dev = _pyproject()["dependency-groups"]["dev"]
    pins = [d for d in dev if d.startswith("python-semantic-release")]
    assert len(pins) == 1
    assert re.fullmatch(r"python-semantic-release==\d+\.\d+\.\d+", pins[0])


# 2. release.yml


def test_release_runs_only_on_push_to_main():
    wf = _workflow(RELEASE)
    assert wf["on"] == {"push": {"branches": ["main"]}}


def test_release_job_needs_validation_and_is_serialized():
    wf = _workflow(RELEASE)
    assert wf["concurrency"] == {"group": "release", "cancel-in-progress": False}
    assert wf["permissions"] == {"contents": "read"}
    validate = wf["jobs"]["validate"]
    assert validate["uses"] == "./.github/workflows/pre-release-validate.yml"
    assert validate["permissions"] == {"contents": "read"}
    release = wf["jobs"]["release"]
    assert release["needs"] == "validate"
    assert release["permissions"] == {"contents": "write"}


def test_release_checks_out_full_history_over_ssh_deploy_key():
    release = _workflow(RELEASE)["jobs"]["release"]
    checkout = next(s for s in release["steps"] if str(s.get("uses", "")).startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0
    assert checkout["with"]["ssh-key"] == "${{ secrets.RELEASE_DEPLOY_KEY }}"
    runs = " ".join(s.get("run", "") for s in release["steps"])
    assert "uv run semantic-release" in runs
    assert "version" in runs


def test_release_fails_fast_without_the_deploy_key():
    steps = _workflow(RELEASE)["jobs"]["release"]["steps"]
    names = [s.get("name", s.get("uses", "")) for s in steps]
    guard = names.index("Require the release deploy key")
    checkout = next(i for i, s in enumerate(steps) if str(s.get("uses", "")).startswith("actions/checkout@"))
    origin = names.index("Require an SSH origin")
    release = names.index("Release")
    assert guard < checkout < origin < release
    # Only a boolean reaches the shell, never the key itself.
    assert steps[guard]["env"] == {"RELEASE_DEPLOY_KEY_SET": "${{ secrets.RELEASE_DEPLOY_KEY != '' }}"}
    assert "exit 1" in steps[guard]["run"]
    assert "git@github.com:" in steps[origin]["run"]


def test_workflows_hold_no_literal_secrets():
    for path in (RELEASE, VALIDATE):
        text = path.read_text(encoding="utf-8")
        assert "BEGIN OPENSSH PRIVATE KEY" not in text
        assert "PRIVATE KEY" not in text
        assert not re.search(r"\bhns_[A-Za-z0-9]", text)
        assert not re.search(r"\bgh[pousr]_[A-Za-z0-9]{20,}", text)
        # Every secret is read through the secrets context, never written inline.
        for line in text.splitlines():
            if "TOKEN" in line and ":" in line and "${{" not in line and not line.strip().startswith("#"):
                key, _, value = line.partition(":")
                assert not value.strip(), f"literal token value in {path.name}: {line}"


# 3. Pre-release validation


def test_validation_is_reusable_and_runs_on_release_workflow_prs():
    wf = _workflow(VALIDATE)
    assert "workflow_call" in wf["on"]
    pr = wf["on"]["pull_request"]
    assert pr["branches"] == ["main"]
    assert set(pr["paths"]) == {
        ".github/workflows/pre-release-validate.yml",
        ".github/workflows/release.yml",
    }
    assert wf["permissions"] == {"contents": "read"}
    runs = [s.get("run", "") for job in wf["jobs"].values() for s in job["steps"]]
    for cmd in (
        "uv sync --locked",
        "uv run ruff check src tests",
        "uv run ruff format --check src tests",
        "uv run pytest",
    ):
        assert any(r.startswith(cmd) for r in runs), cmd


# 4. Version behavior: dry run in a temp repo, no network


def _git(repo: Path, *args: str) -> str:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    out = subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True)
    return out.stdout


def _commit(repo: Path, message: str) -> None:
    (repo / "log.txt").open("a", encoding="utf-8").write(message + "\n")
    _git(repo, "add", "log.txt")
    _git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A git repo on `main` whose pyproject has this repo's release config and version 0.0.0."""
    text = PYPROJECT.read_text(encoding="utf-8")
    text = re.sub(r'(?m)^version = "[^"]*"$', 'version = "0.0.0"', text, count=1)
    (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "remote", "add", "origin", "https://github.com/example/example.git")
    _commit(tmp_path, "chore: initial commit")
    return tmp_path


def _psr(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "semantic_release", "--strict", "version", "--print"],
        cwd=repo,
        capture_output=True,
        text=True,
        env={**os.environ, "NO_COLOR": "1"},
    )


def _next_version(repo: Path) -> str:
    out = _psr(repo)
    assert out.returncode == 0, out.stderr
    return out.stdout.strip().splitlines()[0]


def _assert_no_release(repo: Path) -> None:
    out = _psr(repo)
    # --strict exits 2 when there is nothing to release, and the version stays where it was.
    assert out.returncode == 2, out.stderr
    assert out.stdout.strip().splitlines()[0] == "0.1.0"
    assert "No release will be made" in out.stdout + out.stderr


def test_first_feat_from_zero_gives_0_1_0(repo: Path):
    _commit(repo, "feat(COMMS-1): broker core")
    _commit(repo, "fix(COMMS-9): reject stale tokens")
    assert _next_version(repo) == "0.1.0"


def test_breaking_change_on_0x_bumps_minor_not_major(repo: Path):
    _commit(repo, "feat(COMMS-1): broker core")
    _git(repo, "tag", "v0.1.0")
    _commit(repo, "feat(COMMS-2)!: new turn protocol")
    assert _next_version(repo) == "0.2.0"


def test_docs_chore_ci_alone_make_no_release(repo: Path):
    _commit(repo, "feat(COMMS-1): broker core")
    _git(repo, "tag", "v0.1.0")
    _commit(repo, "docs: explain turn routing")
    _commit(repo, "chore: tidy")
    _commit(repo, "ci(COMMS-8): add release workflow")
    _assert_no_release(repo)


def test_feat_line_in_squash_body_does_not_bump(repo: Path):
    _commit(repo, "feat(COMMS-1): broker core")
    _git(repo, "tag", "v0.1.0")
    _commit(repo, "docs(COMMS-15): add roadmap\n\n* feat: something in the squash body")
    _assert_no_release(repo)


# 5. uv.lock follows pyproject


def test_uv_lock_self_version_matches_pyproject():
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    me = next(p for p in lock["package"] if p["name"] == "agent-harness")
    assert me["version"] == _pyproject()["project"]["version"]


# 6. CONTRIBUTING


def test_contributing_has_release_section():
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert "## Release" in text
    assert "Release is not deploy" in text
    assert "major_on_zero" in text
    assert "0.1.0" in text
    assert "release workflow not built yet" not in text
