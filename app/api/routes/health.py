"""
健康检查接口。

所属层：API
职责：暴露 live/ready/health；就绪细节来自 Infrastructure HealthChecker。
"""

from fastapi import APIRouter, Request, Response

from app.health.checker import HealthChecker

router = APIRouter(tags=["health"])


def _checker(request: Request) -> HealthChecker:
    checker = getattr(request.app.state, "health", None)
    if checker is None:
        return HealthChecker(ready=False)
    return checker


@router.get("/health")
async def health(request: Request) -> dict:
    return _checker(request).overall()


@router.get("/health/live")
async def live(request: Request) -> dict[str, str]:
    return _checker(request).liveness()


@router.get("/health/ready")
async def ready(request: Request, response: Response) -> dict:
    ok, payload = _checker(request).readiness()
    if not ok:
        response.status_code = 503
    return payload
