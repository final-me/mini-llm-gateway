"""Prompt 模板版本与变量替换测试。"""

from pathlib import Path

import pytest

from app.core.config import load_gateway_config
from app.prompt.render import PromptRenderError, render_template
from app.prompt.templates import PromptTemplateNotFoundError, PromptTemplateRegistry


def test_render_template_ok() -> None:
    assert render_template("Hello {{name}}", {"name": "wx"}) == "Hello wx"


def test_render_template_missing_var() -> None:
    with pytest.raises(PromptRenderError):
        render_template("Hello {{name}}", {})


def test_template_registry_version_ref() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = PromptTemplateRegistry.from_config(config)
    name, version, cfg = registry.resolve("summarize@v1")
    assert name == "summarize"
    assert version == "v1"
    assert "Summarize briefly" in cfg.system

    name2, version2, _ = registry.resolve("summarize")
    assert name2 == "summarize"
    assert version2 == "v2"


def test_template_build_messages() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = PromptTemplateRegistry.from_config(config)
    messages = registry.build_messages(
        "summarize@v2",
        variables={"lang": "zh", "text": "hello"},
    )
    assert messages[0].role == "system"
    assert "zh" in messages[0].content
    assert messages[1].role == "user"
    assert "hello" in messages[1].content


def test_template_not_found() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    registry = PromptTemplateRegistry.from_config(config)
    with pytest.raises(PromptTemplateNotFoundError):
        registry.resolve("missing@v1")
