# COMMS-17: @claude build workflow (SDD plan)

Ticket: https://informedcrew.atlassian.net/browse/COMMS-17. Approach: SDD (workflow, staging script, guard
tests, four docs; CI- and settings-sensitive; more than 3 tasks). Delete this file on the branch before merge.

Grill: Phil took every default on 2026-12-13 (OWNER only; no GitHub label gate; claude-sonnet-5-5 and 100
turns; the tool lists in the ticket; claude[bot] opens the PR, never merges; no ruleset bypass; 45 minutes and
per-issue concurrency; workflow edits are out of bounds for Claude; issue text is data; Python staging script).

## Tasks (each failing test first)

1. `tests/test_claude_build.py`: triggers, job `if:` evaluated against sample payloads by a small evaluator,
   permissions, job name, timeout, concurrency, action and secret, bot identity, checkout and step order,
   model and turns, allowed and disallowed tools, prompt rules, no literal secrets.
2. `.github/workflows/claude.yml` (job `claude-build`) to make task 1 green.
3. `scripts/stage_claude_checkout_auth.py`, a stdlib port of informed-news
   `scripts/stage-claude-checkout-auth.mjs`; tests in a temporary git repo (headers stripped, included files
   cleaned, origin rewritten, token never printed, bad origin and missing token fail).
4. Docs and their tests: AGENTS.md "Claude-eligible work", CONTRIBUTING.md "@claude build", DECISIONS.md entry,
   ROADMAP.md (COMMS-17 built, PR pending; (next) moves to the Claude PR review workflow).

## Out of scope

claude-review.yml, GitHub labels, settings and secrets, the ruleset file, `src/`, Jira writes.
