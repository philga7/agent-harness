# Contributing

Same process as Phil's other projects: **`main` + short-lived feature branches**, Conventional Commits,
PR CI, squash merges, and semantic-release on merge to `main`.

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

`.github/workflows/pr-title.yml` checks this. A title without a key passes only for `docs`, `chore`, `ci`,
`test`, `style` or `build`, which cut no release. Use the highest bump type in the batch
(breaking `!` > `feat` > `fix`/`perf` > no-release types).

## Checks

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest
```
