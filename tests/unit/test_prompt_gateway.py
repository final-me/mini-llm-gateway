"""Gateway Prompt 注入测试。"""

from pathlib import Path

import pytest

from app.core.config import load_gateway_config
from app.core.types import ChatMessage, TokenUsage
from app.gateway.orchestrator import LLMGateway
from app.prompt.bundle import PromptBundleRegistry
from app.providers.base import ProviderRequest, ProviderResponse
from app.routing.router import ModelRouter


class CaptureProvider:
    def __init__(self) -> None:
        self.name = "fake"
        self.last_messages: list[ChatMessage] = []

    async def chat(self, request: ProviderRequest) -> ProviderResponse:
        self.last_messages = list(request.messages)
        return ProviderResponse(
            id="id-1",
            model=request.model,
            content="ok",
            usage=TokenUsage(prompt_tokens=1, completion_tokens=1, total_tokens=2),
            provider=self.name,
        )


@pytest.mark.asyncio
async def test_gateway_injects_prompt_bundle() -> None:
    config = load_gateway_config(Path("config/gateway.yaml"))
    capture = CaptureProvider()
    gateway = LLMGateway(
        providers={"fake": capture, "fake_backup": CaptureProvider()},
        router=ModelRouter.from_config(config),
        prompts=PromptBundleRegistry.from_config(config),
        fallback=config.fallback,
        retry=config.retry,
    )
    await gateway.chat(
        model="fast",
        messages=[ChatMessage(role="user", content="Hello")],
    )
    assert capture.last_messages[0].role == "system"
    assert "Mini LLM Gateway" in capture.last_messages[0].content
    assert capture.last_messages[1].role == "system"
    assert capture.last_messages[-1].content == "Hello"
