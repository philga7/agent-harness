"""Git worktree lifecycle: one worktree and branch per (thread, agent).

All git calls use argv lists (never a shell), and every id that reaches a ref
or path has already passed the ``SafeId`` check in ``models``.
"""

from __future__ import annotations

import asyncio
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .config import STATE_DIR, SetupStep
from .models import ID_PATTERN, WorktreeInfo


class GitError(Exception):
    def __init__(self, args: list[str], code: int, stderr: str):
        super().__init__(f"git {' '.join(args)} failed ({code}): {stderr.strip()}")
        self.code = code
        self.stderr = stderr


class UnsafeCleanup(Exception):
    """The worktree has uncommitted changes; pass force=True to remove it anyway."""


@dataclass(frozen=True)
class GitResult:
    stdout: str
    stderr: str
    returncode: int = 0


def branch_name(thread_id: str, agent_id: str) -> str:
    for v in (thread_id, agent_id):
        if not ID_PATTERN.fullmatch(v):
            raise ValueError(f"unsafe id {v!r}")
    return f"harness/{thread_id}/{agent_id}"


class WorktreeManager:
    def __init__(self, repo: Path, setup: list[SetupStep] | None = None):
        self.repo = repo.resolve()
        self.root = self.repo / STATE_DIR / "worktrees"
        self.setup = setup or []

    async def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> GitResult:
        proc = await asyncio.create_subprocess_exec(
            "git",
            *args,
            cwd=str(cwd or self.repo),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
        out, err = await proc.communicate()
        res = GitResult(out.decode(errors="replace"), err.decode(errors="replace"), proc.returncode or 0)
        if check and proc.returncode != 0:
            raise GitError(list(args), proc.returncode or -1, res.stderr)
        return res

    async def resolve(self, ref: str) -> str:
        """Resolve a ref to a commit SHA, so a thread's base never moves."""
        if ref.startswith("-"):
            raise ValueError(f"invalid ref {ref!r}")
        out = await self.git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}")
        return out.stdout.strip()

    def path_for(self, thread_id: str, agent_id: str) -> Path:
        branch_name(thread_id, agent_id)  # validates ids
        return self.root / thread_id / agent_id

    def info(self, thread_id: str, agent_id: str, base_sha: str) -> WorktreeInfo:
        return WorktreeInfo(
            thread_id=thread_id,
            agent_id=agent_id,
            path=str(self.path_for(thread_id, agent_id)),
            branch=branch_name(thread_id, agent_id),
            base_sha=base_sha,
        )

    async def _ref_ok(self, branch: str) -> bool:
        proc = await asyncio.create_subprocess_exec(
            "git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", cwd=str(self.repo)
        )
        return (await proc.wait()) == 0

    async def ensure(self, thread_id: str, agent_id: str, base_sha: str) -> WorktreeInfo:
        """Create the worktree if needed. Safe to call again for an existing one."""
        info = self.info(thread_id, agent_id, base_sha)
        path = Path(info.path)
        if (path / ".git").exists():
            return info
        path.parent.mkdir(parents=True, exist_ok=True)
        if await self._ref_ok(info.branch):
            await self.git("worktree", "add", "--", str(path), info.branch)
        else:
            await self.git("worktree", "add", "-b", info.branch, "--", str(path), base_sha)
        await self._bootstrap(path)
        return info

    async def _bootstrap(self, path: Path) -> None:
        for step in self.setup:
            rel = step.copy_ or step.symlink
            assert rel is not None
            src = self.repo / rel
            dst = path / rel
            if not src.exists():
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() or dst.is_symlink():
                continue
            if step.copy_:
                if src.is_dir():
                    shutil.copytree(src, dst, symlinks=True)
                else:
                    shutil.copy2(src, dst)
            else:
                dst.symlink_to(src)
            await self._exclude(rel)

    async def _exclude(self, rel: str) -> None:
        """Keep bootstrapped files out of agent commits.

        Git reads ``info/exclude`` only from the common git dir, so the entry applies
        to every worktree of the repo (and the main checkout).
        """
        common = (await self.git("rev-parse", "--git-common-dir")).stdout.strip()
        exclude = (self.repo / common) / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        lines = exclude.read_text().splitlines() if exclude.exists() else []
        entry = "/" + rel
        if entry not in lines:
            exclude.write_text("\n".join([*lines, entry]) + "\n")

    async def is_dirty(self, thread_id: str, agent_id: str) -> bool:
        path = self.path_for(thread_id, agent_id)
        res = await self.git("status", "--porcelain", cwd=path)
        return bool(res.stdout.strip())

    async def commit_all(self, thread_id: str, agent_id: str, message: str) -> str | None:
        """Commit everything an agent left behind. Returns the new SHA, or None if clean."""
        path = self.path_for(thread_id, agent_id)
        if not await self.is_dirty(thread_id, agent_id):
            return None
        await self.git("add", "-A", cwd=path)
        await self.git(
            "-c",
            "user.name=agent-harness",
            "-c",
            "user.email=agent-harness@localhost",
            "commit",
            "--no-verify",
            "-m",
            message,
            cwd=path,
        )
        return (await self.git("rev-parse", "HEAD", cwd=path)).stdout.strip()

    async def diff(self, thread_id: str, agent_id: str, base_sha: str, stat: bool = False) -> str:
        """``git diff <base>...<branch>``: the agent's committed work since the thread began."""
        branch = branch_name(thread_id, agent_id)
        if not await self._ref_ok(branch):
            raise GitError(["diff"], 1, f"no branch {branch}")
        args = ["diff", "--no-color", "--no-ext-diff"]
        if stat:
            args.append("--stat")
        args += [f"{base_sha}...refs/heads/{branch}", "--"]
        return (await self.git(*args)).stdout

    async def merge(self, thread_id: str, agent_id: str, target: str) -> str:
        """Merge an agent's branch into ``target`` (a local branch). Returns the new SHA.

        Fast-forwards when possible, else makes a merge commit. Runs in a temporary
        worktree when ``target`` is not checked out, so the user's checkout is untouched;
        if it is checked out, that checkout must be clean. Conflicts abort the merge.
        """
        branch = branch_name(thread_id, agent_id)
        if target.startswith("-") or target in ("HEAD", ""):
            raise ValueError(f"--into must name a local branch, not {target!r}")
        if not await self._ref_ok(target):
            raise GitError(["merge"], 1, f"no local branch {target!r}")
        if not await self._ref_ok(branch):
            raise GitError(["merge"], 1, f"no branch {branch}")
        checked_out = await self._checkout_of(target)
        tmp = None
        if checked_out is None:
            tmp = self.root / "_merge" / f"{thread_id}-{agent_id}"
            tmp.parent.mkdir(parents=True, exist_ok=True)
            await self.git("worktree", "add", "--", str(tmp), target)
            where = tmp
        else:
            where = checked_out
            if (await self.git("status", "--porcelain", "--untracked-files=no", cwd=where)).stdout.strip():
                raise UnsafeCleanup(f"{where} has uncommitted changes; commit or stash them first")
        try:
            res = await self.git(
                "-c",
                "user.name=agent-harness",
                "-c",
                "user.email=agent-harness@localhost",
                "merge",
                "--no-edit",
                "-m",
                f"Merge {branch} (harness thread {thread_id})",
                f"refs/heads/{branch}",
                cwd=where,
                check=False,
            )
            if "CONFLICT" in res.stdout or "CONFLICT" in res.stderr:
                await self.git("merge", "--abort", cwd=where, check=False)
                raise GitError(["merge"], 1, f"conflicts merging {branch} into {target}; merge by hand")
            if res.returncode != 0:
                raise GitError(["merge"], res.returncode, res.stderr)
            return (await self.git("rev-parse", "HEAD", cwd=where)).stdout.strip()
        finally:
            if tmp is not None:
                await self.git("worktree", "remove", "--force", "--", str(tmp), check=False)

    async def _checkout_of(self, branch: str) -> Path | None:
        """The worktree (including the main checkout) that has ``branch`` checked out."""
        out = (await self.git("worktree", "list", "--porcelain")).stdout
        path = None
        for line in out.splitlines():
            if line.startswith("worktree "):
                path = Path(line[len("worktree ") :])
            elif line == f"branch refs/heads/{branch}" and path is not None:
                return path
        return None

    async def remote_url(self, remote: str) -> str:
        if remote.startswith("-"):
            raise ValueError(f"invalid remote {remote!r}")
        return (await self.git("remote", "get-url", "--", remote)).stdout.strip()

    async def push_thread_branches(self, thread_id: str, remote: str) -> str:
        """Push every ``harness/<thread>/*`` branch so a remote agent can fetch them.

        Returns the remote's URL. Never force-pushes: a rejected push means the remote
        agent's branch has commits this machine has not fetched, and the turn fails.
        """
        url = await self.remote_url(remote)
        prefix = f"harness/{thread_id}/"
        branch_name(thread_id, "x")  # validates thread id
        out = (await self.git("for-each-ref", "--format=%(refname:short)", f"refs/heads/{prefix}")).stdout
        refs = [f"refs/heads/{b}:refs/heads/{b}" for b in out.split()]
        if refs:
            await self.git("push", "--porcelain", "--", remote, *refs)
        return url

    async def sync_from_remote(self, thread_id: str, agent_id: str, remote: str) -> bool:
        """Fast-forward an agent's local branch and worktree to what it pushed.

        Returns False when the remote has no such branch. Raises GitError when the
        histories diverged (the agent must rebase onto the branch it was given).
        """
        branch = branch_name(thread_id, agent_id)
        tracking = f"refs/harness-remote/{remote}/{branch}"
        res = await self.git(
            "fetch", "--no-tags", "--", remote, f"+refs/heads/{branch}:{tracking}", check=False
        )
        if res.returncode != 0:
            if "couldn't find remote ref" in res.stderr:
                return False
            raise GitError(["fetch"], res.returncode, res.stderr)
        path = self.path_for(thread_id, agent_id)
        if path.exists():
            if (await self.git("status", "--porcelain", cwd=path)).stdout.strip():
                raise UnsafeCleanup(f"{path} has local changes; cannot apply the remote branch")
            r = await self.git("merge", "--ff-only", tracking, cwd=path, check=False)
        else:
            r = await self.git("fetch", ".", f"{tracking}:refs/heads/{branch}", check=False)
        if r.returncode != 0:
            raise GitError(
                ["merge"], 1, f"{branch} on {remote} diverged from the local branch: {r.stderr.strip()}"
            )
        return True

    async def merge_into_worktree(self, thread_id: str, agent_id: str, source_agent: str) -> str:
        """Merge another agent's branch into this agent's worktree (e.g. to run its tests)."""
        path = self.path_for(thread_id, agent_id)
        src = branch_name(thread_id, source_agent)
        if not await self._ref_ok(src):
            raise GitError(["merge"], 1, f"no branch {src}")
        if (await self.git("status", "--porcelain", "--untracked-files=no", cwd=path)).stdout.strip():
            await self.commit_all(thread_id, agent_id, f"harness: save work before merging {src}")
        res = await self.git(
            "-c",
            "user.name=agent-harness",
            "-c",
            "user.email=agent-harness@localhost",
            "merge",
            "--no-edit",
            f"refs/heads/{src}",
            cwd=path,
            check=False,
        )
        if "CONFLICT" in res.stdout or "CONFLICT" in res.stderr:
            await self.git("merge", "--abort", cwd=path, check=False)
            raise GitError(["merge"], 1, f"conflicts merging {src}; merge aborted")
        if res.returncode != 0:
            raise GitError(["merge"], res.returncode, res.stderr)
        return (await self.git("rev-parse", "HEAD", cwd=path)).stdout.strip()

    async def remove(self, thread_id: str, agent_id: str, force: bool = False) -> None:
        """Remove a worktree. Refuses if it has uncommitted changes unless force.

        The branch is always kept, so committed work is never lost here.
        """
        path = self.path_for(thread_id, agent_id)
        if not path.exists():
            return
        if not force and await self.is_dirty(thread_id, agent_id):
            raise UnsafeCleanup(f"{path} has uncommitted changes; use --force to discard them")
        args = ["worktree", "remove"]
        if force:
            args.append("--force")
        await self.git(*args, "--", str(path))

    async def delete_branch(self, thread_id: str, agent_id: str) -> None:
        await self.git("branch", "-D", branch_name(thread_id, agent_id))

    def list_agents(self, thread_id: str) -> list[str]:
        d = self.root / thread_id
        if not d.is_dir():
            return []
        return sorted(p.name for p in d.iterdir() if (p / ".git").exists())
