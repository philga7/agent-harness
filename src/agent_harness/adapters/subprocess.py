"""Run a local CLI agent (Claude Code, Grok Build, a script) for one turn."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import sys
from pathlib import Path

from ..config import STATE_DIR, SubprocessAgent
from ..prompt import render
from .base import AgentAdapter, TurnContext


def mcp_config(repo: Path, agent_id: str) -> dict:
    """An MCP client config that launches this harness's stdio server for one agent."""
    return {
        "mcpServers": {
            "harness": {
                "type": "stdio",
                "command": sys.executable,
                "args": ["-m", "agent_harness", "mcp", "--agent", agent_id, "--repo", str(repo)],
            }
        }
    }


def extract_text(stdout: str) -> str:
    """Pull the final answer out of a CLI's JSON output; fall back to raw text."""
    text = stdout.strip()
    try:
        data = json.loads(text)
    except ValueError:
        # stream-json style output: use the last JSON line that parses.
        for line in reversed(text.splitlines()):
            try:
                data = json.loads(line)
                break
            except ValueError:
                continue
        else:
            return text
    if isinstance(data, dict):
        for key in ("result", "text", "output", "response", "content"):
            if isinstance(data.get(key), str):
                return data[key]
    return text


class SubprocessAdapter(AgentAdapter):
    is_async = False

    def __init__(self, agent_id: str, cfg: SubprocessAgent, repo: Path):
        self.agent_id = agent_id
        self.cfg = cfg
        self.repo = repo.resolve()
        self.state = self.repo / STATE_DIR

    def _files(self, ctx: TurnContext, prompt: str) -> tuple[Path, Path]:
        prompts = self.state / "prompts"
        prompts.mkdir(parents=True, exist_ok=True)
        prompt_file = prompts / f"{ctx.thread.id}-{ctx.lease.turn}-{self.agent_id}.md"
        prompt_file.write_text(prompt)
        mcp_dir = self.state / "mcp"
        mcp_dir.mkdir(parents=True, exist_ok=True)
        cfg_file = mcp_dir / f"{self.agent_id}.json"
        cfg_file.write_text(json.dumps(mcp_config(self.repo, self.agent_id), indent=2))
        return prompt_file, cfg_file

    def argv(self, ctx: TurnContext, prompt: str, prompt_file: Path, cfg_file: Path) -> list[str]:
        values = {
            "{prompt}": prompt,
            "{prompt_file}": str(prompt_file),
            "{mcp_config}": str(cfg_file),
            "{worktree}": ctx.worktree.path,
            "{thread_id}": ctx.thread.id,
        }
        out = []
        for arg in self.cfg.command:
            for k, v in values.items():
                arg = arg.replace(k, v)
            out.append(arg)
        return out

    async def wake(self, ctx: TurnContext) -> str | None:
        prompt = render(ctx)
        prompt_file, cfg_file = self._files(ctx, prompt)
        argv = self.argv(ctx, prompt, prompt_file, cfg_file)
        env = {
            **os.environ,
            **self.cfg.env,
            "HARNESS_AGENT_ID": self.agent_id,
            "HARNESS_THREAD_ID": ctx.thread.id,
            "HARNESS_LEASE_TOKEN": ctx.lease.token,
            "HARNESS_WORKTREE": ctx.worktree.path,
        }
        stdin = prompt.encode() if self.cfg.prompt_via == "stdin" else None
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=ctx.worktree.path,
            env=env,
            stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(stdin), timeout=self.cfg.timeout)
        except TimeoutError:
            await self._kill(proc)
            raise RuntimeError(f"{argv[0]} timed out after {self.cfg.timeout}s and was stopped") from None
        except asyncio.CancelledError:
            await self._kill(proc)
            raise
        stdout = out.decode(errors="replace")
        if proc.returncode != 0:
            tail = err.decode(errors="replace").strip()[-2000:]
            raise RuntimeError(f"{argv[0]} exited {proc.returncode}: {tail or extract_text(stdout)[-2000:]}")
        return extract_text(stdout)

    @staticmethod
    async def _kill(proc: asyncio.subprocess.Process) -> None:
        """SIGTERM the agent's whole process group, then SIGKILL if it lingers."""
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
        with contextlib.suppress(TimeoutError, ProcessLookupError):
            await asyncio.wait_for(proc.wait(), 10)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
