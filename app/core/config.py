"""
应用配置模型与加载器。

所属层：Infrastructure
职责：YAML → 环境变量展开 → Pydantic 校验 → 供组合根装配。
业务代码禁止到处直接读 YAML / os.environ。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator

_ENV_PATTERN = re.compile(r"\$\{([^}:]+)(?::([^}]*))?\}")


class TimeoutConfig(BaseModel):
    """HTTP 超时：必须区分连接超时与读取超时。"""

    connect: float = 5.0
    read: float = 60.0


class ProviderConfig(BaseModel):
    type: Literal["fake", "openai", "openai_responses", "anthropic_messages"]
    base_url: str | None = None
    api_key: str | None = None
    timeout: TimeoutConfig = Field(default_factory=TimeoutConfig)
    # 仅 fake：前 N 次 chat/stream 抛可重试错误，用于验收重试
    fail_times: int = 0


class ModelPriceConfig(BaseModel):
    """每 1M tokens 美元单价（后续 Cost 使用）。"""

    input: float = 0.0
    output: float = 0.0


class ModelRateLimitConfig(BaseModel):
    """单模型限流覆盖；未配置时使用全局 rate_limit。"""

    rpm: int | None = None
    max_concurrent: int | None = None


class ModelConfig(BaseModel):
    """
    模型别名配置。

    客户端只能请求 alias（如 fast），不能直接打上游模型名。
    """

    provider: str
    upstream_model: str
    enabled: bool = True
    price: ModelPriceConfig = Field(default_factory=ModelPriceConfig)
    # 可选：引用 prompts.bundles 中的名称
    prompt_bundle: str | None = None
    rate_limit: ModelRateLimitConfig | None = None


class PromptBundleConfig(BaseModel):
    """一套可复用的 Prompt 片段。"""

    system: str = ""
    business: str = ""


class PromptTemplateVersionConfig(BaseModel):
    """单个模板版本：支持 {{var}} 占位。"""

    system: str = ""
    user: str = ""


class PromptTemplateConfig(BaseModel):
    """具名模板及其版本集合。"""

    default_version: str | None = None
    versions: dict[str, PromptTemplateVersionConfig] = Field(default_factory=dict)


class PromptConfig(BaseModel):
    """
    Prompt 总配置。

    default_bundle：未在 model 上指定 prompt_bundle 时使用。
    templates：版本化模板（prompt_ref=name@version）。
    """

    default_bundle: str | None = None
    bundles: dict[str, PromptBundleConfig] = Field(default_factory=dict)
    templates: dict[str, PromptTemplateConfig] = Field(default_factory=dict)


class RetryBackoffConfig(BaseModel):
    type: Literal["exponential", "fixed"] = "exponential"
    base: float = 0.5
    max: float = 5.0


class RetryConfig(BaseModel):
    max_attempts: int = 3
    backoff: RetryBackoffConfig = Field(default_factory=RetryBackoffConfig)


class FallbackConfig(BaseModel):
    enabled: bool = False


class AuthKeyConfig(BaseModel):
    """单个 API Key：只存 SHA-256，不存明文。"""

    name: str
    # sha256 hex of raw api key
    hash: str


class AuthConfig(BaseModel):
    enabled: bool = False
    keys: list[AuthKeyConfig] = Field(default_factory=list)


class RateLimitConfig(BaseModel):
    enabled: bool = True
    rpm: int = 60
    max_concurrent: int = 20


class CircuitBreakerConfig(BaseModel):
    """
    进程内熔断配置。

    注意：多副本不共享状态，每实例独立 Open/Closed。
    """

    enabled: bool = True
    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    half_open_max_calls: int = 1


class AuditConfig(BaseModel):
    enabled: bool = True
    sqlite_path: str = "data/audit.sqlite3"


class GatewayConfig(BaseModel):
    """网关总配置。"""

    default_provider: str = "fake"
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)
    models: dict[str, ModelConfig] = Field(default_factory=dict)
    # alias -> 候选 provider 顺序（Phase 4 Fallback 会消费完整列表）
    routing: dict[str, list[str]] = Field(default_factory=dict)
    prompt: PromptConfig = Field(default_factory=PromptConfig)
    auth: AuthConfig = Field(default_factory=AuthConfig)
    rate_limit: RateLimitConfig = Field(default_factory=RateLimitConfig)
    circuit_breaker: CircuitBreakerConfig = Field(default_factory=CircuitBreakerConfig)
    audit: AuditConfig = Field(default_factory=AuditConfig)
    retry: RetryConfig = Field(default_factory=RetryConfig)
    fallback: FallbackConfig = Field(default_factory=FallbackConfig)

    @field_validator("providers")
    @classmethod
    def _ensure_fake_exists(cls, value: dict[str, ProviderConfig]) -> dict[str, ProviderConfig]:
        if "fake" not in value:
            value = {**value, "fake": ProviderConfig(type="fake")}
        return value


def expand_env(value: Any) -> Any:
    """递归展开 ${VAR} / ${VAR:default}。"""
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    if not isinstance(value, str):
        return value

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        default = match.group(2)
        env_val = os.environ.get(name)
        if env_val is not None and env_val != "":
            return env_val
        if default is not None:
            return default
        return ""

    return _ENV_PATTERN.sub(_replace, value)


def load_gateway_config(path: str | Path | None = None) -> GatewayConfig:
    """
    统一配置入口。

    路径优先级：
    1. 显式 path 参数
    2. 环境变量 GATEWAY_CONFIG
    3. 默认 config/gateway.yaml
    """
    config_path = Path(path or os.environ.get("GATEWAY_CONFIG") or "config/gateway.yaml")
    if not config_path.is_file():
        raise FileNotFoundError(f"gateway config not found: {config_path}")

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    data = expand_env(raw)
    config = GatewayConfig.model_validate(data)

    override = os.environ.get("GATEWAY_DEFAULT_PROVIDER")
    if override:
        config.default_provider = override.strip()
    return config
