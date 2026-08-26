"""Cost / Audit 单元测试。"""

from pathlib import Path

import pytest

from app.audit.repository import AuditRepository
from app.core.config import ModelPriceConfig, load_gateway_config
from app.core.types import TokenUsage
from app.gateway.result import GatewayChatResult
from app.usage.cost import calculate_cost
from app.usage.tracker import UsageTracker


def test_calculate_cost_from_yaml_price() -> None:
    usage = TokenUsage(prompt_tokens=1_000_000, completion_tokens=500_000, total_tokens=1_500_000)
    cost = calculate_cost(usage, ModelPriceConfig(input=0.15, output=0.60))
    assert cost.input_cost == pytest.approx(0.15)
    assert cost.output_cost == pytest.approx(0.30)
    assert cost.total_cost == pytest.approx(0.45)


@pytest.mark.asyncio
async def test_audit_repository_roundtrip(tmp_path: Path) -> None:
    db = tmp_path / "audit.sqlite3"
    repo = AuditRepository(db)
    config = load_gateway_config(Path("config/gateway.yaml"))
    tracker = UsageTracker(repository=repo, models=config.models)

    result = GatewayChatResult(
        id="chatcmpl-1",
        model="deepseek-v4-pro",
        content="hi",
        usage=TokenUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
        provider="fake",
        upstream_model="deepseek-v4-pro",
        retry_count=1,
        fallback_count=0,
        ttft_ms=12.5,
    )
    await tracker.track_success(
        request_id="req-1",
        caller_fingerprint="local-test:f3abf2a6cc4f",
        result=result,
        latency_ms=40.0,
    )
    assert await repo.count() == 1
    latest = repo.latest_sync()
    assert latest is not None
    assert latest.request_id == "req-1"
    assert latest.model == "deepseek-v4-pro"
    assert latest.prompt_tokens == 10
    assert latest.total_cost > 0
    # 确认未写入 prompt 字段（表结构本身就没有）
    assert latest.caller_fingerprint.startswith("local-test:")
