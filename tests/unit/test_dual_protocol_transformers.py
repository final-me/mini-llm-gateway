"""OpenAI Chat Completions / Anthropic Messages transformer 单测。"""

import json

import httpx
import pytest

from app.core.config import ProviderConfig, TimeoutConfig
from app.core.types import ChatMessage
from app.providers.anthropic import transformer as anthropic_t
from app.providers.anthropic.adapter import AnthropicMessagesProvider
from app.providers.base import ProviderRequest
from app.providers.openai import transformer as openai_t


def test_openai_chat_body_maps_messages_and_model() -> None:
    req = ProviderRequest(
        model="deepseek-v4-pro",
        messages=[
            ChatMessage(role="system", content="Be helpful"),
            ChatMessage(role="user", content="Hi"),
        ],
        response_format={"type": "json_object"},
        max_tokens=100,
    )
    body = openai_t.to_openai_chat_body(req)
    assert body["model"] == "deepseek-v4-pro"
    assert body["messages"] == [
        {"role": "system", "content": "Be helpful"},
        {"role": "user", "content": "Hi"},
    ]
    assert body["max_tokens"] == 100
    assert body["response_format"]["type"] == "json_object"


def test_openai_chat_payload_usage_mapping() -> None:
    result = openai_t.from_openai_chat_response(
        {
            "id": "chatcmpl_1",
            "model": "deepseek-v4-pro",
            "choices": [
                {
                    "message": {"role": "assistant", "content": "hello"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 3,
                "completion_tokens": 2,
                "total_tokens": 5,
            },
        },
        provider_name="deepseek_openai",
        fallback_model="deepseek-v4-pro",
    )
    assert result.content == "hello"
    assert result.usage.prompt_tokens == 3
    assert result.usage.completion_tokens == 2
    assert result.usage.total_tokens == 5


def test_openai_chat_stream_delta() -> None:
    chunk = openai_t.from_openai_stream_payload(
        {
            "id": "chatcmpl_1",
            "model": "deepseek-v4-pro",
            "choices": [{"delta": {"content": "ab"}, "finish_reason": None}],
        },
        provider_name="p",
        fallback_model="m",
    )
    assert chunk is not None
    assert chunk.delta == "ab"


def test_anthropic_body_and_usage() -> None:
    req = ProviderRequest(
        model="deepseek-v4-flash",
        messages=[
            ChatMessage(role="system", content="sys"),
            ChatMessage(role="user", content="u"),
        ],
        max_tokens=50,
    )
    body = anthropic_t.to_anthropic_body(req)
    assert body["system"] == "sys"
    assert body["messages"] == [{"role": "user", "content": "u"}]
    assert body["max_tokens"] == 50

    result = anthropic_t.from_anthropic_payload(
        {
            "id": "msg_1",
            "model": "deepseek-v4-flash",
            "content": [{"type": "text", "text": "ok"}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 4, "output_tokens": 1},
        },
        provider_name="deepseek_anthropic",
        fallback_model="deepseek-v4-flash",
    )
    assert result.content == "ok"
    assert result.usage.prompt_tokens == 4
    assert result.usage.completion_tokens == 1
    assert result.usage.total_tokens == 5


def test_anthropic_stream_delta() -> None:
    chunk = anthropic_t.from_anthropic_stream_event(
        {
            "type": "content_block_delta",
            "delta": {"type": "text_delta", "text": "x"},
            "message": {"id": "msg_1", "model": "m"},
        },
        provider_name="p",
        fallback_model="m",
    )
    assert chunk is not None
    assert chunk.delta == "x"


@pytest.mark.asyncio
async def test_anthropic_hits_v1_messages() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.deepseek.com/anthropic/v1/messages"
        assert request.headers["x-api-key"] == "sk-deepseek"
        assert request.headers["anthropic-version"] == "2023-06-01"
        body = json.loads(request.content.decode())
        assert body["model"] == "deepseek-v4-flash"
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "model": "deepseek-v4-flash",
                "content": [{"type": "text", "text": "pong"}],
                "stop_reason": "end_turn",
                "usage": {"input_tokens": 2, "output_tokens": 1},
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    provider = AnthropicMessagesProvider(
        name="deepseek_anthropic",
        config=ProviderConfig(
            type="anthropic",
            base_url="https://api.deepseek.com/anthropic",
            api_key="sk-deepseek",
            timeout=TimeoutConfig(connect=1.0, read=2.0),
        ),
        client=client,
    )
    try:
        result = await provider.chat(
            ProviderRequest(
                model="deepseek-v4-flash",
                messages=[ChatMessage(role="user", content="ping")],
            )
        )
    finally:
        await provider.aclose()

    assert result.content == "pong"
    assert result.model == "deepseek-v4-flash"
