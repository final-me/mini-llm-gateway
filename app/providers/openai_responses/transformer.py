"""
OpenAI Responses API 请求/响应转换器。

所属层：Provider
职责：Internal Request/Response ↔ OpenAI Responses JSON。
"""

from __future__ import annotations

from typing import Any

from app.core.exceptions import ProviderError
from app.core.types import TokenUsage
from app.providers.base import ProviderRequest, ProviderResponse, ProviderStreamChunk


def to_responses_body(request: ProviderRequest) -> dict[str, Any]:
    """内部请求 → POST /v1/responses body。"""
    instructions_parts: list[str] = []
    input_items: list[dict[str, Any]] = []

    for message in request.messages:
        if message.role == "system":
            instructions_parts.append(message.content)
            continue
        role = message.role if message.role in ("user", "assistant") else "user"
        input_items.append(
            {
                "type": "message",
                "role": role,
                "content": [{"type": "input_text", "text": message.content}],
            }
        )

    body: dict[str, Any] = {
        "model": request.model,
        "input": input_items,
        "stream": bool(request.stream),
    }
    if instructions_parts:
        body["instructions"] = "\n\n".join(instructions_parts)
    if request.temperature is not None:
        body["temperature"] = request.temperature
    if request.max_tokens is not None:
        body["max_output_tokens"] = request.max_tokens
    if request.response_format is not None:
        body["text"] = {"format": _map_response_format(request.response_format)}
    return body


def _map_response_format(response_format: dict[str, Any]) -> dict[str, Any]:
    fmt_type = response_format.get("type") or "text"
    if fmt_type == "json_object":
        return {"type": "json_object"}
    if fmt_type == "json_schema":
        spec = response_format.get("json_schema") or {}
        mapped: dict[str, Any] = {
            "type": "json_schema",
            "name": spec.get("name") or "response",
            "schema": spec.get("schema") or {},
        }
        if spec.get("strict") is not None:
            mapped["strict"] = spec["strict"]
        return mapped
    return {"type": "text"}


def from_responses_payload(
    payload: dict[str, Any],
    *,
    provider_name: str,
    fallback_model: str,
) -> ProviderResponse:
    """Responses JSON → 内部响应。"""
    try:
        content = _extract_output_text(payload)
        usage = _map_usage(payload.get("usage") or {})
        status = str(payload.get("status") or "completed")
        finish_reason = "stop" if status in ("completed", "incomplete") else status
        return ProviderResponse(
            id=str(payload.get("id") or "resp-unknown"),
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
            f"failed to parse responses payload: {exc}",
            code="provider_bad_response",
        ) from exc


def from_responses_stream_event(
    payload: dict[str, Any],
    *,
    provider_name: str,
    fallback_model: str,
) -> ProviderStreamChunk | None:
    """
    解析单条 Responses SSE JSON。

    关注：
    - response.output_text.delta
    - response.completed（结束）
    """
    event_type = str(payload.get("type") or "")
    response_obj = payload.get("response") or {}
    response_id = str(
        payload.get("item_id") or response_obj.get("id") or payload.get("id") or "resp-unknown"
    )
    model = str(response_obj.get("model") or payload.get("model") or fallback_model)

    if event_type == "response.output_text.delta":
        delta = payload.get("delta")
        text = "" if delta is None else str(delta)
        if not text:
            return None
        return ProviderStreamChunk(
            id=response_id,
            model=model,
            delta=text,
            finish_reason=None,
            provider=provider_name,
        )

    if event_type in ("response.completed", "response.incomplete"):
        return ProviderStreamChunk(
            id=response_id,
            model=model,
            delta="",
            finish_reason="stop",
            provider=provider_name,
        )

    if event_type == "response.failed":
        raise ProviderError(
            f"responses stream failed: {payload.get('response')}",
            code="provider_upstream_error",
        )

    return None


def _extract_output_text(payload: dict[str, Any]) -> str:
    output = payload.get("output") or []
    texts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        if item.get("type") and item.get("type") != "message":
            continue
        for part in item.get("content") or []:
            if not isinstance(part, dict):
                continue
            if part.get("type") in ("output_text", "text"):
                texts.append(str(part.get("text") or ""))
    if texts:
        return "".join(texts)

    # 兼容简化字段
    if payload.get("output_text") is not None:
        return str(payload["output_text"])

    raise ProviderError(
        "responses payload missing output text",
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
