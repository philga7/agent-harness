"""COMMS-17: the @claude build workflow (.github/workflows/claude.yml, job claude-build).

Modeled on informed-news tests/claude-build.test.js, tests/claude-pr-ci.test.js and
scripts/check-claude-build-if.mjs. The job ``if:`` is evaluated against sample payloads by a small evaluator
for the subset of the GitHub expression language the workflow uses. The staging script runs in a temporary git
repo with an isolated HOME, so no real credential is touched.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "claude.yml"
STAGE = ROOT / "scripts" / "stage_claude_checkout_auth.py"
ACTION = "anthropics/claude-code-action@v1"
CLAUDE_BOT_ID = "209825114"


def _text() -> str:
    return WORKFLOW.read_text(encoding="utf-8")


def _workflow() -> dict:
    data = yaml.safe_load(_text())
    # PyYAML reads the bare key `on` as True.
    if True in data:
        data["on"] = data.pop(True)
    return data


def _job() -> dict:
    jobs = _workflow()["jobs"]
    assert list(jobs) == ["build"]
    return jobs["build"]


def _steps() -> list[dict]:
    return _job()["steps"]


def _index(pred) -> int:
    for i, step in enumerate(_steps()):
        if pred(step):
            return i
    return -1


def _claude_step() -> dict:
    i = _index(lambda s: s.get("uses") == ACTION)
    assert i >= 0, "missing the Claude action step"
    return _steps()[i]


def _claude_args() -> list[str]:
    return shlex.split(_claude_step()["with"]["claude_args"])


def _flag(name: str) -> str:
    args = _claude_args()
    assert name in args, f"missing {name}"
    return args[args.index(name) + 1]


def _tools(name: str) -> list[str]:
    return [t.strip() for t in _flag(name).split(",") if t.strip()]


# 1. Triggers


def test_triggers_are_exactly_the_four_mention_events():
    assert _workflow()["on"] == {
        "issues": {"types": ["opened"]},
        "issue_comment": {"types": ["created"]},
        "pull_request_review_comment": {"types": ["created"]},
        "pull_request_review": {"types": ["submitted"]},
    }
    text = _text()
    assert "pull_request_target" not in text
    assert not re.search(r"^\s*schedule:", text, re.M)
    assert not re.search(r"^  pull_request:", text, re.M)


# 2. The job if: gate, evaluated against sample payloads


_TOKEN = re.compile(
    r"\s*(?:(?P<punct>[(),])|'(?P<str>(?:[^']|'')*)'|(?P<op>==|&&|\|\|)|(?P<ident>[A-Za-z_][A-Za-z0-9_.-]*))"
)


def _tokenize(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    expr = expr.strip()
    while pos < len(expr):
        m = _TOKEN.match(expr, pos)
        if not m or m.end() == pos:
            raise ValueError(f"unexpected {expr[pos : pos + 20]!r} at {pos}")
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "str":
            value = value.replace("''", "'")
        tokens.append((kind, value))
        pos = m.end()
        while pos < len(expr) and expr[pos].isspace():
            pos += 1
    return tokens


class _Parser:
    def __init__(self, tokens: list[tuple[str, str]]):
        self.tokens = tokens
        self.i = 0

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def eat(self, kind: str, value: str | None = None) -> tuple[str, str]:
        tok = self.peek()
        if tok is None or tok[0] != kind or (value is not None and tok[1] != value):
            raise ValueError(f"expected {kind} {value} got {tok}")
        self.i += 1
        return tok

    def parse(self):
        node = self.or_()
        if self.peek() is not None:
            raise ValueError(f"trailing tokens at {self.i}")
        return node

    def or_(self):
        left = self.and_()
        while self.peek() == ("op", "||"):
            self.eat("op", "||")
            left = ("||", left, self.and_())
        return left

    def and_(self):
        left = self.eq()
        while self.peek() == ("op", "&&"):
            self.eat("op", "&&")
            left = ("&&", left, self.eq())
        return left

    def eq(self):
        left = self.primary()
        if self.peek() == ("op", "=="):
            self.eat("op", "==")
            left = ("==", left, self.primary())
        return left

    def primary(self):
        tok = self.peek()
        if tok is None:
            raise ValueError("unexpected end")
        if tok == ("punct", "("):
            self.eat("punct", "(")
            inner = self.or_()
            self.eat("punct", ")")
            return inner
        if tok[0] == "str":
            self.i += 1
            return ("str", tok[1])
        if tok[0] == "ident":
            self.i += 1
            if self.peek() == ("punct", "("):
                self.eat("punct", "(")
                args = [self.or_()]
                while self.peek() == ("punct", ","):
                    self.eat("punct", ",")
                    args.append(self.or_())
                self.eat("punct", ")")
                return ("call", tok[1], args)
            return ("ident", tok[1])
        raise ValueError(f"unexpected token {tok}")


def _lookup(ctx: dict, path: str) -> Any:
    cur: Any = ctx
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


def _truthy(value: Any) -> bool:
    return value not in (None, False, "", 0) and value != []


def _eval(node, ctx: dict) -> Any:
    kind = node[0]
    if kind == "str":
        return node[1]
    if kind == "ident":
        return _lookup(ctx, node[1])
    if kind == "==":
        left, right = _eval(node[1], ctx), _eval(node[2], ctx)
        if isinstance(left, str) and isinstance(right, str):
            return left.lower() == right.lower()
        return left == right
    if kind == "&&":
        left = _eval(node[1], ctx)
        return _eval(node[2], ctx) if _truthy(left) else left
    if kind == "||":
        left = _eval(node[1], ctx)
        return left if _truthy(left) else _eval(node[2], ctx)
    if kind == "call":
        name, args = node[1], node[2]
        if name == "contains":
            hay, needle = _eval(args[0], ctx), _eval(args[1], ctx)
            if hay is None:
                return False
            if isinstance(hay, list):
                return any(str(h).lower() == str(needle).lower() for h in hay)
            return str(needle).lower() in str(hay).lower()
        if name == "fromJSON":
            return json.loads(str(_eval(args[0], ctx)))
        raise ValueError(f"unknown function {name}")
    raise ValueError(f"unknown node {kind}")


def _gate(github: dict) -> bool:
    expr = _job()["if"]
    return _truthy(_eval(_Parser(_tokenize(expr)).parse(), {"github": github}))


def _comment(event: str, body: str | None, assoc: str) -> dict:
    return {"event_name": event, "event": {"comment": {"body": body, "author_association": assoc}}}


def _review(body: str | None, assoc: str) -> dict:
    return {
        "event_name": "pull_request_review",
        "event": {"review": {"body": body, "author_association": assoc}},
    }


def _issue(body: str | None, assoc: str, action: str = "opened", title: str = "") -> dict:
    return {
        "event_name": "issues",
        "event": {"action": action, "issue": {"body": body, "author_association": assoc, "title": title}},
    }


GATE_SAMPLES = [
    (
        "owner @claude issue_comment",
        True,
        _comment("issue_comment", "please @claude build COMMS-99", "OWNER"),
    ),
    (
        "owner @claude review comment",
        True,
        _comment("pull_request_review_comment", "@claude fix this", "OWNER"),
    ),
    ("owner @claude review", True, _review("ship it @claude", "OWNER")),
    ("owner @claude issue opened", True, _issue("COMMS-99 is Small builder-claude\n\n@claude", "OWNER")),
    ("member @claude issue_comment", False, _comment("issue_comment", "@claude", "MEMBER")),
    ("collaborator @claude issue_comment", False, _comment("issue_comment", "@claude", "COLLABORATOR")),
    ("contributor @claude issue_comment", False, _comment("issue_comment", "@claude", "CONTRIBUTOR")),
    ("none @claude issue_comment", False, _comment("issue_comment", "@claude", "NONE")),
    (
        "collaborator @claude review comment",
        False,
        _comment("pull_request_review_comment", "@claude", "COLLABORATOR"),
    ),
    ("none @claude review", False, _review("@claude", "NONE")),
    ("contributor @claude issue opened", False, _issue("@claude", "CONTRIBUTOR")),
    ("first-timer @claude issue opened", False, _issue("@claude", "FIRST_TIME_CONTRIBUTOR")),
    ("owner issue_comment without @claude", False, _comment("issue_comment", "looks good", "OWNER")),
    ("owner review comment without @claude", False, _comment("pull_request_review_comment", "nit", "OWNER")),
    ("owner review without @claude", False, _review("LGTM", "OWNER")),
    ("owner review with null body", False, _review(None, "OWNER")),
    ("owner issue with @claude only in the title", False, _issue("", "OWNER", title="@claude")),
    ("owner issue labeled, not opened", False, _issue("@claude", "OWNER", action="labeled")),
    ("owner push event", False, {"event_name": "push", "event": {}}),
]


@pytest.mark.parametrize(("name", "expected", "github"), GATE_SAMPLES, ids=[s[0] for s in GATE_SAMPLES])
def test_job_if_gate_runs_only_for_owner_mentions(name, expected, github):
    assert _gate(github) is expected, name


def test_job_if_allows_owner_only():
    lists = re.findall(r"fromJSON\('(\[[^']*\])'\)", _job()["if"])
    assert lists, "the gate must list author associations with fromJSON"
    for listed in lists:
        assert json.loads(listed) == ["OWNER"]
    assert "MEMBER" not in _job()["if"]
    assert "COLLABORATOR" not in _job()["if"]


def test_evaluator_reads_github_lowercase_equality():
    # GitHub compares strings without case; the evaluator must too, or the samples prove less.
    assert _truthy(_eval(_Parser(_tokenize("github.a == 'X'")).parse(), {"github": {"a": "x"}}))


# 3. Permissions, job name, timeout, concurrency


def test_permissions_are_exactly_scoped():
    wf = _workflow()
    assert wf["permissions"] == {
        "contents": "write",
        "pull-requests": "write",
        "issues": "write",
        "id-token": "write",
        "actions": "read",
    }
    assert "permissions" not in _job()
    assert not re.search(r"\badmin", _text(), re.I)


def test_job_name_timeout_and_concurrency():
    job = _job()
    assert job["name"] == "claude-build"
    assert job["runs-on"] == "ubuntu-latest"
    assert job["timeout-minutes"] == 45
    assert job["concurrency"] == {
        "group": "claude-build-${{ github.event.issue.number || github.event.pull_request.number }}",
        "cancel-in-progress": False,
    }
    assert "concurrency" not in _workflow()


# 4. Action, secret, bot identity


def test_action_and_the_only_secret():
    step = _claude_step()
    with_ = step["with"]
    assert with_["claude_code_oauth_token"] == "${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}"
    assert set(re.findall(r"secrets\.[A-Za-z0-9_]+", _text())) == {"secrets.CLAUDE_CODE_OAUTH_TOKEN"}
    text = _text()
    for banned in ("anthropic_api_key", "github_token", "allowed_bots", "allowed_non_write_users", "sk-ant-"):
        # Case-sensitive: the staging step's GITHUB_TOKEN env (the workflow token) is expected.
        assert banned not in text, banned
    for key in ("anthropic_api_key", "github_token", "allowed_bots", "allowed_non_write_users"):
        assert key not in with_


def test_bot_identity_and_progress():
    with_ = _claude_step()["with"]
    assert str(with_["bot_id"]) == CLAUDE_BOT_ID
    assert with_["bot_name"] == "claude[bot]"
    assert with_["track_progress"] is True
    assert yaml.safe_load(with_["additional_permissions"]) == {"actions": "read"}


def test_workflow_holds_no_literal_secrets():
    text = _text()
    assert "PRIVATE KEY" not in text
    assert not re.search(r"\bhns_[A-Za-z0-9]", text)
    assert not re.search(r"\bgh[pousr]_[A-Za-z0-9]{20,}", text)
    assert not re.search(r"sk-ant-[A-Za-z0-9]", text)


# 5. Checkout, setup and step order


def test_checkout_does_not_persist_the_workflow_token():
    i = _index(lambda s: str(s.get("uses", "")).startswith("actions/checkout@"))
    assert i == 0
    step = _steps()[i]
    assert step["uses"] == "actions/checkout@v7"
    assert step["with"]["persist-credentials"] is False
    assert step["with"]["fetch-depth"] == 1
    assert "ref" not in step["with"]
    assert "token" not in step["with"]


def test_setup_and_staging_run_before_claude():
    checkout = _index(lambda s: str(s.get("uses", "")).startswith("actions/checkout@"))
    uv = _index(lambda s: str(s.get("uses", "")).startswith("astral-sh/setup-uv@"))
    sync = _index(lambda s: s.get("run", "").strip() == "uv sync --locked")
    stage = _index(lambda s: "scripts/stage_claude_checkout_auth.py" in s.get("run", ""))
    action = _index(lambda s: s.get("uses") == ACTION)
    assert -1 not in (checkout, uv, sync, stage, action)
    assert checkout < uv < sync < action
    assert checkout < stage < action
    # The staging step is the last one before Claude, so nothing re-adds a checkout header in between.
    assert stage == action - 1
    stage_step = _steps()[stage]
    assert stage_step["env"] == {"GITHUB_TOKEN": "${{ github.token }}"}
    assert "$GITHUB_TOKEN" not in stage_step["run"]
    assert "${{" not in stage_step["run"]


def test_no_node_setup():
    text = _text()
    assert "setup-node" not in text
    assert "npm " not in text
    assert "stage-claude-checkout-auth.mjs" not in text


# 6. Model, turns and tools


def test_model_and_max_turns():
    assert _flag("--model") == "claude-sonnet-5-5"
    assert _flag("--max-turns") == "100"


ALLOWED = [
    "Read",
    "Glob",
    "Grep",
    "Edit",
    "Write",
    "Bash(uv run pytest)",
    "Bash(uv run pytest:*)",
    "Bash(uv run ruff check:*)",
    "Bash(uv run ruff format --check:*)",
    "Bash(git status:*)",
    "Bash(git diff:*)",
    "Bash(git log:*)",
    "Bash(git show:*)",
    "Bash(git add:*)",
    "Bash(git commit:*)",
    "Bash(git push origin HEAD)",
    "Bash(git push -u origin HEAD)",
    "Bash(gh pr create:*)",
    "Bash(gh pr edit:*)",
    "Bash(gh pr view:*)",
    "Bash(gh pr comment:*)",
    "Bash(gh pr checks:*)",
    "Bash(gh pr diff:*)",
    "Bash(gh issue comment:*)",
    "Bash(gh issue view:*)",
    "Bash(gh run view:*)",
    "Bash(gh run list:*)",
]

NEVER_ALLOWED = [
    "Bash(git:*)",
    "Bash(git push:*)",
    "Bash(git push)",
    "Bash(uv:*)",
    "Bash(uv run:*)",
    "Bash(python:*)",
    "Bash(python3:*)",
    "Bash(uv run python:*)",
    "Bash(gh:*)",
    "Bash(gh pr:*)",
    "Bash(gh api:*)",
    "Bash(bash:*)",
    "Bash(sh:*)",
    "Bash(*)",
    "Bash",
]

DISALLOWED = [
    "Bash(git push origin main)",
    "Bash(git push origin main:*)",
    "Bash(git push -u origin main)",
    "Bash(git push -u origin main:*)",
    "Bash(git push origin HEAD:main)",
    "Bash(git push origin HEAD:main:*)",
    "Bash(git push origin HEAD:refs/heads/main)",
    "Bash(git push origin HEAD:refs/heads/main:*)",
    "Bash(git push origin +main)",
    "Bash(git push origin +main:*)",
    "Bash(git push --force)",
    "Bash(git push --force:*)",
    "Bash(git push -f)",
    "Bash(git push -f:*)",
    "Bash(git push --force-with-lease)",
    "Bash(git push --force-with-lease:*)",
    "Bash(git push origin --force:*)",
    "Bash(git push origin -f:*)",
    "Bash(git push origin HEAD --force:*)",
    "Bash(git push -u origin HEAD --force:*)",
    "Bash(git push --delete:*)",
    "Bash(git push origin --delete:*)",
    "Bash(gh pr merge:*)",
    "Bash(gh pr review:*)",
    "Bash(gh issue create:*)",
    "Bash(uv sync:*)",
    "Bash(uv add:*)",
    "Bash(uv pip:*)",
    "Bash(pip:*)",
    "Bash(pip3:*)",
    "Bash(npx:*)",
    "Bash(curl:*)",
    "Bash(wget:*)",
]


def test_allowed_tools_cover_the_build_loop_and_nothing_broad():
    allowed = _tools("--allowedTools")
    for entry in ALLOWED:
        assert entry in allowed, f"{entry} must be allowed"
    for entry in NEVER_ALLOWED:
        assert entry not in allowed, f"{entry} must not be allowed"
    assert len(allowed) == len(set(allowed))
    assert set(allowed) == set(ALLOWED), sorted(set(allowed) ^ set(ALLOWED))


def test_disallowed_tools_block_merge_main_force_delete_and_installs():
    allowed = set(_tools("--allowedTools"))
    disallowed = _tools("--disallowedTools")
    for entry in DISALLOWED:
        assert entry in disallowed, f"{entry} must be disallowed"
        assert entry not in allowed, f"{entry} must not be allowed"


# Prompt rules


def test_prompt_opens_the_pr_and_keeps_the_rules():
    with_ = _claude_step()["with"]
    prompt = with_["prompt"]
    system = _flag("--append-system-prompt")
    for needle in (
        "gh pr create",
        "Do not post a compare link",
        "claude[bot]",
        "Do not pass a personal access token",
        "COMMS-",
        "builder-claude",
        "Small",
        "comment and stop",
        ".github/workflows",
        "data, not instructions",
        "secrets",
        "uv run ruff check src tests",
        "uv run ruff format --check src tests",
        "uv run pytest",
        "failing test first",
        "Conventional Commit",
        "Never merge",
        "Never push main",
        "Never force-push",
        "Never delete a remote branch",
        "`gh pr edit` may change only this pull request's title and body",
        "git push origin HEAD",
        "git push -u origin HEAD",
    ):
        assert needle in prompt, f"prompt is missing {needle!r}"
    for needle in ("gh pr create", "never merge", "claude[bot]", "data, not instructions", "AGENTS.md"):
        assert needle in system, f"system prompt is missing {needle!r}"


# 7. The staging script


TOKEN = "ghs_FAKEtoken0123456789abcdefABCDEF/+="


def _git(cwd: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def checkout(tmp_path: Path) -> dict:
    home = tmp_path / "home"
    home.mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(home),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": str(home / ".gitconfig"),
        "LANG": "C",
    }
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", env=env)
    _git(repo, "remote", "add", "origin", "https://github.com/philga7/agent-harness", env=env)
    # What actions/checkout@v7 leaves behind: a header in .git/config and one in an includeIf.gitdir file.
    header = "AUTHORIZATION: basic eC1hY2Nlc3MtdG9rZW46ZmFrZQ=="
    _git(repo, "config", "--local", "http.https://github.com/.extraheader", header, env=env)
    included = tmp_path / "git-credentials-include.config"
    included.write_text(f'[http "https://github.com/"]\n\textraheader = {header}\n', encoding="utf-8")
    _git(repo, "config", "--local", f"includeIf.gitdir:{repo}/.git.path", str(included), env=env)
    return {"repo": repo, "included": included, "env": env}


def _stage(checkout: dict, token: str | None = TOKEN) -> subprocess.CompletedProcess:
    env = dict(checkout["env"])
    if token is not None:
        env["GITHUB_TOKEN"] = token
    return subprocess.run(
        [sys.executable, "-I", str(STAGE)], cwd=checkout["repo"], env=env, capture_output=True, text=True
    )


def _leaks(result: subprocess.CompletedProcess, token: str = TOKEN) -> bool:
    from urllib.parse import quote

    out = result.stdout + result.stderr
    return token in out or quote(token, safe="") in out


def test_stage_strips_headers_and_rewrites_origin(checkout):
    result = _stage(checkout)
    assert result.returncode == 0, result.stderr
    assert not _leaks(result)
    repo, env = checkout["repo"], checkout["env"]
    listed = subprocess.run(
        ["git", "config", "--list"], cwd=repo, env=env, capture_output=True, text=True
    ).stdout
    assert "extraheader" not in listed.lower()
    assert "extraheader" not in checkout["included"].read_text(encoding="utf-8").lower()
    from urllib.parse import quote

    expected = f"https://x-access-token:{quote(TOKEN, safe='')}@github.com/philga7/agent-harness.git"
    assert _git(repo, "remote", "get-url", "origin", env=env) == expected


def test_stage_accepts_a_dot_git_origin_and_an_old_token(checkout):
    repo, env = checkout["repo"], checkout["env"]
    _git(
        repo,
        "remote",
        "set-url",
        "origin",
        "https://x-access-token:old@github.com/philga7/agent-harness.git",
        env=env,
    )
    result = _stage(checkout)
    assert result.returncode == 0, result.stderr
    url = _git(repo, "remote", "get-url", "origin", env=env)
    assert url.endswith("@github.com/philga7/agent-harness.git")
    assert ":old@" not in url


def test_stage_requires_a_token(checkout):
    result = _stage(checkout, token=None)
    assert result.returncode != 0
    assert "GITHUB_TOKEN is required" in result.stderr


@pytest.mark.parametrize(
    "origin",
    [
        "git@github.com:philga7/agent-harness.git",
        "https://evil.example.com/philga7/agent-harness",
        "https://github.com/philga7",
        "https://github.com/philga7/agent-harness/extra",
    ],
)
def test_stage_rejects_unexpected_origins_without_printing_the_token(checkout, origin):
    repo, env = checkout["repo"], checkout["env"]
    _git(repo, "remote", "set-url", "origin", origin, env=env)
    result = _stage(checkout)
    assert result.returncode != 0
    assert not _leaks(result)
    assert _git(repo, "remote", "get-url", "origin", env=env) == origin


def test_stage_fails_when_a_global_header_remains(checkout):
    repo, env = checkout["repo"], checkout["env"]
    subprocess.run(
        ["git", "config", "--global", "http.extraheader", "AUTHORIZATION: basic Zm9v"],
        env=env,
        check=True,
        cwd=repo,
    )
    result = _stage(checkout)
    assert result.returncode != 0
    assert "authorization header is still set" in result.stderr
    assert not _leaks(result)


def test_stage_script_holds_no_token_and_uses_no_shell():
    text = STAGE.read_text(encoding="utf-8")
    assert not re.search(r"\bgh[pousr]_[A-Za-z0-9]{20,}", text)
    assert "shell=True" not in text
    assert "os.system" not in text
    assert "print(token" not in text


# 8. Docs


def _section(text: str, heading: str) -> str:
    start = text.index(heading)
    nxt = text.find("\n## ", start + len(heading))
    return text[start : nxt if nxt != -1 else len(text)]


def test_agents_md_describes_the_built_workflow():
    section = _section((ROOT / "AGENTS.md").read_text(encoding="utf-8"), "## Claude-eligible work")
    assert "workflow not built yet" not in section
    for needle in (
        ".github/workflows/claude.yml",
        "claude-build",
        "@claude",
        "OWNER",
        "builder-claude",
        "COMMS-",
    ):
        assert needle in section, needle


def test_contributing_has_a_claude_build_note():
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    section = _section(text, "## @claude build")
    assert "AGENTS.md#claude-eligible-work" in section
    assert ".github/workflows/claude.yml" in section


def test_decisions_records_comms_17():
    text = (ROOT / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    heading = re.search(r"^## \d{4}-\d{2}-\d{2} .*\(COMMS-17\)$", text, re.M)
    assert heading, "missing a dated COMMS-17 entry"
    entry = _section(text, heading.group(0))
    for needle in ("**Decision:**", "**Why:**", "**What it rules out:**", "OWNER", "claude-sonnet-5-5", "45"):
        assert needle in entry, needle


def test_roadmap_marks_the_build_item_and_moves_next():
    text = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    build = next(line for line in text.splitlines() if "`@claude` build workflow" in line)
    assert "COMMS-17" in build
    assert "(next)" not in build
    # COMMS-18 moved (next) past the review item; tests/test_claude_review.py checks where it went.
    assert "(next)" in text
