#!/usr/bin/env python3
"""
验收脚本：覆盖双模型、流式、结构化、模板、可观测、重试、按模型限流。

用法（项目根目录）:
    uv run python scripts/verify_acceptance.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

AUTH = {"Authorization": "Bearer sk-test"}


def _ok(name: str, detail: str = "") -> None:
    suffix = f" — {detail}" if detail else ""
    print(f"[PASS] {name}{suffix}")


def _fail(name: str, detail: str) -> None:
    print(f"[FAIL] {name} — {detail}")
    raise AssertionError(f"{name}: {detail}")


def _audit_by_request_id(request_id: str) -> dict | None:
    db = ROOT / "data" / "audit.sqlite3"
    if not db.is_file():
        return None
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT * FROM audit_logs WHERE request_id = ? ORDER BY id DESC LIMIT 1",
            (request_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def main() -> int:
    failures = 0

    with TestClient(app) as client:
        # 1) 双模型非流式（Fake 路由模拟 Responses / Anthropic）
        for model, provider in (
            ("deepseek-v4-pro", "fake_responses"),
            ("deepseek-v4-flash", "fake_anthropic"),
        ):
            r = client.post(
                "/v1/chat/completions",
                headers=AUTH,
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": f"ping-{model}"}],
                },
            )
            if r.status_code != 200:
                _fail(f"dual-model {model}", f"status={r.status_code} body={r.text}")
                failures += 1
            else:
                data = r.json()
                if data.get("provider") != provider:
                    _fail(f"dual-model {model}", f"provider={data.get('provider')}")
                    failures += 1
                else:
                    _ok(f"dual-model {model}", f"provider={provider}")

        # 2) 流式 SSE
        r = client.post(
            "/v1/chat/completions",
            headers=AUTH,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "stream-me"}],
                "stream": True,
            },
        )
        if r.status_code != 200 or "text/event-stream" not in r.headers.get("content-type", ""):
            _fail("stream", f"status={r.status_code} ct={r.headers.get('content-type')}")
            failures += 1
        elif "data: [DONE]" not in r.text:
            _fail("stream", "missing [DONE]")
            failures += 1
        else:
            _ok("stream", "SSE + [DONE]")

        # 3) 结构化输出
        r = client.post(
            "/v1/chat/completions",
            headers=AUTH,
            json={
                "model": "deepseek-v4-flash",
                "messages": [{"role": "user", "content": "need-json"}],
                "response_format": {"type": "json_object"},
            },
        )
        if r.status_code != 200:
            _fail("structured", f"status={r.status_code} body={r.text}")
            failures += 1
        else:
            content = r.json()["choices"][0]["message"]["content"]
            try:
                obj = json.loads(content)
            except json.JSONDecodeError as exc:
                _fail("structured", f"not json: {exc}")
                failures += 1
            else:
                if obj.get("ok") is not True:
                    _fail("structured", f"unexpected payload={obj}")
                    failures += 1
                else:
                    _ok("structured", "json_object")

        # 4) 提示词版本引用
        r = client.post(
            "/v1/chat/completions",
            headers=AUTH,
            json={
                "model": "deepseek-v4-pro",
                "prompt_ref": "summarize@v2",
                "prompt_variables": {"lang": "zh", "text": "acceptance text"},
            },
        )
        if r.status_code != 200:
            _fail("prompt_ref", f"status={r.status_code} body={r.text}")
            failures += 1
        else:
            _ok("prompt_ref", "summarize@v2")

        # 5) 可观测：token + ttft/latency（审计库）
        r = client.post(
            "/v1/chat/completions",
            headers=AUTH,
            json={
                "model": "deepseek-v4-pro",
                "messages": [{"role": "user", "content": "observe-me"}],
            },
        )
        request_id = r.headers.get("X-Request-Id") or ""
        row = _audit_by_request_id(request_id) if request_id else None
        if r.status_code != 200 or not row:
            _fail("observability", f"status={r.status_code} request_id={request_id} row={row}")
            failures += 1
        elif not row.get("total_tokens") or row.get("latency_ms") is None:
            _fail("observability", f"incomplete audit={row}")
            failures += 1
        else:
            _ok(
                "observability",
                f"tokens={row['prompt_tokens']}/{row['completion_tokens']}/{row['total_tokens']} "
                f"ttft_ms={row.get('ttft_ms')} latency_ms={row.get('latency_ms')}",
            )

        # 6) 重试：fake_flaky 前 2 次失败，retry_count 应 >= 2
        r = client.post(
            "/v1/chat/completions",
            headers=AUTH,
            json={
                "model": "retry-demo",
                "messages": [{"role": "user", "content": "retry-please"}],
            },
        )
        request_id = r.headers.get("X-Request-Id") or ""
        row = _audit_by_request_id(request_id) if request_id else None
        if r.status_code != 200:
            _fail("retry", f"status={r.status_code} body={r.text}")
            failures += 1
        elif not row or int(row.get("retry_count") or 0) < 2:
            _fail("retry", f"expected retry_count>=2 got={row}")
            failures += 1
        else:
            _ok("retry", f"retry_count={row['retry_count']}")

        # 7) 按模型限流：rate-limit-demo rpm=2 → 第 3 次 429
        for i in range(2):
            r = client.post(
                "/v1/chat/completions",
                headers=AUTH,
                json={
                    "model": "rate-limit-demo",
                    "messages": [{"role": "user", "content": f"rl-{i}"}],
                },
            )
            if r.status_code != 200:
                _fail("rate-limit setup", f"i={i} status={r.status_code}")
                failures += 1
                break
        else:
            r = client.post(
                "/v1/chat/completions",
                headers=AUTH,
                json={
                    "model": "rate-limit-demo",
                    "messages": [{"role": "user", "content": "rl-overflow"}],
                },
            )
            if r.status_code != 429:
                _fail("rate-limit", f"expected 429 got {r.status_code} body={r.text}")
                failures += 1
            else:
                # 其它模型不受影响
                r2 = client.post(
                    "/v1/chat/completions",
                    headers=AUTH,
                    json={
                        "model": "deepseek-v4-flash",
                        "messages": [{"role": "user", "content": "still-ok"}],
                    },
                )
                if r2.status_code != 200:
                    _fail("rate-limit isolation", f"other model status={r2.status_code}")
                    failures += 1
                else:
                    _ok("rate-limit", "429 for rate-limit-demo; other model OK")

    if failures:
        print(f"\nAcceptance FAILED ({failures} checks)")
        return 1
    print("\nAcceptance PASSED (all checks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
