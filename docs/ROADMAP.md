# COMMS roadmap (agent pointer)

Single place for **item order**. Jira is the status source of truth; this file is the preferred sequence
when a new thread asks "what's next?". If this file and Jira disagree, **Jira wins**: fix this file in the
same change. Each step starts on Phil's go.

Tracker: **COMMS** on [informedcrew.atlassian.net](https://informedcrew.atlassian.net). Prefer JQL
`project = COMMS`. Ship ritual: [comms-ship-loop](../.cursor/skills/comms-ship-loop/SKILL.md). Binding
choices: [DECISIONS.md](DECISIONS.md). Target: [VISION.md](VISION.md).

## Current next

1. **(next)** [COMMS-15](https://informedcrew.atlassian.net/browse/COMMS-15) — repo setup for the ship loop:
   ship-loop skill, ROADMAP / DECISIONS / VISION, Cursor rules and environment, agent docs. Jira: To Do.
2. Delivery tooling for informed-news parity, each filed in Jira one at a time on Phil's go. Not filed yet,
   so no keys:
   1. Main ruleset (`main` requires CI and the PR title check; no direct pushes).
   2. Release: python-semantic-release on merge to `main`, the release part of
      [COMMS-8](https://informedcrew.atlassian.net/browse/COMMS-8). Needs the `RELEASE_DEPLOY_KEY` secret.
   3. `@claude` build workflow (Small `builder-claude` tickets only).
   4. Claude PR review workflow (comments only).
3. Live runs with the real `claude` and `grok` binaries and a real Grok Bot routine over the tunnel. Phil runs
   these on his machine with his own keys. Not filed yet.
4. Phase 4 extras: [COMMS-5](https://informedcrew.atlassian.net/browse/COMMS-5) (OpenAI-compatible adapter
   and other optional work).

## All COMMS items

Jira status as of 2026-12-13. Every item is still **To Do** in Jira, including the ones whose code is merged.
The "Merged" column says what shipped on `main`; moving those items to Done in Jira is Phil's call (proposed in
the COMMS-15 PR).

### Epics

| Key | Epic | Jira status | Merged |
|-----|------|-------------|--------|
| [COMMS-4](https://informedcrew.atlassian.net/browse/COMMS-4) | Phase 0: Decisions and turn-routing design | To Do | Yes: `docs/turn-routing.md` in PR #1 |
| [COMMS-1](https://informedcrew.atlassian.net/browse/COMMS-1) | Phase 1: Broker core (no agents) | To Do | Yes: PR #1 |
| [COMMS-2](https://informedcrew.atlassian.net/browse/COMMS-2) | Phase 2: Local agents (Claude Code and Grok Build) | To Do | Yes: PR #2 |
| [COMMS-3](https://informedcrew.atlassian.net/browse/COMMS-3) | Phase 3: Grok Bot remote handoff | To Do | Yes: PR #3 (live run not done) |
| [COMMS-5](https://informedcrew.atlassian.net/browse/COMMS-5) | Phase 4: Optional extras | To Do | No |

### Tasks

| Key | Epic | Task | Jira status | Merged |
|-----|------|------|-------------|--------|
| [COMMS-6](https://informedcrew.atlassian.net/browse/COMMS-6) | COMMS-4 | Write the turn-routing state machine | To Do | Yes: PR #1 |
| [COMMS-7](https://informedcrew.atlassian.net/browse/COMMS-7) | COMMS-1 | Scaffold the repo with uv, package layout and pytest | To Do | Yes: PR #1 |
| [COMMS-8](https://informedcrew.atlassian.net/browse/COMMS-8) | COMMS-1 | Add CI, PR title check and python-semantic-release | To Do | Part: CI and PR title in PR #1; release not done |
| [COMMS-9](https://informedcrew.atlassian.net/browse/COMMS-9) | COMMS-1 | Define Pydantic models and safe id validation | To Do | Yes: PR #1 |
| [COMMS-10](https://informedcrew.atlassian.net/browse/COMMS-10) | COMMS-1 | Build the SQLite store with turn leases and atomic claim | To Do | Yes: PR #1 |
| [COMMS-11](https://informedcrew.atlassian.net/browse/COMMS-11) | COMMS-1 | Build the worktree manager | To Do | Yes: PR #1 |
| [COMMS-12](https://informedcrew.atlassian.net/browse/COMMS-12) | COMMS-1 | Serve the MCP tools over stdio and Streamable HTTP | To Do | Yes: PR #1 |
| [COMMS-13](https://informedcrew.atlassian.net/browse/COMMS-13) | COMMS-1 | Add CLI commands init, send, watch and cleanup | To Do | Yes: PR #1 |
| [COMMS-14](https://informedcrew.atlassian.net/browse/COMMS-14) | COMMS-1 | Test lock contention, stale tokens and worktree lifecycle | To Do | Yes: PR #1 |
| [COMMS-15](https://informedcrew.atlassian.net/browse/COMMS-15) | none | Repo setup for the ship loop (informed-news parity) | To Do | In this change |

COMMS-15 has no parent epic in Jira. COMMS-4 (Phase 0) is the closest fit; that is Phil's call.
