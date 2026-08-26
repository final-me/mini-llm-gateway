"""
LLM Gateway 编排器。

所属层：Gateway
职责：RateLimit → Router → Prompt → CircuitBreaker → Retry/Fallback → Provider。
鉴权在 API 层完成；计费/落库后续 Phase。
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator

from app.core.config import FallbackConfig, RetryConfig
from app.core.exceptions import ProviderError, StreamInterruptedError
from app.core.types import ChatMessage
from app.gateway.context import GatewayContext
from app.gateway.result import GatewayChatResult, GatewayStreamChunk
from app.prompt.bundle import PromptBundleRegistry
from app.prompt.injector import inject_prompt_bundle
from app.prompt.templates import PromptTemplateRegistry
from app.providers.base import LLMProvider, ProviderRequest
from app.resilience.circuit_breaker import CircuitBreaker, NoopCircuitBreaker
from app.resilience.errors import is_fallback_eligible, is_retryable
from app.resilience.fallback import resolve_candidates
from app.resilience.rate_limiter import NoopRateLimiter, RateLimiter
from app.resilience.retry import RetryExecutor
from app.routing.router import ModelRouter, RouteDecision
from app.structured.validator import validate_structured_content
from app.usage.tracker import UsageTracker

logger = logging.getLogger(__name__)


class LLMGateway:
    """
    核心编排入口。

    Streaming 一旦已经发送第一个有效 chunk，就不能再执行 fallback。
    """

    def __init__(
        self,
        *,
        providers: dict[str, LLMProvider],
        router: ModelRouter,
        retry: RetryConfig | None = None,
        fallback: FallbackConfig | None = None,
        retry_executor: RetryExecutor | None = None,
        prompts: PromptBundleRegistry | None = None,
        prompt_templates: PromptTemplateRegistry | None = None,
        rate_limiter: RateLimiter | None = None,
        circuit_breaker: CircuitBreaker | None = None,
        usage_tracker: UsageTracker | None = None,
    ) -> None:
        self._providers = providers
        self._router = router
        self._fallback = fallback or FallbackConfig()
        self._retry = retry or RetryConfig()
        self._retry_executor = retry_executor or RetryExecutor(self._retry)
        self._prompts = prompts
        self._prompt_templates = prompt_templates
        self._rate_limiter = rate_limiter or NoopRateLimiter()
        self._breaker = circuit_breaker or NoopCircuitBreaker()
        self._usage = usage_tracker

    async def chat(
        self,
        *,
        model: str,
        messages: list[ChatMessage],
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict | None = None,
        prompt_ref: str | None = None,
        prompt_variables: dict[str, str] | None = None,
        context: GatewayContext | None = None,
    ) -> GatewayChatResult:
        # 按模型独立限流（验收要求）
        limit_key = model
        await self._rate_limiter.acquire(limit_key)
        started = time.perf_counter()
        try:
            result = await self._chat_unlocked(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
                prompt_ref=prompt_ref,
                prompt_variables=prompt_variables,
                context=context,
            )
            if self._usage is not None and context is not None:
                await self._usage.track_success(
                    request_id=context.request_id,
                    caller_fingerprint=context.caller_fingerprint,
                    result=result,
                    latency_ms=(time.perf_counter() - started) * 1000,
                )
            return result
        except Exception as exc:
            if self._usage is not None and context is not None:
                await self._usage.track_failure(
                    request_id=context.request_id,
                    caller_fingerprint=context.caller_fingerprint,
                    model=model,
                    error=exc,
                    latency_ms=(time.perf_counter() - started) * 1000,
                )
            raise
        finally:
            await self._rate_limiter.release(limit_key)

    async def _chat_unlocked(
        self,
        *,
        model: str,
        messages: list[ChatMessage],
        temperature: float | None,
        max_tokens: int | None,
        response_format: dict | None,
        prompt_ref: str | None,
        prompt_variables: dict[str, str] | None,
        context: GatewayContext | None,
    ) -> GatewayChatResult:
        _ = context
        decision, candidates = self._resolve_candidates(model)
        messages = self._apply_prompts(
            decision,
            messages,
            prompt_ref=prompt_ref,
            prompt_variables=prompt_variables,
        )
        total_retries = 0
        last_error: BaseException | None = None
        primary = candidates[0]
        started = time.perf_counter()

        for index, provider_name in enumerate(candidates):
            provider = self._require_provider(
                provider_name,
                index=index,
                candidates=candidates,
            )
            if provider is None:
                last_error = ProviderError(
                    f"provider not available: {provider_name}",
                    code="provider_not_available",
                )
                continue

            request = ProviderRequest(
                model=decision.upstream_model,
                messages=messages,
                stream=False,
                temperature=temperature,
                max_tokens=max_tokens,
                response_format=response_format,
            )

            async def _call_and_validate(
                p: LLMProvider = provider,
                r: ProviderRequest = request,
                pname: str = provider_name,
            ):
                self._breaker.before_call(pname)
                try:
                    response = await p.chat(r)
                except Exception:
                    self._breaker.record_failure(pname)
                    raise
                validate_structured_content(response.content, response_format)
                self._breaker.record_success(pname)
                return response

            try:
                response, retry_count = await self._retry_executor.run(_call_and_validate)
            except Exception as exc:
                last_error = exc
                if index < len(candidates) - 1 and is_fallback_eligible(exc):
                    logger.info(
                        "fallback after provider failure from=%s to=%s code=%s",
                        provider_name,
                        candidates[index + 1],
                        getattr(exc, "code", None),
                    )
                    continue
                raise

            total_retries += retry_count
            fallback_count = index
            return GatewayChatResult(
                id=response.id,
                model=decision.alias,
                content=response.content,
                finish_reason=response.finish_reason,
                usage=response.usage,
                provider=provider_name,
                upstream_model=decision.upstream_model,
                retry_count=total_retries,
                fallback_count=fallback_count,
                fallback_from=primary if fallback_count > 0 else None,
                fallback_to=provider_name if fallback_count > 0 else None,
                ttft_ms=(time.perf_counter() - started) * 1000,
            )

        assert last_error is not None
        raise last_error

    async def stream(
        self,
        *,
        model: str,
        messages: list[ChatMessage],
        temperature: float | None = None,
        max_tokens: int | None = None,
        prompt_ref: str | None = None,
        prompt_variables: dict[str, str] | None = None,
        context: GatewayContext | None = None,
    ) -> AsyncIterator[GatewayStreamChunk]:
        limit_key = model
        await self._rate_limiter.acquire(limit_key)
        started = time.perf_counter()
        completion_chars = 0
        last_provider = "unknown"
        upstream_model: str | None = None
        ttft_ms: float | None = None
        try:
            async for chunk in self._stream_unlocked(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                prompt_ref=prompt_ref,
                prompt_variables=prompt_variables,
                context=context,
            ):
                if chunk.delta:
                    completion_chars += len(chunk.delta)
                    if ttft_ms is None:
                        ttft_ms = (time.perf_counter() - started) * 1000
                last_provider = chunk.provider
                upstream_model = chunk.upstream_model
                yield chunk
            if self._usage is not None and context is not None:
                await self._usage.track_stream_success(
                    request_id=context.request_id,
                    caller_fingerprint=context.caller_fingerprint,
                    model=model,
                    provider=last_provider,
                    upstream_model=upstream_model,
                    completion_chars=completion_chars,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    ttft_ms=ttft_ms,
                )
        except Exception as exc:
            if self._usage is not None and context is not None:
                await self._usage.track_failure(
                    request_id=context.request_id,
                    caller_fingerprint=context.caller_fingerprint,
                    model=model,
                    provider=last_provider,
                    upstream_model=upstream_model,
                    error=exc,
                    latency_ms=(time.perf_counter() - started) * 1000,
                    ttft_ms=ttft_ms,
                )
            raise
        finally:
            await self._rate_limiter.release(limit_key)

    async def _stream_unlocked(
        self,
        *,
        model: str,
        messages: list[ChatMessage],
        temperature: float | None,
        max_tokens: int | None,
        prompt_ref: str | None,
        prompt_variables: dict[str, str] | None,
        context: GatewayContext | None,
    ) -> AsyncIterator[GatewayStreamChunk]:
        decision, candidates = self._resolve_candidates(model)
        messages = self._apply_prompts(
            decision,
            messages,
            prompt_ref=prompt_ref,
            prompt_variables=prompt_variables,
        )
        primary = candidates[0]
        last_error: BaseException | None = None
        started = time.perf_counter()
        ttft_logged = False

        for index, provider_name in enumerate(candidates):
            provider = self._providers.get(provider_name)
            if provider is None:
                last_error = ProviderError(
                    f"provider not available: {provider_name}",
                    code="provider_not_available",
                )
                if index < len(candidates) - 1 and is_fallback_eligible(last_error):
                    continue
                raise last_error

            max_attempts = max(1, self._retry.max_attempts)
            for attempt in range(1, max_attempts + 1):
                emitted_text = False
                request = ProviderRequest(
                    model=decision.upstream_model,
                    messages=messages,
                    stream=True,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                try:
                    self._breaker.before_call(provider_name)
                    role_sent = False
                    async for raw in provider.stream(request):
                        delta = raw.delta or ""
                        role = None
                        if delta and not role_sent:
                            role = "assistant"
                            role_sent = True
                        if delta and not ttft_logged:
                            ttft_ms = (time.perf_counter() - started) * 1000
                            logger.info(
                                "stream ttft_ms=%.2f alias=%s provider=%s request_id=%s",
                                ttft_ms,
                                decision.alias,
                                provider_name,
                                getattr(context, "request_id", None),
                            )
                            ttft_logged = True
                        if delta:
                            emitted_text = True

                        yield GatewayStreamChunk(
                            id=raw.id,
                            model=decision.alias,
                            delta=delta,
                            finish_reason=raw.finish_reason,
                            provider=provider_name,
                            upstream_model=decision.upstream_model,
                            role=role,
                        )
                    self._breaker.record_success(provider_name)
                    if index > 0:
                        logger.info(
                            "stream fallback success from=%s to=%s",
                            primary,
                            provider_name,
                        )
                    return
                except Exception as exc:
                    last_error = exc
                    if not emitted_text:
                        self._breaker.record_failure(provider_name)
                    if emitted_text:
                        logger.error(
                            "stream interrupted after first text; "
                            "retry/fallback forbidden provider=%s err=%s",
                            provider_name,
                            exc,
                        )
                        raise StreamInterruptedError(
                            f"stream interrupted after first token: {exc}"
                        ) from exc

                    if is_retryable(exc) and attempt < max_attempts:
                        logger.info(
                            "stream retry before first text attempt=%s/%s provider=%s",
                            attempt + 1,
                            max_attempts,
                            provider_name,
                        )
                        await self._retry_executor.wait_backoff(attempt)
                        continue

                    if index < len(candidates) - 1 and is_fallback_eligible(exc):
                        logger.info(
                            "stream fallback before first text from=%s to=%s",
                            provider_name,
                            candidates[index + 1],
                        )
                        break

                    raise

        assert last_error is not None
        raise last_error

    def _resolve_candidates(self, model: str):
        decision = self._router.resolve(model)
        candidates = resolve_candidates(
            candidates=decision.candidates,
            fallback=self._fallback,
        )
        if not candidates:
            raise ProviderError(
                f"no provider candidates for model '{model}'",
                code="routing_error",
            )
        return decision, candidates

    def _apply_prompts(
        self,
        decision: RouteDecision,
        messages: list[ChatMessage],
        *,
        prompt_ref: str | None,
        prompt_variables: dict[str, str] | None,
    ) -> list[ChatMessage]:
        """prompt_ref 优先于 bundle。"""
        if prompt_ref:
            if self._prompt_templates is None:
                raise ProviderError(
                    "prompt templates not configured",
                    code="prompt_template_not_found",
                )
            rendered = self._prompt_templates.build_messages(
                prompt_ref,
                variables=prompt_variables,
                extra_messages=messages,
            )
            logger.info(
                "prompt template applied alias=%s ref=%s",
                decision.alias,
                prompt_ref,
            )
            return rendered
        return self._apply_prompt_bundle(decision, messages)

    def _apply_prompt_bundle(
        self,
        decision: RouteDecision,
        messages: list[ChatMessage],
    ) -> list[ChatMessage]:
        if self._prompts is None:
            return messages
        name, bundle = self._prompts.resolve_for_model(
            model_bundle_name=decision.prompt_bundle,
        )
        if name:
            logger.info(
                "prompt bundle applied alias=%s bundle=%s",
                decision.alias,
                name,
            )
        return inject_prompt_bundle(messages, bundle)

    def _require_provider(
        self,
        provider_name: str,
        *,
        index: int,
        candidates: list[str],
    ) -> LLMProvider | None:
        provider = self._providers.get(provider_name)
        if provider is not None:
            return provider
        err = ProviderError(
            f"provider not available: {provider_name}",
            code="provider_not_available",
        )
        if index < len(candidates) - 1 and is_fallback_eligible(err):
            logger.info(
                "fallback skip missing provider from=%s to=%s",
                provider_name,
                candidates[index + 1],
            )
            return None
        raise err
