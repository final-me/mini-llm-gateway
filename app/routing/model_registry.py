"""
模型注册表（别名 + 白名单）。

所属层：Domain
职责：维护允许的模型别名及其上游映射；不做 HTTP、不选 Provider 实例。
"""

from __future__ import annotations

from app.core.config import GatewayConfig, ModelConfig
from app.core.exceptions import ModelNotAllowedError


class ModelRegistry:
    """
    Alias → ModelConfig。

    白名单语义：
    - 未注册 alias → 拒绝
    - enabled=false → 拒绝
    - 上游真实模型名若不在 aliases 中 → 拒绝（防止绕过）
    """

    def __init__(self, models: dict[str, ModelConfig]) -> None:
        self._models = dict(models)

    @classmethod
    def from_config(cls, config: GatewayConfig) -> ModelRegistry:
        return cls(config.models)

    def get(self, alias: str) -> ModelConfig:
        model = self._models.get(alias)
        if model is None or not model.enabled:
            raise ModelNotAllowedError(alias)
        return model

    def list_enabled(self) -> list[str]:
        return [name for name, cfg in self._models.items() if cfg.enabled]
