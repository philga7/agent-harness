"""COMMS-15: ROADMAP, DECISIONS and VISION exist, link each other, and DECISIONS entries are complete."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
NAMES = ("ROADMAP.md", "DECISIONS.md", "VISION.md")


def _read(name: str) -> str:
    return (DOCS / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("name", NAMES)
def test_doc_exists_and_links_the_other_two(name):
    text = _read(name)
    for other in NAMES:
        if other != name:
            assert f"]({other}" in text, f"{name} must link {other}"


@pytest.mark.parametrize("name", NAMES)
def test_relative_links_resolve(name):
    prose = re.sub(r"```.*?```", "", _read(name), flags=re.S)
    broken = []
    for target in re.findall(r"\]\(([^)\s]+)\)", prose):
        if re.match(r"^([a-z][a-z0-9+.-]*:|#|/)", target, re.I):
            continue
        path = target.split("#", 1)[0]
        if path and not (DOCS / path).resolve().exists():
            broken.append(target)
    assert broken == []


def test_decisions_entries_are_dated_and_complete():
    entries = re.split(r"^## ", _read("DECISIONS.md"), flags=re.M)[1:]
    assert len(entries) >= 9
    dates = []
    for entry in entries:
        heading = entry.split("\n", 1)[0]
        m = re.match(r"(\d{4}-\d{2}-\d{2}) — \S", heading)
        assert m, f"heading needs 'YYYY-MM-DD — title': {heading!r}"
        dates.append(m.group(1))
        assert "**Decision:**" in entry, heading
        assert "**Why:**" in entry, heading
        assert "**What it rules out:**" in entry, heading
    assert dates == sorted(dates, reverse=True), "newest first"


def test_roadmap_marks_next_and_links_every_comms_key():
    text = _read("ROADMAP.md")
    assert "(next)" in text
    assert "COMMS-15" in text
    for n in range(1, 16):
        assert f"https://informedcrew.atlassian.net/browse/COMMS-{n})" in text, n


def test_roadmap_says_jira_wins():
    assert "Jira wins" in _read("ROADMAP.md")
