"""
Cost 计算。

所属层：Domain（usage）
职责：根据 YAML 单价计算费用；禁止按模型名写死价格。
"""

from __future__ import annotations

from app.core.config import ModelPriceConfig
from app.core.types import TokenUsage
from app.usage.models import CostBreakdown


def calculate_cost(usage: TokenUsage, price: ModelPriceConfig) -> CostBreakdown:
    """
    单价约定：USD / 1M tokens（与 YAML models.*.price 一致）。

    input_cost  = prompt_tokens / 1e6 * price.input
    output_cost = completion_tokens / 1e6 * price.output
    """
    input_cost = (usage.prompt_tokens / 1_000_000.0) * price.input
    output_cost = (usage.completion_tokens / 1_000_000.0) * price.output
    return CostBreakdown(
        input_cost=input_cost,
        output_cost=output_cost,
        total_cost=input_cost + output_cost,
    )
