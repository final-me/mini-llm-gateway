"""
UsageTracker。

所属层：Domain（usage）协调 → Persistence
职责：算 Cost + 写 Audit；不直接 sqlite3.connect。
"""

from __future__ import annotations

import logging
from typing import Protocol

from app.audit.models import AuditRecord
from app.core.config import ModelConfig, ModelPriceConfig
from app.core.types import TokenUsage
from app.gateway.result import GatewayChatResult
from app.usage.cost import calculate_cost
from app.usage.models import UsageRecord

logger = logging.getLogger(__name__)


class AuditWriter(Protocol):
    async def save(self, record: AuditRecord) -> None: ...


class UsageTracker:
    """
    Gateway
      ↓
    UsageTracker
      ↓
    AuditRepository
      ↓
    SQLite

    禁止把完整 Prompt / messages / API Key 写入审计。
    """

    def __init__(
        self,
        *,
        repository: AuditWriter,
        models: dict[str, ModelConfig],
    ) -> None:
        self._repository = repository
        self._models = models

    def _price_for(self, alias: str) -> ModelPriceConfig:
        model = self._models.get(alias)
        if model is None:
            return ModelPriceConfig()
        return model.price

    async def track_success(
        self,
        *,
        request_id: str,
        caller_fingerprint: str | None,
        result: GatewayChatResult,
        latency_ms: float | None,
    ) -> UsageRecord:
        cost = calculate_cost(result.usage, self._price_for(result.model))
        usage = UsageRecord(
            request_id=request_id,
            caller_fingerprint=caller_fingerprint,
            model=result.model,
            provider=result.provider,
            upstream_model=result.upstream_model,
            usage=result.usage,
            cost=cost,
            ttft_ms=result.ttft_ms,
            latency_ms=latency_ms,
            retry_count=result.retry_count,
            fallback_count=result.fallback_count,
            fallback_from=result.fallback_from,
            fallback_to=result.fallback_to,
            status="success",
        )
        await self._persist(usage)
        return usage

    async def track_failure(
        self,
        *,
        request_id: str,
        caller_fingerprint: str | None,
        model: str,
        error: BaseException,
        provider: str | None = None,
        upstream_model: str | None = None,
        latency_ms: float | None = None,
        retry_count: int = 0,
        fallback_count: int = 0,
        fallback_from: str | None = None,
        fallback_to: str | None = None,
        usage: TokenUsage | None = None,
        ttft_ms: float | None = None,
    ) -> UsageRecord:
        token_usage = usage or TokenUsage()
        cost = calculate_cost(token_usage, self._price_for(model))
        error_type = getattr(error, "code", None) or type(error).__name__
        record = UsageRecord(
            request_id=request_id,
            caller_fingerprint=caller_fingerprint,
            model=model,
            provider=provider or "unknown",
            upstream_model=upstream_model,
            usage=token_usage,
            cost=cost,
            ttft_ms=ttft_ms,
            latency_ms=latency_ms,
            retry_count=retry_count,
            fallback_count=fallback_count,
            fallback_from=fallback_from,
            fallback_to=fallback_to,
            status="error",
            error_type=str(error_type),
        )
        await self._persist(record)
        return record

    async def track_stream_success(
        self,
        *,
        request_id: str,
        caller_fingerprint: str | None,
        model: str,
        provider: str,
        upstream_model: str | None,
        completion_chars: int,
        latency_ms: float | None,
        ttft_ms: float | None,
        retry_count: int = 0,
        fallback_count: int = 0,
        fallback_from: str | None = None,
        fallback_to: str | None = None,
    ) -> UsageRecord:
        # 流式上游常不给 usage；用字符粗估，保证审计链路完整。
        completion_tokens = max(1, completion_chars // 4) if completion_chars else 0
        usage = TokenUsage(
            prompt_tokens=0,
            completion_tokens=completion_tokens,
            total_tokens=completion_tokens,
        )
        result = GatewayChatResult(
            id=request_id,
            model=model,
            content="",
            usage=usage,
            provider=provider,
            upstream_model=upstream_model,
            retry_count=retry_count,
            fallback_count=fallback_count,
            fallback_from=fallback_from,
            fallback_to=fallback_to,
            ttft_ms=ttft_ms,
        )
        return await self.track_success(
            request_id=request_id,
            caller_fingerprint=caller_fingerprint,
            result=result,
            latency_ms=latency_ms,
        )

    async def _persist(self, usage: UsageRecord) -> None:
        audit = AuditRecord(
            request_id=usage.request_id,
            caller_fingerprint=usage.caller_fingerprint,
            model=usage.model,
            provider=usage.provider,
            upstream_model=usage.upstream_model,
            prompt_tokens=usage.usage.prompt_tokens,
            completion_tokens=usage.usage.completion_tokens,
            total_tokens=usage.usage.total_tokens,
            input_cost=usage.cost.input_cost,
            output_cost=usage.cost.output_cost,
            total_cost=usage.cost.total_cost,
            ttft_ms=usage.ttft_ms,
            latency_ms=usage.latency_ms,
            retry_count=usage.retry_count,
            fallback_count=usage.fallback_count,
            fallback_from=usage.fallback_from,
            fallback_to=usage.fallback_to,
            status=usage.status,
            error_type=usage.error_type,
        )
        try:
            await self._repository.save(audit)
            logger.info(
                "audit saved request_id=%s model=%s status=%s total_cost=%.8f",
                usage.request_id,
                usage.model,
                usage.status,
                usage.cost.total_cost,
            )
        except Exception:
            # 审计失败不影响主链路响应。
            logger.exception("audit save failed request_id=%s", usage.request_id)
