"""
Provider 抽象与内部请求/响应模型。

所属层：Provider
职责：定义统一 Provider 协议，屏蔽上游差异。
不负责：Router / Retry / Fallback / Prompt / Cost / Audit / FastAPI。
"""

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.core.types import ChatMessage, TokenUsage


class ProviderRequest(BaseModel):
    """发往 Provider 的内部请求。"""

    model: str
    messages: list[ChatMessage]
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None
    # OpenAI 兼容 response_format（透传上游；本地也会做 Structured 校验）
    response_format: dict | None = None


class ProviderResponse(BaseModel):
    """Provider 返回的内部响应（非流式）。"""

    id: str
    model: str
    content: str
    finish_reason: str = "stop"
    usage: TokenUsage = Field(default_factory=TokenUsage)
    provider: str = "unknown"


class ProviderStreamChunk(BaseModel):
    """Provider 流式分片（Phase 5 使用；协议先占位）。"""

    id: str
    model: str
    delta: str
    finish_reason: str | None = None
    provider: str = "unknown"


@runtime_checkable
class LLMProvider(Protocol):
    """
    统一 Provider 协议。

    Gateway 只依赖本 Protocol，不依赖具体 Adapter。
    这样 Fake / OpenAI 可替换，且 Retry/Fallback 能统一包住整条调用链。
    """

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        """非流式对话。"""
        ...

    def stream(self, request: ProviderRequest) -> AsyncIterator[ProviderStreamChunk]:
        """流式对话（返回异步迭代器）。"""
        ...
