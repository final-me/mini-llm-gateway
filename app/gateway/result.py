"""
Gateway 编排结果。

所属层：Gateway
职责：向上游（API）返回统一结果；附带编排元数据供后续 Audit 使用。
"""

from pydantic import BaseModel, Field

from app.core.types import TokenUsage


class GatewayChatResult(BaseModel):
    id: str
    model: str
    content: str
    finish_reason: str = "stop"
    usage: TokenUsage = Field(default_factory=TokenUsage)
    provider: str
    upstream_model: str | None = None
    retry_count: int = 0
    fallback_count: int = 0
    fallback_from: str | None = None
    fallback_to: str | None = None
    ttft_ms: float | None = None


class GatewayStreamChunk(BaseModel):
    """Gateway 流式分片（对客户端回显 alias model）。"""

    id: str
    model: str
    delta: str = ""
    finish_reason: str | None = None
    provider: str
    upstream_model: str | None = None
    role: str | None = None
