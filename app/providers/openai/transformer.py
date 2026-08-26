"""
OpenAI 请求/响应转换器。

所属层：Provider
职责：Internal Request/Response ↔ OpenAI Chat Completions JSON。
不负责：发 HTTP、重试、路由、落库。
"""

from typing import Any

from app.core.exceptions import ProviderError
from app.core.types import ChatMessage, TokenUsage
from app.providers.base import ProviderRequest, ProviderResponse, ProviderStreamChunk


def to_openai_chat_body(request: ProviderRequest) -> dict[str, Any]:
    """内部请求 → OpenAI /chat/completions body。"""
    body: dict[str, Any] = {
        "model": request.model,
        "messages": [{"role": m.role, "content": m.content} for m in request.messages],
        "stream": bool(request.stream),
    }
    if request.temperature is not None:
        body["temperature"] = request.temperature
    if request.max_tokens is not None:
        body["max_tokens"] = request.max_tokens
    if request.response_format is not None:
        body["response_format"] = request.response_format
    return body


def from_openai_chat_response(
    payload: dict[str, Any],
    *,
    provider_name: str,
    fallback_model: str,
) -> ProviderResponse:
    """
    OpenAI JSON → 内部响应。

    允许未知字段（第三方可能升级加字段），只取我们需要的。
    """
    try:
        choices = payload.get("choices") or []
        if not choices:
            raise ProviderError(
                "openai response missing choices",
                code="provider_bad_response",
            )
        message = choices[0].get("message") or {}
        content = message.get("content")
        if content is None:
            raise ProviderError(
                "openai response missing message.content",
                code="provider_bad_response",
            )
        usage_raw = payload.get("usage") or {}
        prompt_tokens = int(usage_raw.get("prompt_tokens") or 0)
        completion_tokens = int(usage_raw.get("completion_tokens") or 0)
        total_tokens = int(usage_raw.get("total_tokens") or (prompt_tokens + completion_tokens))
        return ProviderResponse(
            id=str(payload.get("id") or "chatcmpl-unknown"),
            model=str(payload.get("model") or fallback_model),
            content=str(content),
            finish_reason=str(choices[0].get("finish_reason") or "stop"),
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=total_tokens,
            ),
            provider=provider_name,
        )
    except ProviderError:
        raise
    except (TypeError, ValueError, KeyError) as exc:
        raise ProviderError(
            f"failed to parse openai response: {exc}",
            code="provider_bad_response",
        ) from exc


def from_openai_stream_payload(
    payload: dict[str, Any],
    *,
    provider_name: str,
    fallback_model: str,
) -> ProviderStreamChunk | None:
    """
    解析单条 stream JSON。

    返回 None 表示心跳/空包可跳过；[DONE] 由上层处理。
    """
    choices = payload.get("choices") or []
    if not choices:
        return None
    choice = choices[0] or {}
    delta = choice.get("delta") or {}
    content = delta.get("content")
    finish_reason = choice.get("finish_reason")
    text = "" if content is None else str(content)
    if not text and not finish_reason:
        # 例如仅 role 的首包，仍需要往下传以便上层发 role
        if delta.get("role"):
            return ProviderStreamChunk(
                id=str(payload.get("id") or "chatcmpl-unknown"),
                model=str(payload.get("model") or fallback_model),
                delta="",
                finish_reason=None,
                provider=provider_name,
            )
        return None
    return ProviderStreamChunk(
        id=str(payload.get("id") or "chatcmpl-unknown"),
        model=str(payload.get("model") or fallback_model),
        delta=text,
        finish_reason=str(finish_reason) if finish_reason else None,
        provider=provider_name,
    )


def messages_from_dicts(raw: list[dict[str, Any]]) -> list[ChatMessage]:
    """测试辅助：dict 列表 → ChatMessage。"""
    return [ChatMessage(role=m["role"], content=m["content"]) for m in raw]
