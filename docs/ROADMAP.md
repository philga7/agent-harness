# COMMS roadmap (agent pointer)

Single place for **item order**. Jira is the status source of truth; this file is the preferred sequence
when a new thread asks "what's next?". If this file and Jira disagree, **Jira wins**: fix this file in the
same change. Each step starts on Phil's go.

Tracker: **COMMS** on [informedcrew.atlassian.net](https://informedcrew.atlassian.net). Prefer JQL
`project = COMMS`. Ship ritual: [comms-ship-loop](../.cursor/skills/comms-ship-loop/SKILL.md). Binding
choices: [DECISIONS.md](DECISIONS.md). Target: [VISION.md](VISION.md).

## Current next

1. [COMMS-15](https://informedcrew.atlassian.net/browse/COMMS-15) — repo setup for the ship loop:
   ship-loop skill, ROADMAP / DECISIONS / VISION, Cursor rules and environment, agent docs. Jira: Done (PR #4).
2. Delivery tooling for informed-news parity, each filed in Jira one at a time on Phil's go:
   1. [COMMS-16](https://informedcrew.atlassian.net/browse/COMMS-16) — main ruleset (`main` requires CI and
      the PR title check, a PR before any change, squash only) and a dry-run apply script. Jira: Done (PR #6).
      Phil applies the ruleset with `scripts/apply-repo-settings.sh --apply`.
   2. Release: python-semantic-release on merge to `main`, the release part of
      [COMMS-8](https://informedcrew.atlassian.net/browse/COMMS-8). Jira: Done (PR #8; v0.1.0 released
      2026-12-13). Uses the `RELEASE_DEPLOY_KEY` secret and the COMMS-16 DeployKey bypass.
   3. [COMMS-17](https://informedcrew.atlassian.net/browse/COMMS-17) — `@claude` build workflow (Small
      `builder-claude` tickets only): `.github/workflows/claude.yml`, job `claude-build`. Jira: Done (PR #10).
   4. [COMMS-18](https://informedcrew.atlassian.net/browse/COMMS-18) — Claude PR review workflow (comments
      only, advisory): `.github/workflows/claude-review.yml`, job `claude-review`. Jira: Done (PR #11).
3. **(next)** Live runs with the real `claude` and `grok` binaries and a real Grok Bot routine over the tunnel:
   [COMMS-20](https://informedcrew.atlassian.net/browse/COMMS-20), a Task under
   [COMMS-3](https://informedcrew.atlassian.net/browse/COMMS-3) (Phase 3). Kit built in PR #13:
   runbook [live-run.md](live-run.md), smoke check `scripts/live_smoke.py` and record template
   [live-run-record.md](live-run-record.md). Run pending: Phil runs it on his machine with his own keys and
   records it in `docs/live-runs/<date>.md`; COMMS-3 stays To Do until that run shows both exit conditions.
4. Phase 4 extras: [COMMS-5](https://informedcrew.atlassian.net/browse/COMMS-5) (OpenAI-compatible adapter
   and other optional work).

## All COMMS items

Jira status as of 2026-12-15. Phil moved the merged items to Done after PR #4. COMMS-3 stays open for the
live run. COMMS-16 moved to Done when PR #6 merged, COMMS-8 when the first release succeeded (v0.1.0, PR #8),
COMMS-17 when PR #10 merged, COMMS-18 when PR #11 merged, and COMMS-19 when PR #12 merged. COMMS-20 is the
live-run Task under COMMS-3.

### Epics

| Key | Epic | Jira status | Merged |
|-----|------|-------------|--------|
| [COMMS-4](https://informedcrew.atlassian.net/browse/COMMS-4) | Phase 0: Decisions and turn-routing design | Done | Yes: `docs/turn-routing.md` in PR #1 |
| [COMMS-1](https://informedcrew.atlassian.net/browse/COMMS-1) | Phase 1: Broker core (no agents) | Done | Yes: PR #1 |
| [COMMS-2](https://informedcrew.atlassian.net/browse/COMMS-2) | Phase 2: Local agents (Claude Code and Grok Build) | Done | Yes: PR #2 |
| [COMMS-3](https://informedcrew.atlassian.net/browse/COMMS-3) | Phase 3: Grok Bot remote handoff | To Do | Yes: PR #3 (live run not done) |
| [COMMS-5](https://informedcrew.atlassian.net/browse/COMMS-5) | Phase 4: Optional extras | To Do | No |

### Tasks

| Key | Epic | Task | Jira status | Merged |
|-----|------|------|-------------|--------|
| [COMMS-6](https://informedcrew.atlassian.net/browse/COMMS-6) | COMMS-4 | Write the turn-routing state machine | Done | Yes: PR #1 |
| [COMMS-7](https://informedcrew.atlassian.net/browse/COMMS-7) | COMMS-1 | Scaffold the repo with uv, package layout and pytest | Done | Yes: PR #1 |
| [COMMS-8](https://informedcrew.atlassian.net/browse/COMMS-8) | COMMS-1 | Add CI, PR title check and python-semantic-release | Done | Yes: CI and PR title in PR #1; release in PR #8 (v0.1.0) |
| [COMMS-9](https://informedcrew.atlassian.net/browse/COMMS-9) | COMMS-1 | Define Pydantic models and safe id validation | Done | Yes: PR #1 |
| [COMMS-10](https://informedcrew.atlassian.net/browse/COMMS-10) | COMMS-1 | Build the SQLite store with turn leases and atomic claim | Done | Yes: PR #1 |
| [COMMS-11](https://informedcrew.atlassian.net/browse/COMMS-11) | COMMS-1 | Build the worktree manager | Done | Yes: PR #1 |
| [COMMS-12](https://informedcrew.atlassian.net/browse/COMMS-12) | COMMS-1 | Serve the MCP tools over stdio and Streamable HTTP | Done | Yes: PR #1 |
| [COMMS-13](https://informedcrew.atlassian.net/browse/COMMS-13) | COMMS-1 | Add CLI commands init, send, watch and cleanup | Done | Yes: PR #1 |
| [COMMS-14](https://informedcrew.atlassian.net/browse/COMMS-14) | COMMS-1 | Test lock contention, stale tokens and worktree lifecycle | Done | Yes: PR #1 |
| [COMMS-15](https://informedcrew.atlassian.net/browse/COMMS-15) | none | Repo setup for the ship loop (informed-news parity) | Done | Yes: PR #4 |
| [COMMS-16](https://informedcrew.atlassian.net/browse/COMMS-16) | none | Main ruleset (informed-news parity) | Done | Yes: PR #6 |
| [COMMS-17](https://informedcrew.atlassian.net/browse/COMMS-17) | none | @claude build workflow (informed-news parity) | Done | Yes: PR #10 |
| [COMMS-18](https://informedcrew.atlassian.net/browse/COMMS-18) | none | Claude PR review workflow (informed-news parity) | Done | Yes: PR #11 |
| [COMMS-19](https://informedcrew.atlassian.net/browse/COMMS-19) | none | ROADMAP and ship-loop skill name the claude-review step | Done | Yes: PR #12 |
| [COMMS-20](https://informedcrew.atlassian.net/browse/COMMS-20) | COMMS-3 | Live-run kit: runbook, smoke check and run-record template | To Do | Kit: PR #13; live run pending (Phil) |

COMMS-15 through COMMS-19 have no parent epic in Jira. COMMS-4 (Phase 0) is the closest fit; that is Phil's call.
