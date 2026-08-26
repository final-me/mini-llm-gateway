"""
跨层共享基础类型。

所属层：Domain / 共享内核
职责：描述与传输协议无关的消息与用量结构。
OpenAI HTTP Schema 放在 API 层；Provider 协议类型放在 Provider 层。
"""

from typing import Literal

from pydantic import BaseModel


class ChatMessage(BaseModel):
    """内部统一的对话消息（与厂商字段解耦）。"""

    role: Literal["system", "user", "assistant", "tool"]
    content: str


class TokenUsage(BaseModel):
    """Token 用量（计费/审计后续复用）。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
