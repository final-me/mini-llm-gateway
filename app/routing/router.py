"""
模型路由器。

所属层：Domain
职责：Request model → Alias/Whitelist → 解析 provider + upstream_model。
不创建 Provider 实例、不发 HTTP。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.core.config import GatewayConfig
from app.core.exceptions import ProviderError
from app.routing.model_registry import ModelRegistry
from app.routing.strategy import FirstProviderStrategy


class RouteDecision(BaseModel):
    """一次路由决议，供 Gateway 执行。"""

    alias: str
    provider: str
    upstream_model: str
    # Phase 4 Fallback 使用完整候选列表
    candidates: list[str] = Field(default_factory=list)
    prompt_bundle: str | None = None


class ModelRouter:
    """
    路由入口。

    调用链：
    Request Model → Registry(白名单) → routing 候选 → Strategy 选择 provider
    """

    def __init__(
        self,
        registry: ModelRegistry,
        routing: dict[str, list[str]],
        *,
        strategy: FirstProviderStrategy | None = None,
    ) -> None:
        self._registry = registry
        self._routing = routing
        self._strategy = strategy or FirstProviderStrategy()

    @classmethod
    def from_config(cls, config: GatewayConfig) -> ModelRouter:
        return cls(
            registry=ModelRegistry.from_config(config),
            routing=config.routing,
        )

    def resolve(self, request_model: str) -> RouteDecision:
        # 白名单校验：未注册 / 禁用一律 ModelNotAllowedError
        model_cfg = self._registry.get(request_model)

        candidates = list(self._routing.get(request_model) or [])
        if not candidates:
            # routing 未配置时回退到 models.*.provider，避免重复写配置
            candidates = [model_cfg.provider]

        try:
            provider = self._strategy.choose(candidates)
        except ValueError as exc:
            raise ProviderError(
                f"no routing candidates for model '{request_model}'",
                code="routing_error",
            ) from exc

        return RouteDecision(
            alias=request_model,
            provider=provider,
            upstream_model=model_cfg.upstream_model,
            candidates=candidates,
            prompt_bundle=model_cfg.prompt_bundle,
        )
