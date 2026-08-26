"""
Prompt 模板渲染。

所属层：Domain（prompt）
职责：{{var}} 变量替换；缺变量时报错。
"""

from __future__ import annotations

import re

from app.core.exceptions import GatewayError

_VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}")


class PromptRenderError(GatewayError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="prompt_render_error")


def render_template(template: str, variables: dict[str, str] | None = None) -> str:
    """
    将 {{name}} 替换为 variables[name]。

    未提供的变量：抛 PromptRenderError。
    """
    vars_map = variables or {}

    def _replace(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in vars_map:
            raise PromptRenderError(f"missing prompt variable: {name}")
        return str(vars_map[name])

    return _VAR_PATTERN.sub(_replace, template)
