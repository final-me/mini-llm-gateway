"""
Mini LLM Gateway 应用入口。

所属层：Infrastructure / 组合根（composition root）
职责：加载配置、装配 Auth / RateLimit / CircuitBreaker / Usage / Gateway。

启动：
    uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import chat_completions, health
from app.audit.repository import AuditRepository, NoopAuditRepository
from app.auth.api_key import ApiKeyAuthenticator
from app.core.config import load_gateway_config
from app.gateway.orchestrator import LLMGateway
from app.health.checker import HealthChecker
from app.prompt.bundle import PromptBundleRegistry
from app.prompt.templates import PromptTemplateRegistry
from app.providers.factory import aclose_providers, create_providers
from app.resilience.circuit_breaker import create_circuit_breaker
from app.resilience.rate_limiter import create_rate_limiter_from_gateway
from app.routing.router import ModelRouter
from app.usage.tracker import UsageTracker


@asynccontextmanager
async def lifespan(app: FastAPI):
    config = load_gateway_config()
    providers = create_providers(config)
    router = ModelRouter.from_config(config)
    prompts = PromptBundleRegistry.from_config(config)
    prompt_templates = PromptTemplateRegistry.from_config(config)
    auth = ApiKeyAuthenticator(config.auth)
    rate_limiter = create_rate_limiter_from_gateway(config)
    circuit_breaker = create_circuit_breaker(config.circuit_breaker)
    audit_repo = (
        AuditRepository(config.audit.sqlite_path) if config.audit.enabled else NoopAuditRepository()
    )
    usage_tracker = UsageTracker(repository=audit_repo, models=config.models)

    app.state.config = config
    app.state.providers = providers
    app.state.router = router
    app.state.prompts = prompts
    app.state.prompt_templates = prompt_templates
    app.state.auth = auth
    app.state.rate_limiter = rate_limiter
    app.state.circuit_breaker = circuit_breaker
    app.state.audit_repository = audit_repo
    app.state.usage_tracker = usage_tracker
    app.state.health = HealthChecker(
        ready=True,
        details={
            "providers": sorted(providers.keys()),
            "auth_enabled": auth.enabled,
            "audit_enabled": config.audit.enabled,
        },
    )
    app.state.gateway = LLMGateway(
        providers=providers,
        router=router,
        retry=config.retry,
        fallback=config.fallback,
        prompts=prompts,
        prompt_templates=prompt_templates,
        rate_limiter=rate_limiter,
        circuit_breaker=circuit_breaker,
        usage_tracker=usage_tracker,
    )
    try:
        yield
    finally:
        app.state.health = HealthChecker(ready=False)
        await aclose_providers(providers)


app = FastAPI(
    title="Mini LLM Gateway",
    version="0.1.0",
    description="OpenAI-compatible Mini LLM Gateway",
    lifespan=lifespan,
)

app.include_router(health.router)
app.include_router(chat_completions.router)
