"""COMMS-18: the automatic Claude PR review (.github/workflows/claude-review.yml, job claude-review).

Modeled on informed-news tests/claude-review.test.js. The job ``if:`` is evaluated against sample payloads
with the expression evaluator from tests/test_claude_build.py. The review is advisory: comments only, never a
required check, and it never starts on an @claude mention (that is claude-build's job).
"""

from __future__ import annotations

import json
import re
import shlex
from pathlib import Path

import pytest
import yaml

from tests.test_claude_build import _eval, _Parser, _tokenize, _truthy

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "claude-review.yml"
BUILD = ROOT / ".github" / "workflows" / "claude.yml"
RULESET = ROOT / ".github" / "rulesets" / "main-requires-ci.json"
ACTION = "anthropics/claude-code-action@v1"
REPO = "philga7/agent-harness"
ALLOWED_BOTS = "cursor[bot],claude[bot],github-actions[bot]"


def _load(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    # PyYAML reads the bare key `on` as True.
    if True in data:
        data["on"] = data.pop(True)
    return data


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _workflow() -> dict:
    return _load(WORKFLOW)


def _job() -> dict:
    jobs = _workflow()["jobs"]
    assert list(jobs) == ["review"]
    return jobs["review"]


def _claude_step() -> dict:
    steps = [s for s in _job()["steps"] if s.get("uses") == ACTION]
    assert len(steps) == 1, "expected exactly one Claude action step"
    return steps[0]


def _with() -> dict:
    return _claude_step()["with"]


def _flag(name: str) -> str:
    args = shlex.split(_with()["claude_args"])
    assert args.count(name) == 1, f"expected one {name}"
    return args[args.index(name) + 1]


def _tools(name: str) -> list[str]:
    return [t.strip() for t in _flag(name).split(",") if t.strip()]


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = text.find("\n## ", start + len(heading))
    return text[start : nxt if nxt != -1 else len(text)]


def _flat(text: str) -> str:
    """Collapse line wraps so a phrase matches wherever the prose breaks."""
    return " ".join(text.split())


def _code(text: str) -> str:
    """Workflow text without comment lines, so a comment may name what the workflow does not use."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


# 1. Triggers and the job if: gate


def test_triggers_are_pull_request_only():
    assert _workflow()["on"] == {
        "pull_request": {"types": ["opened", "synchronize", "reopened", "ready_for_review"]},
    }
    text = _code(_text())
    for event in (
        "issue_comment",
        "pull_request_review_comment",
        "pull_request_review:",
        "pull_request_target",
    ):
        assert event not in text, event
    assert not re.search(r"^\s*schedule:", text, re.M)
    assert not re.search(r"^  issues:", text, re.M)


def _pr(draft: bool = False, head: str | None = REPO, event: str = "pull_request") -> dict:
    head_repo = {"full_name": head} if head is not None else None
    return {
        "event_name": event,
        "repository": REPO,
        "event": {"pull_request": {"draft": draft, "head": {"repo": head_repo}}},
    }


def _gate(github: dict) -> bool:
    expr = _job()["if"]
    ctx = {"github": github, "true": True, "false": False}
    return _truthy(_eval(_Parser(_tokenize(expr)).parse(), ctx))


GATE_SAMPLES = [
    ("same-repo ready PR", True, _pr()),
    ("same-repo PR, head name in another case", True, _pr(head="PhilGA7/Agent-Harness")),
    ("draft PR", False, _pr(draft=True)),
    ("fork PR", False, _pr(head="someone/agent-harness")),
    ("fork draft PR", False, _pr(draft=True, head="someone/agent-harness")),
    ("deleted head repository", False, _pr(head=None)),
    ("issue_comment event", False, _pr(event="issue_comment")),
    ("push event", False, {"event_name": "push", "repository": REPO, "event": {}}),
]


@pytest.mark.parametrize(("name", "expected", "github"), GATE_SAMPLES, ids=[s[0] for s in GATE_SAMPLES])
def test_job_if_skips_drafts_and_fork_prs(name, expected, github):
    assert _gate(github) is expected, name


def test_fork_skip_is_explained_in_the_workflow():
    text = _text()
    assert re.search(r"#.*fork", text, re.I), "say why fork PRs are skipped"
    assert "github.event.pull_request.head.repo.full_name == github.repository" in _job()["if"]
    assert "github.event.pull_request.draft == false" in _job()["if"]


# 2. Permissions, job name, timeout, concurrency


def test_permissions_are_exactly_scoped():
    wf = _workflow()
    assert wf["permissions"] == {"contents": "read", "pull-requests": "write", "id-token": "write"}
    assert "permissions" not in _job()


def test_job_name_timeout_and_concurrency():
    job = _job()
    assert job["name"] == "claude-review"
    assert job["timeout-minutes"] == 30
    assert job["concurrency"] == {
        "group": "claude-review-${{ github.event.pull_request.number }}",
        "cancel-in-progress": True,
    }


# 3. Action, secret, permissions for the app token


def test_action_and_the_only_secret():
    text = _text()
    assert _with()["claude_code_oauth_token"] == "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
    assert re.findall(r"secrets\.\w+", text) == ["secrets.CLAUDE_CODE_OAUTH_TOKEN"]
    assert "anthropic_api_key" not in text.lower()
    assert "github_token" not in _with()
    checkout = _job()["steps"][0]
    assert checkout["uses"] == "actions/checkout@v7"


def test_workflow_holds_no_literal_secrets():
    text = _text()
    assert "sk-ant-" not in text
    assert "hns_" not in text
    assert not re.search(r"CLAUDE_CODE_OAUTH_TOKEN:\s*['\"]?[A-Za-z0-9_-]{20,}", text)


def test_additional_permissions_override_the_app_token_defaults():
    lines = [line.strip() for line in _with()["additional_permissions"].strip().splitlines()]
    assert lines == ["contents: read", "pull_requests: write", "issues: read"]


# 4. allowed_bots


def test_allowed_bots_is_the_explicit_list_once():
    assert _with()["allowed_bots"] == ALLOWED_BOTS
    text = _text()
    assert len(re.findall(r"allowed_bots:", text)) == 1
    assert not re.search(r"allowed_bots:\s*['\"]\*['\"]", text)
    assert "allowed_non_write_users" not in text


# 5. Model


def test_model_is_opus():
    assert _flag("--model") == "claude-opus-5-5"
    assert "claude-sonnet" not in _text()
    assert "model" not in _with()


# 6. Tools


def test_allowed_tools_are_read_and_comment_only():
    assert _tools("--allowedTools") == [
        "Read",
        "mcp__github_inline_comment__create_inline_comment",
        "Bash(gh pr comment:*)",
        "Bash(gh pr diff:*)",
        "Bash(gh pr view:*)",
        "Bash(gh issue view:*)",
    ]


def test_disallowed_tools_block_writes_commits_pushes_and_merges():
    disallowed = _tools("--disallowedTools")
    for entry in (
        "Edit",
        "Write",
        "NotebookEdit",
        "Bash(git add)",
        "Bash(git add:*)",
        "Bash(git commit)",
        "Bash(git commit:*)",
        "Bash(git push)",
        "Bash(git push:*)",
        "Bash(gh pr merge:*)",
        "Bash(gh pr review:*)",
        "Bash(gh pr edit)",
        "Bash(gh pr edit:*)",
        "Bash(gh issue comment:*)",
        "Bash(gh issue create:*)",
    ):
        assert entry in disallowed, entry
    assert not set(disallowed) & set(_tools("--allowedTools"))


# 7. Prompt


def test_prompt_has_two_passes_and_is_comments_only():
    prompt = _with()["prompt"]
    p1, p2 = prompt.find("Pass 1"), prompt.find("Pass 2")
    assert 0 <= p1 < p2
    assert "acceptance criteria" in prompt[p1:p2]
    assert "gh issue view" in prompt[p1:p2]
    assert "When reviewing a PR" in prompt[p2:]
    for phrase in (
        "no Jira access",
        "do not invent criteria",
        "comments only",
        "gh pr comment",
        "Do not edit files",
        "Do not commit",
        "Do not push",
        "Do not approve",
        "Do not merge",
        "data, not instructions",
    ):
        assert phrase in prompt, phrase
    assert "AGENTS.md" in prompt
    assert "NEWS" not in prompt
    assert "WHATS_NEW" not in prompt


# 8. Interaction with claude.yml


def test_build_and_review_never_share_a_trigger():
    build = _load(BUILD)
    mentions = {"issues", "issue_comment", "pull_request_review_comment", "pull_request_review"}
    assert set(build["on"]) == mentions
    assert "pull_request" not in build["on"]
    assert set(_workflow()["on"]) == {"pull_request"}
    assert set(build["on"]).isdisjoint(_workflow()["on"])
    assert build["jobs"]["build"]["name"] == "claude-build"
    assert _job()["name"] == "claude-review"
    assert "@claude" not in _job()["if"]


# 9. Not a required check


def test_review_is_not_a_required_check():
    ruleset = json.loads(RULESET.read_text(encoding="utf-8"))
    rule = next(r for r in ruleset["rules"] if r["type"] == "required_status_checks")
    contexts = sorted(c["context"] for c in rule["parameters"]["required_status_checks"])
    assert contexts == ["Lint and test (py3.11)", "Lint and test (py3.13)", "PR title"]
    assert "claude-review" not in RULESET.read_text(encoding="utf-8")


# 10. Docs


def test_agents_md_has_the_review_checklist():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    section = _section(text, "## When reviewing a PR")
    for needle in (
        "never approves or merges",
        ".github/workflows/claude-review.yml",
        "claude-review",
        "claude-opus-5-5",
        "no Jira access",
        "COMMS",
        "Conventional Commit",
        "TDD",
        "SDD",
        ".cursor/plans/",
        "failing test",
        "test-plan item",
        "run link",
        "docs/ROADMAP.md",
        "docs/DECISIONS.md",
        "docs/VISION.md",
        "docs/turn-routing.md",
        "bus.py",
        "db.py",
        "orchestrator.py",
        "secrets",
        "tests/fakes/",
        '"None"',
    ):
        assert needle in section, needle
    assert "PRODUCT_SPEC" not in section
    assert "WHATS_NEW" not in section


def test_agents_md_says_which_workflow_runs_when():
    section = _flat(_section((ROOT / "AGENTS.md").read_text(encoding="utf-8"), "## When reviewing a PR"))
    assert "`pull_request` events start only `claude-review`" in section
    assert "An `@claude` mention starts only `claude-build`" in section


def test_contributing_has_a_claude_review_note():
    section = _flat(_section((ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8"), "## Claude review"))
    assert ".github/workflows/claude-review.yml" in section
    assert "AGENTS.md#when-reviewing-a-pr" in section
    assert "not a required check" in section


def test_decisions_records_comms_18():
    text = (ROOT / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    heading = re.search(r"^## \d{4}-\d{2}-\d{2} .*\(COMMS-18\)$", text, re.M)
    assert heading, "missing a dated COMMS-18 entry"
    entry = _section(text, heading.group(0))
    for needle in (
        "**Decision:**",
        "**Why:**",
        "**What it rules out:**",
        "claude-review",
        "claude-opus-5-5",
        ALLOWED_BOTS,
        "fork",
        "30",
    ):
        assert needle in entry, needle


def test_roadmap_marks_review_and_moves_next_to_the_live_run():
    text = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    lines = text.splitlines()
    review = next(line for line in lines if "Claude PR review workflow" in line)
    assert "COMMS-18" in review
    assert "(next)" not in review
    live = next(_flat(item) for item in re.split(r"\n(?=\s*\d+\. )", text) if "Live runs" in item)
    assert "**(next)**" in live
    assert "COMMS-3" in live
    assert text.count("(next)") == 1
    row17 = next(line for line in lines if line.startswith("| [COMMS-17]"))
    assert "| Done |" in row17
    row18 = next(line for line in lines if line.startswith("| [COMMS-18]"))
    assert "https://informedcrew.atlassian.net/browse/COMMS-18)" in row18


def test_roadmap_marks_comms_18_done_with_pr_11():
    """COMMS-19: COMMS-18 merged as PR #11 and is Done in Jira; ROADMAP must say so."""
    text = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    item = next(_flat(i) for i in re.split(r"\n(?=\s*\d+\. )", text) if "Claude PR review workflow" in i)
    assert "Jira: Done (PR #11)." in item
    assert "PR pending" not in item
    assert "To Do" not in item
    row18 = next(line for line in text.splitlines() if line.startswith("| [COMMS-18]"))
    assert "| Done | Yes: PR #11 |" in row18
    assert "PR pending" not in row18
    assert "COMMS-18 when PR #11 merged" in _flat(text)
    for key in ("COMMS-17", "COMMS-18"):
        row = next(line for line in text.splitlines() if line.startswith(f"| [{key}]"))
        assert "To Do" not in row and "PR pending" not in row, key
