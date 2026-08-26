"""
流式响应处理器。

所属层：Infrastructure（streaming）
职责：消费 Gateway.stream → 转为 SSE 字节流；感知客户端断开并停止迭代。

取消传播：
- 谁创建：API 路由创建 StreamingResponse，驱动本 generator
- 谁等待：ASGI server 向客户端写响应
- 客户端断开后：停止向 Gateway 取下一 chunk；generator 关闭触发 Provider async with 释放连接
"""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator

from starlette.requests import Request

from app.core.exceptions import StreamInterruptedError
from app.core.types import ChatMessage
from app.gateway.context import GatewayContext
from app.gateway.orchestrator import LLMGateway
from app.gateway.result import GatewayStreamChunk
from app.streaming.sse import chunk_to_openai_sse, format_sse_done

logger = logging.getLogger(__name__)


async def stream_chat_sse(
    *,
    request: Request,
    gateway: LLMGateway,
    model: str,
    messages: list[ChatMessage],
    temperature: float | None,
    max_tokens: int | None,
    context: GatewayContext,
    prompt_ref: str | None = None,
    prompt_variables: dict[str, str] | None = None,
) -> AsyncIterator[str]:
    """
    产出 SSE 字符串帧。

    注意：业务 Retry/Fallback 边界在 Gateway；此处只做协议转换与断开检测。
    """
    created = int(time.time())
    sent_done = False
    try:
        async for chunk in gateway.stream(
            model=model,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            prompt_ref=prompt_ref,
            prompt_variables=prompt_variables,
            context=context,
        ):
            if await request.is_disconnected():
                logger.info(
                    "client disconnected, stop streaming request_id=%s",
                    context.request_id,
                )
                break

            yield chunk_to_openai_sse(chunk, created=created)

            if chunk.finish_reason is not None:
                yield format_sse_done()
                sent_done = True
                break
    except StreamInterruptedError:
        # 首段后上游失败：已禁止换模型；结束 SSE，不再把异常打成中途 500。
        logger.exception("stream interrupted after first text request_id=%s", context.request_id)
    except Exception:
        logger.exception("stream aborted request_id=%s", context.request_id)
        raise
    finally:
        # 正常完成、客户端断开或异常退出：确保补 [DONE]，避免 SDK 挂起。
        if not sent_done:
            yield format_sse_done()


def is_effective_text_chunk(chunk: GatewayStreamChunk) -> bool:
    """是否算「首段有效文本」。"""
    return bool(chunk.delta)
