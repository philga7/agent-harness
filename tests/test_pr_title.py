from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "check_pr_title", Path(__file__).parents[1] / "scripts" / "check_pr_title.py"
)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


@pytest.mark.parametrize(
    "title",
    [
        "feat(COMMS-1): broker core",
        "fix(COMMS-2, COMMS-3): x",
        "docs: readme",
        "ci: add workflow",
        "feat(COMMS-4)!: breaking",
        "revert(COMMS-3): feat(COMMS-3): add X",
    ],
)
def test_good(title):
    assert mod.check(title) is None


@pytest.mark.parametrize(
    "title",
    [
        "feat: no key",
        "Add stuff",
        "fix(core): wrong scope",
        "chore!: breaking without key",
        "docs: COMMS-15 key in the subject",
        "feat(COMMS-1): also fixes comms-2",
    ],
)
def test_bad(title):
    assert mod.check(title) is not None
