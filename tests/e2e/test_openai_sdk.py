"""
E2E：通过本机临时 uvicorn + OpenAI SDK 验收兼容性。

所属层：测试（不进入业务分层）
默认 API Key：sk-test（与 config/gateway.yaml 中 hash 对应）
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator

import httpx
import pytest
import uvicorn
from openai import OpenAI

from app.main import app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def gateway_base_url() -> Iterator[str]:
    port = _free_port()
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        lifespan="on",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15
    last_error: Exception | None = None
    while time.time() < deadline:
        if server.started:
            try:
                response = httpx.get(f"{base}/health/live", timeout=1.0)
                if response.status_code == 200:
                    break
            except Exception as exc:  # noqa: BLE001 - 启动探测允许任意瞬时失败
                last_error = exc
        time.sleep(0.05)
    else:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError(f"uvicorn failed to start: {last_error}")

    try:
        yield base
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@pytest.fixture(scope="module")
def openai_client(gateway_base_url: str) -> OpenAI:
    return OpenAI(
        api_key="sk-test",
        base_url=f"{gateway_base_url}/v1",
    )


def test_e2e_health(gateway_base_url: str) -> None:
    live = httpx.get(f"{gateway_base_url}/health/live", timeout=5.0)
    ready = httpx.get(f"{gateway_base_url}/health/ready", timeout=5.0)
    assert live.status_code == 200
    assert ready.status_code == 200
    assert ready.json()["status"] == "ready"


def test_e2e_openai_sdk_chat(openai_client: OpenAI) -> None:
    response = openai_client.chat.completions.create(
        model="deepseek-v4-pro",
        messages=[{"role": "user", "content": "Hello"}],
    )
    assert response.model == "deepseek-v4-pro"
    assert response.choices[0].message.content == "fake-response:Hello"


def test_e2e_openai_sdk_stream(openai_client: OpenAI) -> None:
    stream = openai_client.chat.completions.create(
        model="deepseek-v4-pro",
        messages=[{"role": "user", "content": "Hello"}],
        stream=True,
    )
    parts: list[str] = []
    for chunk in stream:
        delta = chunk.choices[0].delta
        if delta and delta.content:
            parts.append(delta.content)
    assert "".join(parts) == "fake-response:Hello"
