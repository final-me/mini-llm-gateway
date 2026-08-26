"""
Chat Completions 集成测试：API → Auth → Gateway → FakeProvider。
"""

import json

from fastapi.testclient import TestClient

from app.main import app
from tests.conftest import AUTH_HEADERS


def test_chat_completions_ok() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            headers=AUTH_HEADERS,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": False,
            },
        )
    assert response.status_code == 200
    data = response.json()
    assert data["object"] == "chat.completion"
    assert data["model"] == "deepseek-v4-pro"
    assert data["choices"][0]["message"]["content"] == "fake-response:Hello"
    assert data["provider"] == "fake"


def test_chat_completions_unauthorized() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "authentication_error"


def test_chat_completions_stream_ok() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            headers=AUTH_HEADERS,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": True,
            },
        )
    assert response.status_code == 200
    assert "text/event-stream" in response.headers["content-type"]
    body = response.text
    assert "data: " in body
    assert "data: [DONE]" in body

    contents: list[str] = []
    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        data = line[6:]
        if data == "[DONE]":
            continue
        payload = json.loads(data)
        delta = payload["choices"][0]["delta"]
        if "content" in delta:
            contents.append(delta["content"])
    assert "".join(contents) == "fake-response:Hello"


def test_chat_completions_model_not_allowed() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            headers=AUTH_HEADERS,
            json={
                "model": "gpt-4o-mini",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "model_not_allowed"


def test_chat_completions_json_object() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            headers=AUTH_HEADERS,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "Hello"}],
                "response_format": {"type": "json_object"},
            },
        )
    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    data = json.loads(content)
    assert data["echo"] == "Hello"
    assert data["ok"] is True


def test_chat_completions_structured_with_stream_rejected() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            headers=AUTH_HEADERS,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": True,
                "response_format": {"type": "json_object"},
            },
        )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "structured_stream_conflict"


def test_chat_completions_writes_audit() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/v1/chat/completions",
            headers=AUTH_HEADERS,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "AuditMe"}],
            },
        )
        assert response.status_code == 200
        repo = client.app.state.audit_repository
        # 至少有一条审计（可能与其它测试共享同一 sqlite 文件）
        assert repo.count_sync() >= 1
        latest = repo.latest_sync()
        assert latest is not None
        assert latest.model == "deepseek-v4-pro"
        assert latest.status == "success"
