"""COMMS-20: the live-run runbook, the run-record template and the docs that point at them."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNBOOK = ROOT / "docs" / "live-run.md"
RECORD = ROOT / "docs" / "live-run-record.md"
STEPS = ("Step A", "Step B", "Step C", "Step D", "Step E")
# A real token is hns_ followed by a long random tail; placeholders such as hns_... are fine.
TOKEN = re.compile(r"hns_[A-Za-z0-9_-]{8,}")


def _read(path: Path) -> str:
    assert path.exists(), f"missing {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8")


def test_runbook_names_both_comms3_exit_conditions():
    text = _read(RUNBOOK)
    assert "COMMS-3" in text
    assert "README scenario works with the real Grok Bot routine" in text
    assert "unauthenticated request is rejected" in text
    assert "through the tunnel" in text
    assert "COMMS-2" in text  # step B is the Phase 2 exit


def test_runbook_has_setup_steps_and_cleanup_in_order():
    text = _read(RUNBOOK)
    headings = ["## Preconditions", "## Setup", *(f"## {s}" for s in STEPS), "## Clean-up", "## Safety"]
    found = []
    for h in headings:
        m = re.search(rf"^{re.escape(h)}\b", text, re.M)
        assert m, h
        found.append(m.start())
    assert found == sorted(found), "sections out of order"


def test_runbook_commands_match_the_kit_and_the_cli():
    text = _read(RUNBOOK)
    for needle in (
        "uv run python scripts/live_smoke.py --url",
        "--token-env",
        "HARNESS_SMOKE_TOKEN",
        "server.public_url",
        "server.host: 127.0.0.1",
        "cloudflared tunnel --url http://127.0.0.1:8765",
        "tailscale funnel 8765",
        "harness token create grok-bot",
        "harness token revoke grok-bot",
        "harness send --to grok-bot",
        "harness history",
        "harness diff",
        "harness cleanup",
        "callback_timeout",
        "paused_human",
        "tests/test_orchestrator.py::test_async_callback_timeout_pauses",
        "docs/live-run-record.md",
    ):
        assert needle in text, needle


def test_runbook_names_secrets_only_by_env_var():
    text = _read(RUNBOOK)
    for name in ("GROK_BOT_WEBHOOK_URL", "GROK_BOT_WEBHOOK_KEY", "ANTHROPIC_API_KEY"):
        assert name in text, name
    assert not TOKEN.search(text)
    placeholder_only = r"export GROK_BOT_WEBHOOK_(URL|KEY)=(?!\.\.\.|<)"
    assert not re.search(placeholder_only, text), "a value, not a placeholder"


def test_record_template_has_step_rows_and_a_secrets_checklist():
    text = _read(RECORD)
    for step in STEPS:
        assert re.search(rf"^\| {step}\b.*\|$", text, re.M), step
    assert "## Secrets checklist" in text
    checklist = text.split("## Secrets checklist", 1)[1]
    for needle in ("hns_", "GROK_BOT_WEBHOOK_URL", "GROK_BOT_WEBHOOK_KEY"):
        assert needle in checklist, needle
    assert checklist.count("- [ ]") >= 4
    assert "docs/live-runs/" in text
    assert not TOKEN.search(text)


def test_roadmap_names_comms20_under_comms3_with_one_next():
    text = (ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    assert text.count("(next)") == 1
    item = next(i for i in re.split(r"\n(?=\s*\d+\. )", text) if "**(next)**" in i)
    assert "https://informedcrew.atlassian.net/browse/COMMS-20)" in item
    assert "COMMS-3" in item
    assert "live-run.md" in item
    assert re.search(r"^\| \[COMMS-20\]\(.*\) \| COMMS-3 \|", text, re.M)
    assert re.search(r"^\| \[COMMS-19\]\(.*\) \|", text, re.M)


def test_readme_and_grok_bot_doc_link_the_runbook():
    assert "(docs/live-run.md)" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert "(live-run.md)" in (ROOT / "docs" / "grok-bot.md").read_text(encoding="utf-8")


def test_decisions_records_the_live_run_split():
    text = (ROOT / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    heading = re.search(r"^## \d{4}-\d{2}-\d{2} .*\(COMMS-20\)$", text, re.M)
    assert heading, "missing a dated COMMS-20 entry"
    entry = text[heading.end() :].split("\n## ", 1)[0]
    for needle in ("**Decision:**", "**Why:**", "**What it rules out:**", "live_smoke.py", "docs/live-runs/"):
        assert needle in entry, needle
