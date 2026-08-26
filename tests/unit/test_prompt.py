"""Prompt Bundle / Injector 单元测试。"""

from pathlib import Path

import pytest

from app.core.config import PromptBundleConfig, load_gateway_config
from app.core.types import ChatMessage
from app.prompt.bundle import PromptBundleNotFoundError, PromptBundleRegistry
from app.prompt.injector import inject_prompt_bundle


def test_inject_order() -> None:
    bundle = PromptBundleConfig(system="SYS", business="BIZ")
    out = inject_prompt_bundle(
        [ChatMessage(role="user", content="Hi")],
        bundle,
    )
    assert [m.role for m in out] == ["system", "system", "user"]
    assert out[0].content == "SYS"
    assert out[1].content == "BIZ"
    assert out[2].content == "Hi"


def test_inject_none_bundle_keeps_messages() -> None:
    messages = [ChatMessage(role="user", content="Hi")]
    assert inject_prompt_bundle(messages, None) == messages


def test_registry_resolve_default() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = PromptBundleRegistry.from_config(config)
    name, bundle = registry.resolve_for_model(model_bundle_name="default")
    assert name == "default"
    assert bundle is not None
    assert "Mini LLM Gateway" in bundle.system


def test_registry_missing_bundle() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = PromptBundleRegistry.from_config(config)
    with pytest.raises(PromptBundleNotFoundError):
        registry.get("not-exist")
