"""COMMS-16: main requires CI. The checked-in ruleset, its dry-run apply script, and the docs that explain it.

The required check names are tied to the workflow job names, so renaming a job without updating the ruleset
fails here instead of blocking every merge on GitHub.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
RULESET = ROOT / ".github" / "rulesets" / "main-requires-ci.json"
SCRIPT = ROOT / "scripts" / "apply-repo-settings.sh"
GITHUB_ACTIONS_APP_ID = 15368
API_ONLY_KEYS = (
    "id",
    "source_type",
    "source",
    "node_id",
    "created_at",
    "updated_at",
    "current_user_can_bypass",
    "_links",
)


def _ruleset() -> dict:
    return json.loads(RULESET.read_text(encoding="utf-8"))


def _rule(ruleset: dict, rule_type: str) -> dict:
    matches = [r for r in ruleset["rules"] if r["type"] == rule_type]
    assert len(matches) == 1, f"expected exactly one {rule_type} rule"
    return matches[0]


def _job_names(workflow: Path) -> list[str]:
    """Check-run names a workflow reports, with ${{ matrix.<key> }} expanded."""
    data = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    names: list[str] = []
    for job_id, job in data["jobs"].items():
        name = job.get("name", job_id)
        matrix = (job.get("strategy") or {}).get("matrix") or {}
        keys = re.findall(r"\$\{\{\s*matrix\.(\w+)\s*\}\}", name)
        if not keys:
            names.append(name)
            continue
        assert len(keys) == 1, f"{workflow.name}: one matrix key per job name is supported"
        for value in matrix[keys[0]]:
            names.append(re.sub(r"\$\{\{\s*matrix\.\w+\s*\}\}", str(value), name))
    return names


def test_ruleset_targets_the_default_branch_and_is_active() -> None:
    ruleset = _ruleset()
    assert ruleset["name"] == "main requires CI"
    assert ruleset["target"] == "branch"
    assert ruleset["enforcement"] == "active"
    assert ruleset["conditions"]["ref_name"] == {"exclude": [], "include": ["~DEFAULT_BRANCH"]}
    for key in API_ONLY_KEYS:
        assert key not in ruleset, f"{key} is set by GitHub and must not be checked in"


def test_required_checks_match_the_workflow_job_names() -> None:
    workflows = ROOT / ".github" / "workflows"
    expected = _job_names(workflows / "ci.yml") + _job_names(workflows / "pr-title.yml")
    assert expected == ["Lint and test (py3.11)", "Lint and test (py3.13)", "PR title"]

    params = _rule(_ruleset(), "required_status_checks")["parameters"]
    checks = params["required_status_checks"]
    assert [c["context"] for c in checks] == expected
    assert all(c["integration_id"] == GITHUB_ACTIONS_APP_ID for c in checks)
    assert params["strict_required_status_checks_policy"] is False


def test_pull_request_rule_is_squash_only_with_no_required_approvals() -> None:
    ruleset = _ruleset()
    params = _rule(ruleset, "pull_request")["parameters"]
    assert params["allowed_merge_methods"] == ["squash"]
    assert params["required_approving_review_count"] == 0
    assert params["require_last_push_approval"] is False
    assert params["dismiss_stale_reviews_on_push"] is True
    assert params["require_code_owner_review"] is False
    assert params["required_reviewers"] == []
    _rule(ruleset, "non_fast_forward")
    _rule(ruleset, "deletion")


def test_bypass_actors_are_admin_on_pull_requests_and_the_release_deploy_key() -> None:
    actors = _ruleset()["bypass_actors"]
    assert actors == [
        {"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "pull_request"},
        {"actor_id": None, "actor_type": "DeployKey", "bypass_mode": "always"},
    ]
    assert not any(a["actor_type"] in {"Integration", "User", "Team", "OrganizationAdmin"} for a in actors)


# --- apply script ---------------------------------------------------------------------------------------

LIVE_RULESET = {
    "id": 4242,
    "name": "main requires CI",
    "target": "branch",
    "source_type": "Repository",
    "source": "philga7/agent-harness",
    "enforcement": "active",
    "conditions": {"ref_name": {"exclude": [], "include": ["refs/heads/main"]}},
    "rules": [{"type": "deletion"}],
    "node_id": "RRS_x",
    "created_at": "2026-12-13T00:00:00Z",
    "updated_at": "2026-12-13T00:00:00Z",
    "current_user_can_bypass": "never",
}


def _stub_gh(tmp_path: Path, *, existing: bool) -> tuple[Path, Path]:
    """A fake gh that logs every call and refuses any write."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "gh-calls.log"
    fixtures = tmp_path / "fixtures"
    fixtures.mkdir()
    listing = [{"id": 4242, "name": "main requires CI"}, {"id": 7, "name": "other"}] if existing else []
    (fixtures / "list.json").write_text(json.dumps(listing))
    (fixtures / "ruleset.json").write_text(json.dumps(LIVE_RULESET))
    (fixtures / "repo.json").write_text(
        json.dumps(
            {
                "squash_merge_commit_title": "COMMIT_OR_PR_TITLE",
                "squash_merge_commit_message": "COMMIT_MESSAGES",
            }
        )
    )
    gh = bin_dir / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n"
        f'printf "%s\\n" "$*" >> "{log}"\n'
        'for a in "$@"; do case "$a" in\n'
        '  POST|PUT|PATCH|DELETE|--method=*) echo "refusing write" >&2; exit 99 ;;\n'
        "esac; done\n"
        'case "$*" in\n'
        f'  *rulesets/4242*) cat "{fixtures}/ruleset.json" ;;\n'
        f'  *rulesets*) cat "{fixtures}/list.json" ;;\n'
        f'  *) cat "{fixtures}/repo.json" ;;\n'
        "esac\n"
    )
    gh.chmod(0o755)
    return bin_dir, log


