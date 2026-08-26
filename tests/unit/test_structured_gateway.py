"""Structured Output 经 Gateway 的重试测试。"""

from pathlib import Path

import pytest

from app.core.config import (
    FallbackConfig,
    RetryBackoffConfig,
    RetryConfig,
    load_gateway_config,
)
from app.core.types import ChatMessage, TokenUsage
from app.gateway.orchestrator import LLMGateway
from app.providers.base import ProviderRequest, ProviderResponse
from app.resilience.retry import RetryExecutor
from app.routing.router import ModelRouter


class SometimesBadJsonProvider:
    """前几次返回非法 JSON，之后返回合法 JSON。"""

    def __init__(self, name: str = "fake", *, bad_times: int = 2) -> None:
        self.name = name
        self.bad_times = bad_times
        self.calls = 0

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        self.calls += 1
        content = "not-json" if self.calls <= self.bad_times else '{"ok": true}'
        return ProviderResponse(
            id=f"id-{self.calls}",
            model=request.model,
            content=content,
            usage=TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            provider=self.name,
        )


@pytest.mark.asyncio
async def test_structured_retry_then_success() -> None:
    provider = SometimesBadJsonProvider(bad_times=2)
    config = load_gateway_config(Path("config/gateway.yaml"))

    async def no_sleep(_: float) -> None:
        return None

    gateway = LLMGateway(
        providers={
            "fake": provider,
            "fake_backup": SometimesBadJsonProvider("fake_backup", bad_times=0),
        },
        router=ModelRouter.from_config(config),
        fallback=FallbackConfig(enabled=False),
        retry_executor=RetryExecutor(
            RetryConfig(
                max_attempts=3,
                backoff=RetryBackoffConfig(type="fixed", base=0, max=0),
            ),
            sleep=no_sleep,
        ),
    )
    result = await gateway.chat(
        model="fast",
        messages=[ChatMessage(role="user", content="hi")],
        response_format={"type": "json_object"},
    )
    assert result.content == '{"ok": true}'
    assert result.retry_count == 2
    assert provider.calls == 3
