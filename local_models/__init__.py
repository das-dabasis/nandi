"""Local model discovery and management."""

from .manager import LocalModelManager
from .ollama import OllamaProvider

__all__ = ["LocalModelManager", "OllamaProvider"]
