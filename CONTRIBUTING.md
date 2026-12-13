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

## main requires CI (ruleset)

The repository ruleset **main requires CI** targets the default branch. The checked-in copy is
[`.github/rulesets/main-requires-ci.json`](.github/rulesets/main-requires-ci.json). GitHub enforces it only
after Phil applies it (below); until then the file changes nothing. Once applied, it requires:

* The CI jobs **Lint and test (py3.11)** and **Lint and test (py3.13)** and the **PR title** check, all
  reported by GitHub Actions (`integration_id` 15368). A pull request cannot merge while any of them is
  missing, pending or red.
* A pull request before any update to `main`. Direct pushes are rejected, admins included. Land everything,
  plan-file cleanups and doc fixes too, through a PR.
* No approving review (`required_approving_review_count` 0, `require_last_push_approval` false). A later push
  still dismisses earlier approvals.
* Squash as the only merge method. The squash commit title is the PR title and the body is the PR body.
* No force-push and no deletion of `main`.

Bypass actors, and nothing else (no bot, GitHub App, team or user):

* The repository **admin role** (`RepositoryRole` 5), in `pull_request` mode: only when merging a pull
  request. Agents never use it, and merges do not use it either.
* **DeployKey**, in `always` mode. This is for the COMMS-8 release job: python-semantic-release pushes its
  release commit and tag over SSH with a write deploy key (private half in the `RELEASE_DEPLOY_KEY` secret).
  Without this bypass the pull-request rule would reject that push. GitHub does not allow the GitHub Actions
  app as a bypass actor on a personal-account repo, so `GITHUB_TOKEN` cannot push the release commit.
  GitHub cannot narrow this bypass to one key: **every** deploy key on the repo bypasses **every** rule,
  force-push and deletion included. Keep the release key as the only write deploy key, and add no others.

The required check names must match the workflow job names exactly. **Renaming a job in `ci.yml` or
`pr-title.yml` (or changing the Python matrix) means updating the ruleset file in the same change**, and Phil
re-applying it after merge; otherwise every PR waits forever on a check that never reports.
`tests/test_main_ruleset.py` fails when they drift.

Phil applies or re-checks the ruleset and the squash defaults with his own admin `gh` login.
[`scripts/apply-repo-settings.sh`](scripts/apply-repo-settings.sh) finds the ruleset by name, prints the diff
between GitHub and the checked-in file, and changes nothing unless he passes `--apply`. With `--apply` it
creates the ruleset if it is missing (POST), otherwise updates it (PUT), and sets the squash defaults.
Agents never run `--apply`.

```bash
scripts/apply-repo-settings.sh          # dry run: diff only
scripts/apply-repo-settings.sh --apply  # Phil only
```

## Checks

```bash
uv run ruff check src tests
uv run ruff format --check src tests
uv run pytest
```
