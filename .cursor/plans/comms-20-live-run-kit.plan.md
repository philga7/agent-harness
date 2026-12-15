# COMMS-20 live-run kit (SDD plan)

Ticket: COMMS-20 (Task, parent COMMS-3). Approach: SDD (runbook, record template, new script, tests and
docs links across several files). Tests are TDD inside: failing first. Phil took every grill default on
2026-12-15. This file is deleted on the branch before merge.

## Tasks

1. Failing tests: `tests/test_live_smoke.py` (script against a real local uvicorn app with a token the test
   issues; missing and wrong token give 401, valid token not 401, token never printed, failure exits
   non-zero, URLs with credentials refused) and `tests/test_live_run_docs.py` (runbook, record template,
   ROADMAP, README and grok-bot links, DECISIONS entry).
2. `scripts/live_smoke.py`: httpx, stdlib argparse; `--url`, `--token-env` (default `HARNESS_SMOKE_TOKEN`),
   `--timeout`. Prints check name, PASS/FAIL/SKIP and status code only.
3. `docs/live-run.md`: preconditions, setup, steps A-E, clean-up, safety; both COMMS-3 exit conditions.
4. `docs/live-run-record.md`: header fields, a row per step A-E, secrets checklist.
5. Docs: ROADMAP item 3 names COMMS-20 (kit built, run pending, one (next)); COMMS-19 and COMMS-20 rows;
   README and docs/grok-bot.md link the runbook; DECISIONS entry for the live-run split.

## Out of scope

Any live run, `src/` changes, CI or workflow changes, Jira writes.
