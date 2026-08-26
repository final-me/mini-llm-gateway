"""
FakeProvider 单元测试。

所属层验证：Provider 可独立于 FastAPI 运行。
"""

import pytest

from app.core.types import ChatMessage
from app.providers.base import ProviderRequest
from app.providers.fake.adapter import FakeProvider


@pytest.mark.asyncio
async def test_fake_provider_chat_echoes_last_user() -> None:
    provider = FakeProvider()
    response = await provider.chat(
        ProviderRequest(
            model="gpt-4o-mini",
            messages=[
                ChatMessage(role="system", content="sys"),
                ChatMessage(role="user", content="Hello"),
            ],
        )
    )
    assert response.provider == "fake"
    assert response.content == "fake-response:Hello"
    assert response.usage.total_tokens > 0
    assert response.model == "gpt-4o-mini"
