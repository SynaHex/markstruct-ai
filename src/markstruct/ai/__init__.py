"""Optional AI intelligence package for MarkStruct AI."""

from markstruct.ai.guardrails import build_task_prompt, parse_safe_ai_json, wrap_untrusted_content
from markstruct.ai.providers import (
    AIProviderError,
    GeminiProvider,
    OllamaProvider,
    OpenAIProvider,
    create_ai_provider,
)
from markstruct.ai.service import AIAssistantService

__all__ = [
    "AIAssistantService",
    "AIProviderError",
    "GeminiProvider",
    "OllamaProvider",
    "OpenAIProvider",
    "build_task_prompt",
    "create_ai_provider",
    "parse_safe_ai_json",
    "wrap_untrusted_content",
]
