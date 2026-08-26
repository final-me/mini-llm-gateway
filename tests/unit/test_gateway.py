"""Gateway Retry + Fallback + Streaming 编排测试。"""

from pathlib import Path

import pytest

from app.core.config import (
    FallbackConfig,
    RetryBackoffConfig,
    RetryConfig,
    load_gateway_config,
)
from app.core.exceptions import ProviderError, StreamInterruptedError
from app.core.types import ChatMessage, TokenUsage
from app.gateway.orchestrator import LLMGateway
from app.providers.base import ProviderRequest, ProviderResponse, ProviderStreamChunk
from app.providers.factory import create_providers
from app.resilience.retry import RetryExecutor
from app.routing.router import ModelRouter


class FlakyProvider:
    def __init__(self, name: str, *, fail_times: int = 0) -> None:
        self.name = name
        self.fail_times = fail_times
        self.calls = 0

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ProviderError("flaky", code="provider_upstream_error")
        return ProviderResponse(
            id=f"id-{self.name}",
            model=request.model,
            content=f"ok-from-{self.name}",
            usage=TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            provider=self.name,
        )

    async def stream(self, request: ProviderRequest):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise ProviderError("flaky-stream", code="provider_upstream_error")
            yield  # pragma: no cover
        for ch in f"ok-from-{self.name}":
            yield ProviderStreamChunk(
                id=f"id-{self.name}",
                model=request.model,
                delta=ch,
                provider=self.name,
            )
        yield ProviderStreamChunk(
            id=f"id-{self.name}",
            model=request.model,
            delta="",
            finish_reason="stop",
            provider=self.name,
        )


class AlwaysFailProvider:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls = 0

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        self.calls += 1
        raise ProviderError("down", code="provider_connect_timeout")

    async def stream(self, request: ProviderRequest):
        self.calls += 1
        raise ProviderError("down-stream", code="provider_connect_timeout")
        yield  # pragma: no cover


class FailAfterFirstTokenProvider:
    """发出首段有效文本后再失败 —— 禁止 Fallback。"""

    def __init__(self, name: str) -> None:
        self.name = name
        self.calls = 0

    async def stream(self, request: ProviderRequest):
        self.calls += 1
        yield ProviderStreamChunk(
            id="id-partial",
            model=request.model,
            delta="Hello",
            provider=self.name,
        )
        raise ProviderError("after-first", code="provider_upstream_error")


def _no_sleep_retry(max_attempts: int = 3) -> RetryExecutor:
    async def no_sleep(_: float) -> None:
        return None

    return RetryExecutor(
        RetryConfig(
            max_attempts=max_attempts,
            backoff=RetryBackoffConfig(type="fixed", base=0, max=0),
        ),
        sleep=no_sleep,
    )


def _gateway(
    providers: dict,
    *,
    fallback_enabled: bool = True,
    max_attempts: int = 3,
) -> LLMGateway:
    config = load_gateway_config(Path("config/gateway.yaml"))
    if "fake_backup" in providers:
        config.routing["deepseek-v4-pro"] = ["fake", "fake_backup"]
    return LLMGateway(
        providers=providers,
        router=ModelRouter.from_config(config),
        fallback=FallbackConfig(enabled=fallback_enabled),
        retry_executor=_no_sleep_retry(max_attempts),
        retry=RetryConfig(max_attempts=max_attempts),
    )


@pytest.mark.asyncio
async def test_gateway_retry_same_provider() -> None:
    primary = FlakyProvider("fake", fail_times=2)
    gateway = _gateway({"fake": primary, "fake_backup": FlakyProvider("fake_backup")})
    result = await gateway.chat(
        model="deepseek-v4-pro",
        messages=[ChatMessage(role="user", content="Hi")],
    )
    assert result.content == "ok-from-fake"
    assert result.retry_count == 2
    assert primary.calls == 3


@pytest.mark.asyncio
async def test_gateway_fallback_to_backup() -> None:
    primary = AlwaysFailProvider("fake")
    backup = FlakyProvider("fake_backup", fail_times=0)
    gateway = _gateway({"fake": primary, "fake_backup": backup}, max_attempts=2)
    result = await gateway.chat(
        model="deepseek-v4-pro",
        messages=[ChatMessage(role="user", content="Hi")],
    )
    assert result.provider == "fake_backup"
    assert result.fallback_count == 1
    assert primary.calls == 2


@pytest.mark.asyncio
async def test_gateway_fallback_disabled_does_not_switch() -> None:
    primary = AlwaysFailProvider("fake")
    backup = FlakyProvider("fake_backup")
    gateway = _gateway(
        {"fake": primary, "fake_backup": backup},
        fallback_enabled=False,
        max_attempts=2,
    )
    with pytest.raises(ProviderError):
        await gateway.chat(
            model="deepseek-v4-pro",
            messages=[ChatMessage(role="user", content="Hi")],
        )
    assert backup.calls == 0


@pytest.mark.asyncio
async def test_stream_fallback_before_first_text() -> None:
    primary = AlwaysFailProvider("fake")
    backup = FlakyProvider("fake_backup")
    gateway = _gateway({"fake": primary, "fake_backup": backup}, max_attempts=1)
    chunks = [
        c
        async for c in gateway.stream(
            model="deepseek-v4-pro",
            messages=[ChatMessage(role="user", content="Hi")],
        )
    ]
    text = "".join(c.delta for c in chunks)
    assert "ok-from-fake_backup" in text
    assert chunks[-1].finish_reason == "stop"
    assert primary.calls == 1
    assert backup.calls == 1


@pytest.mark.asyncio
async def test_stream_no_fallback_after_first_text() -> None:
    primary = FailAfterFirstTokenProvider("fake")
    backup = FlakyProvider("fake_backup")
    gateway = _gateway({"fake": primary, "fake_backup": backup}, max_attempts=3)
    gen = gateway.stream(
        model="deepseek-v4-pro",
        messages=[ChatMessage(role="user", content="Hi")],
    )
    first = await gen.__anext__()
    assert first.delta == "Hello"
    with pytest.raises(StreamInterruptedError):
        await gen.__anext__()
    assert backup.calls == 0


@pytest.mark.asyncio
async def test_gateway_chat_ok_real_fake() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    gateway = LLMGateway(
        providers=create_providers(config),
        router=ModelRouter.from_config(config),
        retry=config.retry,
        fallback=config.fallback,
        retry_executor=_no_sleep_retry(1),
    )
    result = await gateway.chat(
        model="deepseek-v4-pro",
        messages=[ChatMessage(role="user", content="Hi")],
    )
    assert result.content == "fake-response:Hi"
