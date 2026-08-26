"""
Retry 执行器。

所属层：Domain（resilience）
职责：最大尝试次数、可重试判定、Backoff。
不放在 Provider Adapter：否则 Router/Fallback 无法统一控制整条调用链。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import TypeVar

from app.core.config import RetryConfig
from app.resilience.errors import is_retryable

logger = logging.getLogger(__name__)

T = TypeVar("T")


class RetryExecutor:
    """
    对同一 Provider 调用做有限次重试。

    attempt 从 1 计：第 1 次是首次调用，失败后再 sleep + 重试。
    """

    def __init__(
        self,
        config: RetryConfig,
        *,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._config = config
        self._sleep = sleep or asyncio.sleep

    def compute_backoff(self, failure_index: int) -> float:
        """
        failure_index：第几次失败（从 1 开始）。

        exponential: min(max, base * 2^(n-1))
        fixed: base
        """
        backoff = self._config.backoff
        delay = backoff.base if backoff.type == "fixed" else backoff.base * 2 ** (failure_index - 1)
        return min(delay, backoff.max)

    async def run(self, operation: Callable[[], Awaitable[T]]) -> tuple[T, int]:
        """
        执行 operation。

        返回：(结果, retry_count)
        retry_count = 实际额外重试次数（首次成功则为 0）。
        """
        max_attempts = max(1, self._config.max_attempts)
        last_error: BaseException | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                result = await operation()
                return result, attempt - 1
            except Exception as exc:
                last_error = exc
                if not is_retryable(exc):
                    # 不可重试：立即抛出，不消耗后续 attempt。
                    raise
                if attempt >= max_attempts:
                    break

                delay = self.compute_backoff(attempt)
                logger.info(
                    "retryable error, will retry attempt=%s/%s delay=%.3fs code=%s err=%s",
                    attempt + 1,
                    max_attempts,
                    delay,
                    getattr(exc, "code", None),
                    exc,
                )
                if delay > 0:
                    await self._sleep(delay)

        assert last_error is not None
        raise last_error

    async def wait_backoff(self, failure_index: int) -> None:
        delay = self.compute_backoff(failure_index)
        if delay > 0:
            await self._sleep(delay)
