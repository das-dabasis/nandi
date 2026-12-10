"""Speech-to-text providers with local-first preference."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import importlib
import importlib.util
import io
import logging
import os
from pathlib import Path
import re
import socket
import threading
import wave

import numpy as np

from ..audio import DetectedTurn
from ..config import get_setting
from ..text_quality import contains_bengali_script, has_problem_script_noise, latin_ratio

AUTO_LANGUAGE = "auto"
ENGLISH_LANGUAGE = "en"
BENGALI_LANGUAGE = "bn"
HINDI_LANGUAGE = "hi"
URDU_LANGUAGE = "ur"
_BENGALI_RETRY_LANGUAGES = {BENGALI_LANGUAGE, HINDI_LANGUAGE, URDU_LANGUAGE}
_BENGALI_SCRIPT_PROMPT = "বাংলা ভাষা হলে বাংলা হরফে লিখুন। ইংরেজি হলে ইংরেজিতে লিখুন।"


@dataclass(frozen=True, slots=True)
class TranscriptResult:
    """Normalized transcription result."""

    text: str
    language: str


class SpeechToTextProvider(ABC):
    """Interface for speech transcription backends."""

    provider_name: str

    @abstractmethod
    def transcribe(
        self,
        turn: DetectedTurn,
        *,
        language_preference: str | None,
    ) -> TranscriptResult:
        """Transcribe one utterance."""


@dataclass(frozen=True, slots=True)
class WhisperRuntimeConfig:
    """Runtime configuration for Whisper backends."""

    model_size: str
    device: str
    compute_type: str
    download_root: Path


@dataclass(frozen=True, slots=True)
class _TranscriptionAttempt:
    text: str
    detected_language: str
    language_probability: float
    avg_logprob: float
    compression_ratio: float
    no_speech_prob: float
    segment_count: int


class FasterWhisperProvider(SpeechToTextProvider):
    """Local transcription using faster-whisper."""

    provider_name = "faster-whisper"

    def __init__(self, config: WhisperRuntimeConfig, *, logger: logging.Logger) -> None:
        self._config = config
        self._logger = logger
        self._model = None
        self._model_lock = threading.Lock()

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None) -> TranscriptResult:
        model = self._load_model()
        requested_language = normalize_language_choice(language_preference)
        samples = turn.samples.astype(np.float32)
        if turn.debug_wav_callback is not None:
            from ..audio.voice_debug import samples_to_wav
            turn.debug_wav_callback(samples_to_wav(samples, turn.sample_rate))

        if requested_language == BENGALI_LANGUAGE:
            attempt = self._transcribe_once(
                model,
                samples,
                language=BENGALI_LANGUAGE,
                beam_size=7,
                initial_prompt=_BENGALI_SCRIPT_PROMPT,
            )
        else:
            attempt = self._transcribe_once(
                model,
                samples,
                language=requested_language,
            )

            if _should_retry_for_bengali(attempt.text, attempt.detected_language, requested_language):
                self._logger.info("Retrying faster-whisper with forced Bengali decoding.")
                retry_attempt = self._transcribe_once(
                    model,
                    samples,
                    language=BENGALI_LANGUAGE,
                    beam_size=7,
                    initial_prompt=_BENGALI_SCRIPT_PROMPT,
                )
                if _prefer_retry_result(
                    primary_attempt=attempt,
                    retry_attempt=retry_attempt,
                    requested_language=requested_language,
                ):
                    attempt = retry_attempt

        normalized_language = _normalize_detected_language(
            attempt.detected_language,
            requested_language=requested_language,
            text=attempt.text,
        )
        if _is_unusable_transcription_attempt(
            attempt,
            language=normalized_language,
            requested_language=requested_language,
            turn_duration_seconds=turn.duration_seconds,
        ):
            self._logger.warning(
                "Rejecting low-quality transcription. language=%s avg_logprob=%.3f compression=%.3f no_speech=%.3f lang_prob=%.3f preview=%s",
                normalized_language,
                attempt.avg_logprob,
                attempt.compression_ratio,
                attempt.no_speech_prob,
                attempt.language_probability,
                _preview_text(attempt.text),
            )
            return TranscriptResult(text="", language=normalized_language)
        return TranscriptResult(text=attempt.text, language=normalized_language)

    def _load_model(self):
        with self._model_lock:
            if self._model is not None:
                return self._model
            from ..local_models.storage import prepare_storage

            prepare_storage(self._config.download_root.parent)
            os.environ["HF_HOME"] = str(self._config.download_root.parent / "Cache" / "huggingface")
            os.environ["HF_HUB_CACHE"] = str(self._config.download_root.parent / "Cache" / "huggingface" / "hub")
            os.environ["HF_XET_CACHE"] = str(self._config.download_root.parent / "Cache" / "huggingface" / "xet")
            self._logger.info(
                "Loading faster-whisper model size=%s device=%s compute_type=%s. "
                "The first run may download model files and take a while.",
                self._config.model_size,
                self._config.device,
                self._config.compute_type,
            )
            module = importlib.import_module("faster_whisper")
            whisper_model = getattr(module, "WhisperModel")
            self._model = whisper_model(
                self._config.model_size,
                device=self._config.device,
                compute_type=self._config.compute_type,
                download_root=str(self._config.download_root),
            )
            self._logger.info("faster-whisper model ready.")
            return self._model

    def _transcribe_once(
        self,
        model,  # noqa: ANN001
        samples: np.ndarray,
        *,
        language: str | None,
        beam_size: int = 5,
        initial_prompt: str | None = None,
    ) -> _TranscriptionAttempt:
        self._logger.info("Transcribing audio with faster-whisper language=%s", language or AUTO_LANGUAGE)
        segments, info = model.transcribe(
            samples,
            language=language,
            beam_size=beam_size,
            vad_filter=True,
            condition_on_previous_text=False,
            initial_prompt=initial_prompt,
        )
        collected_segments = [segment for segment in segments if segment.text.strip()]
        text = " ".join(segment.text.strip() for segment in collected_segments).strip()
        detected_language = getattr(info, "language", None) or language or "unknown"
        avg_logprob = _mean_metric(collected_segments, "avg_logprob", default=-2.0)
        compression_ratio = _mean_metric(collected_segments, "compression_ratio", default=3.0)
        no_speech_prob = _max_metric(collected_segments, "no_speech_prob", default=1.0)
        language_probability = float(getattr(info, "language_probability", 0.0) or 0.0)
        self._logger.info(
            "faster-whisper metrics language=%s avg_logprob=%.3f compression=%.3f no_speech=%.3f lang_prob=%.3f segments=%s",
            str(detected_language).strip().lower() or "unknown",
            avg_logprob,
            compression_ratio,
            no_speech_prob,
            language_probability,
            len(collected_segments),
        )
        return _TranscriptionAttempt(
            text=text,
            detected_language=str(detected_language).strip().lower() or "unknown",
            language_probability=language_probability,
            avg_logprob=avg_logprob,
            compression_ratio=compression_ratio,
            no_speech_prob=no_speech_prob,
            segment_count=len(collected_segments),
        )


class WhisperProvider(SpeechToTextProvider):
    """Fallback local transcription using openai-whisper."""

    provider_name = "whisper"

    def __init__(self, config: WhisperRuntimeConfig, *, logger: logging.Logger) -> None:
        self._config = config
        self._logger = logger
        self._model = None
        self._model_lock = threading.Lock()

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None) -> TranscriptResult:
        model = self._load_model()
        language = normalize_language_choice(language_preference)
        self._logger.info("Transcribing audio with whisper language=%s", language or AUTO_LANGUAGE)
        samples = turn.samples.astype(np.float32)
        if turn.debug_wav_callback is not None:
            from ..audio.voice_debug import samples_to_wav
            turn.debug_wav_callback(samples_to_wav(samples, turn.sample_rate))
        result = model.transcribe(samples, language=language, fp16=False)
        text = str(result.get("text", "")).strip()
        detected_language = str(result.get("language", "")).strip() or language or "unknown"
        return TranscriptResult(text=text, language=detected_language)

    def _load_model(self):
        with self._model_lock:
            if self._model is not None:
                return self._model
            from ..local_models.storage import prepare_storage

            prepare_storage(self._config.download_root.parent)
            self._logger.info(
                "Loading whisper model size=%s. The first run may download model files and take a while.",
                self._config.model_size,
            )
            module = importlib.import_module("whisper")
            self._model = module.load_model(self._config.model_size, download_root=str(self._config.download_root))
            self._logger.info("whisper model ready.")
            return self._model


class GoogleFallbackProvider(SpeechToTextProvider):
    """Network fallback using SpeechRecognition."""

    provider_name = "google-fallback"

    def __init__(self, *, logger: logging.Logger) -> None:
        self._logger = logger
        self._module = importlib.import_module("speech_recognition")
        self._cancel_event = threading.Event()
        configured_timeout = get_setting("GENIE_STT_NETWORK_TIMEOUT_SECONDS", "10")
        try:
            self._operation_timeout = min(30.0, max(0.5, float(configured_timeout)))
        except ValueError:
            self._operation_timeout = 10.0

    def cancel(self) -> None:
        """Cancel a pending network recognition call at its next timeout boundary."""
        self._cancel_event.set()

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None) -> TranscriptResult:
        self._cancel_event.clear()
        recognizer = self._module.Recognizer()
        # SpeechRecognition uses this value for its HTTP request timeout. The
        # library default is long enough to make the voice UI appear stuck.
        recognizer.operation_timeout = self._operation_timeout
        wav_bytes, audio_stats = _turn_to_wav_bytes(turn)
        if turn.debug_wav_callback is not None:
            turn.debug_wav_callback(wav_bytes)
        candidates = _google_language_candidates(language_preference)
        errors: list[str] = []
        unknown_value_error = getattr(self._module, "UnknownValueError", None)

        self._logger.info(
            "Prepared audio for google fallback duration=%.2fs rms=%.4f peak=%.4f",
            audio_stats["duration_seconds"],
            audio_stats["rms"],
            audio_stats["peak"],
        )

        for candidate in candidates:
            if self._cancel_event.is_set():
                raise TimeoutError("Speech recognition was cancelled.")
            with self._module.AudioFile(io.BytesIO(wav_bytes)) as source:
                audio_data = recognizer.record(source)
            try:
                self._logger.info("Transcribing audio with google fallback language=%s", candidate)
                text = recognizer.recognize_google(audio_data, language=candidate).strip()
                if text:
                    self._logger.info(
                        "Transcription completed with google fallback detected_language=%s",
                        _normalize_google_language(candidate),
                    )
                    return TranscriptResult(text=text, language=_normalize_google_language(candidate))
            except Exception as exc:
                if self._cancel_event.is_set():
                    raise TimeoutError("Speech recognition was cancelled.") from exc
                if _is_network_timeout(exc):
                    self._logger.warning(
                        "Google speech recognition timed out after %.1fs; skipping retries.",
                        self._operation_timeout,
                    )
                    raise TimeoutError("Google speech recognition request timed out.") from exc
                if unknown_value_error is not None and isinstance(exc, unknown_value_error):
                    errors.append(f"{candidate}: could_not_understand")
                else:
                    errors.append(f"{candidate}: {exc}")

        if errors and all(error.endswith("could_not_understand") for error in errors):
            focused_turn = _speech_focused_turn(turn)
            if focused_turn is not None:
                focused_wav, focused_stats = _turn_to_wav_bytes(focused_turn)
                self._logger.info("Retrying google fallback with quiet edges removed duration=%.2fs",
                                  focused_stats["duration_seconds"])
                if turn.debug_wav_callback is not None:
                    turn.debug_wav_callback(focused_wav)
                for candidate in candidates:
                    if self._cancel_event.is_set():
                        raise TimeoutError("Speech recognition was cancelled.")
                    with self._module.AudioFile(io.BytesIO(focused_wav)) as source:
                        audio_data = recognizer.record(source)
                    try:
                        text = recognizer.recognize_google(audio_data, language=candidate).strip()
                        if text:
                            return TranscriptResult(text=text, language=_normalize_google_language(candidate))
                    except Exception as exc:
                        self._raise_if_stopped(exc)
                        if unknown_value_error is not None and isinstance(exc, unknown_value_error):
                            continue
                        errors.append(f"{candidate} focused retry: {exc}")

                if all(error.endswith("could_not_understand") for error in errors):
                    boosted_focused_wav, boosted_focused_stats = _turn_to_wav_bytes(
                        focused_turn, robust_gain=True,
                    )
                    if boosted_focused_stats["rms"] > focused_stats["rms"] * 1.5:
                        if turn.debug_wav_callback is not None:
                            turn.debug_wav_callback(boosted_focused_wav)
                        self._logger.info(
                            "Retrying google fallback with focused speech gain rms=%.4f",
                            boosted_focused_stats["rms"],
                        )
                        for candidate in candidates:
                            if self._cancel_event.is_set():
                                raise TimeoutError("Speech recognition was cancelled.")
                            with self._module.AudioFile(io.BytesIO(boosted_focused_wav)) as source:
                                audio_data = recognizer.record(source)
                            try:
                                text = recognizer.recognize_google(audio_data, language=candidate).strip()
                                if text:
                                    return TranscriptResult(text=text, language=_normalize_google_language(candidate))
                            except Exception as exc:
                                self._raise_if_stopped(exc)
                                if unknown_value_error is not None and isinstance(exc, unknown_value_error):
                                    continue
                                errors.append(f"{candidate} focused gain retry: {exc}")

        if (errors and all(error.endswith("could_not_understand") for error in errors)
                and audio_stats["rms"] < 0.06):
            boosted_wav, boosted_stats = _turn_to_wav_bytes(turn, robust_gain=True)
            if boosted_stats["rms"] > audio_stats["rms"] * 1.5:
                if turn.debug_wav_callback is not None:
                    turn.debug_wav_callback(boosted_wav)
                self._logger.info("Retrying google fallback with speech-focused gain rms=%.4f",
                                  boosted_stats["rms"])
                for candidate in candidates:
                    if self._cancel_event.is_set():
                        raise TimeoutError("Speech recognition was cancelled.")
                    with self._module.AudioFile(io.BytesIO(boosted_wav)) as source:
                        audio_data = recognizer.record(source)
                    try:
                        text = recognizer.recognize_google(audio_data, language=candidate).strip()
                        if text:
                            return TranscriptResult(text=text, language=_normalize_google_language(candidate))
                    except Exception as exc:
                        self._raise_if_stopped(exc)
                        if unknown_value_error is not None and isinstance(exc, unknown_value_error):
                            continue
                        errors.append(f"{candidate} retry: {exc}")

        raise RuntimeError(
            "SpeechRecognition fallback did not return a transcription. "
            + (" | ".join(errors) if errors else "")
        )

    def _raise_if_stopped(self, error: Exception) -> None:
        if self._cancel_event.is_set():
            raise TimeoutError("Speech recognition was cancelled.") from error
        if _is_network_timeout(error):
            self._logger.warning("Google speech recognition timed out after %.1fs; skipping retries.",
                                 self._operation_timeout)
            raise TimeoutError("Google speech recognition request timed out.") from error


class UnavailableSpeechToTextProvider(SpeechToTextProvider):
    """Explicit failure mode when no backend is installed."""

    provider_name = "unavailable"

    def __init__(self, message: str) -> None:
        self._message = message

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None) -> TranscriptResult:
        del turn, language_preference
        raise RuntimeError(self._message)


class FallbackSpeechToTextProvider(SpeechToTextProvider):
    """Try a primary speech-to-text backend, then recover with backups."""

    def __init__(
        self,
        primary_provider: SpeechToTextProvider,
        *,
        fallback_providers: tuple[SpeechToTextProvider, ...],
        logger: logging.Logger,
    ) -> None:
        self.primary_provider = primary_provider
        self._fallback_providers = fallback_providers
        self._logger = logger
        provider_names = [primary_provider.provider_name, *(provider.provider_name for provider in fallback_providers)]
        self.provider_name = "+".join(provider_names)

    def cancel(self) -> None:
        for provider in (self.primary_provider, *self._fallback_providers):
            cancel = getattr(provider, "cancel", None)
            if callable(cancel):
                cancel()

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None) -> TranscriptResult:
        providers = (self.primary_provider, *self._fallback_providers)
        collected_errors: list[str] = []
        last_empty_result: TranscriptResult | None = None

        for index, provider in enumerate(providers):
            try:
                result = provider.transcribe(turn, language_preference=language_preference)
            except RuntimeError as exc:
                collected_errors.append(f"{provider.provider_name}: {exc}")
                if index + 1 < len(providers):
                    self._logger.warning(
                        "Speech-to-text provider failed; trying backup. provider=%s error=%s",
                        provider.provider_name,
                        exc,
                    )
                    continue
                raise RuntimeError(" | ".join(collected_errors)) from exc

            if result.text.strip():
                if index > 0:
                    self._logger.info(
                        "Recovered transcription with backup speech-to-text provider=%s",
                        provider.provider_name,
                    )
                return result

            last_empty_result = result
            if index + 1 < len(providers):
                self._logger.warning(
                    "Speech-to-text provider returned empty transcript; trying backup. provider=%s",
                    provider.provider_name,
                )

        if last_empty_result is not None:
            return last_empty_result
        fallback_language = normalize_language_choice(language_preference) or "unknown"
        if collected_errors:
            raise RuntimeError(" | ".join(collected_errors))
        return TranscriptResult(text="", language=fallback_language)


def build_default_speech_to_text_provider(cache_dir: Path, *, logger: logging.Logger) -> SpeechToTextProvider:
    """Build the best available speech-to-text backend."""
    from ..local_models.storage import DEFAULT_ROOT

    config = WhisperRuntimeConfig(
        model_size=get_setting("GENIE_STT_MODEL", "small"),
        device=get_setting("GENIE_STT_DEVICE", "auto"),
        compute_type=get_setting("GENIE_STT_COMPUTE_TYPE", "int8"),
        download_root=DEFAULT_ROOT / "Whisper",
    )
    available_providers: list[SpeechToTextProvider] = []
    for module_name, builder in (
        ("faster_whisper", lambda: FasterWhisperProvider(config, logger=logger)),
        ("whisper", lambda: WhisperProvider(config, logger=logger)),
        ("speech_recognition", lambda: GoogleFallbackProvider(logger=logger)),
    ):
        if importlib.util.find_spec(module_name) is not None:
            available_providers.append(builder())

    if available_providers:
        primary_provider = available_providers[0]
        logger.info("Using speech-to-text backend: %s", primary_provider.provider_name)
        backup_providers = tuple(
            provider for provider in available_providers[1:] if provider.provider_name == "google-fallback"
        )
        if backup_providers and primary_provider.provider_name in {"faster-whisper", "whisper"}:
            wrapped_provider = FallbackSpeechToTextProvider(
                primary_provider,
                fallback_providers=backup_providers,
                logger=logger,
            )
            logger.info("Configured speech-to-text fallback chain: %s", wrapped_provider.provider_name)
            return wrapped_provider
        return primary_provider

    return UnavailableSpeechToTextProvider(
        "No speech-to-text backend is installed. Install the genie_assistant requirements first."
    )


def preload_speech_to_text_model(provider: SpeechToTextProvider, *, logger: logging.Logger) -> None:
    """Warm the local STT model in the background when supported."""
    load_target = getattr(provider, "primary_provider", provider)
    provider_name = getattr(load_target, "provider_name", provider.provider_name)
    if provider_name not in {"faster-whisper", "whisper"}:
        return
    load_model = getattr(load_target, "_load_model", None)
    if not callable(load_model):
        return
    try:
        logger.info("Preloading speech-to-text backend: %s", provider_name)
        load_model()
    except Exception:
        logger.exception("Speech-to-text preload failed for backend=%s", provider_name)


def normalize_language_choice(language_preference: str | None) -> str | None:
    """Normalize UI language choices to language codes."""
    if language_preference is None:
        return None
    normalized = language_preference.strip().lower()
    if normalized in {"", AUTO_LANGUAGE, "auto detect", "auto-detect"}:
        return None
    if normalized in {"english", "en-us", ENGLISH_LANGUAGE}:
        return ENGLISH_LANGUAGE
    if normalized in {"bengali", "bangla", "bn-bd", BENGALI_LANGUAGE}:
        return BENGALI_LANGUAGE
    if normalized in {"hindi", "hi-in", HINDI_LANGUAGE}:
        return HINDI_LANGUAGE
    return normalized


def display_language_name(language_code: str) -> str:
    """Return a UI-friendly language label."""
    normalized = normalize_language_choice(language_code)
    if normalized == ENGLISH_LANGUAGE:
        return "English"
    if normalized == BENGALI_LANGUAGE:
        return "Bengali"
    if normalized == HINDI_LANGUAGE:
        return "Hindi"
    if normalized is None:
        return "Auto"
    return language_code


def _turn_to_wav_bytes(turn: DetectedTurn, *, robust_gain: bool = False) -> tuple[bytes, dict[str, float]]:
    prepared = _prepare_samples_for_recognition(turn.samples, sample_rate=turn.sample_rate,
                                                robust_gain=robust_gain)
    pcm = np.clip(prepared, -1.0, 1.0)
    pcm = (pcm * 32767).astype(np.int16)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(turn.sample_rate)
        wav_file.writeframes(pcm.tobytes())
    stats = {
        "duration_seconds": len(prepared) / float(turn.sample_rate) if len(prepared) else 0.0,
        "rms": float(np.sqrt(np.mean(np.square(prepared)))) if len(prepared) else 0.0,
        "peak": float(np.max(np.abs(prepared))) if len(prepared) else 0.0,
    }
    return buffer.getvalue(), stats


def _prepare_samples_for_recognition(samples: np.ndarray, *, sample_rate: int,
                                     robust_gain: bool = False) -> np.ndarray:
    prepared = np.asarray(samples, dtype=np.float32).reshape(-1)
    if prepared.size == 0:
        return prepared

    peak = float(np.max(np.abs(prepared))) if prepared.size else 0.0
    if peak > 0.0:
        target_peak = 0.85
        gain = min(10.0, target_peak / peak)
        if robust_gain:
            speech_level = float(np.percentile(np.abs(prepared), 95))
            if speech_level >= 0.002:
                gain = min(10.0, max(gain, 0.3 / speech_level))
        prepared = np.clip(prepared * gain, -1.0, 1.0)

    return prepared


def _speech_focused_turn(turn: DetectedTurn) -> DetectedTurn | None:
    """Retry with quiet recording edges removed, leaving internal pauses intact."""
    rate = turn.sample_rate
    samples = turn.samples
    if rate <= 0 or len(samples) < 4 * rate:
        return None
    frame_size = max(1, rate // 10)
    levels = np.array([
        float(np.sqrt(np.mean(np.square(samples[pos:pos + frame_size]))))
        for pos in range(0, len(samples), frame_size)
    ])
    threshold = max(0.001, float(np.percentile(levels, 90)) * 0.12)
    active = np.flatnonzero(levels >= threshold)
    if not len(active):
        return None
    padding = rate // 2
    start = max(0, int(active[0]) * frame_size - padding)
    end = min(len(samples), (int(active[-1]) + 1) * frame_size + padding)
    if len(samples) - (end - start) < 2 * rate:
        return None
    return DetectedTurn(samples[start:end], rate, turn.started_at, turn.ended_at)


def _google_language_candidates(language_preference: str | None) -> tuple[str, ...]:
    normalized = normalize_language_choice(language_preference)
    if normalized == ENGLISH_LANGUAGE:
        return ("en-US",)
    if normalized == BENGALI_LANGUAGE:
        return ("bn-BD",)
    return ("bn-BD", "en-US")


def _is_network_timeout(error: BaseException) -> bool:
    """Recognize timeout forms raised by requests/urllib on Windows and POSIX."""
    if isinstance(error, (TimeoutError, socket.timeout)):
        return True
    message = str(error).lower()
    return any(marker in message for marker in ("timed out", "timeout", "winerror 10060"))


def _normalize_google_language(language_code: str) -> str:
    normalized = language_code.strip().lower()
    if normalized.startswith("bn"):
        return BENGALI_LANGUAGE
    if normalized.startswith("en"):
        return ENGLISH_LANGUAGE
    if normalized.startswith("hi"):
        return HINDI_LANGUAGE
    return normalized


def _should_retry_for_bengali(
    text: str,
    detected_language: str,
    requested_language: str | None,
) -> bool:
    if requested_language not in {None, BENGALI_LANGUAGE}:
        return False
    normalized_detected = str(detected_language or "").strip().lower()
    if not text.strip():
        return True
    if has_problem_script_noise(text):
        return True
    if normalized_detected in _BENGALI_RETRY_LANGUAGES and not _contains_bengali_script(text):
        return True
    if requested_language == BENGALI_LANGUAGE and _latin_ratio(text) > 0.65:
        return True
    return False


def _normalize_detected_language(
    detected_language: str,
    *,
    requested_language: str | None,
    text: str,
) -> str:
    normalized = str(detected_language or "").strip().lower()
    if requested_language == BENGALI_LANGUAGE:
        return BENGALI_LANGUAGE
    if normalized in {HINDI_LANGUAGE, URDU_LANGUAGE} and _contains_bengali_script(text):
        return BENGALI_LANGUAGE
    if normalized == "unknown" and requested_language:
        return requested_language
    return normalized or "unknown"


def _contains_bengali_script(text: str) -> bool:
    return contains_bengali_script(text)


def _latin_ratio(text: str) -> float:
    return latin_ratio(text)


def _prefer_retry_result(
    *,
    primary_attempt: _TranscriptionAttempt,
    retry_attempt: _TranscriptionAttempt,
    requested_language: str | None,
) -> bool:
    if not retry_attempt.text.strip():
        return False
    if not primary_attempt.text.strip():
        return True
    primary_is_unusable = _is_unusable_transcription_attempt(
        primary_attempt,
        language=requested_language or BENGALI_LANGUAGE,
        requested_language=requested_language,
        turn_duration_seconds=0.0,
    )
    retry_is_unusable = _is_unusable_transcription_attempt(
        retry_attempt,
        language=BENGALI_LANGUAGE,
        requested_language=requested_language,
        turn_duration_seconds=0.0,
    )
    if primary_is_unusable and not retry_is_unusable:
        return True
    if retry_is_unusable and not primary_is_unusable:
        return False
    if contains_bengali_script(retry_attempt.text) and not contains_bengali_script(primary_attempt.text):
        return True
    if retry_attempt.avg_logprob > primary_attempt.avg_logprob + 0.15:
        return True
    if retry_attempt.language_probability > primary_attempt.language_probability + 0.2:
        return True
    return len(retry_attempt.text.strip()) >= len(primary_attempt.text.strip())


def _is_unusable_transcription_attempt(
    attempt: _TranscriptionAttempt,
    *,
    language: str,
    requested_language: str | None,
    turn_duration_seconds: float,
) -> bool:
    compact = attempt.text.strip()
    if not compact:
        return True
    if has_problem_script_noise(compact):
        return True
    if attempt.segment_count <= 0:
        return True
    if attempt.no_speech_prob >= 0.72 and attempt.avg_logprob <= -0.8:
        return True
    if attempt.compression_ratio >= 2.45:
        return True
    if attempt.avg_logprob <= -1.15:
        return True
    if language == BENGALI_LANGUAGE and requested_language == BENGALI_LANGUAGE:
        word_count = len(re.findall(r"\S+", compact))
        if attempt.avg_logprob <= -0.85 and word_count <= 2 and turn_duration_seconds >= 4.0:
            return True
        if attempt.language_probability <= 0.45 and attempt.avg_logprob <= -0.7:
            return True
    return False


def _mean_metric(segments, field_name: str, *, default: float) -> float:  # noqa: ANN001
    values = [float(getattr(segment, field_name, default)) for segment in segments]
    if not values:
        return default
    return float(sum(values) / len(values))


def _max_metric(segments, field_name: str, *, default: float) -> float:  # noqa: ANN001
    values = [float(getattr(segment, field_name, default)) for segment in segments]
    if not values:
        return default
    return float(max(values))


def _preview_text(value: str, limit: int = 100) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."
