"""
Prompt 注入器。

所属层：Domain（prompt）
职责：System + Business + 用户 messages 组装。
不修改调用方传入的原列表（返回新列表）。
"""

from __future__ import annotations

from app.core.config import PromptBundleConfig
from app.core.types import ChatMessage


def inject_prompt_bundle(
    messages: list[ChatMessage],
    bundle: PromptBundleConfig | None,
) -> list[ChatMessage]:
    """
    注入顺序：

    System Prompt
      ↓
    Business Prompt
      ↓
    原始 messages（含客户端 system/user/assistant）

    为什么前置而不是覆盖客户端 system：
    Gateway 策略提示应始终生效；客户端 system 作为后续上下文保留。
    """
    if bundle is None:
        return list(messages)

    prefix: list[ChatMessage] = []
    system = (bundle.system or "").strip()
    business = (bundle.business or "").strip()
    if system:
        prefix.append(ChatMessage(role="system", content=system))
    if business:
        prefix.append(ChatMessage(role="system", content=business))
    return prefix + list(messages)
