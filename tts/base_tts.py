"""Base interface for text-to-speech providers."""

from __future__ import annotations

from abc import ABC, abstractmethod


class TextToSpeechProvider(ABC):
    """Interface for assistant speech synthesis."""

    provider_name: str

    @abstractmethod
    def speak(self, text: str, *, language: str) -> None:
        """Speak one assistant reply."""
