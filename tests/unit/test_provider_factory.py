"""Provider 工厂测试。"""

from pathlib import Path

import pytest

from app.core.config import load_gateway_config
from app.core.exceptions import ProviderError
from app.providers.factory import (
    collect_required_provider_names,
    create_provider,
    create_providers,
)
from app.providers.fake.adapter import FakeProvider


def test_create_fake_from_config() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    provider = create_provider("fake", gateway_config=config)
    assert isinstance(provider, FakeProvider)


def test_create_providers_only_required() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    assert collect_required_provider_names(config) == {
        "fake",
        "fake_backup",
        "fake_responses",
        "fake_anthropic",
        "fake_flaky",
    }
    providers = create_providers(config)
    assert set(providers) == {
        "fake",
        "fake_backup",
        "fake_responses",
        "fake_anthropic",
        "fake_flaky",
    }
    assert isinstance(providers["fake"], FakeProvider)
    assert isinstance(providers["fake_responses"], FakeProvider)


def test_create_openai_without_key_fails() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    with pytest.raises(ProviderError) as exc:
        create_provider("openai", gateway_config=config)
    assert exc.value.code == "provider_config_error"
