"""Capture a spoken request for the Development workspace."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np

from ..audio import MicrophoneStream
from ..audio.microphone_stream import CaptureProgress
from ..audio.turn_detector import DetectedTurn
from ..audio.voice_debug import VoiceDebugStore, wav_stats
from ..stt import SpeechToTextProvider, normalize_language_choice
from .manual_recording_service import _build_detected_turn


class VoiceInputError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(f"{code}: {message}")


class DictationService:
    def __init__(self, *, microphone_stream: MicrophoneStream,
                 speech_to_text: SpeechToTextProvider, logger: logging.Logger,
                 debug_directory: Path | None = None, debug_retention: int = 20) -> None:
        self._microphone_stream = microphone_stream
        self._speech_to_text = speech_to_text
        self._logger = logger
        self._debug = VoiceDebugStore(debug_directory, retention=debug_retention) if debug_directory else None
        self._stop_event = threading.Event()
        self._cancel_event = threading.Event()
        self._active = False
        self._started_at: float | None = None
        self._lock = threading.Lock()

    @property
    def is_active(self) -> bool:
        with self._lock:
            return self._active

    @property
    def debug_store(self) -> VoiceDebugStore | None:
        return self._debug

    def start(self, *, language_preference: str | None, input_device_index: int | None,
              on_finished: Callable[[str | None, str | None], None]) -> None:
        with self._lock:
            if self._active:
                raise RuntimeError("Dictation is already running.")
            self._active = True
            self._started_at = time.monotonic()
            self._stop_event = threading.Event()
            self._cancel_event = threading.Event()
        try:
            self._microphone_stream.set_input_device(input_device_index)
            threading.Thread(
                target=self._capture,
                args=(language_preference, on_finished),
                name="genie-development-dictation", daemon=True,
            ).start()
        except Exception:
            with self._lock:
                self._active = False
                self._started_at = None
            raise

    def stop(self) -> None:
        if self._started_at is not None:
            self._logger.info("Development voice stop requested elapsed=%.2fs",
                              time.monotonic() - self._started_at)
        self._stop_event.set()

    def cancel(self) -> None:
        self._cancel_event.set()
        self._stop_event.set()
        cancel = getattr(self._speech_to_text, "cancel", None)
        if callable(cancel):
            cancel()

    def _capture(self, language_preference: str | None,
                 on_finished: Callable[[str | None, str | None], None]) -> None:
        text: str | None = None
        error: str | None = None
        started = time.monotonic()
        stage = "capture"
        capture_timeout = False
        try:
            recording = self._debug.new_recording() if self._debug else None
            chunks = []
            strong_input_seen = False
            quiet_tail_seconds = 0.0
            source_suspected_lost = False
            with self._microphone_stream as stream:
                progress = CaptureProgress(stream, self._logger)
                config = getattr(stream, "config", None)
                self._logger.info(
                    "Development voice recording started device=%s rate=%s channels=%s dtype=%s chunk_ms=%s",
                    getattr(config, "device", "default"), getattr(config, "sample_rate", "unknown"),
                    getattr(config, "channels", "unknown"), getattr(config, "dtype", "unknown"),
                    getattr(config, "chunk_duration_ms", "unknown"),
                )
                last_audio = time.monotonic()
                while not self._stop_event.is_set():
                    chunk = stream.read_chunk(timeout=0.25)
                    progress.observe(chunk)
                    if chunk is not None:
                        chunks.append(chunk)
                        last_audio = time.monotonic()
                        if len(chunk.samples):
                            rms = float(np.sqrt(np.mean(np.square(chunk.samples, dtype=np.float64))))
                            if rms >= 0.01:
                                strong_input_seen = True
                                quiet_tail_seconds = 0.0
                            elif strong_input_seen and rms < 0.0005:
                                quiet_tail_seconds += chunk.duration_seconds
                                if quiet_tail_seconds >= 5 and not source_suspected_lost:
                                    source_suspected_lost = True
                                    self._logger.warning(
                                        "Microphone input fell near silence for %.1fs after strong audio; "
                                        "callbacks continue. Check the selected input device and host API.",
                                        quiet_tail_seconds,
                                    )
                            else:
                                quiet_tail_seconds = 0.0
                    elif hasattr(stream, "is_active") and not stream.is_active:
                        capture_timeout = True
                        self._logger.error("Development microphone stream became inactive during recording.")
                        break
                    elif time.monotonic() - last_audio > 3:
                        capture_timeout = True
                        break
                if hasattr(stream, "stop"):
                    stream.stop()
                while (chunk := stream.read_chunk(timeout=0)) is not None:
                    chunks.append(chunk)
                    progress.observe(chunk)
                progress.flush()
            diagnostics = stream.capture_diagnostics() if hasattr(stream, "capture_diagnostics") else None
            if self._cancel_event.is_set():
                return
            frames = sum(len(chunk.samples) for chunk in chunks)
            rate = chunks[0].sample_rate if chunks else getattr(config, "sample_rate", 0)
            self._logger.info(
                "Development voice recording ended elapsed=%.2fs audio_duration=%.2fs frames=%s bytes=%s "
                "rate=%s channels=1 chunks=%s speech_detected=%s diagnostics=%s",
                time.monotonic() - started, frames / rate if rate else 0, frames,
                frames * 4, rate, len(chunks),
                any(np.max(np.abs(chunk.samples)) >= 0.0005 for chunk in chunks if len(chunk.samples)),
                diagnostics,
            )
            captured_turn = _build_detected_turn(chunks) if chunks and frames else None
            if captured_turn is not None and self._debug and recording and rate > 0:
                raw_path = self._debug.save_raw(recording, captured_turn.samples, rate)
                self._log_wav("Raw recording", raw_path)
            if capture_timeout:
                raise VoiceInputError("MICROPHONE_STREAM_LOST", "Microphone stopped delivering audio or its stream became inactive.")
            if diagnostics and (diagnostics.dropped_frames or diagnostics.overflow_count or
                                diagnostics.stream_errors or diagnostics.received_frames != frames):
                raise VoiceInputError("MICROPHONE_ERROR", "Microphone audio was lost during recording.")
            if not chunks or not frames:
                raise VoiceInputError("NO_AUDIO_CAPTURED", "No audio was captured. Check the selected microphone.")
            if rate <= 0 or any(chunk.sample_rate != rate or chunk.samples.ndim != 1 or
                   not np.isfinite(chunk.samples).all() for chunk in chunks):
                raise VoiceInputError("MICROPHONE_ERROR", "Microphone returned invalid audio.")
            assert captured_turn is not None
            if self._debug and recording:
                captured_turn = DetectedTurn(
                    captured_turn.samples, captured_turn.sample_rate,
                    captured_turn.started_at, captured_turn.ended_at,
                    lambda data: self._save_prepared(recording, data),
                )
            if _is_quiet(captured_turn):
                raise VoiceInputError("NO_SPEECH_DETECTED", "No clear speech was captured. Check the selected microphone.")
            language = normalize_language_choice(language_preference)
            stage = "transcription"
            self._logger.info("Development voice transcription started provider=%s language=%s duration=%.2fs rate=%s",
                              getattr(self._speech_to_text, "provider_name", "unknown"),
                              language or "auto", captured_turn.duration_seconds, rate)
            transcription_started = time.monotonic()
            try:
                text = self._speech_to_text.transcribe(captured_turn, language_preference=language).text.strip()
            except RuntimeError as exc:
                if "could_not_understand" not in str(exc) or (
                    " | " in str(exc) and any("could_not_understand" not in part
                                             for part in str(exc).split(" | "))
                ):
                    raise
                if captured_turn.duration_seconds <= 6:
                    raise VoiceInputError("SPEECH_NOT_RECOGNIZED", "Speech could not be recognized.") from exc
                if source_suspected_lost and quiet_tail_seconds >= 5:
                    raise VoiceInputError(
                        "MICROPHONE_STREAM_LOST",
                        "Input became nearly silent after speech while the microphone stream stayed active. "
                        "Select another microphone input in Settings.",
                    ) from exc
                self._logger.info("Retrying development voice transcription in sections.")
                section_lengths = ((8, 10), (4, 6)) if captured_turn.duration_seconds >= 12 else ((4, 6),)
                for target_seconds, max_seconds in section_lengths:
                    sections = _split_long_turn(captured_turn, target_seconds=target_seconds,
                                                max_seconds=max_seconds)
                    recovered = []
                    failed = False
                    for section in sections:
                        if _is_quiet(section):
                            continue
                        try:
                            part = self._speech_to_text.transcribe(section, language_preference=language).text.strip()
                        except RuntimeError as section_error:
                            if "could_not_understand" not in str(section_error):
                                raise
                            failed = True
                            break
                        if not part:
                            failed = True
                            break
                        recovered.append(part)
                    if not failed and recovered:
                        text = " ".join(recovered)
                        break
                if not text:
                    raise VoiceInputError("SPEECH_NOT_RECOGNIZED", "Speech could not be recognized in the recording.") from exc
            if not text:
                raise VoiceInputError("EMPTY_TRANSCRIPTION", "Speech recognition returned no text.")
            if self._cancel_event.is_set():
                text = None
                return
            self._logger.info("Development voice transcription succeeded characters=%s duration=%.2fs",
                              len(text), time.monotonic() - transcription_started)
        except Exception as exc:
            if isinstance(exc, VoiceInputError):
                error = str(exc)
            else:
                if isinstance(exc, TimeoutError) or "timeout" in type(exc).__name__.lower():
                    code = "TIMEOUT"
                    error = str(VoiceInputError(
                        code, "Speech recognition timed out. Check your connection and try again.",
                    ))
                else:
                    code = "MICROPHONE_ERROR" if stage == "capture" else "TRANSCRIPTION_ERROR"
                    error = str(VoiceInputError(code, f"{type(exc).__name__}: {exc}"))
            if isinstance(exc, (VoiceInputError, TimeoutError)):
                self._logger.warning("Development voice request failed type=%s stage=%s detail=%s",
                                     code if not isinstance(exc, VoiceInputError) else exc.code,
                                     stage, exc)
            else:
                self._logger.exception("Development voice request failed type=%s stage=%s",
                                       error.split(":", 1)[0], stage)
        finally:
            if self._cancel_event.is_set():
                text = None
                error = None
            with self._lock:
                self._active = False
                self._started_at = None
            on_finished(text, error)

    def _save_prepared(self, recording: str, data: bytes) -> None:
        assert self._debug is not None
        path = self._debug.save_prepared(recording, data)
        self._log_wav("Prepared STT audio", path)

    def _log_wav(self, label: str, path: Path) -> None:
        frames, rate, channels, duration, rms, peak = wav_stats(path.read_bytes())
        self._logger.info("%s duration=%.2fs frames=%s sample_rate=%s channels=%s rms=%.4f peak=%.4f file=%s",
                          label, duration, frames, rate, channels, rms, peak, path)


def _is_quiet(turn: DetectedTurn) -> bool:
    if not len(turn.samples):
        return True
    frame_size = max(1, turn.sample_rate // 10)
    return all(float(np.sqrt(np.mean(np.square(turn.samples[pos:pos + frame_size])))) < 0.0005
               for pos in range(0, len(turn.samples), frame_size))


def _split_long_turn(turn: DetectedTurn, *, target_seconds: int = 8,
                     max_seconds: int = 10) -> list[DetectedTurn]:
    """Cut near a quiet point so the retry is less likely to split a word."""
    samples = turn.samples
    rate = turn.sample_rate
    sections: list[DetectedTurn] = []
    start = 0
    while len(samples) - start > max_seconds * rate:
        low = start + max(2, target_seconds - 2) * rate
        high = min(start + max_seconds * rate, len(samples) - 2 * rate)
        step = max(1, rate // 10)
        target = start + target_seconds * rate
        boundary = min(range(low, high + 1, step),
                       key=lambda pos: (float(np.mean(np.abs(samples[pos:pos + step]))),
                                        abs(pos - target)))
        sections.append(DetectedTurn(samples[start:boundary], rate, turn.started_at, turn.ended_at,
                                     turn.debug_wav_callback))
        start = boundary
    sections.append(DetectedTurn(samples[start:], rate, turn.started_at, turn.ended_at,
                                 turn.debug_wav_callback))
    return sections
