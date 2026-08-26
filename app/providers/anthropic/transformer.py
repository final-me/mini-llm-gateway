"""
Anthropic Messages API 请求/响应转换器。

所属层：Provider
职责：Internal Request/Response ↔ Anthropic Messages JSON。
"""

from __future__ import annotations

from typing import Any

from app.core.exceptions import ProviderError
from app.core.types import TokenUsage
from app.providers.base import ProviderRequest, ProviderResponse, ProviderStreamChunk


def to_anthropic_body(request: ProviderRequest) -> dict[str, Any]:
    """内部请求 → POST /v1/messages body。"""
    system_parts: list[str] = []
    messages: list[dict[str, Any]] = []

    for message in request.messages:
        if message.role == "system":
            system_parts.append(message.content)
            continue
        role = message.role if message.role in ("user", "assistant") else "user"
        messages.append({"role": role, "content": message.content})

    if not messages:
        messages = [{"role": "user", "content": ""}]

    body: dict[str, Any] = {
        "model": request.model,
        "messages": messages,
        "max_tokens": request.max_tokens if request.max_tokens is not None else 1024,
        "stream": bool(request.stream),
    }
    if system_parts:
        body["system"] = "\n\n".join(system_parts)
    if request.temperature is not None:
        body["temperature"] = request.temperature
    # Anthropic 无统一 response_format；结构化由 Gateway 本地校验。
    return body


def from_anthropic_payload(
    payload: dict[str, Any],
    *,
    provider_name: str,
    fallback_model: str,
) -> ProviderResponse:
    try:
        content = _extract_text(payload)
        usage = _map_usage(payload.get("usage") or {})
        stop_reason = payload.get("stop_reason") or "end_turn"
        finish_reason = "stop" if stop_reason in ("end_turn", "stop_sequence") else str(stop_reason)
        return ProviderResponse(
            id=str(payload.get("id") or "msg-unknown"),
            model=str(payload.get("model") or fallback_model),
            content=content,
            finish_reason=finish_reason,
            usage=usage,
            provider=provider_name,
        )
    except ProviderError:
        raise
    except (TypeError, ValueError, KeyError) as exc:
        raise ProviderError(
            f"failed to parse anthropic payload: {exc}",
            code="provider_bad_response",
        ) from exc


def from_anthropic_stream_event(
    payload: dict[str, Any],
    *,
    provider_name: str,
    fallback_model: str,
) -> ProviderStreamChunk | None:
    """
    解析 Anthropic SSE event JSON。

    关注：
    - content_block_delta / text_delta
    - message_stop
    """
    event_type = str(payload.get("type") or "")
    message = payload.get("message") or {}
    msg_id = str(message.get("id") or payload.get("id") or "msg-unknown")
    model = str(message.get("model") or payload.get("model") or fallback_model)

    if event_type == "content_block_delta":
        delta = payload.get("delta") or {}
        text = delta.get("text")
        if text is None and delta.get("type") == "text_delta":
            text = delta.get("text")
        if text is None:
            return None
        return ProviderStreamChunk(
            id=msg_id,
            model=model,
            delta=str(text),
            finish_reason=None,
            provider=provider_name,
        )

    if event_type == "message_delta":
        # 可能携带 stop_reason，无文本
        delta = payload.get("delta") or {}
        stop_reason = delta.get("stop_reason")
        if stop_reason:
            return ProviderStreamChunk(
                id=msg_id,
                model=model,
                delta="",
                finish_reason="stop",
                provider=provider_name,
            )
        return None

    if event_type == "message_stop":
        return ProviderStreamChunk(
            id=msg_id,
            model=model,
            delta="",
            finish_reason="stop",
            provider=provider_name,
        )

    if event_type == "error":
        raise ProviderError(
            f"anthropic stream error: {payload.get('error')}",
            code="provider_upstream_error",
        )

    return None


def _extract_text(payload: dict[str, Any]) -> str:
    parts = payload.get("content") or []
    texts: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("type") == "text":
            texts.append(str(part.get("text") or ""))
    if texts:
        return "".join(texts)
    raise ProviderError(
        "anthropic payload missing text content",
        code="provider_bad_response",
    )


def _map_usage(usage_raw: dict[str, Any]) -> TokenUsage:
    prompt_tokens = int(usage_raw.get("input_tokens") or usage_raw.get("prompt_tokens") or 0)
    completion_tokens = int(
        usage_raw.get("output_tokens") or usage_raw.get("completion_tokens") or 0
    )
    total_tokens = int(usage_raw.get("total_tokens") or (prompt_tokens + completion_tokens))
    return TokenUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
    )
