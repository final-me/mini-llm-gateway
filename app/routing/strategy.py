"""
路由策略。

所属层：Domain
职责：从候选 provider 列表中选出本次使用的 provider。
Phase 3：取第一个；Phase 4 Fallback 会在失败后消费后续候选。
"""

from __future__ import annotations


class FirstProviderStrategy:
    """简单策略：使用候选列表的第一个 provider。"""

    def choose(self, candidates: list[str]) -> str:
        if not candidates:
            raise ValueError("routing candidates must not be empty")
        return candidates[0]
