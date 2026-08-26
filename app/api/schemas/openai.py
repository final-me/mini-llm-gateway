"""
OpenAI Chat Completions 兼容 Schema。

所属层：API
职责：描述 HTTP 请求/响应形状；不做业务编排。
"""

from typing import Any, Literal

from pydantic import BaseModel, Field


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
    messages: list[ChatMessageSchema] = Field(min_length=1)
    stream: bool = False
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)
    response_format: ResponseFormatSchema | None = None

    # 兼容 OpenAI SDK 可能附带的其它字段，避免因未知字段直接 422。
    model_config = {"extra": "allow"}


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
