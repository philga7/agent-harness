"""The adapter interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from ..models import Lease, Message, Thread, WorktreeInfo


@dataclass(frozen=True)
class TurnContext:
    thread: Thread
    lease: Lease
    task: Message
    worktree: WorktreeInfo
    agents: list[str]
    mcp_url: str | None
    """Public MCP URL for remote agents; None for local (stdio) agents."""


class AgentAdapter(ABC):
    """Wake an agent for one turn.

    A **sync** adapter returns when the agent's process has finished; if the agent did
    not end its turn through ``post_message`` the orchestrator posts the returned text
    for it. An **async** adapter returns as soon as the agent has been notified; the
    turn ends when the agent calls ``post_message``, or its lease expires.
    """

    is_async: bool = False

    @abstractmethod
    async def wake(self, ctx: TurnContext) -> str | None:
        """Run or notify the agent. Sync adapters return the agent's final output."""
