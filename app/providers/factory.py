"""
Provider 工厂。

所属层：Provider / Infrastructure 边界
职责：根据配置创建具体 Adapter；Gateway 只拿 LLMProvider 协议。
"""

from __future__ import annotations

from app.core.config import GatewayConfig, ProviderConfig
from app.core.exceptions import ProviderError
from app.providers.anthropic.adapter import AnthropicMessagesProvider
from app.providers.base import LLMProvider
from app.providers.fake.adapter import FakeProvider
from app.providers.openai.adapter import OpenAIProvider
from app.providers.openai_responses.adapter import OpenAIResponsesProvider


def create_provider_from_config(
    name: str,
    config: ProviderConfig,
) -> LLMProvider:
    """
    按单条 ProviderConfig 创建实例。

    为什么不让 Gateway 直接 new Fake/OpenAI：
    组合根/工厂负责装配，Gateway 对具体类无感知，便于 YAML 驱动切换。
    """
    if config.type == "fake":
        return FakeProvider(name=name, fail_times=config.fail_times)
    if config.type == "openai":
        return OpenAIProvider(name=name, config=config)
    if config.type == "openai_responses":
        return OpenAIResponsesProvider(name=name, config=config)
    if config.type == "anthropic_messages":
        return AnthropicMessagesProvider(name=name, config=config)
    raise ProviderError(
        f"unsupported provider type: {config.type}",
        code="provider_config_error",
    )


def create_provider(
    name: str = "fake",
    *,
    gateway_config: GatewayConfig | None = None,
) -> LLMProvider:
    """兼容旧调用：创建单个 Provider。"""
    if gateway_config is None:
        if name.strip().lower() == "fake":
            return FakeProvider(name="fake")
        raise ProviderError(
            f"provider '{name}' requires gateway config",
            code="provider_config_error",
        )

    providers = gateway_config.providers
    if name not in providers:
        raise ProviderError(
            f"provider '{name}' not found in config",
            code="provider_config_error",
        )
    return create_provider_from_config(name, providers[name])


def collect_required_provider_names(config: GatewayConfig) -> set[str]:
    """
    收集启用模型实际会用到的 provider。

    不预创建未引用的 openai（避免无 API Key 时启动失败）。
    """
    names: set[str] = set()
    for alias, model in config.models.items():
        if not model.enabled:
            continue
        route = config.routing.get(alias) or [model.provider]
        names.update(route)

    if not names:
        names.add(config.default_provider)
    return names


def create_providers(config: GatewayConfig) -> dict[str, LLMProvider]:
    """按 routing/models 引用创建 Provider 字典。"""
    required = collect_required_provider_names(config)
    result: dict[str, LLMProvider] = {}
    for name in required:
        provider_cfg = config.providers.get(name)
        if provider_cfg is None:
            raise ProviderError(
                f"provider '{name}' referenced by routing/models but not configured",
                code="provider_config_error",
            )
        result[name] = create_provider_from_config(name, provider_cfg)
    return result


async def aclose_provider(provider: LLMProvider) -> None:
    """关闭 Provider 持有的资源（如 httpx 客户端）。"""
    close = getattr(provider, "aclose", None)
    if close is not None:
        await close()


async def aclose_providers(providers: dict[str, LLMProvider]) -> None:
    for provider in providers.values():
        await aclose_provider(provider)
