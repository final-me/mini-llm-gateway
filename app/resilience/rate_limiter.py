"""
限流抽象与进程内实现。

所属层：Infrastructure（resilience 实现）/ Domain 接口边界
职责：按 key（默认 model alias）做 RPM + 并发上限。
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from typing import Protocol

from app.core.config import GatewayConfig, RateLimitConfig
from app.core.exceptions import RateLimitExceededError


class RateLimiter(Protocol):
    async def acquire(self, key: str) -> None:
        """获取配额；超限抛 RateLimitExceededError。"""
        ...

    async def release(self, key: str) -> None:
        """释放并发槽位。"""
        ...


class InMemoryRateLimiter:
    """
    进程内限流（按 key 独立计数）。

    验收要求：按模型独立限流 → Gateway 传入 model alias 作为 key。
    可为不同 key 配置不同 rpm / max_concurrent。
    """

    def __init__(
        self,
        config: RateLimitConfig,
        *,
        per_key: dict[str, RateLimitConfig] | None = None,
    ) -> None:
        self._enabled = config.enabled
        self._default_rpm = max(1, config.rpm)
        self._default_max_concurrent = max(1, config.max_concurrent)
        self._per_key = per_key or {}
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._inflight: dict[str, int] = defaultdict(int)
        self._lock = asyncio.Lock()

    def _limits_for(self, key: str) -> tuple[int, int]:
        override = self._per_key.get(key)
        if override is None:
            return self._default_rpm, self._default_max_concurrent
        rpm = max(1, override.rpm if override.rpm is not None else self._default_rpm)
        concurrent = max(
            1,
            override.max_concurrent
            if override.max_concurrent is not None
            else self._default_max_concurrent,
        )
        return rpm, concurrent

    async def acquire(self, key: str) -> None:
        if not self._enabled:
            return
        now = time.monotonic()
        rpm, max_concurrent = self._limits_for(key)
        async with self._lock:
            if self._inflight[key] >= max_concurrent:
                raise RateLimitExceededError(
                    f"max concurrent requests exceeded for '{key}' ({max_concurrent})"
                )

            window = self._hits[key]
            while window and now - window[0] >= 60.0:
                window.popleft()
            if len(window) >= rpm:
                raise RateLimitExceededError(f"rpm limit exceeded for '{key}' ({rpm}/min)")

            window.append(now)
            self._inflight[key] += 1

    async def release(self, key: str) -> None:
        if not self._enabled:
            return
        async with self._lock:
            current = self._inflight.get(key, 0)
            if current <= 1:
                self._inflight.pop(key, None)
            else:
                self._inflight[key] = current - 1


class NoopRateLimiter:
    """测试或关闭限流时使用。"""

    async def acquire(self, key: str) -> None:
        return None

    async def release(self, key: str) -> None:
        return None


def create_rate_limiter(config: RateLimitConfig) -> RateLimiter:
    if not config.enabled:
        return NoopRateLimiter()
    return InMemoryRateLimiter(config)


def create_rate_limiter_from_gateway(config: GatewayConfig) -> RateLimiter:
    """全局限流 + 按模型覆盖。"""
    if not config.rate_limit.enabled:
        return NoopRateLimiter()
    per_key: dict[str, RateLimitConfig] = {}
    for alias, model in config.models.items():
        if not model.enabled or model.rate_limit is None:
            continue
        rpm = model.rate_limit.rpm if model.rate_limit.rpm is not None else config.rate_limit.rpm
        max_concurrent = (
            model.rate_limit.max_concurrent
            if model.rate_limit.max_concurrent is not None
            else config.rate_limit.max_concurrent
        )
        per_key[alias] = RateLimitConfig(
            enabled=True,
            rpm=rpm,
            max_concurrent=max_concurrent,
        )
    return InMemoryRateLimiter(config.rate_limit, per_key=per_key)
