"""Prompt 包。"""

from app.prompt.bundle import PromptBundleRegistry
from app.prompt.injector import inject_prompt_bundle

__all__ = ["PromptBundleRegistry", "inject_prompt_bundle"]
