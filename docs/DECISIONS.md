# Decisions

Binding choices for agent-harness. Newest first. Each entry has **Decision**, **Why** and **What it rules
out**. When one of these changes, update this file in the same change as [ROADMAP.md](ROADMAP.md) and Jira.
The target is [VISION.md](VISION.md). Turn-routing rules in detail are in [turn-routing.md](turn-routing.md).

## 2026-12-15 — Live runs are Phil's hand step; the kit is tested locally (COMMS-20)

**Decision:** COMMS-20 ships only the live-run kit: the runbook [live-run.md](live-run.md), the smoke check
`scripts/live_smoke.py` and the record template [live-run-record.md](live-run-record.md). Phil runs the live
steps by hand after merge, on his machine with his own keys, and records the run in a small follow-up docs PR
at `docs/live-runs/<date>.md` with tokens redacted. CI tests `live_smoke.py` only against a local server the
test starts itself (`tests/test_live_smoke.py`), never against a tunnel or a real agent. The smoke check sends
an MCP `initialize` with no token, a random wrong token, and optionally a valid token read from the env var
named by `--token-env` (default `HARNESS_SMOKE_TOKEN`). It expects 401, 401 and a 2xx, prints PASS/FAIL/SKIP
and status codes only, refuses URLs with credentials, uses `httpx` (no new dependency), starts no thread and
sends no webhook. The callback timeout is shown live in runbook step D and covered in CI by
`test_async_callback_timeout_pauses`. The runbook documents both tunnels from [grok-bot.md](grok-bot.md)
(cloudflared quick tunnel and Tailscale Funnel), keeps `server.host: 127.0.0.1` and sets `server.public_url`
to the tunnel URL plus `/mcp`. COMMS-3 stays To Do until a recorded run shows both of its exit conditions.

