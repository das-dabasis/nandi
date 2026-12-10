"""Explicit child-process environment construction."""

from __future__ import annotations

import os
from typing import Mapping

from .config import ProviderConfig
from .credentials import CredentialStore


class RuntimeEnvironment:
    def __init__(self, credentials: CredentialStore) -> None:
        self.credentials = credentials

    def build(self, provider: ProviderConfig | None, *, include_credentials: bool = False,
              base: Mapping[str, str] | None = None) -> dict[str, str]:
        env = dict(os.environ if base is None else base)
        if provider is None:
            return env
        for name in ("GENIE_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
                     "OPENAI_BASE_URL", "ANTHROPIC_BASE_URL", "GENIE_BASE_URL", "GENIE_PROVIDER", "GENIE_MODEL"):
            env.pop(name, None)
        env.update(GENIE_PROVIDER=provider.kind, GENIE_MODEL=provider.model)
        base_url = provider.base_url or (
            "https://api.anthropic.com/v1" if provider.kind == "anthropic" else
            "http://127.0.0.1:11434/api/generate" if provider.kind == "ollama" else
            "https://api.openai.com/v1" if provider.kind == "openai" else "")
        if base_url:
            env["GENIE_BASE_URL"] = base_url
            if provider.kind in {"openai", "compatible", "local"}:
                env["OPENAI_BASE_URL"] = base_url
            elif provider.kind == "anthropic":
                env["ANTHROPIC_BASE_URL"] = base_url
        if include_credentials:
            secret = self.credentials.get(provider.id, provider.credential_env)
            if secret:
                env["GENIE_API_KEY"] = secret
                if provider.kind == "anthropic":
                    env["ANTHROPIC_API_KEY"] = secret
                elif provider.kind in {"openai", "compatible", "local"}:
                    env["OPENAI_API_KEY"] = secret
        return env
