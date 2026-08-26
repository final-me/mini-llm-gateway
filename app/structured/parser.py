"""
结构化输出解析。

所属层：Domain（structured）
职责：从模型文本中提取 JSON（容忍 markdown code fence）。
"""

from __future__ import annotations

import json
import re
from typing import Any

from app.core.exceptions import StructuredOutputError

_FENCE_RE = re.compile(
    r"```(?:json)?\s*([\s\S]*?)\s*```",
    re.IGNORECASE,
)


def parse_json_content(content: str) -> Any:
    """
    解析助手输出为 JSON。

    失败抛 StructuredOutputError，供 Gateway 按 Retry 策略重试。
    """
    text = (content or "").strip()
    if not text:
        raise StructuredOutputError("empty content, expected json")

    candidates = [text]
    match = _FENCE_RE.search(text)
    if match:
        candidates.insert(0, match.group(1).strip())

    last_error: Exception | None = None
    for candidate in candidates:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc

    raise StructuredOutputError(f"failed to parse json: {last_error}") from last_error
