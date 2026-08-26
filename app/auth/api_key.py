"""
API Key 认证。

所属层：Infrastructure（auth）
职责：Bearer 校验；只比对 SHA-256，不存/不打明文 Key。
"""

from __future__ import annotations

import hashlib
import logging
import re

from app.core.config import AuthConfig
from app.core.exceptions import AuthenticationError

logger = logging.getLogger(__name__)

_BEARER_RE = re.compile(r"^\s*Bearer\s+(.+)$", re.IGNORECASE)


def hash_api_key(raw_key: str) -> str:
    """计算 API Key 的 SHA-256 hex。"""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def fingerprint_from_hash(key_hash: str) -> str:
    """调用方指纹：hash 前 12 位，避免日志泄露完整 hash。"""
    return key_hash[:12]


class ApiKeyAuthenticator:
    """
    为什么只存 hash：
    配置泄露时攻击者无法直接还原原始 Key（仍应轮换）。
    """

    def __init__(self, config: AuthConfig) -> None:
        self._enabled = config.enabled
        self._by_hash = {item.hash.lower(): item.name for item in config.keys}

    @property
    def enabled(self) -> bool:
        return self._enabled

    def authenticate(self, authorization: str | None) -> str:
        """
        校验 Authorization 头。

        返回 caller_fingerprint（非明文 Key）。
        auth.enabled=false 时返回 anonymous。
        """
        if not self._enabled:
            return "anonymous"

        if not authorization:
            raise AuthenticationError("missing authorization header")

        match = _BEARER_RE.match(authorization)
        if not match:
            raise AuthenticationError("authorization must be Bearer <api_key>")

        raw = match.group(1).strip()
        if not raw:
            raise AuthenticationError("empty api key")

        digest = hash_api_key(raw)
        name = self._by_hash.get(digest)
        if name is None:
            # 日志只打指纹，不打明文 Key
            logger.info(
                "auth failed fingerprint=%s",
                fingerprint_from_hash(digest),
            )
            raise AuthenticationError("invalid api key")

        fp = f"{name}:{fingerprint_from_hash(digest)}"
        logger.info("auth ok caller=%s", fp)
        return fp
