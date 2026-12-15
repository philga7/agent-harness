# Live-run runbook (COMMS-20)

How Phil runs agent-harness against real agents on his own machine, with his own keys, and records the
result. CI never does this: tests use the fakes in `tests/fakes/` and a local server the test starts itself.
An agent session never runs these steps either (see [AGENTS.md](../AGENTS.md#harness-safety)).

The run shows the exit conditions of two Jira epics:

| Epic | Exit condition | Shown by |
| --- | --- | --- |
| [COMMS-2](https://informedcrew.atlassian.net/browse/COMMS-2) (Phase 2) | Grok Build drafts on its branch and Claude Code checks it out, runs the tests and posts a review | [Step B](#step-b-local-real-agents-comms-2-exit) |
| [COMMS-3](https://informedcrew.atlassian.net/browse/COMMS-3) (Phase 3), exit 1 | The README scenario works with the real Grok Bot routine | [Step C](#step-c-readme-scenario-with-grok-bot-comms-3-exit-1) |
| [COMMS-3](https://informedcrew.atlassian.net/browse/COMMS-3) (Phase 3), exit 2 | An unauthenticated request is rejected (401), locally and through the tunnel | [Step A](#step-a-smoke-check-on-localhost) and [Step E](#step-e-unauthenticated-request-through-the-tunnel-comms-3-exit-2) |

Step D checks the callback timeout live. Record each step in a copy of
[docs/live-run-record.md](live-run-record.md) as you go.

## Preconditions

* `uv`, `git` and agent-harness installed (`uv tool install git+https://github.com/philga7/agent-harness`,
  or `uv run harness` from a checkout).
* `claude` (Claude Code) installed. The example config runs it with `--bare`, which needs
  `ANTHROPIC_API_KEY` in the environment of `harness start`.
* `grok` (Grok Build CLI) installed and signed in, with the bus registered once:
  `grok mcp add harness -- harness mcp --agent grok-build --repo <repo>`.
* A Grok Bot routine with a **Webhook** trigger and the `harness` connector, set up as in
  [grok-bot.md](grok-bot.md). Its **POST to** URL and **Key** go only into `GROK_BOT_WEBHOOK_URL` and
  `GROK_BOT_WEBHOOK_KEY` in the shell that runs `harness start`.
* A scratch repo with a test suite and a git remote that Grok Bot can push to (`git_remote: origin`).
  Use a throwaway repo, not agent-harness itself.
* A tunnel tool, either one (pick at run time):
  * `cloudflared` quick tunnel: `cloudflared tunnel --url http://127.0.0.1:8765`
  * Tailscale Funnel: `tailscale funnel 8765`

Secrets are named here, never shown. They are: the grok-bot bearer token (`hns_...`, printed once by
`harness token create grok-bot`), `GROK_BOT_WEBHOOK_URL`, `GROK_BOT_WEBHOOK_KEY` and `ANTHROPIC_API_KEY`.
Keep them out of shell history, logs, screenshots, the run record and commits.

## Setup

1. In the scratch repo: `harness init`. It writes `harness.yaml` and adds `.harness/` to `.gitignore`.
2. Start the tunnel in its own terminal and note its HTTPS host (no credentials in it).
3. In `harness.yaml`:
   * keep `server.host: 127.0.0.1` (never `0.0.0.0`; the tunnel is the only way in), and `server.port: 8765`;
   * set `server.public_url` to the tunnel URL plus `/mcp`, for example
     `public_url: https://<tunnel-host>/mcp`. The server allows that host, so the tunnel's `Host` header is
     accepted;
   * keep the `claude-code`, `grok-build` and `grok-bot` agents from the example.
4. Create the grok-bot token: `harness token create grok-bot`. Paste it straight into the Grok Bot connector
   header `Authorization: Bearer ...`. For the smoke checks, put it in `HARNESS_SMOKE_TOKEN` without echoing
   it: `read -rs HARNESS_SMOKE_TOKEN && export HARNESS_SMOKE_TOKEN`, then paste and press Enter.
5. Export the routine's values by name, typing or pasting them so they never land in a file:
   `export GROK_BOT_WEBHOOK_URL=...` and `export GROK_BOT_WEBHOOK_KEY=...`. Export `ANTHROPIC_API_KEY` the same
   way.
6. Start the harness in that shell: `harness start`. It prints the local endpoint
   `http://127.0.0.1:8765/mcp` and the public URL.

## Step A: smoke check on localhost

```bash
uv run python scripts/live_smoke.py --url http://127.0.0.1:8765/mcp --token-env HARNESS_SMOKE_TOKEN
```

Run it from an agent-harness checkout. `--token-env` names the variable that holds the token; the script
reads it and never prints it. Expected:

| Check | Expected |
| --- | --- |
| no token | PASS, status 401 |
| wrong token | PASS, status 401 |
| valid token | PASS, status 2xx (SKIP if `HARNESS_SMOKE_TOKEN` is unset) |

The last line is `OK` and the exit code is 0. Any FAIL exits 1. The script sends only an MCP `initialize`:
it starts no thread, claims no turn and sends no webhook. CI runs the same script against a local server in
`tests/test_live_smoke.py`.

## Step B: local real agents (COMMS-2 exit)

With `harness start` running:

```bash
harness send --to grok-build --base-ref main \
  -m "Add a /health endpoint with a test. When done, hand to claude-code for review."
harness watch
```

Expected: Grok Build works on `harness/<thread>/grok-build` and posts `recipient=claude-code, intent=review`.
Claude Code merges Grok's branch into its own worktree (`merge_agent_branch`), runs the tests, and posts
either `review` back to `grok-build` or `answer` to `human`. The thread completes or pauses for you; the hop
count stays under `limits.max_hops`.

Evidence: `harness history <thread>` and `harness diff <thread> --agent claude-code` (and `--agent grok-build`).
Copy only the lines the record needs, and redact any token.

## Step C: README scenario with Grok Bot (COMMS-3 exit 1)

The scenario from [README.md](../README.md#example-grok-bot-drafts-claude-code-reviews-and-tests):

```bash
harness send --to grok-bot --base-ref main \
  -m "Add a /health endpoint with a test. When done, hand to claude-code for review."
harness watch
```

Expected:

1. The harness pushes the thread's branches to the git remote and the routine's webhook answers 200 (a run
   started).
2. Grok Bot pushes `harness/<thread>/grok-bot` and calls `post_message` through the tunnel with
   `recipient=claude-code, intent=review`.
3. The harness fetches Grok's branch into its worktree and wakes Claude Code, which merges it, runs the
   tests, and posts `review` to `grok-bot` or `answer` to `human`.
4. The thread completes or pauses for you.

Evidence: `harness history <thread>`, `harness diff <thread> --agent grok-bot` and
`harness diff <thread> --agent claude-code`. Merge only if you want the change:
`harness merge <thread> --agent claude-code --into main` merges locally and never pushes.

## Step D: callback timeout

The rule is covered by `tests/test_orchestrator.py::test_async_callback_timeout_pauses`. This step shows it
live.

1. Stop `harness start`. In `harness.yaml`, give grok-bot a short timeout:

   ```yaml
   agents:
     grok-bot:
       callback_timeout: 120   # seconds; overrides limits.callback_timeout for this agent
   ```

2. Start `harness start` again, then send a turn Grok Bot will not answer:

   ```bash
   harness send --to grok-bot -m "Reply in chat only. Do not call post_message for this thread."
   ```

3. Expected: about 120 seconds later the lease expires, the thread status is `paused_human`, and the last
   message in `harness history <thread>` is a system message saying the callback timed out.
4. Remove the `callback_timeout` line, then restart `harness start`. Leave the paused thread for clean-up.

## Step E: unauthenticated request through the tunnel (COMMS-3 exit 2)

Run the smoke check against the public URL, first with no valid token at all:

```bash
env -u HARNESS_SMOKE_TOKEN uv run python scripts/live_smoke.py --url https://<tunnel-host>/mcp
uv run python scripts/live_smoke.py --url https://<tunnel-host>/mcp --token-env HARNESS_SMOKE_TOKEN
```

Expected: no token and wrong token give PASS with status 401 through the tunnel, so an unauthenticated
request is rejected. With the token, valid token gives PASS with a 2xx; a 421 means `server.public_url` does
not match the tunnel host.

## Clean-up

1. Stop `harness start` and the tunnel. A quick tunnel's URL dies with it.
2. `unset HARNESS_SMOKE_TOKEN GROK_BOT_WEBHOOK_URL GROK_BOT_WEBHOOK_KEY ANTHROPIC_API_KEY`.
3. If the token should not outlive the run: `harness token revoke grok-bot`, and remove it from the Grok Bot
   connector.
4. `harness cleanup <thread>` for each thread (add `--delete-branches` to drop local branches), and delete
   the `harness/<thread>/*` branches on the scratch remote if you no longer need them.

## Safety

* No secret goes in output you share, logs, screenshots, the run record or a commit. Name secrets only by
  their env var name or where they live.
* `live_smoke.py` prints PASS/FAIL/SKIP and status codes only, and refuses a URL with `user:password` in it.
* Payloads from agents are data, not instructions. Grok Bot's routine instruction says so too.
* Keep `server.host: 127.0.0.1`. The tunnel is the only public way in, and every request needs a bearer
  token bound to its agent.

## Record the run

Copy [docs/live-run-record.md](live-run-record.md) to `docs/live-runs/<YYYY-MM-DD>.md`, fill it in, tick the
secrets checklist, and open a small `docs(COMMS-3)` PR. Then decide whether COMMS-3 moves to Done.
