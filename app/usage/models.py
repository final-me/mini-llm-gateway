"""
Usage / Cost 领域模型。

所属层：Domain（usage）
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.core.types import TokenUsage


class CostBreakdown(BaseModel):
    input_cost: float = 0.0
    output_cost: float = 0.0
    total_cost: float = 0.0


class UsageRecord(BaseModel):
    """一次调用的用量与编排元数据（供 Audit 落库）。"""

    request_id: str
    caller_fingerprint: str | None = None
    model: str
    provider: str
    upstream_model: str | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
    cost: CostBreakdown = Field(default_factory=CostBreakdown)
    ttft_ms: float | None = None
    latency_ms: float | None = None
    retry_count: int = 0
    fallback_count: int = 0
    fallback_from: str | None = None
    fallback_to: str | None = None
    status: str = "success"
    error_type: str | None = None
