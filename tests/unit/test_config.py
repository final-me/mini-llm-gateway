"""配置加载单元测试。"""

from pathlib import Path

from app.core.config import expand_env, load_gateway_config


def test_expand_env_with_default(monkeypatch) -> None:
    monkeypatch.delenv("DEMO_KEY", raising=False)
    assert expand_env("${DEMO_KEY:fallback}") == "fallback"
    monkeypatch.setenv("DEMO_KEY", "secret")
    assert expand_env("${DEMO_KEY:fallback}") == "secret"


def test_load_gateway_config_default_fake() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    assert config.default_provider == "fake"
    assert "fake" in config.providers
    assert config.providers["openai"].type == "openai"
    assert config.providers["anthropic"].type == "anthropic"
    assert config.models["deepseek-v4-pro"].upstream_model == "deepseek-v4-pro"
    assert config.routing["deepseek-v4-pro"] == ["fake"]
    assert config.fallback.enabled is True


def test_default_provider_env_override(monkeypatch) -> None:
    monkeypatch.setenv("GATEWAY_DEFAULT_PROVIDER", "openai")
    config = load_gateway_config(Path("config/gateway.yaml"))
    assert config.default_provider == "openai"
