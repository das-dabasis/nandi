"""Ollama-compatible local LLM provider."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Callable, TYPE_CHECKING
from urllib.parse import urlsplit, urlunsplit

import requests

from .base_provider import LLMProvider, LLMRequest, LLMResponse
from ..system_identity import build_system_instructions
from ..config import get_setting

if TYPE_CHECKING:
    from ..local_models.ollama import OllamaProvider


@dataclass(frozen=True, slots=True)
class LocalLLMStatus:
    state: str
    endpoint: str
    model_name: str
    message: str
    available_models: tuple[str, ...] = ()


class OllamaLocalProvider(LLMProvider):
    """Local LLM provider backed by an Ollama-compatible HTTP API."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        logger: logging.Logger,
        endpoint: str | None = None,
        model_name: str | None = None,
        timeout_seconds: float | None = None,
        backend: OllamaProvider | None = None,
        on_success: Callable[[str], None] | None = None,
    ) -> None:
        self._logger = logger
        self._endpoint = endpoint or get_setting("GENIE_LOCAL_LLM_ENDPOINT", "http://127.0.0.1:11434/api/generate")
        self._model_name = model_name or get_setting("GENIE_LOCAL_LLM_MODEL", "gemma3:1b")
        self._timeout_seconds = timeout_seconds or float(get_setting("GENIE_LOCAL_LLM_TIMEOUT", "18"))
        self._backend = backend
        self._on_success = on_success
        self.last_error = ""

    @property
    def endpoint(self) -> str:
        return self._endpoint

    @property
    def model_name(self) -> str:
        return self._model_name

    def check_status(self) -> LocalLLMStatus:
        tags_endpoint = _build_tags_endpoint(self._endpoint)
        try:
            response = requests.get(tags_endpoint, timeout=min(self._timeout_seconds, 3.0))
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:
            return LocalLLMStatus(
                state="offline",
                endpoint=self._endpoint,
                model_name=self._model_name,
                message=f"Ollama is offline at {self._endpoint}: {exc}",
            )

        available_models = tuple(
            str(item.get("model") or item.get("name") or "").strip()
            for item in payload.get("models", [])
            if str(item.get("model") or item.get("name") or "").strip()
        )
        if _model_is_available(self._model_name, available_models):
            return LocalLLMStatus(
                state="online",
                endpoint=self._endpoint,
                model_name=self._model_name,
                available_models=available_models,
                message=f"Ollama is online. Model ready: {self._model_name}",
            )
        return LocalLLMStatus(
            state="model_missing",
            endpoint=self._endpoint,
            model_name=self._model_name,
            available_models=available_models,
            message=(
                f"Ollama is online but model {self._model_name} is not installed. "
                f"Run `ollama pull {self._model_name}` or `setup_genie_ollama.py`."
            ),
        )

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        prompt = _build_prompt(request)
        try:
            if self._backend is not None:
                text = self._backend.generate(self._model_name, prompt)
            else:
                response = requests.post(
                    self._endpoint,
                    json={"model": self._model_name, "prompt": prompt, "stream": False},
                    timeout=self._timeout_seconds,
                )
                response.raise_for_status()
                data = response.json()
                text = str(data.get("response", "")).strip()
        except Exception as exc:
            self._logger.info("Local LLM unavailable: %s", exc)
            self.last_error = str(exc)
            return None

        if not text:
            self.last_error = f"Model {self._model_name} returned an empty response."
            return None
        self.last_error = ""
        if self._on_success is not None:
            self._on_success(self._model_name)
        return LLMResponse(
            text=text,
            provider_name=self.provider_name,
            model_name=self._model_name,
            confidence_score=0.62,
            metadata={"endpoint": self._endpoint,
                      "actual_model": data.get("model") if self._backend is None and isinstance(data.get("model"), str) else None},
        )


def _build_prompt(request: LLMRequest) -> str:
    memory_block = "\n".join(f"- {hit.title}: {hit.content}" for hit in request.memory_hits[:5]) or "- none"
    return "\n".join(
        [
            build_system_instructions("Answer directly and concisely."),
            f"Reply language: {request.preferred_language}",
            "Recent session context:",
            request.session_context or "(empty)",
            "Relevant memory hits:",
            memory_block,
            "User request:",
            request.user_text,
        ]
    )


def _build_tags_endpoint(generate_endpoint: str) -> str:
    parsed = urlsplit(generate_endpoint)
    path = parsed.path or "/api/generate"
    if "/api/" in path:
        prefix = path.split("/api/", 1)[0]
        tags_path = prefix + "/api/tags"
    else:
        tags_path = "/api/tags"
    return urlunsplit((parsed.scheme, parsed.netloc, tags_path, "", ""))


def _model_is_available(requested_model: str, available_models: tuple[str, ...]) -> bool:
    if requested_model in available_models:
        return True
    requested_base = requested_model.split(":", 1)[0].strip().lower()
    return any(model.split(":", 1)[0].strip().lower() == requested_base for model in available_models)
