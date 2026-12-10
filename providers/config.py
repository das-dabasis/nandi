"""Non-secret provider records."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from urllib.parse import urlsplit


PROVIDER_TYPES = {"openai", "anthropic", "compatible", "local", "ollama"}


@dataclass(frozen=True, slots=True)
class ProviderConfig:
    id: str
    name: str
    kind: str
    model: str
    base_url: str = ""
    enabled: bool = True
    credential_env: str = ""
    api_style: str = "chat"

    def validate(self) -> None:
        if not self.id or not self.name.strip() or not self.model.strip():
            raise ValueError("Provider name and model are required.")
        if self.kind not in PROVIDER_TYPES:
            raise ValueError("Unsupported provider type.")
        if self.api_style not in {"chat", "responses"} or (self.api_style == "responses" and self.kind not in {"openai", "compatible", "local"}):
            raise ValueError("Unsupported API style for this provider.")
        if self.base_url:
            parsed = urlsplit(self.base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
                raise ValueError("Base URL must be an HTTP(S) URL without credentials.")
        if self.kind in {"local", "compatible"} and not self.base_url:
            raise ValueError("A Base URL is required for this provider.")

    def public(self, has_credential: bool) -> dict[str, object]:
        value = asdict(self)
        value.pop("credential_env")
        value["has_credential"] = has_credential
        return value
