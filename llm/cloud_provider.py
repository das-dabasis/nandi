"""OpenAI-compatible cloud LLM provider."""

from __future__ import annotations

import logging
import os

import requests

from .base_provider import LLMProvider, LLMRequest, LLMResponse
from ..system_identity import build_system_instructions
from ..config import get_setting


class OpenAICompatibleCloudProvider(LLMProvider):
    """Cloud LLM provider backed by an OpenAI-compatible chat completion API."""

    provider_name = "openai-compatible"

    def __init__(
        self,
        *,
        logger: logging.Logger,
        api_key: str | None = None,
        api_base: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self._logger = logger
        self._api_key = api_key or os.getenv("OPENAI_API_KEY", "")
        self._api_base = api_base or get_setting("GENIE_CLOUD_API_BASE", "https://api.openai.com/v1")
        self._model_name = model_name or get_setting("GENIE_CLOUD_MODEL", "gpt-4o-mini")
        self._timeout_seconds = timeout_seconds or float(get_setting("GENIE_CLOUD_TIMEOUT", "25"))
        self.last_error_kind: str | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key)

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        self.last_error_kind = None
        if not self._api_key:
            self.last_error_kind = "missing_key"
            return None

        memory_block = "\n".join(f"- {hit.title}: {hit.content}" for hit in request.memory_hits[:5]) or "- none"
        payload = {
            "model": self._model_name,
            "messages": [
                {
                    "role": "system",
                    "content": build_system_instructions(
                        "Answer directly and concisely. Match the user's language when practical."
                    ),
                },
                {
                    "role": "user",
                    "content": "\n".join(
                        [
                            f"Reply language: {request.preferred_language}",
                            "Recent session context:",
                            request.session_context or "(empty)",
                            "Relevant memory hits:",
                            memory_block,
                            "User request:",
                            request.user_text,
                            "If a local draft is present, improve it only when necessary.",
                            request.local_draft or "(no local draft)",
                        ]
                    ),
                },
            ],
        }
        try:
            response = requests.post(
                f"{self._api_base.rstrip('/')}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self._timeout_seconds,
            )
            response.raise_for_status()
        except requests.HTTPError as exc:
            status = exc.response.status_code if exc.response is not None else None
            self.last_error_kind = "authentication" if status in {401, 403} else "request"
            self._logger.info("Cloud LLM request failed with HTTP status %s.", status)
            return None
        except requests.RequestException as exc:
            self.last_error_kind = "connection"
            self._logger.info("Cloud LLM connection failed: %s", type(exc).__name__)
            return None

        try:
            data = response.json()
        except ValueError:
            self.last_error_kind = "invalid_response"
            return None
        choices = data.get("choices", [])
        if not choices:
            self.last_error_kind = "empty_response"
            return None
        message = choices[0].get("message", {})
        text = str(message.get("content", "")).strip()
        if not text:
            self.last_error_kind = "empty_response"
            return None
        return LLMResponse(
            text=text,
            provider_name=self.provider_name,
            model_name=self._model_name,
            confidence_score=0.8,
            metadata={"api_base": self._api_base,
                      "actual_model": data.get("model") if isinstance(data.get("model"), str) else None,
                      "usage": data.get("usage") if isinstance(data.get("usage"), dict) else None},
        )
