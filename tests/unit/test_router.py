"""Router / Registry 单元测试。"""

from pathlib import Path

import pytest

from app.core.config import load_gateway_config
from app.core.exceptions import ModelNotAllowedError
from app.routing.model_registry import ModelRegistry
from app.routing.router import ModelRouter


def test_resolve_fast_alias() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    router = ModelRouter.from_config(config)
    decision = router.resolve("fast")
    assert decision.alias == "fast"
    assert decision.provider == "fake"
    assert decision.upstream_model == "gpt-4o-mini"
    assert decision.candidates == ["fake", "fake_backup"]
    assert decision.prompt_bundle == "default"


def test_unknown_model_not_allowed() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    router = ModelRouter.from_config(config)
    with pytest.raises(ModelNotAllowedError):
        router.resolve("gpt-4o-mini")


def test_disabled_model_not_allowed() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    router = ModelRouter.from_config(config)
    with pytest.raises(ModelNotAllowedError):
        router.resolve("disabled-demo")


def test_registry_list_enabled() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = ModelRegistry.from_config(config)
    assert "fast" in registry.list_enabled()
    assert "disabled-demo" not in registry.list_enabled()
