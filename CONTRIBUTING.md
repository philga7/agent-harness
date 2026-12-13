# Contributing

Same process as Phil's other projects: **`main` + short-lived feature branches**, Conventional Commits,
PR CI, squash merges, and semantic-release on merge to `main` (release workflow not built yet; see
[docs/ROADMAP.md](docs/ROADMAP.md)).

The ship ritual for a COMMS ticket is the skill at
[`.cursor/skills/comms-ship-loop/SKILL.md`](.cursor/skills/comms-ship-loop/SKILL.md). Which tickets the
`@claude` builder may take is in [AGENTS.md](AGENTS.md#claude-eligible-work) (`CLAUDE.md` is a symlink to it).

## Tickets

Jira key: **COMMS**. Every `feat`, `fix`, `perf`, `refactor`, `revert` or breaking (`!`) change names its
tickets in the scope.

## PR titles

The PR title is the squash subject on `main`, so it must be a Conventional Commit:

```
feat(COMMS-3): add subprocess adapter for Claude Code
fix(COMMS-7, COMMS-9): reject stale lease tokens
docs: explain turn routing
```

`.github/workflows/pr-title.yml` runs `scripts/check_pr_title.py` on every title edit. The rule:

* Type is one of `feat`, `fix`, `perf`, `refactor`, `revert`, `docs`, `chore`, `ci`, `test`, `style`, `build`.
* A scope, if present, lists only `COMMS-<n>` keys, comma-separated.
* `feat`, `fix`, `perf`, `refactor`, `revert` and any breaking `!` need keys. `docs`, `chore`, `ci`, `test`,
  `style` and `build` may omit them because they cut no release, but include them when there is a ticket
  (there almost always is).
* Keys go in the scope, never the subject. A `revert` subject may quote the reverted title, keys included.

Use the highest bump type in the batch (breaking `!` > `feat` > `fix`/`perf` > no-release types).

## Squash merges

The release tool reads the **commit subject on `main`**. With squash merges, that subject is the PR title at
merge time, not the commit lines inside the PR.

| Do | Don't |
|----|-------|
| Make the PR title the bump you intend (`feat(COMMS-n): ...`, `fix(COMMS-n): ...`, `docs(COMMS-n): ...`) | Rely on `feat:` lines in the squash body |
| Name every ticket key in the title's scope | Leave a key out: a multi-ticket PR squashes to one subject, so a missing key is missing from `main` |
| Keep the squash body short | Put a skip-ci token in the squash body |

Merge with `gh pr merge <n> --squash --subject "<PR title> (#<n>)"` so a one-commit PR still squashes to the
checked title. Only Phil merges, or an agent on his explicit ask with checks green and no ruleset bypass.

## Checks

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest
```
