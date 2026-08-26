"""
OpenAI Responses API 适配器。

所属层：Provider
职责：Internal Request → Transformer → HTTP /v1/responses → Internal Response。
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.core.config import ProviderConfig
from app.core.exceptions import ProviderError
from app.providers.base import ProviderRequest, ProviderResponse, ProviderStreamChunk
from app.providers.openai_responses import transformer

logger = logging.getLogger(__name__)


class OpenAIResponsesProvider:
    """调用 OpenAI / DeepSeek Responses API（POST /responses）。"""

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
        if self._owns_client:
            await self._client.aclose()

    def _url(self) -> str:
        if self._base_url.endswith("/v1"):
            return f"{self._base_url}/responses"
        return f"{self._base_url}/v1/responses"

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        url = self._url()
        body = transformer.to_responses_body(request)
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        logger.info(
            "responses chat start provider=%s model=%s url=%s",
            self.name,
            request.model,
            url,
        )
        payload = await self._post_json(url, body=body, headers=headers)
        result = transformer.from_responses_payload(
            payload,
            provider_name=self.name,
            fallback_model=request.model,
        )
        logger.info(
            "responses chat ok provider=%s model=%s id=%s total_tokens=%s",
            self.name,
            result.model,
            result.id,
            result.usage.total_tokens,
        )
        return result

    async def stream(self, request: ProviderRequest) -> AsyncIterator[ProviderStreamChunk]:
        url = self._url()
        body = transformer.to_responses_body(request.model_copy(update={"stream": True}))
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        }
        logger.info(
            "responses stream start provider=%s model=%s url=%s",
            self.name,
            request.model,
            url,
        )
        try:
            async with self._client.stream("POST", url, json=body, headers=headers) as response:
                await self._raise_for_status(response)
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        if data == "[DONE]":
                            break
                        continue
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError as exc:
                        raise ProviderError(
                            f"invalid responses stream json: {data[:200]}",
                            code="provider_bad_response",
                        ) from exc
                    chunk = transformer.from_responses_stream_event(
                        payload,
                        provider_name=self.name,
                        fallback_model=request.model,
                    )
                    if chunk is not None:
                        yield chunk
                        if chunk.finish_reason:
                            break
        except ProviderError:
            raise
        except httpx.HTTPError as exc:
            raise self._map_http_error(exc, url) from exc

    async def _post_json(
        self,
        url: str,
        *,
        body: dict[str, Any],
        headers: dict[str, str],
    ) -> dict[str, Any]:
        try:
            response = await self._client.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise self._map_http_error(exc, url) from exc
        await self._raise_for_status(response)
        try:
            return response.json()
        except ValueError as exc:
            raise ProviderError(
                "upstream returned non-json body",
                code="provider_bad_response",
            ) from exc

    async def _raise_for_status(self, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        if hasattr(response, "aread"):
            raw = await response.aread()
            if isinstance(raw, bytes):
                text = raw[:2000].decode("utf-8", errors="replace")
            else:
                text = str(raw)[:2000]
        else:
            text = response.text[:2000]
        logger.info(
            "responses upstream error provider=%s status=%s body=%s",
            self.name,
            response.status_code,
            text,
        )
        code = (
            "provider_upstream_error"
            if response.status_code == 429 or response.status_code >= 500
            else "provider_client_error"
        )
        raise ProviderError(
            f"upstream returned HTTP {response.status_code}: {text}",
            code=code,
        )

    def _map_http_error(self, exc: httpx.HTTPError, url: str) -> ProviderError:
        if isinstance(exc, httpx.ConnectTimeout):
            return ProviderError(
                f"connect timeout talking to responses upstream: {url}",
                code="provider_connect_timeout",
            )
        if isinstance(exc, httpx.ReadTimeout):
            return ProviderError(
                f"read timeout talking to responses upstream: {url}",
                code="provider_read_timeout",
            )
        if isinstance(exc, httpx.ConnectError):
            return ProviderError(
                f"tcp connect failed to responses upstream: {url}: {exc}",
                code="provider_connect_error",
            )
        return ProviderError(
            f"http error talking to responses upstream: {exc}",
            code="provider_http_error",
        )
