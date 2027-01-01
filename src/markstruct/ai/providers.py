"""Optional AI provider adapters (Ollama local, Google Gemini, OpenAI)."""

from __future__ import annotations

import os
from typing import Any

import httpx

from markstruct.ai.guardrails import SAFE_SYSTEM_PROMPT, build_task_prompt, parse_safe_ai_json
from markstruct.core.config import AppSettings
from markstruct.core.exceptions import MarkStructError
from markstruct.core.interfaces import BaseAIProvider
from markstruct.core.models import IntermediateDocument


class AIProviderError(MarkStructError):
    """Raised when an optional AI provider fails or is misconfigured."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="ai_provider_error")


def _extract_document_sample(document: IntermediateDocument) -> str:
    if document.source_text_snapshot:
        return document.source_text_snapshot
    parts: list[str] = []
    for block in document.blocks:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return "\n\n".join(parts)


class OllamaProvider(BaseAIProvider):
    """Local Ollama provider (no external network transmission)."""

    provider_name = "ollama"
    requires_external_network = False

    def __init__(
        self,
        *,
        base_url: str = "http://localhost:11434",
        model: str = "llama3.2",
        timeout_seconds: float = 30.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        try:
            with httpx.Client(timeout=2.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                return resp.status_code == 200
        except Exception:
            return False

    def analyze_document(
        self,
        document: IntermediateDocument,
        *,
        task: str,
    ) -> dict[str, Any]:
        prompt = build_task_prompt(task, _extract_document_sample(document))
        payload = {
            "model": self.model,
            "system": SAFE_SYSTEM_PROMPT,
            "prompt": prompt,
            "format": "json",
            "stream": False,
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(f"{self.base_url}/api/generate", json=payload)
                resp.raise_for_status()
                raw_text = str(resp.json().get("response", "{}"))
                return parse_safe_ai_json(raw_text)
        except Exception as exc:
            raise AIProviderError(f"Ollama request failed: {exc}") from exc


class GeminiProvider(BaseAIProvider):
    """Optional Google Gemini API provider (requires explicit user consent)."""

    provider_name = "gemini"
    requires_external_network = True

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = "gemini-2.0-flash",
        timeout_seconds: float = 30.0,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return bool(self.api_key.strip())

    def analyze_document(
        self,
        document: IntermediateDocument,
        *,
        task: str,
    ) -> dict[str, Any]:
        if not self.is_available():
            raise AIProviderError("GEMINI_API_KEY is not configured.")
        prompt = build_task_prompt(task, _extract_document_sample(document))
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )
        payload = {
            "system_instruction": {"parts": [{"text": SAFE_SYSTEM_PROMPT}]},
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json"},
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(
                    url,
                    params={"key": self.api_key},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                text = (
                    data["candidates"][0]["content"]["parts"][0]["text"]
                )
                return parse_safe_ai_json(str(text))
        except Exception as exc:
            raise AIProviderError(f"Gemini request failed: {exc}") from exc


class OpenAIProvider(BaseAIProvider):
    """Optional OpenAI API provider (requires explicit user consent)."""

    provider_name = "openai"
    requires_external_network = True

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = "gpt-4o-mini",
        timeout_seconds: float = 30.0,
    ) -> None:
        self.api_key = api_key if api_key is not None else os.getenv("OPENAI_API_KEY", "")
        self.model = model
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        return bool(self.api_key.strip())

    def analyze_document(
        self,
        document: IntermediateDocument,
        *,
        task: str,
    ) -> dict[str, Any]:
        if not self.is_available():
            raise AIProviderError("OPENAI_API_KEY is not configured.")
        prompt = build_task_prompt(task, _extract_document_sample(document))
        payload = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": SAFE_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                resp = client.post(
                    "https://api.openai.com/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                return parse_safe_ai_json(str(content))
        except Exception as exc:
            raise AIProviderError(f"OpenAI request failed: {exc}") from exc


def create_ai_provider(
    provider_name: str | None = None,
    *,
    settings: AppSettings | None = None,
) -> BaseAIProvider | None:
    """Instantiate an optional AI provider by name without importing heavy SDKs."""
    cfg = settings or AppSettings.from_env()
    name = (provider_name or cfg.ai_provider).strip().lower()
    if name == "ollama":
        return OllamaProvider(base_url=cfg.ollama_base_url, model=cfg.ollama_model)
    if name == "gemini":
        return GeminiProvider()
    if name == "openai":
        return OpenAIProvider()
    return None
