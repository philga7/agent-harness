"""COMMS-15: the comms-ship-loop skill exists, states the COMMS rules, and its links resolve."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / ".cursor" / "skills"
SKILL = SKILLS / "comms-ship-loop" / "SKILL.md"
CLOUD_ID = "ebcd227d-1f6d-4a54-a6d7-cfe70e377a50"


def _skill() -> str:
    return SKILL.read_text(encoding="utf-8")


def _front_matter(text: str) -> dict[str, str]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    assert m, "SKILL.md must start with YAML front matter"
    fields: dict[str, str] = {}
    for line in m.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and not line.startswith(" "):
            fields[key.strip()] = value.strip()
    return fields


def _relative_links(text: str) -> list[str]:
    """Relative markdown link targets outside fenced code blocks, without #anchors."""
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    targets = re.findall(r"\]\(([^)\s]+)\)", prose)
    out = []
    for t in targets:
        if re.match(r"^([a-z][a-z0-9+.-]*:|#|/)", t, re.I):
            continue
        t = t.split("#", 1)[0]
        if t:
            out.append(t)
    return out


def test_skill_has_front_matter():
    fm = _front_matter(_skill())
    assert fm.get("name") == "comms-ship-loop"
    assert "description" in fm


@pytest.mark.parametrize(
    "phrase",
    [
        "COMMS",
        CLOUD_ID,
        "never merge",
        "searchJiraIssuesUsingJql",
        "getJiraIssue",
        "listJiraIssueTransitions",
        "transitionJiraIssue",
        "uv run ruff check src tests",
        "uv run ruff format --check src tests",
        "uv run pytest",
        "docs/turn-routing.md",
    ],
)
def test_skill_states_required_phrase(phrase):
    assert phrase.lower() in _skill().lower()


def test_skill_has_discovered_tickets_override():
    text = _skill().lower()
    assert "discovered tickets are proposed in the pr body" in text
    assert "never filed" in text
    assert "overrides any filing step in any skill" in text


def test_skill_lists_comms_transitions_and_not_news_ids():
    text = _skill()
    for status, tid in (("To Do", "11"), ("In Progress", "21"), ("Done", "31")):
        assert re.search(rf"\*\*{status}\*\*\s*`{tid}`", text), f"{status} {tid}"
    # The NEWS ids are named only as a warning.
    assert re.search(r"Never use NEWS ids here: in NEWS, `31` is In Review and `41` is Done", text)


LINKED_FILES = [
    *SKILLS.rglob("*.md"),
    *(ROOT / ".cursor" / "rules").glob("*.mdc"),
    ROOT / "docs" / "agents" / "issue-tracker.md",
    ROOT / "AGENTS.md",
    ROOT / "CONTRIBUTING.md",
]


def test_skill_and_agent_doc_links_resolve():
    broken = []
    for md in LINKED_FILES:
        for target in _relative_links(md.read_text(encoding="utf-8")):
            if not (md.parent / target).resolve().exists():
                broken.append(f"{md.relative_to(ROOT)} -> {target}")
    assert broken == []


def test_skill_links_roadmap_from_repo_root():
    assert "](../../../docs/ROADMAP.md)" in _skill()


SHIP_RULE = '"ship N" is also the go to move'


@pytest.mark.parametrize(
    "path",
    [
        SKILL,
        ROOT / "AGENTS.md",
        ROOT / ".cursor" / "rules" / "jira-comms.mdc",
        ROOT / "docs" / "agents" / "issue-tracker.md",
    ],
)
def test_ship_word_also_moves_jira_to_done(path):
    """Phil, 2026-12-13: "ship N" merges the PR and moves its Jira item(s) to Done."""
    text = " ".join(path.read_text(encoding="utf-8").split())
    assert SHIP_RULE in text, path.relative_to(ROOT)
