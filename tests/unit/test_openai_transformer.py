"""OpenAI Transformer 单元测试。"""

from app.core.types import ChatMessage
from app.providers.base import ProviderRequest
from app.providers.openai.transformer import (
    from_openai_chat_response,
    to_openai_chat_body,
)


def test_to_openai_chat_body() -> None:
    body = to_openai_chat_body(
        ProviderRequest(
            model="gpt-4o-mini",
            messages=[ChatMessage(role="user", content="Hi")],
            temperature=0.2,
            max_tokens=16,
        )
    )
    assert body["model"] == "gpt-4o-mini"
    assert body["stream"] is False
    assert body["temperature"] == 0.2
    assert body["max_tokens"] == 16
    assert body["messages"][0]["content"] == "Hi"


def test_from_openai_chat_response_ok() -> None:
    result = from_openai_chat_response(
        {
            "id": "chatcmpl-1",
            "model": "gpt-4o-mini",
            "choices": [
                {
                    "message": {"role": "assistant", "content": "Hello"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "prompt_tokens": 3,
                "completion_tokens": 1,
                "total_tokens": 4,
            },
            "unknown_future_field": True,
        },
        provider_name="openai",
        fallback_model="gpt-4o-mini",
    )
    assert result.content == "Hello"
    assert result.usage.total_tokens == 4
    assert result.provider == "openai"
