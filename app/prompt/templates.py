"""
版本化 Prompt 模板注册表。

所属层：Domain（prompt）
职责：解析 name@version / 默认 latest；不负责 HTTP。
"""

from __future__ import annotations

from app.core.config import (
    GatewayConfig,
    PromptConfig,
    PromptTemplateVersionConfig,
)
from app.core.exceptions import GatewayError
from app.core.types import ChatMessage
from app.prompt.render import render_template


class PromptTemplateNotFoundError(GatewayError):
    def __init__(self, ref: str) -> None:
        super().__init__(
            f"prompt template not found: {ref}",
            code="prompt_template_not_found",
        )
        self.ref = ref


class PromptTemplateRegistry:
    """templates 名称 → 版本集合。"""

    def __init__(self, prompt: PromptConfig) -> None:
        self._prompt = prompt

    @classmethod
    def from_config(cls, config: GatewayConfig) -> PromptTemplateRegistry:
        return cls(config.prompt)

    def resolve(
        self,
        ref: str,
    ) -> tuple[str, str, PromptTemplateVersionConfig]:
        """
        解析 prompt_ref。

        支持：
        - name@version
        - name（使用 default_version；若无则取 versions 中排序后最后一个）
        """
        name, version = _split_ref(ref)
        template = self._prompt.templates.get(name)
        if template is None or not template.versions:
            raise PromptTemplateNotFoundError(ref)

        if version is None:
            version = template.default_version
        if version is None:
            version = sorted(template.versions.keys())[-1]

        cfg = template.versions.get(version)
        if cfg is None:
            raise PromptTemplateNotFoundError(f"{name}@{version}")
        return name, version, cfg

    def build_messages(
        self,
        ref: str,
        *,
        variables: dict[str, str] | None = None,
        extra_messages: list[ChatMessage] | None = None,
    ) -> list[ChatMessage]:
        """渲染模板并拼装 messages（system + user + 可选额外 messages）。"""
        name, version, cfg = self.resolve(ref)
        _ = (name, version)
        messages: list[ChatMessage] = []
        system = render_template(cfg.system, variables).strip()
        user = render_template(cfg.user, variables).strip()
        if system:
            messages.append(ChatMessage(role="system", content=system))
        if user:
            messages.append(ChatMessage(role="user", content=user))
        if extra_messages:
            messages.extend(extra_messages)
        return messages


def _split_ref(ref: str) -> tuple[str, str | None]:
    text = (ref or "").strip()
    if not text:
        raise PromptTemplateNotFoundError(ref)
    if "@" not in text:
        return text, None
    name, version = text.rsplit("@", 1)
    name = name.strip()
    version = version.strip()
    if not name or not version:
        raise PromptTemplateNotFoundError(ref)
    return name, version
