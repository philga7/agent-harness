from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from agent_harness.config import HarnessConfig

EXAMPLE = Path(__file__).parents[1] / "src" / "agent_harness" / "harness.yaml.example"


def test_example_config_is_valid():
    cfg = HarnessConfig.model_validate(yaml.safe_load(EXAMPLE.read_text()))
    assert set(cfg.agents) == {"claude-code", "grok-build", "grok-bot"}
    assert cfg.server.host == "127.0.0.1"


@pytest.mark.parametrize("name", ["human", "harness", "Bad_Name"])
def test_reserved_or_unsafe_agent_ids_rejected(name: str):
    with pytest.raises(ValidationError):
        HarnessConfig.model_validate({"agents": {name: {"adapter": "subprocess", "command": ["x"]}}})
