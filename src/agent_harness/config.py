"""Loader for harness.yaml."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

import yaml
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from .models import HUMAN, SafeId

CONFIG_FILE = "harness.yaml"
STATE_DIR = ".harness"


def _relative_path(value: str) -> str:
    p = PurePosixPath(value)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError(f"path {value!r} must be relative to the repo and must not contain '..'")
    return value


RelPath = Annotated[str, AfterValidator(_relative_path)]


class _Cfg(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SetupStep(_Cfg):
    """Prepare a new worktree. Exactly one of copy / symlink."""

    copy_: RelPath | None = Field(default=None, alias="copy")
    symlink: RelPath | None = None

    @model_validator(mode="after")
    def _one(self) -> SetupStep:
        if (self.copy_ is None) == (self.symlink is None):
            raise ValueError("a setup step needs exactly one of 'copy' or 'symlink'")
        return self


class WorktreeConfig(_Cfg):
    setup: list[SetupStep] = Field(default_factory=list)


class ServerConfig(_Cfg):
    host: str = "127.0.0.1"
    port: int = 8765
    public_url: str | None = None
    """Public HTTPS URL of the MCP endpoint (e.g. a tunnel), sent to remote agents."""


class Limits(_Cfg):
    max_hops: int = Field(default=10, ge=1)
    """Agent wakes per thread before the harness pauses for a human."""
    turn_timeout: float = Field(default=1800, gt=0)
    """Seconds a sync agent may hold a turn without a heartbeat."""
    callback_timeout: float = Field(default=3600, gt=0)
    """Seconds an async (webhook) agent may hold a turn before the thread pauses."""


class SubprocessAgent(_Cfg):
    adapter: Literal["subprocess"]
    command: list[str]
    """argv template. Placeholders: {prompt_file}, {mcp_config}, {worktree}, {thread_id}."""
    prompt_via: Literal["stdin", "file"] = "stdin"
    env: dict[str, str] = Field(default_factory=dict)
    timeout: float | None = None


class WebhookAgent(_Cfg):
    adapter: Literal["webhook"]
    url_env: str
    """Name of the environment variable that holds the webhook URL."""
    key_env: str
    """Name of the environment variable that holds the bearer key."""
    callback_timeout: float | None = None
    git_remote: str = "origin"
    """Remote the agent pushes its branch to; the harness fetches it into the worktree."""


class OpenAICompatAgent(_Cfg):
    adapter: Literal["openai_compat"]
    base_url: str
    model: str
    api_key_env: str | None = None


AgentConfig = Annotated[SubprocessAgent | WebhookAgent | OpenAICompatAgent, Field(discriminator="adapter")]


class HarnessConfig(_Cfg):
    base_ref: str = "HEAD"
    limits: Limits = Field(default_factory=Limits)
    server: ServerConfig = Field(default_factory=ServerConfig)
    worktree: WorktreeConfig = Field(default_factory=WorktreeConfig)
    agents: dict[SafeId, AgentConfig] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _no_reserved(self) -> HarnessConfig:
        for reserved in (HUMAN, "harness"):
            if reserved in self.agents:
                raise ValueError(f"'{reserved}' is reserved and cannot be an agent id")
        return self


def load_config(repo: Path) -> HarnessConfig:
    path = repo / CONFIG_FILE
    if not path.exists():
        return HarnessConfig()
    data = yaml.safe_load(path.read_text()) or {}
    return HarnessConfig.model_validate(data)
