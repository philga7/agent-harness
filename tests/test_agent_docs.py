"""COMMS-15: CLAUDE.md stays a symlink to AGENTS.md, which carries the ship-loop and safety rules."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_claude_md_is_symlink_to_agents_md():
    claude = ROOT / "CLAUDE.md"
    assert claude.is_symlink()
    assert os.readlink(claude) == "AGENTS.md"


def test_agents_md_has_ship_loop_and_claude_eligible_sections():
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for heading in ("## Ship-loop conventions", "## Claude-eligible work", "## Harness safety"):
        assert heading in text
    assert ".cursor/skills/comms-ship-loop/SKILL.md" in text
    assert "builder-claude" in text


def test_contributing_points_at_skill_and_claude_eligible():
    text = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    assert ".cursor/skills/comms-ship-loop/SKILL.md" in text
    assert "AGENTS.md#claude-eligible-work" in text
    assert "## Squash merges" in text
