# agent-harness

Let different AI agents work as one team. Claude Code, the Grok Build CLI and Grok Bot (and later any
OpenAI-compatible model) take turns on a task through a shared **MCP message bus**, each in its **own git
worktree**, while an **orchestrator** wakes them, enforces turn order and stops runaway loops.

> Status: Phase 3. Claude Code and the Grok Build CLI run as local subprocess agents; Grok Bot runs as a
> remote webhook agent over a tunnel and a shared git remote. See
> [docs/turn-routing.md](docs/turn-routing.md) for the rules.

## How it works

1. `harness send --to grok-bot -m "..."` starts a **thread** and gives the first **turn** to an agent.
2. The orchestrator claims the turn (a lease in SQLite), creates the agent's worktree on
   `harness/<thread>/<agent>`, and wakes the agent.
3. The agent calls `get_my_turn`, works in its worktree, and ends its turn with one `post_message` that
   **names who goes next** (another agent, or `human`).
4. The harness commits the agent's work, routes the turn, and repeats until an agent answers the human,
   someone escalates, a lease times out, or the hop budget runs out.

Many threads can run at once; each has its own worktrees, hop count and lease.

## Install

```bash
uv tool install git+https://github.com/philga7/agent-harness   # or: uvx --from git+... harness
cd your-repo
harness init          # writes harness.yaml, adds .harness/ to .gitignore
```

Requires Python 3.11+ and git.

## Commands

| Command | Does |
| --- | --- |
| `harness init` | Write `harness.yaml`; ignore `.harness/` |
| `harness send --to <agent> -m "..." [--base-ref main]` | Start a thread |
| `harness watch` | Live table of threads, turn holders, leases, hops |
| `harness history <thread>` | Messages in a thread |
| `harness diff <thread> --agent <agent>` | An agent's committed changes |
| `harness approve <thread> [-m ...] [--to <agent>]` | Resume a paused or timed-out thread |
| `harness cancel <thread>` | Take the turn back and pause |
| `harness cleanup <thread> [--force] [--delete-branches]` | Remove worktrees (branches kept by default) |
| `harness merge <thread> --agent <agent> [--into <branch>]` | Merge an agent's branch locally after review (never pushes) |
| `harness start [--port 8765]` | Serve MCP over HTTP and run the orchestrator |
| `harness mcp --agent <agent>` | Serve MCP over stdio for one local agent |
| `harness token create/revoke <agent>` | Bearer tokens for remote agents |

## MCP tools

| Tool | Purpose |
| --- | --- |
| `get_my_turn(thread_id)` | Your task, `lease_token` and worktree |
| `post_message(thread_id, recipient, intent, payload, lease_token, branch?, artifacts?)` | End your turn and name who is next |
| `get_thread_history(thread_id, limit=20)` | Messages, worktrees, branches, turn holder |
| `inspect_agent_diff(thread_id, target_agent_id, stat_only=False)` | Review another agent's branch |
| `merge_agent_branch(thread_id, source_agent_id)` | Merge another agent's branch into your worktree (local agents) |
| `escalate_to_human(thread_id, reason)` | Stop and ask the person |

`intent` is one of `delegate`, `question`, `review`, `answer`, `escalate`. The sender is never a
parameter: it is the identity of the connection.

## Connecting agents

**Claude Code (local, stdio).** The subprocess adapter passes an MCP config like this with
`--mcp-config`, and runs Claude with `--bare` so hooks or `.mcp.json` files that another agent committed
into the worktree are not executed:

```json
{"mcpServers": {"harness": {"type": "stdio", "command": "harness",
  "args": ["mcp", "--agent", "claude-code", "--repo", "/path/to/repo"]}}}
```

**Grok Build CLI (local).** Register the bus once with
`grok mcp add harness -- harness mcp --agent grok-build --repo /path/to/repo`; runs use
`grok -p ... --output-format json --cwd <worktree>`.

Each turn, a local agent gets a prompt (see `src/agent_harness/prompt.py`) with its task, worktree and
lease token, plus `HARNESS_THREAD_ID`, `HARNESS_LEASE_TOKEN` and `HARNESS_WORKTREE` in its environment.
If its process exits without calling `post_message`, its final output goes to you as an escalation.

**Grok Bot (remote).** Grok Bot runs on its own cloud computer, so it cannot see your worktrees or
`localhost`. The harness wakes it through a routine webhook, swaps code through a shared git remote, and
takes its reply over MCP behind a tunnel. Setup: [docs/grok-bot.md](docs/grok-bot.md).

**Live run.** To try all of this with the real `claude`, `grok` and Grok Bot, follow the runbook in
[docs/live-run.md](docs/live-run.md). Its smoke check, `scripts/live_smoke.py`, confirms that the endpoint
rejects requests without a valid token.

## Example: Grok Bot drafts, Claude Code reviews and tests

```bash
harness start &          # HTTP MCP on 127.0.0.1:8765, tunnelled to server.public_url
harness send --to grok-bot --base-ref main \
  -m "Add a /health endpoint with a test. When done, hand to claude-code for review."
harness watch
```

1. Grok Bot gets the webhook, works on `harness/<t>/grok-bot`, pushes, and posts
   `recipient=claude-code, intent=review`.
2. The harness fetches Grok's branch and wakes Claude Code in its own worktree. Claude calls
   `merge_agent_branch(source=grok-bot)`, runs the tests, and either posts `review` back to `grok-bot`
   with fixes needed, or `answer` to `human`.
3. You read `harness diff <t> --agent claude-code`, then `harness merge <t> --agent claude-code --into main`.

## Security notes

* The HTTP endpoint refuses requests without a valid token, and binds to localhost by default.
* Agent payloads are untrusted input to the next agent. Keep CLI permissions narrow.
* `inspect_agent_diff` and all ids are validated before they reach git; git runs without a shell.
* `harness merge` merges locally (in a temporary worktree when the target is not checked out), aborts on conflicts, and never pushes.

## Development

```bash
uv sync
uv run pytest
uv run ruff check src tests && uv run ruff format --check src tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md).
