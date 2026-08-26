"""
Gateway 调用上下文。

所属层：Gateway
职责：承载一次请求在编排过程中需要的上下文（后续扩展 auth / request_id 等）。
"""

from pydantic import BaseModel, Field


class GatewayContext(BaseModel):
    request_id: str = Field(default="")
    # Phase 8 再填入调用方指纹；此处先占位，避免后续改方法签名。
    caller_fingerprint: str | None = None
