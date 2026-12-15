# Live-run record (template)

Copy this file to `docs/live-runs/<YYYY-MM-DD>.md` and fill it in after a run of
[docs/live-run.md](live-run.md). Keep it short. Redact every token: write `hns_<redacted>`, never a value.

## Run

* Date and time (ET):
* Who ran it: Phil
* agent-harness commit on `main`:
* `claude --version`:
* `grok --version`:
* Tunnel: cloudflared / tailscale funnel, and its version:
* Scratch repo (name only):

## Steps

| Step | Expected | Observed | Pass/Fail | Evidence |
| --- | --- | --- | --- | --- |
| Step A: smoke check on localhost | no token 401, wrong token 401, valid token 2xx, exit 0 | | | |
| Step B: local real agents (COMMS-2 exit) | grok-build drafts, claude-code merges, tests and reviews | | | thread id, `harness history` excerpt |
| Step C: README scenario with Grok Bot (COMMS-3 exit 1) | webhook 200, Grok pushes and posts, claude-code reviews, thread ends | | | thread id, `harness history` excerpt |
| Step D: callback timeout | `paused_human` after `callback_timeout`, system message "callback timed out" | | | thread id, timeout used |
| Step E: unauthenticated request through the tunnel (COMMS-3 exit 2) | no token 401 and wrong token 401 through the tunnel | | | smoke-check output |

## Notes

Anything unexpected, and any proposed ticket (type, epic, one line, why).

## COMMS-3 decision

Both exit conditions shown (Step C and Step E): yes / no. Proposed move:

## Secrets checklist

- [ ] No harness token (`hns_...`) in this record, its evidence or the commit.
- [ ] No `GROK_BOT_WEBHOOK_URL` or `GROK_BOT_WEBHOOK_KEY` value anywhere.
- [ ] No `ANTHROPIC_API_KEY` or other model key, OAuth token or deploy key.
- [ ] No `Authorization` header or tunnel URL with credentials in pasted output.
- [ ] `harness history` excerpts checked line by line before pasting.
