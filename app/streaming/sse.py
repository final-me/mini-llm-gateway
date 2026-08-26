"""
OpenAI 兼容 SSE 编解码辅助。

所属层：Infrastructure（streaming）
职责：Internal Chunk ↔ OpenAI SSE 文本帧。
不负责：Retry / Fallback / 选 Provider。
"""

from __future__ import annotations

import json
import time
from typing import Any

from app.gateway.result import GatewayStreamChunk


def format_sse_data(payload: dict[str, Any]) -> str:
    """编码为一帧 SSE：data: {...}\\n\\n"""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def format_sse_done() -> str:
    return "data: [DONE]\n\n"


def chunk_to_openai_sse(
    chunk: GatewayStreamChunk,
    *,
    created: int | None = None,
) -> str:
    """
    Gateway 分片 → OpenAI chat.completion.chunk SSE。

    首段可带 role=assistant；后续仅 content delta。
    """
    delta: dict[str, Any] = {}
    if chunk.delta:
        delta["content"] = chunk.delta
    if chunk.role:
        delta["role"] = chunk.role

    payload = {
        "id": chunk.id,
        "object": "chat.completion.chunk",
        "created": created if created is not None else int(time.time()),
        "model": chunk.model,
        "choices": [
            {
                "index": 0,
                "delta": delta,
                "finish_reason": chunk.finish_reason,
            }
        ],
    }
    return format_sse_data(payload)
