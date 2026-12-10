"""Persist provider selection and supply the active Genie LLM."""

from __future__ import annotations

from dataclasses import asdict, replace
import json
import logging
import os
from pathlib import Path
import threading
from uuid import uuid4

from ..llm import LLMProvider, LLMRequest, LLMResponse, OpenAICompatibleCloudProvider
from .clients import ConfiguredProvider, test_connection
from .config import ProviderConfig
from ..config import get_setting
from .credentials import CredentialStore


class ProviderManager(LLMProvider):
    provider_name = "genie-selected"

    def __init__(self, path: Path, credentials: CredentialStore, *, logger: logging.Logger | None = None) -> None:
        self.path = path
        self.credentials = credentials
        self.logger = logger or logging.getLogger(__name__)
        self._lock = threading.RLock()
        self._providers: dict[str, ProviderConfig] = {}
        self._active_id: str | None = None
        self._load()
        self._migrate_environment()

    def _load(self) -> None:
        if not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        for item in data.get("providers", []):
            config = ProviderConfig(**item)
            config.validate()
            self._providers[config.id] = config
        active_id = data.get("active_id")
        self._active_id = active_id if active_id in self._providers and self._providers[active_id].enabled else None

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"active_id": self._active_id,
                                         "providers": [asdict(item) for item in self._providers.values()]}, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def _migrate_environment(self) -> None:
        base = get_setting("GENIE_CLOUD_API_BASE").strip()
        model = get_setting("GENIE_CLOUD_MODEL").strip()
        has_key = bool(os.getenv("OPENAI_API_KEY"))
        if not (base or model or has_key) or "legacy-cloud" in self._providers:
            return
        config = ProviderConfig(id="legacy-cloud", name="Existing cloud", kind="compatible",
                                model=model or "gpt-4o-mini", base_url=base or "https://api.openai.com/v1",
                                credential_env="OPENAI_API_KEY")
        self._providers[config.id] = config
        self._save()

    def list(self) -> list[ProviderConfig]:
        with self._lock:
            return list(self._providers.values())

    @property
    def active_config(self) -> ProviderConfig | None:
        with self._lock:
            return self._providers.get(self._active_id) if self._active_id else None

    def add(self, name: str, kind: str, model: str, base_url: str = "", *,
            credential: str = "", api_style: str = "chat") -> ProviderConfig:
        config = ProviderConfig(id=uuid4().hex, name=name.strip(), kind=kind,
                                model=model.strip(), base_url=base_url.strip(), api_style=api_style)
        config.validate()
        with self._lock:
            if credential:
                self.credentials.set(config.id, credential)
            self._providers[config.id] = config
            self._save()
        return config

    def edit(self, provider_id: str, *, name: str, model: str, base_url: str,
             enabled: bool, credential: str = "", api_style: str = "chat") -> ProviderConfig:
        with self._lock:
            old = self._providers[provider_id]
            config = replace(old, name=name.strip(), model=model.strip(),
                             base_url=base_url.strip(), enabled=enabled, api_style=api_style)
            config.validate()
            if credential:
                self.credentials.set(provider_id, credential)
            self._providers[provider_id] = config
            if not enabled and self._active_id == provider_id:
                self._active_id = None
            self._save()
            return config

    def remove(self, provider_id: str) -> None:
        with self._lock:
            del self._providers[provider_id]
            if self._active_id == provider_id:
                self._active_id = None
            self.credentials.delete(provider_id)
            self._save()

    def set_active(self, provider_id: str | None) -> None:
        with self._lock:
            if provider_id is not None and (provider_id not in self._providers or not self._providers[provider_id].enabled):
                raise ValueError("Provider is unavailable.")
            self._active_id = provider_id
            self._save()

    def connection_status(self, provider_id: str) -> dict[str, object]:
        config = self._providers[provider_id]
        return test_connection(config, self.credentials.get(config.id, config.credential_env))

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        config = self.active_config
        if config is None:
            return None
        return self.provider_for(config).generate(request)

    def provider_for(self, config: ProviderConfig) -> LLMProvider:
        """Bind a model-only request to the selected configuration at submission time."""
        secret = self.credentials.get(config.id, config.credential_env)
        if config.id == "legacy-cloud" and config.api_style == "chat":
            return OpenAICompatibleCloudProvider(logger=self.logger, api_key=secret,
                                                 api_base=config.base_url, model_name=config.model)
        return ConfiguredProvider(config, secret, self.logger)
