"""OpenAI Adapter 单元测试（httpx MockTransport，不访问真实网络）。"""

import json

import httpx
import pytest

from app.core.config import ProviderConfig, TimeoutConfig
from app.core.exceptions import ProviderError
from app.core.types import ChatMessage
from app.providers.base import ProviderRequest
from app.providers.openai.adapter import OpenAIProvider


def _provider_with_handler(handler) -> OpenAIProvider:
    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    return OpenAIProvider(
        name="openai",
        config=ProviderConfig(
            type="openai",
            base_url="https://example.test/v1",
            api_key="sk-test",
            timeout=TimeoutConfig(connect=1.0, read=2.0),
        ),
        client=client,
    )


@pytest.mark.asyncio
async def test_openai_chat_ok() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["Authorization"] == "Bearer sk-test"
        body = json.loads(request.content.decode())
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-mock",
                "model": "gpt-4o-mini",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "pong"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 2,
                    "completion_tokens": 1,
                    "total_tokens": 3,
                },
            },
        )

    provider = _provider_with_handler(handler)
    try:
        result = await provider.chat(
            ProviderRequest(
                model="gpt-4o-mini",
                messages=[ChatMessage(role="user", content="ping")],
            )
        )
    finally:
        await provider.aclose()

    assert result.content == "pong"
    assert result.id == "chatcmpl-mock"
    assert result.usage.total_tokens == 3


@pytest.mark.asyncio
async def test_openai_chat_upstream_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="boom")

    provider = _provider_with_handler(handler)
    try:
        with pytest.raises(ProviderError) as exc:
            await provider.chat(
                ProviderRequest(
                    model="gpt-4o-mini",
                    messages=[ChatMessage(role="user", content="ping")],
                )
            )
        assert exc.value.code == "provider_upstream_error"
    finally:
        await provider.aclose()


@pytest.mark.asyncio
async def test_openai_chat_client_error_not_retryable_code() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad request")

    provider = _provider_with_handler(handler)
    try:
        with pytest.raises(ProviderError) as exc:
            await provider.chat(
                ProviderRequest(
                    model="gpt-4o-mini",
                    messages=[ChatMessage(role="user", content="ping")],
                )
            )
        assert exc.value.code == "provider_client_error"
    finally:
        await provider.aclose()


@pytest.mark.asyncio
async def test_openai_missing_api_key() -> None:
    with pytest.raises(ProviderError) as exc:
        OpenAIProvider(
            name="openai",
            config=ProviderConfig(
                type="openai",
                base_url="https://example.test/v1",
                api_key="",
            ),
        )
    assert exc.value.code == "provider_config_error"


@pytest.mark.asyncio
async def test_deepseek_openai_hits_chat_completions() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.deepseek.com/chat/completions"
        assert request.headers["Authorization"] == "Bearer sk-deepseek"
        body = json.loads(request.content.decode())
        assert body["model"] == "deepseek-v4-pro"
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl-ds",
                "model": "deepseek-v4-pro",
                "choices": [
                    {
                        "message": {"role": "assistant", "content": "pong"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 2,
                    "completion_tokens": 1,
                    "total_tokens": 3,
                },
            },
        )

    transport = httpx.MockTransport(handler)
    client = httpx.AsyncClient(transport=transport)
    provider = OpenAIProvider(
        name="deepseek_openai",
        config=ProviderConfig(
            type="openai",
            base_url="https://api.deepseek.com",
            api_key="sk-deepseek",
            timeout=TimeoutConfig(connect=1.0, read=2.0),
        ),
        client=client,
    )
    try:
        result = await provider.chat(
            ProviderRequest(
                model="deepseek-v4-pro",
                messages=[ChatMessage(role="user", content="ping")],
            )
        )
    finally:
        await provider.aclose()

    assert result.content == "pong"
    assert result.model == "deepseek-v4-pro"
