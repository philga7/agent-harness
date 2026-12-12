"""Pydantic v2 schemas shared by the broker, orchestrator and adapters."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")

HUMAN = "human"
"""Reserved recipient/sender id for the person running the harness."""


def _check_id(value: str) -> str:
    if not ID_PATTERN.fullmatch(value):
        raise ValueError(
            f"invalid id {value!r}: use 1-40 chars of a-z, 0-9 and '-', starting with a letter or digit"
        )
    return value


SafeId = Annotated[str, AfterValidator(_check_id)]
"""An id that is safe to use in git ref names and filesystem paths."""


class ThreadStatus(StrEnum):
    ACTIVE = "active"
    PAUSED_HUMAN = "paused_human"
    COMPLETED = "completed"
    FAILED = "failed"


class Intent(StrEnum):
    DELEGATE = "delegate"
    QUESTION = "question"
    REVIEW = "review"
    ANSWER = "answer"
    ESCALATE = "escalate"


class MessageStatus(StrEnum):
    PENDING = "pending"
    CLAIMED = "claimed"
    PROCESSED = "processed"


class LeaseMode(StrEnum):
    SYNC = "sync"
    """A local process (subprocess adapter) holds the turn and heartbeats it."""
    ASYNC = "async"
    """A remote agent (webhook adapter) holds the turn until it calls back."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Thread(_Model):
    id: SafeId
    title: str
    base_ref: str
    base_sha: str
    status: ThreadStatus
    hop_count: int = 0
    max_hops: int = 10
    created_at: float


class Message(_Model):
    id: int
    thread_id: SafeId
    turn: int
    sender: SafeId
    recipient: SafeId
    intent: Intent
    payload: str
    branch: str | None = None
    artifacts: list[str] = Field(default_factory=list)
    status: MessageStatus
    created_at: float


class Lease(_Model):
    """Who holds the turn in a thread. At most one per thread."""

    thread_id: SafeId
    agent_id: SafeId
    message_id: int
    token: str
    turn: int
    mode: LeaseMode
    acquired_at: float
    expires_at: float

    def expired(self, now: float) -> bool:
        return self.expires_at <= now


class WorktreeInfo(_Model):
    thread_id: SafeId
    agent_id: SafeId
    path: str
    branch: str
    base_sha: str
