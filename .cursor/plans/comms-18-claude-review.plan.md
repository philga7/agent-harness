# COMMS-18: Claude PR review workflow (plan)

COMMS-18 → SDD → one workflow, guard tests and four docs; CI-sensitive, more than 3 tasks.
Deleted on the branch before merge.

## Grill answers (Phil, 2026-12-14: "Take all defaults.")

1. Review every non-draft PR, including claude[bot] and Cursor agent PRs.
2. Model `claude-opus-5-5` (build stays on Sonnet).
3. `allowed_bots: "cursor[bot],claude[bot],github-actions[bot]"`, never `*`.
4. New AGENTS.md "When reviewing a PR" section adapted to COMMS.
5. Not a required check; ruleset file unchanged.
6. Review listens to `pull_request` only; `claude.yml` unchanged.
7. Skip PRs whose head repository is not `philga7/agent-harness` (fork PRs get no secrets).
8. Pass 1 reads the PR body and linked GitHub issue; no Jira; no invented criteria.
9. `timeout-minutes: 30`; concurrency `claude-review-<PR number>`, `cancel-in-progress: true`.

## Tasks

1. Failing tests `tests/test_claude_review.py` (triggers, if gate incl. draft and fork samples, permissions,
   action and secret, allowed_bots, additional_permissions, model, tools, prompt, interaction with
   `claude.yml`, ruleset unchanged, docs). Show red.
2. `.github/workflows/claude-review.yml`, job `review` named `claude-review`.
3. AGENTS.md "## When reviewing a PR" plus which workflow runs when.
4. CONTRIBUTING.md "## Claude review" note; DECISIONS.md dated entry; ROADMAP.md marks COMMS-17 Done and
   COMMS-18, moves (next) to the live-run Task under COMMS-3 (not filed).
5. Update `tests/test_claude_build.py` ROADMAP assertion, which pinned (next) on the review item.
6. ruff check, ruff format --check, pytest; fresh-eyes review; delete this plan.