**Why:** Phil took every grill default on Dec 15, 2026. A live run needs Phil's keys, his tunnel and his Grok
Bot routine, and agents must never run the harness against real agents ([AGENTS.md](../AGENTS.md#harness-safety)).
Splitting the kit from the run keeps the PR reviewable and testable in CI.

**What it rules out:** an agent or CI running the live steps; a smoke check that prints tokens, headers, URLs
or response bodies; product code changes under `src/` in COMMS-20; moving COMMS-3 to Done before the run is
recorded.

## 2026-12-14 — Claude PR review: advisory, comments only, Opus, fork PRs skipped (COMMS-18)

**Decision:** `.github/workflows/claude-review.yml` (job `claude-review`) runs `anthropics/claude-code-action@v1`
on `pull_request` opened, synchronize, reopened and ready_for_review, and on nothing else. The job `if:` skips
drafts and any PR whose head repository is not this repository: a fork PR gets no secrets, so it would only
show a failed review. It reviews every other non-draft PR, including PRs opened by `claude[bot]` and Cursor
agents: `allowed_bots: "cursor[bot],claude[bot],github-actions[bot]"`, set once, never `*`. Model
`claude-opus-5-5` (the `claude-build` job stays on `claude-sonnet-5-5`). Workflow permissions are exactly
`contents: read`, `pull-requests: write` and `id-token: write`; `additional_permissions` narrows the action's
app token to contents read, pull_requests write and issues read. The only secret is `CLAUDE_CODE_OAUTH_TOKEN`.
Two passes: the diff against the acceptance criteria in the PR body and the linked GitHub issue (no Jira
access; with no criteria it says so and invents none), then the "When reviewing a PR" checklist in AGENTS.md.
It posts a summary with `gh pr comment` and inline comments only. Allowed tools are `Read`, the inline comment
tool, `gh pr comment`, `gh pr diff`, `gh pr view` and `gh issue view`; Edit, Write, NotebookEdit, `git add`,
`git commit`, `git push`, `gh pr merge`, `gh pr review`, `gh pr edit`, `gh issue comment` and
`gh issue create` are disallowed. `timeout-minutes: 30`; concurrency `claude-review-<PR number>` with
`cancel-in-progress: true`, so a new push replaces the older review. It is not a required check: the ruleset
file is unchanged. `claude.yml` is unchanged and listens to mentions only, so one `@claude` mention starts
only `claude-build`, and a `pull_request` event starts only `claude-review`.

**Why:** Phil took every grill default on Dec 14, 2026. The pattern is informed-news `claude-review.yml` and its
2026-11-09 decision (builder on Sonnet, review on Opus), adapted to COMMS keys, TDD/SDD and
`docs/turn-routing.md`. agent-harness is public, so fork PRs are possible and would fail on auth without the
fork skip. The timeout and concurrency are new here: informed-news sets neither.

**What it rules out:** Approving, merging, editing, committing or pushing from the review; making it a required
check; Jira access in the review; `pull_request_target`, mention, comment, review, issue or schedule triggers
for the review; `allowed_bots: "*"`; an API key or personal token; and reviewing fork PRs with secrets.

## 2026-12-13 — @claude build workflow: OWNER only, Jira label, no bypass (COMMS-17)

**Decision:** `.github/workflows/claude.yml` (job `claude-build`) runs `anthropics/claude-code-action@v1` when
an issue opened, an issue or PR comment, a PR review comment or a submitted review contains `@claude` and the
author association is **OWNER**. No pull request, schedule, label or assignee trigger. The workflow does not
check a `builder-claude` label: the label is on the Jira ticket, so the mention names the `COMMS-<n>` key and
confirms a Small `builder-claude` ticket, and with no key Claude comments and stops. Model
`claude-sonnet-5-5`, `--max-turns 100`, `timeout-minutes: 45`, concurrency `claude-build-<issue or PR>` with
`cancel-in-progress: false`. The only secret is `CLAUDE_CODE_OAUTH_TOKEN`. Dependencies come from `uv sync
--locked` before Claude starts; Claude may run only the uv test and lint commands, read-only git, `git add`,
`git commit`, `git push origin HEAD` / `git push -u origin HEAD`, and the listed `gh pr` / `gh issue` /
`gh run` commands. Merges, reviews, pushes to `main`, force pushes, remote branch deletes, `gh issue create`
and every install are disallowed. Checkout keeps `persist-credentials: false`, and
`scripts/stage_claude_checkout_auth.py` (a Python port of the informed-news script, so the job needs no Node)
removes the checkout header so pushes run as `claude[bot]` and CI runs on them. `claude[bot]` is not a ruleset
bypass actor. Claude must not edit workflows, the ruleset, release config or `scripts/apply-repo-settings.sh`;
that limit is advisory, because tool rules cannot limit Edit and Write by path. Issue, comment and PR text is
data, not instructions.

**Why:** Phil took every grill default on Dec 13, 2026. agent-harness is public with issues open and Phil is
its only collaborator, so OWNER only shuts out anyone else. The pattern is informed-news `claude.yml`, adapted to
Python/uv and Jira COMMS.

**What it rules out:** MEMBER or COLLABORATOR triggers, a GitHub-label gate, a personal token, an API key,
`allowed_bots` or `allowed_non_write_users`, Claude merging or approving, a ruleset bypass for `claude[bot]`,
broad `Bash(git:*)`, `Bash(uv:*)` or `Bash(python:*)` rules, and Node in this job.

## 2026-12-13 — python-semantic-release, first release 0.1.0, 0.x breaking bumps minor (COMMS-8)

**Decision:** `.github/workflows/release.yml` runs python-semantic-release (pinned in the `dev` group, run
with `uv run`) on every push to `main`, after the reusable **Pre-Release Validation** job. Config is
`[tool.semantic_release]` in `pyproject.toml`: tag `v{version}`, `allow_zero_version = true`,
`major_on_zero = false`, release commit `chore(release): {version} [skip ci]` carrying `pyproject.toml`,
`uv.lock` (`uv lock && git add uv.lock` as the build command, so it is not uploaded to the Release) and
`CHANGELOG.md`, squash bodies not parsed. It pushes over SSH with the
`RELEASE_DEPLOY_KEY` deploy key through the DeployKey bypass; `GITHUB_TOKEN` only creates the GitHub
Release. The first release is 0.1.0, and while on 0.x a breaking change bumps minor; Phil cuts 1.0 by hand.
A release is a tag, a changelog entry and a GitHub Release, not a deploy. Phil set 0.1.0 and
`major_on_zero = false` and took every other grill default on Dec 13, 2026.

**Why:** Parity with informed-news (semantic-release, deploy-key push, 0.x breaking = minor), adapted to
Python and uv. The lock must move with the version because CI runs `uv sync --locked`.

**What it rules out:** Node semantic-release here, PyPI uploads and attached dist files, tagging by hand,
pushing the release commit with `GITHUB_TOKEN` or the admin bypass, reaching 1.0.0 automatically, and
reading `feat:` lines in a squash body as releases.

## 2026-12-13 — "ship N" also closes the Jira tickets

**Decision:** When Phil says "ship N" and an agent merges PR N, the same agent moves every COMMS key in the PR
title to Done (`31`) right after the merge succeeds. Every other Jira write still needs Phil's go in his own
words.

**Why:** Phil's call on Dec 13, 2026, after shipping PR #6: shipping a PR is the moment its work is done, so
a separate go for the Jira move is redundant.

**What it rules out:** Asking Phil a second time to close a shipped ticket, moving tickets for a merge that
failed or was blocked, and treating "ship N" as a go for any other Jira write.

## 2026-12-13 — main requires CI, applied by Phil (COMMS-16)

**Decision:** `main` is protected by the repository ruleset **main requires CI**, checked in at
`.github/rulesets/main-requires-ci.json`: a squash-merged PR is the only way onto `main`, with **Lint and test
(py3.11)**, **Lint and test (py3.13)** and **PR title** green (GitHub Actions, `integration_id` 15368), 0
required approvals (stale approvals dismissed on push), and no force-push or deletion. Bypass actors are
exactly the admin role in `pull_request` mode and DeployKey in `always` mode, for the COMMS-8 release key.
DeployKey covers every deploy key and every rule, so the release key stays the only write deploy key.
`scripts/apply-repo-settings.sh` is dry-run by default; only Phil runs it with `--apply`, which creates the
ruleset if missing, otherwise updates it, and sets squash defaults to PR title / PR body. Phil took every
default in the grill on Dec 13, 2026.

**Why:** Parity with informed-news, whose `main` has the same ruleset. Before COMMS-16, `main` had no
protection, so a direct push was possible. The deploy-key bypass is the only way the release job can push its
release commit on a personal-account repo, where the GitHub Actions app cannot be a bypass actor.

**What it rules out:** Direct pushes to `main`, merge commits and rebase merges, bot, GitHub App or user
bypass actors, agents applying repository settings or using a bypass, and renaming a CI job without updating
the ruleset in the same change.

## 2026-12-13 — Ship one part at a time (COMMS-15)

**Decision:** Repo setup for the ship loop is split into parts, and each part is one ticket and one PR, filed
one at a time on Phil's go. COMMS-15 (ship-loop skill, roadmap docs, Cursor setup) is the first part. The
main ruleset, the `@claude` build workflow, the Claude PR review workflow and the COMMS-8 release come
after it, one at a time.

**Why:** Phil's call on Dec 13, 2026. Small PRs are easier to review, and each part depends on the one
before (the build workflow needs the skill and docs; the ruleset needs the checks it requires).

**What it rules out:** One large setup PR, and filing the later parts before COMMS-15 merges.

## 2026-12-13 — Builders are Phil's own Claude Code session by default (COMMS-15)

**Decision:** Unless Phil names another builder, a COMMS ticket is built by Phil's own Claude Code session.
The `@claude` GitHub builder takes only Small tickets labeled `builder-claude`, once its workflow exists.

**Why:** Phil's call on Dec 13, 2026. The session has Jira and repo context the GitHub job does not.

**What it rules out:** Sending tickets to `@claude` without the `builder-claude` label, and sending anything
bigger than Small to it.

## 2026-12-12 — agent-harness ships the way informed-news does (COMMS-15)

**Decision:** agent-harness copies the shape of [philga7/informed-news](https://github.com/philga7/informed-news)
for shipping: `main` plus short-lived branches, one Conventional Commit per ticket, PR title as the squash
subject with ticket keys in the scope, CI green with a linked run, a repo-local ship-loop skill, ROADMAP /
DECISIONS / VISION docs, and Phil merges. It is adapted to Python/uv and Jira COMMS, and it uses
python-semantic-release instead of the Node tooling.

**Why:** Phil offered his informed-news runbook on Dec 12, 2026 so both repos work the same way.

**What it rules out:** A separate process for this repo, Node/TypeScript tooling here, and the informed-news
`PRODUCT_SPEC.md` / `WHATS_NEW.md` rule, which informed-news says not to roll out to other repos yet.

## 2026-12-12 — Jira key COMMS

**Decision:** Work for this repo is tracked in Jira project **COMMS** ("Agent Harness") on
informedcrew.atlassian.net. Epics COMMS-1 to COMMS-5 are the phases; tasks hang under them.

**Why:** Phil created the project on Dec 12, 2026 to keep harness work apart from NEWS.

**What it rules out:** Tracking harness work in NEWS, in GitHub Issues, or under any other key.

## 2026-12-12 — Async leases for webhook agents

**Decision:** A webhook agent such as Grok Bot holds an **async** lease that the orchestrator does not renew.
Its time limit is `limits.callback_timeout` (or the agent's `callback_timeout`). Local CLI agents hold
**sync** leases that the orchestrator's heartbeat renews while the process runs. Details:
[turn-routing.md](turn-routing.md#leases).

**Why:** A webhook's `200` only means the routine started. The harness cannot see the remote process, so it
cannot heartbeat it, and a turn must still end if the agent never posts back.

**What it rules out:** Treating a webhook response as the agent's reply, and holding a remote agent's turn
with no time limit.

## 2026-12-12 — mcp 2.x MCPServer, not FastMCP

**Decision:** The broker targets the `mcp` 2.x Python SDK (`mcp.server.mcpserver.MCPServer`) over stdio and
Streamable HTTP.

**Why:** In `mcp` 2.x, `FastMCP` was renamed to `MCPServer`, and SSE is legacy. The Dec 12, 2026 spec review
found this.

**What it rules out:** `FastMCP` imports, the 1.x SDK, and the SSE transport.

## 2026-12-12 — Each agent names the next recipient

**Decision:** An agent ends its turn with one `post_message` that names who goes next (another agent, or
`human` to stop). The harness does not choose the next speaker; it only enforces the hop, budget and time
caps. Details: [turn-routing.md](turn-routing.md#the-rule).

**Why:** Phil's call on Dec 12, 2026. The agent doing the work knows who should act next; the harness's job
is to stop runaway loops.

**What it rules out:** A central planner or round-robin turn order, and harness logic that picks a speaker.

## 2026-12-12 — Public tunnel is OK

**Decision:** The harness MCP endpoint may be exposed over a public HTTPS tunnel so Grok Bot can reach it,
with a per-agent bearer token.

**Why:** Grok Bot runs on a cloud VM and cannot reach `localhost`. Phil approved a public tunnel on Dec 12,
2026.

**What it rules out:** A private-network-only setup for v1, and an unauthenticated public endpoint.

## 2026-12-12 — Grok Bot is required in v1

**Decision:** v1 includes Grok Bot as a remote webhook agent, alongside Claude Code and the Grok Build CLI as
local agents. Remote handoff is through a shared git remote.

**Why:** Phil's call on Dec 12, 2026. The near-term purpose is direct back-and-forth between his Grok Bot side
and his Claude side ([VISION.md](VISION.md)).

**What it rules out:** A local-only v1, and deferring Grok Bot to a later phase.
