"""
Fake Provider 适配器。

所属层：Provider
职责：在不访问真实上游的情况下返回确定性结果，便于联调与测试。
不负责：HTTP 路由、重试、计费、落库。
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator

from app.core.types import TokenUsage
from app.providers.base import (
    ProviderRequest,
    ProviderResponse,
    ProviderStreamChunk,
)


class FakeProvider:
    """
    确定性 Fake 实现。

    为什么单独一层 Adapter：
    Gateway 编排策略（重试/降级）与「如何生成回复」必须分离，
    否则后续接入真实 OpenAI 时会被迫改 Gateway。
    """

    def __init__(self, name: str = "fake") -> None:
        self.name = name

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        last_user = _last_user_content(request.messages)
        content = _build_content(last_user, request.response_format)

        # 粗略估算，仅用于打通 usage 字段；真实计费在后续 Phase。
        prompt_tokens = max(1, sum(len(m.content) for m in request.messages) // 4)
        completion_tokens = max(1, len(content) // 4)

        return ProviderResponse(
            id=f"chatcmpl-fake-{uuid.uuid4().hex[:12]}",
            model=request.model,
            content=content,
            finish_reason="stop",
            usage=TokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
            provider=self.name,
        )

    async def stream(self, request: ProviderRequest) -> AsyncIterator[ProviderStreamChunk]:
        """
        Phase 1 提供最小流式实现，便于协议完整；
        API/Gateway 在 Phase 5 前默认不走此路径。
        """
        response = await self.chat(request)
        # 按字符切片，模拟上游分片到达。
        for ch in response.content:
            yield ProviderStreamChunk(
                id=response.id,
                model=response.model,
                delta=ch,
                finish_reason=None,
                provider=self.name,
            )
            # 让出事件循环，避免整段同步占满；不做真实 sleep，保持测试速度。
            await asyncio.sleep(0)
        yield ProviderStreamChunk(
            id=response.id,
            model=response.model,
            delta="",
            finish_reason="stop",
            provider=self.name,
        )


def _last_user_content(messages: list) -> str:
    for message in reversed(messages):
        if message.role == "user":
            return message.content
    return ""


def _build_content(last_user: str, response_format: dict | None) -> str:
    """
    Fake 在要求结构化输出时返回合法 JSON，便于本地联调。
    真实 JSON 质量由上游模型保证；此处只保证 Gateway 校验链路可跑通。
    """
    if not response_format:
        return f"fake-response:{last_user}" if last_user else "fake-response"

    fmt = response_format.get("type")
    if fmt == "json_object":
        return json.dumps({"echo": last_user, "ok": True}, ensure_ascii=False)

    if fmt == "json_schema":
        schema = (response_format.get("json_schema") or {}).get("schema") or {}
        # 按 schema 尽量填最小合法对象；未知结构回退通用 JSON。
        if schema.get("type") == "object":
            props = schema.get("properties") or {}
            required = schema.get("required") or list(props.keys())
            obj: dict = {}
            for key in required:
                prop = props.get(key) or {}
                obj[key] = _fake_value_for_schema(prop, last_user)
            return json.dumps(obj, ensure_ascii=False)
        return json.dumps({"echo": last_user, "ok": True}, ensure_ascii=False)

    return f"fake-response:{last_user}" if last_user else "fake-response"


def _fake_value_for_schema(prop: dict, last_user: str):
    t = prop.get("type")
    if t == "string":
        return last_user or "fake"
    if t == "integer":
        return 1
    if t == "number":
        return 1.0
    if t == "boolean":
        return True
    if t == "array":
        return []
    if t == "object":
        return {}
    return last_user or "fake"
