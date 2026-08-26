"""Auth / RateLimit / CircuitBreaker 单元测试。"""

import pytest

from app.auth.api_key import ApiKeyAuthenticator, hash_api_key
from app.core.config import (
    AuthConfig,
    AuthKeyConfig,
    CircuitBreakerConfig,
    RateLimitConfig,
)
from app.core.exceptions import (
    AuthenticationError,
    CircuitOpenError,
    RateLimitExceededError,
)
from app.resilience.circuit_breaker import InMemoryCircuitBreaker
from app.resilience.rate_limiter import InMemoryRateLimiter


def test_hash_api_key_sk_test() -> None:
    assert (
        hash_api_key("sk-test")
        == "f3abf2a6cc4f00987743db5f544ba345b4899ae31f326d8ee9c4816de153c9e0"
    )


def test_auth_ok() -> None:
    auth = ApiKeyAuthenticator(
        AuthConfig(
            enabled=True,
            keys=[
                AuthKeyConfig(name="local-test", hash=hash_api_key("sk-test")),
            ],
        )
    )
    fp = auth.authenticate("Bearer sk-test")
    assert fp.startswith("local-test:")


def test_auth_invalid() -> None:
    auth = ApiKeyAuthenticator(
        AuthConfig(
            enabled=True,
            keys=[AuthKeyConfig(name="local-test", hash=hash_api_key("sk-test"))],
        )
    )
    with pytest.raises(AuthenticationError):
        auth.authenticate("Bearer wrong")


@pytest.mark.asyncio
async def test_rate_limit_rpm() -> None:
    limiter = InMemoryRateLimiter(RateLimitConfig(enabled=True, rpm=2, max_concurrent=10))
    await limiter.acquire("u1")
    await limiter.release("u1")
    await limiter.acquire("u1")
    await limiter.release("u1")
    with pytest.raises(RateLimitExceededError):
        await limiter.acquire("u1")


@pytest.mark.asyncio
async def test_rate_limit_per_model_independent() -> None:
    """不同 model key 互不影响；单 model 可独立收紧 rpm。"""
    limiter = InMemoryRateLimiter(
        RateLimitConfig(enabled=True, rpm=100, max_concurrent=10),
        per_key={
            "rate-limit-demo": RateLimitConfig(enabled=True, rpm=2, max_concurrent=10),
        },
    )
    await limiter.acquire("rate-limit-demo")
    await limiter.release("rate-limit-demo")
    await limiter.acquire("rate-limit-demo")
    await limiter.release("rate-limit-demo")
    with pytest.raises(RateLimitExceededError):
        await limiter.acquire("rate-limit-demo")

    # 其它模型仍可用全局配额
    await limiter.acquire("deepseek-v4-pro")
    await limiter.release("deepseek-v4-pro")


@pytest.mark.asyncio
async def test_rate_limit_concurrent() -> None:
    limiter = InMemoryRateLimiter(RateLimitConfig(enabled=True, rpm=100, max_concurrent=1))
    await limiter.acquire("u1")
    with pytest.raises(RateLimitExceededError):
        await limiter.acquire("u1")
    await limiter.release("u1")
    await limiter.acquire("u1")
    await limiter.release("u1")


def test_circuit_breaker_opens() -> None:
    breaker = InMemoryCircuitBreaker(
        CircuitBreakerConfig(
            enabled=True,
            failure_threshold=2,
            recovery_timeout_seconds=60,
            half_open_max_calls=1,
        )
    )
    breaker.before_call("fake")
    breaker.record_failure("fake")
    breaker.before_call("fake")
    breaker.record_failure("fake")
    with pytest.raises(CircuitOpenError):
        breaker.before_call("fake")
