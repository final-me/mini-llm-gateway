"""
错误分类：哪些异常可 Retry / Fallback。

所属层：Domain（resilience）
职责：统一判定，避免 Provider / Gateway 各自硬编码一套规则。
"""

from __future__ import annotations

from app.core.exceptions import ProviderError, StructuredOutputError

# 瞬时故障：允许在同一 Provider 上重试，并在耗尽后 Fallback。
RETRYABLE_CODES = frozenset(
    {
        "provider_connect_timeout",
        "provider_read_timeout",
        "provider_connect_error",
        "provider_http_error",
        "provider_upstream_error",  # 429 / 5xx
        "provider_not_available",
        "structured_output_error",
        "circuit_open",
    }
)

# 明确不可重试：参数/鉴权/配置/业务拒绝等。
NON_RETRYABLE_CODES = frozenset(
    {
        "provider_config_error",
        "provider_client_error",  # 4xx（不含 429）
        "provider_bad_response",
        "model_not_allowed",
        "streaming_not_supported",
        "routing_error",
    }
)


def is_retryable(exc: BaseException) -> bool:
    """
    是否允许 Retry。

    默认：未知 ProviderError 偏保守，不自动重试，避免放大错误请求。
    StructuredOutputError：允许重试（模型偶发非 JSON）。
    """
    if isinstance(exc, StructuredOutputError):
        return True
    if not isinstance(exc, ProviderError):
        return False
    if exc.code in NON_RETRYABLE_CODES:
        return False
    return exc.code in RETRYABLE_CODES


def is_fallback_eligible(exc: BaseException) -> bool:
    """
    是否允许切换到 routing 中的下一个 Provider。

    与 Retry 共用瞬时故障集合：非瞬时错误（如 400）不应换模型碰运气。
    """
    return is_retryable(exc)
