"""Router / Registry 单元测试。"""

from pathlib import Path

import pytest

from app.core.config import ModelConfig, load_gateway_config
from app.core.exceptions import ModelNotAllowedError
from app.routing.model_registry import ModelRegistry
from app.routing.router import ModelRouter


def test_resolve_deepseek_openai_alias() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    router = ModelRouter.from_config(config)
    decision = router.resolve("deepseek-v4-pro")
    assert decision.alias == "deepseek-v4-pro"
    assert decision.provider == "fake"
    assert decision.upstream_model == "deepseek-v4-pro"


def test_resolve_deepseek_anthropic_alias() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    router = ModelRouter.from_config(config)
    decision = router.resolve("deepseek-v4-flash")
    assert decision.alias == "deepseek-v4-flash"
    assert decision.provider == "fake"
    assert decision.upstream_model == "deepseek-v4-flash"


def test_unknown_model_not_allowed() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    router = ModelRouter.from_config(config)
    with pytest.raises(ModelNotAllowedError):
        router.resolve("gpt-4o-mini")


def test_disabled_model_not_allowed() -> None:
    registry = ModelRegistry(
        {
            "disabled": ModelConfig(
                provider="fake",
                upstream_model="deepseek-v4-pro",
                enabled=False,
            )
        }
    )
    with pytest.raises(ModelNotAllowedError):
        registry.get("disabled")


def test_registry_list_enabled() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = ModelRegistry.from_config(config)
    enabled = registry.list_enabled()
    assert "deepseek-v4-pro" in enabled
    assert "deepseek-v4-flash" in enabled
