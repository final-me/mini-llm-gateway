"""
就绪检查。

所属层：Infrastructure（health）
职责：判断进程是否可对外服务（配置/依赖已装配）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class HealthChecker:
    """组合根把 app.state 快照注入，避免 Health 路由直接摸全局。"""

    ready: bool = False
    details: dict[str, Any] | None = None

    def liveness(self) -> dict[str, str]:
        return {"status": "live"}

    def readiness(self) -> tuple[bool, dict[str, Any]]:
        payload: dict[str, Any] = {"status": "ready" if self.ready else "not_ready"}
        if self.details:
            payload.update(self.details)
        return self.ready, payload

    def overall(self) -> dict[str, Any]:
        ok, ready_payload = self.readiness()
        return {
            "status": "ok" if ok else "degraded",
            "live": "live",
            "ready": ready_payload.get("status"),
        }
