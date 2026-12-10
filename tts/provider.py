"""Text-to-speech provider implementations."""

from __future__ import annotations

import importlib
import importlib.util
import logging
import sys
from typing import Callable

from .base_tts import TextToSpeechProvider


class Pyttsx3TextToSpeechProvider(TextToSpeechProvider):
    """Local TTS using pyttsx3 and the system voices."""

    provider_name = "pyttsx3"

    def __init__(self, *, logger: logging.Logger) -> None:
        self._logger = logger
        self._engine = None
        self._activity_callback: Callable[[float], None] | None = None

    def set_activity_callback(self, callback: Callable[[float], None] | None) -> None:
        self._activity_callback = callback

    def speak(self, text: str, *, language: str) -> None:
        engine = self._load_engine()
        self._select_voice(engine, language)
        engine.say(text)
        try:
            engine.runAndWait()
        finally:
            if self._activity_callback is not None:
                self._activity_callback(0.0)

    def _load_engine(self):
        if sys.platform != "win32" and self._engine is not None:
            return self._engine
        module = importlib.import_module("pyttsx3")
        # SAPI's event loop can report later utterances complete without playing them
        # when the same pyttsx3 engine is reused across runAndWait calls.
        engine = module.engine.Engine() if sys.platform == "win32" else module.init()
        if sys.platform != "win32":
            self._engine = engine
        try:
            engine.connect("started-word", self._on_word)
        except Exception:
            self._logger.warning("Speech word events are unavailable for this voice.")
        return engine

    def _on_word(self, name: str, location: int, length: int) -> None:
        del name, location
        if self._activity_callback is not None:
            self._activity_callback(min(1.0, 0.38 + max(0, length) * 0.065))

    def _select_voice(self, engine, language: str) -> None:  # noqa: ANN001
        try:
            voices = engine.getProperty("voices")
        except Exception:  # pragma: no cover - backend specific
            return
        target = language.lower()
        for voice in voices:
            descriptor = " ".join(
                filter(
                    None,
                    [
                        str(getattr(voice, "name", "")),
                        str(getattr(voice, "id", "")),
                        " ".join(str(item) for item in getattr(voice, "languages", [])),
                    ],
                )
            ).lower()
            if target.startswith("bn") and ("bn" in descriptor or "bangla" in descriptor or "bengali" in descriptor):
                engine.setProperty("voice", voice.id)
                return
            if target.startswith("en") and "en" in descriptor:
                engine.setProperty("voice", voice.id)
                return


class UnavailableTextToSpeechProvider(TextToSpeechProvider):
    """Explicit failure mode when no TTS backend is installed."""

    provider_name = "unavailable"

    def __init__(self, message: str) -> None:
        self._message = message

    def speak(self, text: str, *, language: str) -> None:
        del text, language
        raise RuntimeError(self._message)


def build_default_tts_provider(*, logger: logging.Logger) -> TextToSpeechProvider:
    """Build the best available text-to-speech provider."""
    if importlib.util.find_spec("pyttsx3") is not None:
        provider = Pyttsx3TextToSpeechProvider(logger=logger)
        logger.info("Using text-to-speech backend: %s", provider.provider_name)
        return provider
    return UnavailableTextToSpeechProvider(
        "No text-to-speech backend is installed. Install the genie_assistant requirements first."
    )
