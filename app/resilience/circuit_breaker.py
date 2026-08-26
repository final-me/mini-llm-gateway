"""
熔断器抽象与进程内实现。

所属层：Infrastructure（resilience 实现）
职责：Closed → Open → Half Open → Closed；状态仅本进程有效。

多副本不共享状态：Instance A Open 不影响 Instance B。
未来可替换为 RedisCircuitBreaker，Gateway 只依赖 Protocol。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

from app.core.config import CircuitBreakerConfig
from app.core.exceptions import CircuitOpenError


class CircuitState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker(Protocol):
    def before_call(self, name: str) -> None:
        """调用前检查；打开则抛 CircuitOpenError。"""
        ...

    def record_success(self, name: str) -> None: ...

    def record_failure(self, name: str) -> None: ...


@dataclass
class _BreakerEntry:
    state: CircuitState = CircuitState.CLOSED
    failure_count: int = 0
    opened_at: float = 0.0
    half_open_calls: int = 0


@dataclass
class InMemoryCircuitBreaker:
    config: CircuitBreakerConfig
    _entries: dict[str, _BreakerEntry] = field(default_factory=dict)

    def before_call(self, name: str) -> None:
        if not self.config.enabled:
            return
        entry = self._entries.setdefault(name, _BreakerEntry())
        now = time.monotonic()

        if entry.state == CircuitState.OPEN:
            if now - entry.opened_at >= self.config.recovery_timeout_seconds:
                entry.state = CircuitState.HALF_OPEN
                entry.half_open_calls = 0
            else:
                raise CircuitOpenError(name)

        if entry.state == CircuitState.HALF_OPEN:
            if entry.half_open_calls >= self.config.half_open_max_calls:
                raise CircuitOpenError(name)
            entry.half_open_calls += 1

    def record_success(self, name: str) -> None:
        if not self.config.enabled:
            return
        entry = self._entries.setdefault(name, _BreakerEntry())
        entry.failure_count = 0
        entry.half_open_calls = 0
        entry.state = CircuitState.CLOSED

    def record_failure(self, name: str) -> None:
        if not self.config.enabled:
            return
        entry = self._entries.setdefault(name, _BreakerEntry())
        if entry.state == CircuitState.HALF_OPEN:
            entry.state = CircuitState.OPEN
            entry.opened_at = time.monotonic()
            entry.half_open_calls = 0
            return

        entry.failure_count += 1
        if entry.failure_count >= self.config.failure_threshold:
            entry.state = CircuitState.OPEN
            entry.opened_at = time.monotonic()


class NoopCircuitBreaker:
    def before_call(self, name: str) -> None:
        return None

    def record_success(self, name: str) -> None:
        return None

    def record_failure(self, name: str) -> None:
        return None


def create_circuit_breaker(config: CircuitBreakerConfig) -> CircuitBreaker:
    if not config.enabled:
        return NoopCircuitBreaker()
    return InMemoryCircuitBreaker(config=config)
