"""
结构化输出校验。

所属层：Domain（structured）
职责：json_object / json_schema 本地校验；不发 HTTP、不选 Provider。
"""

from __future__ import annotations

from typing import Any

from app.core.exceptions import StructuredOutputError
from app.structured.parser import parse_json_content


def validate_structured_content(
    content: str,
    response_format: dict[str, Any] | None,
) -> Any | None:
    """
    按 response_format 校验内容。

    - None / type=text：不校验，返回 None
    - json_object：必须是合法 JSON
    - json_schema：合法 JSON + 轻量 schema 校验
    """
    if not response_format:
        return None

    fmt_type = response_format.get("type") or "text"
    if fmt_type in ("text", None):
        return None

    data = parse_json_content(content)

    if fmt_type == "json_object":
        if not isinstance(data, (dict, list)):
            raise StructuredOutputError("json_object requires object or array root")
        return data

    if fmt_type == "json_schema":
        spec = response_format.get("json_schema") or {}
        schema = spec.get("schema")
        if not isinstance(schema, dict):
            raise StructuredOutputError("json_schema.schema must be an object")
        _validate_against_schema(data, schema, path="$")
        return data

    raise StructuredOutputError(f"unsupported response_format.type: {fmt_type}")


def _validate_against_schema(value: Any, schema: dict[str, Any], *, path: str) -> None:
    """
    轻量 JSON Schema 子集校验（不引入 jsonschema 依赖）。

    支持：type / properties / required / items / enum
    """
    expected_type = schema.get("type")
    if expected_type is not None and not _type_matches(value, expected_type):
        raise StructuredOutputError(
            f"schema type mismatch at {path}: expected {expected_type}, got {type(value).__name__}"
        )

    if "enum" in schema and value not in schema["enum"]:
        raise StructuredOutputError(f"schema enum mismatch at {path}")

    if expected_type == "object" or isinstance(value, dict):
        if not isinstance(value, dict):
            return
        required = schema.get("required") or []
        for key in required:
            if key not in value:
                raise StructuredOutputError(f"missing required field at {path}.{key}")
        properties = schema.get("properties") or {}
        for key, child_schema in properties.items():
            if key in value and isinstance(child_schema, dict):
                _validate_against_schema(value[key], child_schema, path=f"{path}.{key}")

    if expected_type == "array" or isinstance(value, list):
        if not isinstance(value, list):
            return
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for i, item in enumerate(value):
                _validate_against_schema(item, item_schema, path=f"{path}[{i}]")


def _type_matches(value: Any, expected: str | list[str]) -> bool:
    types = [expected] if isinstance(expected, str) else list(expected)
    for t in types:
        if t == "object" and isinstance(value, dict):
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "string" and isinstance(value, str):
            return True
        if t == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if t == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if t == "boolean" and isinstance(value, bool):
            return True
        if t == "null" and value is None:
            return True
    return False
