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
      [COMMS-8](https://informedcrew.atlassian.net/browse/COMMS-8), in the `ci(COMMS-8)` PR. Uses the
      `RELEASE_DEPLOY_KEY` secret and the COMMS-16 DeployKey bypass. First release 0.1.0. Jira: To Do; Done
      after the first release succeeds.
   3. **(next)** `@claude` build workflow (Small `builder-claude` tickets only). Not filed yet.
   4. Claude PR review workflow (comments only). Not filed yet.
3. Live runs with the real `claude` and `grok` binaries and a real Grok Bot routine over the tunnel. Phil runs
   these on his machine with his own keys. Not filed yet.
4. Phase 4 extras: [COMMS-5](https://informedcrew.atlassian.net/browse/COMMS-5) (OpenAI-compatible adapter
   and other optional work).

## All COMMS items

Jira status as of 2026-12-13, checked when the COMMS-8 release PR opened (after PR #7 merged). Phil moved
the merged items to Done after PR #4. COMMS-3 stays open for the live run, and COMMS-8 until its first release
succeeds. COMMS-16 was filed that day and moved to Done when PR #6 merged.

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
| [COMMS-8](https://informedcrew.atlassian.net/browse/COMMS-8) | COMMS-1 | Add CI, PR title check and python-semantic-release | To Do | Part: CI and PR title in PR #1; release in the `ci(COMMS-8)` PR |
| [COMMS-9](https://informedcrew.atlassian.net/browse/COMMS-9) | COMMS-1 | Define Pydantic models and safe id validation | Done | Yes: PR #1 |
| [COMMS-10](https://informedcrew.atlassian.net/browse/COMMS-10) | COMMS-1 | Build the SQLite store with turn leases and atomic claim | Done | Yes: PR #1 |
| [COMMS-11](https://informedcrew.atlassian.net/browse/COMMS-11) | COMMS-1 | Build the worktree manager | Done | Yes: PR #1 |
| [COMMS-12](https://informedcrew.atlassian.net/browse/COMMS-12) | COMMS-1 | Serve the MCP tools over stdio and Streamable HTTP | Done | Yes: PR #1 |
| [COMMS-13](https://informedcrew.atlassian.net/browse/COMMS-13) | COMMS-1 | Add CLI commands init, send, watch and cleanup | Done | Yes: PR #1 |
| [COMMS-14](https://informedcrew.atlassian.net/browse/COMMS-14) | COMMS-1 | Test lock contention, stale tokens and worktree lifecycle | Done | Yes: PR #1 |
| [COMMS-15](https://informedcrew.atlassian.net/browse/COMMS-15) | none | Repo setup for the ship loop (informed-news parity) | Done | Yes: PR #4 |
| [COMMS-16](https://informedcrew.atlassian.net/browse/COMMS-16) | none | Main ruleset (informed-news parity) | Done | Yes: PR #6 |

COMMS-15 and COMMS-16 have no parent epic in Jira. COMMS-4 (Phase 0) is the closest fit; that is Phil's call.
