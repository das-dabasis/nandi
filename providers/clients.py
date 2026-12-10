"""Nandi AI clients and lightweight connection checks."""

from __future__ import annotations

import logging

import requests

from ..llm import LLMProvider, LLMRequest, LLMResponse, OllamaLocalProvider
from ..system_identity import build_system_instructions
from .config import ProviderConfig


def _base(config: ProviderConfig) -> str:
    return (config.base_url or ("https://api.anthropic.com/v1" if config.kind == "anthropic"
                                else "https://api.openai.com/v1")).rstrip("/")


def _status(response: requests.Response, model: str) -> dict[str, object]:
    if response.status_code in (401, 403):
        return {"state": "authentication_failed", "message": "Authentication failed"}
    if response.status_code == 429:
        return {"state": "rate_limited", "message": "Rate limited"}
    if not response.ok:
        return {"state": "unavailable", "message": f"Endpoint returned HTTP {response.status_code}"}
    try:
        data = response.json()
        models = tuple(str(item.get("id", "")) for item in data.get("data", []) if item.get("id"))
    except (ValueError, AttributeError, TypeError):
        return {"state": "unavailable", "message": "Invalid model listing"}
    if models and model not in models:
        return {"state": "model_unavailable", "message": "Model unavailable", "models": models}
    return {"state": "connected", "message": "Connected", "models": models}


def test_connection(config: ProviderConfig, secret: str) -> dict[str, object]:
    if config.kind == "ollama":
        status = OllamaLocalProvider(logger=logging.getLogger(__name__),
                                     endpoint=config.base_url or None, model_name=config.model).check_status()
        return {"state": "connected" if status.state == "online" else
                "model_unavailable" if status.state == "model_missing" else "unavailable",
                "message": "Connected" if status.state == "online" else
                "Model unavailable" if status.state == "model_missing" else "Endpoint unavailable",
                "models": status.available_models}
    if not secret and config.kind != "local":
        return {"state": "authentication_failed", "message": "Credential required"}
    headers = ({"x-api-key": secret, "anthropic-version": "2023-06-01"}
               if config.kind == "anthropic" else {"Authorization": f"Bearer {secret}"} if secret else {})
    try:
        response = requests.get(f"{_base(config)}/models", headers=headers, timeout=5)
        return _status(response, config.model)
    except requests.Timeout:
        return {"state": "timeout", "message": "Connection timed out"}
    except requests.RequestException:
        return {"state": "unavailable", "message": "Endpoint unavailable"}


class ConfiguredProvider(LLMProvider):
    def __init__(self, config: ProviderConfig, secret: str, logger: logging.Logger) -> None:
        self.config = config
        self.secret = secret
        self.logger = logger
        self.provider_name = config.kind

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        config = self.config
        if config.kind == "ollama":
            return OllamaLocalProvider(logger=self.logger, endpoint=config.base_url or None,
                                       model_name=config.model).generate(request)
        if not self.secret and config.kind != "local":
            return None
        context = f"Recent conversation:\n{request.session_context}\nRelevant memory:\n" + (
            "\n".join(f"- {hit.title}: {hit.content}" for hit in request.memory_hits[:5]) or "(none)")
        headers = {"Content-Type": "application/json"}
        if config.kind == "anthropic":
            headers.update({"x-api-key": self.secret, "anthropic-version": "2023-06-01"})
            url = f"{_base(config)}/messages"
            payload = {"model": config.model, "max_tokens": 1024,
                       "system": build_system_instructions(
                           f"Reply in {request.preferred_language}. {context}"),
                       "messages": [{"role": "user", "content": request.user_text}]}
        else:
            if self.secret:
                headers["Authorization"] = f"Bearer {self.secret}"
            if config.api_style == "responses":
                url = f"{_base(config)}/responses"
                payload = {"model": config.model, "instructions":
                           build_system_instructions(
                               f"Reply in {request.preferred_language}. {context}"),
                           "input": request.user_text}
            else:
                url = f"{_base(config)}/chat/completions"
                payload = {"model": config.model, "messages": [
                    {"role": "system", "content": build_system_instructions(
                        f"Reply in {request.preferred_language}. {context}")},
                    {"role": "user", "content": request.user_text}]}
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=25)
            response.raise_for_status()
            data = response.json()
            if config.kind == "anthropic":
                answer = "".join(item.get("text", "") for item in data.get("content", []) if item.get("type") == "text")
            elif config.api_style == "responses":
                answer = data.get("output_text") or "".join(
                    part.get("text", "") for item in data.get("output", [])
                    for part in item.get("content", []) if part.get("type") == "output_text")
            else:
                answer = data["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                return None
            return LLMResponse(text=answer.strip(), provider_name=self.provider_name,
                               model_name=config.model, confidence_score=0.8,
                               metadata={"provider_id": config.id,
                                         "actual_model": data.get("model") if isinstance(data.get("model"), str) else None,
                                         "usage": data.get("usage") if isinstance(data.get("usage"), dict) else None})
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            self.logger.warning("Selected Genie provider request failed (%s).", config.id)
            return None
