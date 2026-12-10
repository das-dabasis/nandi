"""Speech output wrapper for the assistant."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

from .base_tts import TextToSpeechProvider


class AssistantSpeaker:
    """Thin wrapper around the configured text-to-speech provider."""

    def __init__(self, provider: TextToSpeechProvider, *, logger: logging.Logger) -> None:
        self._provider = provider
        self._logger = logger
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="genie-tts")
        self._speech_lock = threading.Lock()

    @property
    def provider_name(self) -> str:
        return self._provider.provider_name

    def set_activity_callback(self, callback: Callable[[float], None] | None) -> None:
        setter = getattr(self._provider, "set_activity_callback", None)
        if callable(setter):
            setter(callback)

    def speak(self, text: str, *, language: str) -> None:
        with self._speech_lock:
            self._speak(text, language=language)

    def speak_if_idle(self, text: str, *, language: str) -> bool:
        if not self._speech_lock.acquire(blocking=False):
            return False
        try:
            self._speak(text, language=language)
            return True
        finally:
            self._speech_lock.release()

    def _speak(self, text: str, *, language: str) -> None:
        preview = _preview(text)
        self._logger.info(
            "Speaking assistant reply language=%s provider=%s text=%s",
            language,
            self._provider.provider_name,
            preview,
        )
        try:
            self._executor.submit(self._provider.speak, text, language=language).result()
        except Exception:
            self._logger.exception("Assistant speech output failed.")
            raise
        self._logger.info("Assistant speech output completed.")


def _preview(value: str, limit: int = 200) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."
