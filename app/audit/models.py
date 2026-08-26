"""
Audit 记录模型。

所属层：Persistence（audit）
默认不包含 Prompt / messages / API Key。
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class AuditRecord(BaseModel):
    request_id: str
    caller_fingerprint: str | None = None
    model: str
    provider: str
    upstream_model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    input_cost: float = 0.0
    output_cost: float = 0.0
    total_cost: float = 0.0
    ttft_ms: float | None = None
    latency_ms: float | None = None
    retry_count: int = 0
    fallback_count: int = 0
    fallback_from: str | None = None
    fallback_to: str | None = None
    status: str = "success"
    error_type: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
