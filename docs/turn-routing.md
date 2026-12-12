# Turn routing

The rules every part of the harness follows. `bus.py` and `db.py` implement them; the tests in
`tests/test_db_locking.py` and `tests/test_orchestrator.py` pin them down.

## The rule

**The agent that holds the turn names who goes next.** It ends its turn with exactly one
`post_message`, whose `recipient` is another agent or `human`. The harness never picks the next agent;
it only enforces guardrails (hop budget, lease timeouts, payload size).

## Thread states

| State | Meaning | Leaves by |
| --- | --- | --- |
| `active` | A turn is pending or held | a post routed to `human`, a guardrail, `harness cancel` |
| `paused_human` | Waiting for the person | `harness approve` |
| `completed` | An agent posted `answer` to `human` | `harness send` starts a new thread |
| `failed` | Reserved for unrecoverable errors | — |

Whether an `active` thread is running a local agent or waiting for a remote callback is not a thread
state: it is the lease's `mode` (`sync` or `async`). `harness watch` shows the async case as
`awaiting_callback`.

## What a post does

| Posted by | `recipient` | `intent` | Result |
| --- | --- | --- | --- |
| lease holder | another agent | any but `escalate` | message `pending`; thread stays `active`; that agent is woken next |
| lease holder | `human` | `answer` | thread `completed` |
| lease holder | `human` | anything else | thread `paused_human` |
| lease holder | anyone | `escalate` | recipient forced to `human`; thread `paused_human` |
| an agent without the live lease | — | — | rejected (`TurnError`) |
| `human` (CLI) | an agent | `delegate` | allowed only when no live lease exists; starts or resumes the thread |

An agent cannot hand the turn to itself, and the recipient must be configured in `harness.yaml`.

## Leases

* One row per thread in `leases`; at most one agent holds the turn.
* Claiming is a single `BEGIN IMMEDIATE` transaction: pick the oldest `pending` message in an `active`
  thread with no lease, insert the lease, mark the message `claimed`, increment `hop_count`.
* Each lease has a random `token` and a `turn` number. `get_my_turn` hands the token to the agent;
  passing it back in `post_message` makes a late reply from an earlier, timed-out turn fail instead of
  being applied to a newer turn.
* **Sync** leases (local CLI agents) are renewed by the orchestrator's heartbeat while the process runs.
  TTL: `limits.turn_timeout` or the agent's `timeout`.
* **Async** leases (webhook agents such as Grok Bot) are not renewed. TTL: `limits.callback_timeout` or
  the agent's `callback_timeout`.
* An expired lease pauses the thread (`paused_human`) with a system message, and abandons the claimed
  message. `harness approve` resumes it.

## Identity

The caller's identity never comes from a tool argument.

* stdio: fixed when the server starts (`harness mcp --agent claude-code`).
* HTTP: the bearer token maps to one agent (`harness token create grok-bot`). The middleware strips any
  client-sent `x-harness-agent` header and sets the verified one.

## Sync agents that never post

If a local agent's process exits without calling `post_message`, the orchestrator posts its final output
as an `escalate` to `human`. It cannot know who should go next, so the person decides. If the agent did
post, its output is discarded (no double replies).

## Hops

`hop_count` counts agent wakes. When a claim would exceed `max_hops`, the thread pauses instead.
`harness approve` grants a fresh budget of `limits.max_hops` from the current count.

## Work and commits

When an agent posts, anything uncommitted in its worktree is committed on
`harness/<thread>/<agent>`, the branch is attached to the message, and the commit SHA is added to
`artifacts`. Reviewers read it with `inspect_agent_diff` (`git diff <base_sha>...<branch>`). `base_sha` is
`base_ref` resolved when the thread starts, so it never moves.

## Remote agents

A webhook agent's work arrives by `git push`, not in a local worktree. When it posts, the bus first
fetches `harness/<thread>/<agent>` from the agent's `git_remote` and fast-forwards the local branch. A
diverged branch makes the post fail, and the agent keeps the turn. See [grok-bot.md](grok-bot.md).

Local agents can pull another agent's branch into their own worktree with `merge_agent_branch` (for
example, to run its tests). Conflicts abort the merge.
