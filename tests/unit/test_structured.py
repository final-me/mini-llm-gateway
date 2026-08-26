"""Structured Output 解析/校验单元测试。"""

import pytest

from app.core.exceptions import StructuredOutputError
from app.structured.parser import parse_json_content
from app.structured.validator import validate_structured_content


def test_parse_json_plain() -> None:
    assert parse_json_content('{"a": 1}') == {"a": 1}


def test_parse_json_fence() -> None:
    assert parse_json_content('```json\n{"a": 1}\n```') == {"a": 1}


def test_parse_json_invalid() -> None:
    with pytest.raises(StructuredOutputError):
        parse_json_content("not-json")


def test_validate_json_object() -> None:
    data = validate_structured_content(
        '{"ok": true}',
        {"type": "json_object"},
    )
    assert data == {"ok": True}


def test_validate_json_schema_ok() -> None:
    fmt = {
        "type": "json_schema",
        "json_schema": {
            "name": "echo",
            "schema": {
                "type": "object",
                "properties": {
                    "echo": {"type": "string"},
                    "ok": {"type": "boolean"},
                },
                "required": ["echo", "ok"],
            },
        },
    }
    data = validate_structured_content(
        '{"echo": "hi", "ok": true}',
        fmt,
    )
    assert data["echo"] == "hi"


def test_validate_json_schema_missing_required() -> None:
    fmt = {
        "type": "json_schema",
        "json_schema": {
            "name": "echo",
            "schema": {
                "type": "object",
                "properties": {"echo": {"type": "string"}},
                "required": ["echo"],
            },
        },
    }
    with pytest.raises(StructuredOutputError):
        validate_structured_content('{"ok": true}', fmt)
