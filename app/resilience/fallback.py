"""
Fallback 辅助。

所属层：Domain（resilience）
职责：根据开关与 routing 候选列表，生成实际尝试顺序。
具体「何时切换」由 Gateway 在捕获可 Fallback 异常后推进。
"""

from __future__ import annotations

from app.core.config import FallbackConfig


def resolve_candidates(
    *,
    candidates: list[str],
    fallback: FallbackConfig,
) -> list[str]:
    """
    生成 Provider 尝试顺序。

    - fallback.enabled=false：只试第一个，避免无意换模型
    - enabled=true：按 YAML routing 顺序依次尝试
    """
    if not candidates:
        return []
    if not fallback.enabled:
        return [candidates[0]]
    # 去重但保序，防止 YAML 误配重复项导致重复打同一上游
    seen: set[str] = set()
    ordered: list[str] = []
    for name in candidates:
        if name in seen:
            continue
        seen.add(name)
        ordered.append(name)
    return ordered
