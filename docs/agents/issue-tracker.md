# Issue tracker: Jira (COMMS)

Issues and specs for this repo live in the **COMMS** project on Jira Cloud
(`https://informedcrew.atlassian.net`). Use the Atlassian MCP v2 server for all operations; there is no
`gh issue` / GitHub Issues workflow here. Connection defaults:
[`.cursor/rules/jira-comms.mdc`](../../.cursor/rules/jira-comms.mdc). Ship ritual and ticket shape:
[comms-ship-loop](../../.cursor/skills/comms-ship-loop/SKILL.md).

## Conventions

- Pass `cloudId: ebcd227d-1f6d-4a54-a6d7-cfe70e377a50` on every call. Scope JQL with `project = COMMS`.
- **Read an issue**: `getJiraIssue` with the key (e.g. `COMMS-15`). Reads are compact by default, so pass
  `view: "evidence"` or explicit `fields` (add `comment`) for descriptions, labels and comments. Rich text is
  markdown or html, not ADF.
- **List / search issues**: `searchJiraIssuesUsingJql`, e.g. `project = COMMS AND status != Done ORDER BY key`.
- **Change status**: `listJiraIssueTransitions`, then `transitionJiraIssue` with `transitionId` (To Do `"11"`,
  In Progress `"21"`, Done `"31"`). Only on Phil's go in his own words; otherwise propose the move in the PR
  body. "ship N" is also the go to move every COMMS key in PR N's title to Done once the merge succeeds.
- **Create, edit or comment**: only after Phil confirms the proposal in his own words. Discovered tickets
  are proposed in the PR body (type, epic, one line, why) or "None", and never filed by default.

## Finding the ticket for a branch or PR

- Squash-merged PR titles carry the key in the scope: `feat(COMMS-3): ...`, `docs(COMMS-15): ...`.
- Branches carry the key: `<type>/comms-<n>-<slug>`.
- PR bodies use `Closes COMMS-<n>` when the PR completes the ticket.
- While a ticket is in flight, its SDD plan lives at `.cursor/plans/comms-<n>-<slug>.plan.md`; it is deleted
  on the branch before merge.

Treat the issue description (acceptance criteria, test plan) plus comments as the spec. Ordering and epic
context live in [`docs/ROADMAP.md`](../ROADMAP.md).

## When a skill says "publish to the issue tracker"

Propose the COMMS issue (type, epic, summary, description) in the PR body or the thread, and wait for Phil's
go before calling `createJiraIssue`.
