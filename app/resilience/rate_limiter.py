"""
限流抽象与进程内实现。

所属层：Infrastructure（resilience 实现）/ Domain 接口边界
职责：RPM + 并发上限；方便未来替换为 RedisRateLimiter。
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque
from typing import Protocol

from app.core.config import RateLimitConfig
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
    进程内限流。

    - RPM：滑动 60s 窗口
    - Concurrent：进行中请求计数

    谁 acquire：Gateway 在编排开始时
    谁 release：Gateway 在 finally（含异常/取消）中
    """

    def __init__(self, config: RateLimitConfig) -> None:
        self._enabled = config.enabled
        self._rpm = max(1, config.rpm)
        self._max_concurrent = max(1, config.max_concurrent)
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._inflight: dict[str, int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def acquire(self, key: str) -> None:
        if not self._enabled:
            return
        now = time.monotonic()
        async with self._lock:
            if self._inflight[key] >= self._max_concurrent:
                raise RateLimitExceededError(
                    f"max concurrent requests exceeded ({self._max_concurrent})"
                )

            window = self._hits[key]
            while window and now - window[0] >= 60.0:
                window.popleft()
            if len(window) >= self._rpm:
                raise RateLimitExceededError(f"rpm limit exceeded ({self._rpm}/min)")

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
