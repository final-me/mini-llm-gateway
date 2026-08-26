"""
Phase 0 冒烟测试。

只验证包可导入、FastAPI 应用可创建。
业务行为在后续 Phase 覆盖。
"""

from fastapi.testclient import TestClient

from app.main import app


def test_app_import() -> None:
    assert app.title == "Mini LLM Gateway"


def test_health_ok() -> None:
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


def test_health_live_ready() -> None:
    with TestClient(app) as client:
        assert client.get("/health/live").status_code == 200
        ready = client.get("/health/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
