"""
OpenAI 兼容 Provider 适配器。

所属层：Provider
职责：Internal Request → Transformer → HTTP → Transformer → Internal Response。
不负责：Router / Retry / Fallback / Prompt / Cost / Audit / FastAPI。
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import ProviderConfig
from app.core.exceptions import ProviderError
from app.providers.base import (
    ProviderRequest,
    ProviderResponse,
    ProviderStreamChunk,
)
from app.providers.openai import transformer

logger = logging.getLogger(__name__)


class OpenAIProvider:
    """
    调用 OpenAI 兼容 /v1/chat/completions 的 Adapter。

    为什么 Adapter 内不做 Retry：
    Retry/Fallback 属于 Gateway 编排策略；若 Adapter 自己重试，
    Router 与 Fallback 将无法统一控制整条调用链。
    """

    def __init__(
        self,
        *,
        name: str,
        config: ProviderConfig,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not config.base_url:
            raise ProviderError(
                f"provider '{name}' missing base_url",
                code="provider_config_error",
            )
        if not config.api_key:
            raise ProviderError(
                f"provider '{name}' missing api_key",
                code="provider_config_error",
            )

        self.name = name
        self._base_url = config.base_url.rstrip("/")
        self._api_key = config.api_key
        self._timeout = config.timeout
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=self._timeout.connect,
                read=self._timeout.read,
                write=self._timeout.read,
                pool=self._timeout.connect,
            )
        )

    async def aclose(self) -> None:
        """释放自建 HTTP 客户端；外部注入的 client 由调用方关闭。"""
        if self._owns_client:
            await self._client.aclose()

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        url = f"{self._base_url}/chat/completions"
        body = transformer.to_openai_chat_body(request)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        logger.info(
            "openai chat start provider=%s model=%s url=%s",
            self.name,
            request.model,
            url,
        )

        try:
            response = await self._client.post(url, json=body, headers=headers)
        except httpx.ConnectTimeout as exc:
            raise ProviderError(
                f"connect timeout talking to openai-compatible upstream: {url}",
                code="provider_connect_timeout",
            ) from exc
        except httpx.ReadTimeout as exc:
            raise ProviderError(
                f"read timeout talking to openai-compatible upstream: {url}",
                code="provider_read_timeout",
            ) from exc
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"tcp connect failed to openai-compatible upstream: {url}: {exc}",
                code="provider_connect_error",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"http error talking to openai-compatible upstream: {exc}",
                code="provider_http_error",
            ) from exc

        if response.status_code >= 400:
            # 不把 API Key 打进日志；body 可能含业务错误信息，便于联调。
            text = response.text[:2000]
            logger.info(
                "openai chat upstream error provider=%s status=%s body=%s",
                self.name,
                response.status_code,
                text,
            )
            # 429/5xx：瞬时，可 Retry/Fallback；其它 4xx：客户端/权限问题，不可重试。
            if response.status_code == 429 or response.status_code >= 500:
                code = "provider_upstream_error"
            else:
                code = "provider_client_error"
            raise ProviderError(
                f"upstream returned HTTP {response.status_code}: {text}",
                code=code,
            )

        try:
            payload: dict[str, Any] = response.json()
        except ValueError as exc:
            raise ProviderError(
                "upstream returned non-json body",
                code="provider_bad_response",
            ) from exc

        result = transformer.from_openai_chat_response(
            payload,
            provider_name=self.name,
            fallback_model=request.model,
        )
        logger.info(
            "openai chat ok provider=%s model=%s id=%s total_tokens=%s",
            self.name,
            result.model,
            result.id,
            result.usage.total_tokens,
        )
        return result

    async def stream(self, request: ProviderRequest) -> AsyncIterator[ProviderStreamChunk]:
        """
        OpenAI SSE 流式读取。

        取消时：async generator 被关闭 → 退出 async with → httpx 释放连接。
        """
        url = f"{self._base_url}/chat/completions"
        body = transformer.to_openai_chat_body(request.model_copy(update={"stream": True}))
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }

        logger.info(
            "openai stream start provider=%s model=%s url=%s",
            self.name,
            request.model,
            url,
        )

        try:
            async with self._client.stream("POST", url, json=body, headers=headers) as response:
                if response.status_code >= 400:
                    text = (await response.aread())[:2000].decode("utf-8", errors="replace")
                    if response.status_code == 429 or response.status_code >= 500:
                        code = "provider_upstream_error"
                    else:
                        code = "provider_client_error"
                    raise ProviderError(
                        f"upstream returned HTTP {response.status_code}: {text}",
                        code=code,
                    )

                async for line in response.aiter_lines():
                    if not line:
                        continue
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data:
                        continue
                    if data == "[DONE]":
                        break
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError as exc:
                        raise ProviderError(
                            f"invalid stream json: {data[:200]}",
                            code="provider_bad_response",
                        ) from exc

                    chunk = transformer.from_openai_stream_payload(
                        payload,
                        provider_name=self.name,
                        fallback_model=request.model,
                    )
                    if chunk is not None:
                        yield chunk
        except ProviderError:
            raise
        except httpx.ConnectTimeout as exc:
            raise ProviderError(
                f"connect timeout talking to openai-compatible upstream: {url}",
                code="provider_connect_timeout",
            ) from exc
        except httpx.ReadTimeout as exc:
            raise ProviderError(
                f"read timeout talking to openai-compatible upstream: {url}",
                code="provider_read_timeout",
            ) from exc
        except httpx.ConnectError as exc:
            raise ProviderError(
                f"tcp connect failed to openai-compatible upstream: {url}: {exc}",
                code="provider_connect_error",
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                f"http error talking to openai-compatible upstream: {exc}",
                code="provider_http_error",
            ) from exc
