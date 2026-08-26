"""Retry / 错误分类单元测试。"""

import pytest

from app.core.config import RetryBackoffConfig, RetryConfig
from app.core.exceptions import ProviderError
from app.resilience.errors import is_fallback_eligible, is_retryable
from app.resilience.retry import RetryExecutor


def test_retryable_classification() -> None:
    assert is_retryable(ProviderError("x", code="provider_read_timeout"))
    assert is_fallback_eligible(ProviderError("x", code="provider_upstream_error"))
    assert not is_retryable(ProviderError("x", code="provider_client_error"))
    assert not is_retryable(ProviderError("x", code="provider_config_error"))


def test_backoff_exponential() -> None:
    executor = RetryExecutor(
        RetryConfig(
            max_attempts=3,
            backoff=RetryBackoffConfig(type="exponential", base=0.5, max=5),
        )
    )
    assert executor.compute_backoff(1) == 0.5
    assert executor.compute_backoff(2) == 1.0
    assert executor.compute_backoff(4) == 4.0
    assert executor.compute_backoff(10) == 5.0


@pytest.mark.asyncio
async def test_retry_then_success() -> None:
    calls = {"n": 0}

    async def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise ProviderError("temp", code="provider_connect_timeout")
        return "ok"

    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    executor = RetryExecutor(
        RetryConfig(
            max_attempts=3,
            backoff=RetryBackoffConfig(type="fixed", base=0.01, max=1),
        ),
        sleep=fake_sleep,
    )
    result, retry_count = await executor.run(flaky)
    assert result == "ok"
    assert retry_count == 2
    assert len(sleeps) == 2


@pytest.mark.asyncio
async def test_non_retryable_fails_fast() -> None:
    calls = {"n": 0}

    async def bad() -> str:
        calls["n"] += 1
        raise ProviderError("bad req", code="provider_client_error")

    executor = RetryExecutor(RetryConfig(max_attempts=5))
    with pytest.raises(ProviderError):
        await executor.run(bad)
    assert calls["n"] == 1
