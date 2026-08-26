"""OpenAI Responses / Anthropic Messages transformer 单测。"""

from app.core.types import ChatMessage
from app.providers.anthropic import transformer as anthropic_t
from app.providers.base import ProviderRequest
from app.providers.openai_responses import transformer as responses_t


def test_responses_body_maps_system_and_input() -> None:
    req = ProviderRequest(
        model="deepseek-v4-pro",
        messages=[
            ChatMessage(role="system", content="Be helpful"),
            ChatMessage(role="user", content="Hi"),
        ],
        response_format={"type": "json_object"},
        max_tokens=100,
    )
    body = responses_t.to_responses_body(req)
    assert body["model"] == "deepseek-v4-pro"
    assert body["instructions"] == "Be helpful"
    assert body["input"][0]["role"] == "user"
    assert body["max_output_tokens"] == 100
    assert body["text"]["format"]["type"] == "json_object"


def test_responses_payload_usage_mapping() -> None:
    payload = {
        "id": "resp_1",
        "model": "deepseek-v4-pro",
        "status": "completed",
        "output": [
            {
                "type": "message",
                "content": [{"type": "output_text", "text": "hello"}],
            }
        ],
        "usage": {"input_tokens": 3, "output_tokens": 2, "total_tokens": 5},
    }
    result = responses_t.from_responses_payload(
        payload, provider_name="deepseek_responses", fallback_model="deepseek-v4-pro"
    )
    assert result.content == "hello"
    assert result.usage.prompt_tokens == 3
    assert result.usage.completion_tokens == 2
    assert result.usage.total_tokens == 5


def test_responses_stream_delta() -> None:
    chunk = responses_t.from_responses_stream_event(
        {"type": "response.output_text.delta", "delta": "ab", "id": "resp_1"},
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