def _run_dry(tmp_path: Path, *, existing: bool) -> tuple[subprocess.CompletedProcess[str], str]:
    bin_dir, log = _stub_gh(tmp_path, existing=existing)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}"}
    result = subprocess.run(
        ["bash", str(SCRIPT)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60, check=False
    )
    calls = log.read_text() if log.exists() else ""
    return result, calls


def test_apply_script_text_writes_only_after_the_dry_run_exit() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    assert "--apply" in text
    assert "squash_merge_commit_title=PR_TITLE" in text
    assert "squash_merge_commit_message=PR_BODY" in text
    assert "repos/${repo}/rulesets" in text
    assert (
        re.search(r"ghp_|github_pat_|gho_|hns_|Bearer |sk-ant-|AKIA|BEGIN [A-Z ]*PRIVATE KEY", text) is None
    )
    dry_exit = text.index("Dry run.")
    for write in ("-X POST", "-X PUT", "-X PATCH"):
        assert text.index(write) > dry_exit, f"{write} must come after the dry-run exit"


needs_bash = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None, reason="needs bash and python3"
)


@needs_bash
def test_dry_run_with_no_live_ruleset_says_it_would_create_and_writes_nothing(tmp_path: Path) -> None:
    result, calls = _run_dry(tmp_path, existing=False)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "Dry run" in result.stdout
    assert "would create" in result.stdout
    assert "Lint and test (py3.11)" in result.stdout  # the diff shows the checked-in checks
    assert "PR_TITLE" in result.stdout and "PR_BODY" in result.stdout
    assert calls, "the stub gh was not called"
    assert not re.search(r"\b(POST|PUT|PATCH|DELETE)\b", calls)


@needs_bash
def test_dry_run_with_a_live_ruleset_diffs_it_by_id_and_writes_nothing(tmp_path: Path) -> None:
    result, calls = _run_dry(tmp_path, existing=True)
    assert result.returncode == 0, result.stderr + result.stdout
    assert "Dry run" in result.stdout
    assert "would update ruleset 4242" in result.stdout
    assert "rulesets/4242" in calls
    assert re.search(r'^-\s+"refs/heads/main"', result.stdout, re.M)  # live value removed in the diff
    assert "node_id" not in result.stdout  # API-only keys are dropped before diffing
    assert not re.search(r"\b(POST|PUT|PATCH|DELETE)\b", calls)


# --- docs -----------------------------------------------------------------------------------------------


def test_contributing_and_skill_state_the_main_requires_ci_rule() -> None:
    contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    skill = (ROOT / ".cursor" / "skills" / "comms-ship-loop" / "SKILL.md").read_text(encoding="utf-8")
    assert "## main requires CI (ruleset)" in contributing
    for needle in ("Phil applies", "Agents never run `--apply`", "COMMS-8", "DeployKey", "same change"):
        assert needle in contributing, needle
    assert "main requires CI" in skill
    assert "ruleset bypass" in skill
