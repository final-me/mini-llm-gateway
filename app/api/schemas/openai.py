"""
OpenAI Chat Completions 兼容 Schema。

所属层：API
职责：描述 HTTP 请求/响应形状；不做业务编排。
"""

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, model_validator


class ChatMessageSchema(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    name: str | None = None


class JsonSchemaSpec(BaseModel):
    name: str
    # OpenAI 字段名为 schema；避免与 BaseModel.schema 方法阴影冲突。
    schema_: dict[str, Any] = Field(alias="schema")
    strict: bool | None = None
    description: str | None = None

    model_config = {"extra": "allow", "populate_by_name": True}


class ResponseFormatSchema(BaseModel):
    """OpenAI 兼容 response_format。"""

    type: Literal["text", "json_object", "json_schema"] = "text"
    json_schema: JsonSchemaSpec | None = None

    model_config = {"extra": "allow"}


class ChatCompletionRequest(BaseModel):
    model: str
    messages: list[ChatMessageSchema] = Field(default_factory=list)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)
    response_format: ResponseFormatSchema | None = None
    # 版本化模板引用，如 summarize@v1；与 messages 并存（模板在前）
    prompt_ref: str | None = None
    prompt_variables: dict[str, str] | None = None

    # 兼容 OpenAI SDK 可能附带的其它字段，避免因未知字段直接 422。
    model_config = {"extra": "allow"}

    @model_validator(mode="after")
    def _require_messages_or_prompt(self) -> Self:
        if not self.messages and not self.prompt_ref:
            raise ValueError("either messages or prompt_ref is required")
        return self


class ChatCompletionMessage(BaseModel):
    role: Literal["assistant"] = "assistant"
    content: str


class ChatCompletionChoice(BaseModel):
    index: int = 0
    message: ChatCompletionMessage
    finish_reason: str | None = "stop"


class ChatCompletionUsage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatCompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatCompletionChoice]
    usage: ChatCompletionUsage
    # 非 OpenAI 标准字段，便于调试；客户端可忽略。
    provider: str | None = None


class ErrorDetail(BaseModel):
    message: str
    type: str
    code: str | None = None
    param: Any | None = None


class ErrorResponse(BaseModel):
    error: ErrorDetail
