"""
Prompt Bundle 注册表。

所属层：Domain（prompt）
职责：按名称解析 YAML 中的 Prompt Bundle；不负责拼装 messages。
"""

from __future__ import annotations

from app.core.config import GatewayConfig, PromptBundleConfig, PromptConfig
from app.core.exceptions import GatewayError


class PromptBundleNotFoundError(GatewayError):
    def __init__(self, name: str) -> None:
        super().__init__(
            f"prompt bundle not found: {name}",
            code="prompt_bundle_not_found",
        )
        self.name = name


class PromptBundleRegistry:
    """
    bundles 名称 → PromptBundleConfig。

    完整 Prompt 默认不写入 SQLite（后续 Audit 只记 bundle 名，不记正文）。
    """

    def __init__(self, prompt: PromptConfig) -> None:
        self._prompt = prompt

    @classmethod
    def from_config(cls, config: GatewayConfig) -> PromptBundleRegistry:
        return cls(config.prompt)

    def get(self, name: str) -> PromptBundleConfig:
        bundle = self._prompt.bundles.get(name)
        if bundle is None:
            raise PromptBundleNotFoundError(name)
        return bundle

    def resolve_for_model(
        self,
        *,
        model_bundle_name: str | None,
    ) -> tuple[str | None, PromptBundleConfig | None]:
        """
        解析某模型应使用的 bundle。

        优先级：model.prompt_bundle > prompt.default_bundle > 无
        返回：(bundle_name, bundle_config)
        """
        name = model_bundle_name or self._prompt.default_bundle
        if not name:
            return None, None
        return name, self.get(name)
