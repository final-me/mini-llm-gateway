"""
Chat Completions 路由。

所属层：API
职责：Auth → 调 Gateway → JSON/SSE；不做限流/熔断/重试实现。
"""

import time
import uuid

from fastapi import APIRouter, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from app.api.schemas.openai import (
    ChatCompletionChoice,
    ChatCompletionMessage,
    ChatCompletionRequest,
    ChatCompletionResponse,
    ChatCompletionUsage,
)
from app.auth.api_key import ApiKeyAuthenticator
from app.core.exceptions import (
    AuthenticationError,
    GatewayError,
    ModelNotAllowedError,
    RateLimitExceededError,
    StructuredOutputError,
)
from app.core.types import ChatMessage
from app.gateway.context import GatewayContext
from app.gateway.orchestrator import LLMGateway
from app.prompt.bundle import PromptBundleNotFoundError
from app.prompt.render import PromptRenderError
from app.prompt.templates import PromptTemplateNotFoundError
from app.streaming.handler import stream_chat_sse

router = APIRouter(prefix="/v1", tags=["chat"])


def _get_gateway(request: Request) -> LLMGateway:
    gateway = getattr(request.app.state, "gateway", None)
    if gateway is None:
        raise RuntimeError("gateway is not initialized on app.state")
    return gateway


def _get_auth(request: Request) -> ApiKeyAuthenticator:
    auth = getattr(request.app.state, "auth", None)
    if auth is None:
        raise RuntimeError("auth is not initialized on app.state")
    return auth


@router.post("/chat/completions", response_model=None)
async def create_chat_completion(
    body: ChatCompletionRequest,
    request: Request,
    response: Response,
    authorization: str | None = Header(default=None),
):
    gateway = _get_gateway(request)
    auth = _get_auth(request)

    try:
        caller = auth.authenticate(authorization)
    except AuthenticationError as exc:
        raise HTTPException(
            status_code=401,
            detail={"message": exc.message, "type": exc.code, "code": exc.code},
        ) from exc

    messages = [ChatMessage(role=m.role, content=m.content) for m in body.messages]
    context = GatewayContext(
        request_id=f"req-{uuid.uuid4().hex[:12]}",
        caller_fingerprint=caller,
    )
    response.headers["X-Request-Id"] = context.request_id

    if body.stream:
        if body.response_format and body.response_format.type not in (
            None,
            "text",
        ):
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "response_format is not supported with stream=true",
                    "type": "structured_stream_conflict",
                    "code": "structured_stream_conflict",
                },
            )
        generator = stream_chat_sse(
            request=request,
            gateway=gateway,
            model=body.model,
            messages=messages,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            prompt_ref=body.prompt_ref,
            prompt_variables=body.prompt_variables,
            context=context,
        )
        return StreamingResponse(
            generator,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Request-Id": context.request_id,
            },
        )

    response_format = None
    if body.response_format is not None:
        response_format = body.response_format.model_dump(exclude_none=True, by_alias=True)

    try:
        result = await gateway.chat(
            model=body.model,
            messages=messages,
            temperature=body.temperature,
            max_tokens=body.max_tokens,
            response_format=response_format,
            prompt_ref=body.prompt_ref,
            prompt_variables=body.prompt_variables,
            context=context,
        )
    except ModelNotAllowedError as exc:
        raise HTTPException(
            status_code=404,
            detail={"message": exc.message, "type": exc.code, "code": exc.code},
        ) from exc
    except (
        PromptBundleNotFoundError,
        PromptTemplateNotFoundError,
        PromptRenderError,
    ) as exc:
        raise HTTPException(
            status_code=400,
            detail={"message": exc.message, "type": exc.code, "code": exc.code},
        ) from exc
    except StructuredOutputError as exc:
        raise HTTPException(
            status_code=422,
            detail={"message": exc.message, "type": exc.code, "code": exc.code},
        ) from exc
    except RateLimitExceededError as exc:
        raise HTTPException(
            status_code=429,
            detail={"message": exc.message, "type": exc.code, "code": exc.code},
        ) from exc
    except GatewayError as exc:
        raise HTTPException(
            status_code=502,
            detail={"message": exc.message, "type": exc.code, "code": exc.code},
        ) from exc

    return ChatCompletionResponse(
        id=result.id,
        created=int(time.time()),
        model=result.model,
        choices=[
            ChatCompletionChoice(
                index=0,
                message=ChatCompletionMessage(content=result.content),
                finish_reason=result.finish_reason,
            )
        ],
        usage=ChatCompletionUsage(
            prompt_tokens=result.usage.prompt_tokens,
            completion_tokens=result.usage.completion_tokens,
            total_tokens=result.usage.total_tokens,
        ),
        provider=result.provider,
    )
