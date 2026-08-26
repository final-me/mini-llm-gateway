"""
核心异常定义。

所属层：Domain / 共享内核
职责：定义跨层可识别的业务/技术异常类型。
不依赖 FastAPI / httpx / SQLite。
"""


class GatewayError(Exception):
    """Gateway 及相关层的基础异常。"""

    def __init__(self, message: str, *, code: str = "gateway_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class StreamingNotSupportedError(GatewayError):
    """
    Phase 1 尚未实现流式。

    不放在 API 层硬编码字符串：
    业务能力边界由 Gateway/Domain 表达，API 只负责映射 HTTP 状态码。
    """

    def __init__(self, message: str = "streaming is not supported yet") -> None:
        super().__init__(message, code="streaming_not_supported")


class ModelNotAllowedError(GatewayError):
    """
    模型不在白名单或已禁用。

    为什么拒绝直接传上游模型名（如 gpt-4o-mini）：
    必须经过 Alias → Registry → Whitelist → Router，
    否则客户端可绕过价格、路由与降级配置。
    """

    def __init__(self, model: str) -> None:
        super().__init__(
            f"model not allowed: {model}",
            code="model_not_allowed",
        )
        self.model = model


class StreamInterruptedError(GatewayError):
    """
    流式已向客户端发出有效文本后上游失败。

    此时禁止 Retry/Fallback/换模型拼接，只能结束 SSE 并记录错误。
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, code="stream_interrupted")


class ProviderError(GatewayError):
    """Provider 调用失败（含配置错误、超时、上游业务错误等）。"""

    def __init__(self, message: str, *, code: str = "provider_error") -> None:
        super().__init__(message, code=code)


class StructuredOutputError(GatewayError):
    """
    结构化输出解析/校验失败。

    可按 Retry 策略对同一调用链重试；
    若 Streaming 已发出有效文本，则不允许换模型拼接重试。
    """

    def __init__(self, message: str) -> None:
        super().__init__(message, code="structured_output_error")


class AuthenticationError(GatewayError):
    """API Key 缺失或无效。"""

    def __init__(self, message: str = "invalid api key") -> None:
        super().__init__(message, code="authentication_error")


class RateLimitExceededError(GatewayError):
    """触发 RPM 或并发上限。"""

    def __init__(self, message: str = "rate limit exceeded") -> None:
        super().__init__(message, code="rate_limit_exceeded")


class CircuitOpenError(ProviderError):
    """
    熔断器打开，拒绝调用该 Provider。

    继承 ProviderError 且 code=circuit_open，便于 Fallback 跳过该候选。
    """

    def __init__(self, provider: str) -> None:
        super().__init__(
            f"circuit open for provider: {provider}",
            code="circuit_open",
        )
        self.provider = provider
