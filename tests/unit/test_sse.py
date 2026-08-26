"""SSE 编码单元测试。"""

from app.gateway.result import GatewayStreamChunk
from app.streaming.sse import chunk_to_openai_sse, format_sse_done


def test_chunk_to_openai_sse() -> None:
    frame = chunk_to_openai_sse(
        GatewayStreamChunk(
            id="chatcmpl-1",
            model="deepseek-v4-pro",
            delta="Hi",
            provider="fake",
            role="assistant",
        ),
        created=1,
    )
    assert frame.startswith("data: ")
    assert '"content": "Hi"' in frame or '"content":"Hi"' in frame
    assert '"model": "deepseek-v4-pro"' in frame or '"model":"deepseek-v4-pro"' in frame
    assert frame.endswith("\n\n")


def test_format_sse_done() -> None:
    assert format_sse_done() == "data: [DONE]\n\n"
