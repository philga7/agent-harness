"""Adapters wake an agent for one turn."""

from __future__ import annotations

from pathlib import Path

from ..config import HarnessConfig, SubprocessAgent, WebhookAgent
from ..worktree import WorktreeManager
from .base import AgentAdapter, TurnContext


def build_adapters(
    config: HarnessConfig, repo: Path, worktrees: WorktreeManager | None = None
) -> dict[str, AgentAdapter]:
    """Adapters for every configured agent this version can wake."""
    from .subprocess import SubprocessAdapter
    from .webhook import WebhookAdapter

    worktrees = worktrees or WorktreeManager(repo, config.worktree.setup)
    adapters: dict[str, AgentAdapter] = {}
    for agent_id, cfg in config.agents.items():
        if isinstance(cfg, SubprocessAgent):
            adapters[agent_id] = SubprocessAdapter(agent_id, cfg, repo)
        elif isinstance(cfg, WebhookAgent):
            adapters[agent_id] = WebhookAdapter(agent_id, cfg, worktrees)
    return adapters


__all__ = ["AgentAdapter", "TurnContext", "build_adapters"]
