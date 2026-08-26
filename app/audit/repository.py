"""
Audit Repository（SQLite）。

所属层：Persistence
职责：落库审计记录；Gateway 禁止直接 sqlite3.connect。
"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
from pathlib import Path

from app.audit.models import AuditRecord

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL,
    caller_fingerprint TEXT,
    model TEXT NOT NULL,
    provider TEXT NOT NULL,
    upstream_model TEXT,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    input_cost REAL NOT NULL DEFAULT 0,
    output_cost REAL NOT NULL DEFAULT 0,
    total_cost REAL NOT NULL DEFAULT 0,
    ttft_ms REAL,
    latency_ms REAL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    fallback_count INTEGER NOT NULL DEFAULT 0,
    fallback_from TEXT,
    fallback_to TEXT,
    status TEXT NOT NULL,
    error_type TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_request_id ON audit_logs(request_id);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON audit_logs(created_at);
"""


class AuditRepository:
    """
    SQLite 实现。

    写操作放到线程池，避免阻塞事件循环。
    后续可替换为 PostgreSQL，而不改 Gateway。
    """

    def __init__(self, sqlite_path: str | Path) -> None:
        self._path = Path(sqlite_path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    def save_sync(self, record: AuditRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO audit_logs (
                    request_id, caller_fingerprint, model, provider, upstream_model,
                    prompt_tokens, completion_tokens, total_tokens,
                    input_cost, output_cost, total_cost,
                    ttft_ms, latency_ms,
                    retry_count, fallback_count, fallback_from, fallback_to,
                    status, error_type, created_at
                ) VALUES (
                    ?, ?, ?, ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?, ?, ?,
                    ?, ?, ?
                )
                """,
                (
                    record.request_id,
                    record.caller_fingerprint,
                    record.model,
                    record.provider,
                    record.upstream_model,
                    record.prompt_tokens,
                    record.completion_tokens,
                    record.total_tokens,
                    record.input_cost,
                    record.output_cost,
                    record.total_cost,
                    record.ttft_ms,
                    record.latency_ms,
                    record.retry_count,
                    record.fallback_count,
                    record.fallback_from,
                    record.fallback_to,
                    record.status,
                    record.error_type,
                    record.created_at.isoformat(),
                ),
            )
            conn.commit()

    async def save(self, record: AuditRecord) -> None:
        await asyncio.to_thread(self.save_sync, record)

    def count_sync(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS c FROM audit_logs").fetchone()
            return int(row["c"] if row else 0)

    async def count(self) -> int:
        return await asyncio.to_thread(self.count_sync)

    def latest_sync(self) -> AuditRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 1").fetchone()
            if row is None:
                return None
            return AuditRecord(
                request_id=row["request_id"],
                caller_fingerprint=row["caller_fingerprint"],
                model=row["model"],
                provider=row["provider"],
                upstream_model=row["upstream_model"],
                prompt_tokens=row["prompt_tokens"],
                completion_tokens=row["completion_tokens"],
                total_tokens=row["total_tokens"],
                input_cost=row["input_cost"],
                output_cost=row["output_cost"],
                total_cost=row["total_cost"],
                ttft_ms=row["ttft_ms"],
                latency_ms=row["latency_ms"],
                retry_count=row["retry_count"],
                fallback_count=row["fallback_count"],
                fallback_from=row["fallback_from"],
                fallback_to=row["fallback_to"],
                status=row["status"],
                error_type=row["error_type"],
            )


class NoopAuditRepository:
    """audit.enabled=false 时使用。"""

    async def save(self, record: AuditRecord) -> None:
        logger.debug("audit noop skip request_id=%s", record.request_id)

    async def count(self) -> int:
        return 0
