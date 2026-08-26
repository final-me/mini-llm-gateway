"""Resilience 包：Retry / Fallback / 错误分类。"""

from app.resilience.errors import is_fallback_eligible, is_retryable
from app.resilience.fallback import resolve_candidates
from app.resilience.retry import RetryExecutor

__all__ = [
    "RetryExecutor",
    "is_fallback_eligible",
    "is_retryable",
    "resolve_candidates",
]
