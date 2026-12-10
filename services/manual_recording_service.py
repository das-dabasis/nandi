"""Manual long-form recording mode for the standalone assistant."""

from __future__ import annotations

from datetime import timedelta
import logging
from pathlib import Path
import threading
import tempfile
import time
import wave

import numpy as np

from ..audio import DetectedTurn, MicrophoneStream, MicrophoneChunk
from ..audio.microphone_stream import CaptureProgress
from ..conversation import TurnOrchestrator
from ..stt import SpeechToTextProvider, normalize_language_choice
from ..tts import AssistantSpeaker
from .conversation_service import AssistantNoticeTurn, ConversationCallbacks, _transcription_retry_prompt
from .memory_service import AssistantMemoryService


class ManualRecordingService:
    """Capture one long-form recording, then process it as a single assistant turn."""

    def __init__(
        self,
        *,
        memory_service: AssistantMemoryService,
        orchestrator: TurnOrchestrator,
        microphone_stream: MicrophoneStream,
        speech_to_text: SpeechToTextProvider,
        speaker: AssistantSpeaker,
        logger: logging.Logger,
    ) -> None:
        self._memory_service = memory_service
        self._orchestrator = orchestrator
        self._microphone_stream = microphone_stream
        self._speech_to_text = speech_to_text
        self._speaker = speaker
        self._logger = logger
        self._worker: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._cancel_event = threading.Event()
        self._session_id: str | None = None
        self._lifecycle_lock = threading.Lock()

    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def is_active(self) -> bool:
        return self._session_id is not None

    def start_recording(
        self,
        *,
        language_preference: str | None,
        input_device_index: int | None = None,
        callbacks: ConversationCallbacks,
    ) -> str:
        with self._lifecycle_lock:
            if self._session_id is not None:
                raise RuntimeError("A recording session is already running.")
            self._stop_event = threading.Event()
            self._cancel_event = threading.Event()
            self._microphone_stream.set_input_device(input_device_index)
            session = self._memory_service.start_session(
                title="Voice note",
                metadata={
                    "conversation_mode": "recording",
                    "language_preference": normalize_language_choice(language_preference) or "auto",
                    "input_device_index": input_device_index,
                },
            )
            self._session_id = session.id
            callbacks.on_session_started(session.id)
            self._worker = threading.Thread(
                target=self._run_recording,
                args=(session.id, language_preference, callbacks),
                daemon=True,
            )
            self._worker.start()
        return session.id

    def stop_recording(self) -> None:
        self._stop_event.set()

    def cancel_recording(self) -> None:
        self._cancel_event.set()
        self._stop_event.set()

    def _run_recording(
        self,
        session_id: str,
        language_preference: str | None,
        callbacks: ConversationCallbacks,
    ) -> None:
        requested_language = normalize_language_choice(language_preference)
        try:
            with tempfile.TemporaryDirectory(prefix="genie-recording-") as temporary_dir:
                wav_path = Path(temporary_dir) / "capture.wav"
                with self._microphone_stream as stream:
                    started = time.monotonic()
                    config = getattr(stream, "config", None)
                    rate = getattr(config, "sample_rate", None)
                    channels = getattr(config, "channels", 1)
                    self._logger.info("Manual recording started. session=%s device=%s rate=%s channels=%s",
                                      session_id, getattr(config, "device", "unknown"), rate, channels)
                    callbacks.on_status_changed("Recording")
                    markers, captured_frames, chunk_count = self._collect_chunks(stream, wav_path)
                    duration = time.monotonic() - started
                if self._cancel_event.is_set():
                    return
                diagnostics = stream.capture_diagnostics() if hasattr(stream, "capture_diagnostics") else None
                expected_frames = diagnostics.received_frames if diagnostics else captured_frames
                self._logger.info(
                    "Manual recording stopped. session=%s duration=%.2fs expected_frames=%s "
                    "captured_frames=%s dropped_frames=%s dropped_chunks=%s overflows=%s stream_errors=%s",
                    session_id, duration, expected_frames, captured_frames,
                    diagnostics.dropped_frames if diagnostics else 0,
                    diagnostics.dropped_chunks if diagnostics else 0,
                    diagnostics.overflow_count if diagnostics else 0,
                    diagnostics.stream_errors if diagnostics else (),
                )
                if diagnostics and (diagnostics.dropped_frames or diagnostics.stream_errors or
                                    diagnostics.received_frames != captured_frames):
                    raise RuntimeError("Microphone audio was lost or interrupted. Recording was not sent to transcription; check the recording log.")
                if not markers or not captured_frames:
                    raise RuntimeError("No audio data was captured from the microphone.")
                with wave.open(str(wav_path), "rb") as wav_file:
                    if wav_file.getnframes() != captured_frames:
                        raise RuntimeError("Recorded WAV frame count does not match captured audio.")
                    samples = np.frombuffer(wav_file.readframes(captured_frames), dtype="<i2").astype(np.float32) / 32768.0
                if not np.isfinite(samples).all():
                    raise RuntimeError("Recorded audio contains invalid samples.")
                detected_turn = _build_detected_turn(markers, samples=samples)
                self._logger.info(
                    "Manual recording captured. duration=%.2fs chunks=%s",
                    detected_turn.duration_seconds,
                    chunk_count,
                )

                callbacks.on_status_changed("Processing")
                try:
                    transcript = self._speech_to_text.transcribe(
                        detected_turn,
                        language_preference=requested_language,
                    )
                except RuntimeError as exc:
                    self._logger.warning("Recording could not be transcribed: %s", exc)
                    language = requested_language or "en"
                    message = _transcription_retry_prompt(language)
                    callbacks.on_assistant_turn(AssistantNoticeTurn(text=message, language=language), "unknown")
                    callbacks.on_status_changed("Speaking")
                    self._speaker.speak(message, language=language)
                    return
                transcript_text = transcript.text.strip()
                if self._cancel_event.is_set():
                    return
                if not transcript_text:
                    raise RuntimeError("No speech was transcribed from the recording.")

                self._logger.info(
                    "Manual recording transcription result language=%s text=%s",
                    transcript.language or requested_language or "unknown",
                    _preview_text(transcript_text),
                )
                result = self._orchestrator.process_user_turn(
                    session_id=session_id,
                    user_text=transcript_text,
                    language=transcript.language or requested_language or "en",
                    user_source_type="recording",
                )
                if self._cancel_event.is_set():
                    return
                callbacks.on_user_turn(result.user_turn)
                callbacks.on_assistant_turn(result.assistant_turn, result.response_source)

                callbacks.on_status_changed("Speaking")
                self._speaker.speak(result.answer_text, language=result.assistant_turn.language)
        except Exception as exc:
            if self._cancel_event.is_set():
                return
            if hasattr(self._microphone_stream, "capture_diagnostics"):
                self._logger.error("Manual recording failure diagnostics: %s",
                                   self._microphone_stream.capture_diagnostics())
            self._logger.exception("Manual recording failed.")
            callbacks.on_error(str(exc))
        finally:
            self._memory_service.end_session(session_id)
            callbacks.on_status_changed("Idle")
            with self._lifecycle_lock:
                self._session_id = None
            callbacks.on_session_ended(session_id)

    def _collect_chunks(self, stream: MicrophoneStream, wav_path: Path) -> tuple[list[MicrophoneChunk], int, int]:
        markers: list[MicrophoneChunk] = []
        frames = 0
        chunk_count = 0
        configured_rate = getattr(getattr(stream, "config", None), "sample_rate", None)
        rate = configured_rate or 16_000
        progress = CaptureProgress(stream, self._logger)
        with wave.open(str(wav_path), "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(rate)
            last_audio = time.monotonic()
            while not self._stop_event.is_set():
                chunk = stream.read_chunk(timeout=0.1)
                progress.observe(chunk)
                if chunk is None:
                    if hasattr(stream, "is_active") and not stream.is_active:
                        raise RuntimeError("Microphone stream became inactive during recording.")
                    if time.monotonic() - last_audio > 3:
                        raise RuntimeError("Microphone stopped delivering audio; check the device connection.")
                    continue
                if not markers:
                    rate = chunk.sample_rate
                    wav_file.setframerate(rate)
                if (rate <= 0 or chunk.sample_rate != rate or
                        (configured_rate is not None and chunk.sample_rate != configured_rate) or
                        chunk.samples.ndim != 1 or not np.isfinite(chunk.samples).all()):
                    raise RuntimeError("Microphone produced invalid audio or changed sample rate.")
                wav_file.writeframesraw((np.clip(chunk.samples, -1, 1) * 32767).astype("<i2").tobytes())
                frames += len(chunk.samples)
                _update_markers(markers, chunk)
                chunk_count += 1
                last_audio = time.monotonic()
            stream.stop()
            while True:
                if self._cancel_event.is_set():
                    break
                chunk = stream.read_chunk(timeout=0)
                if chunk is None:
                    break
                progress.observe(chunk)
                if chunk.sample_rate != rate or chunk.samples.ndim != 1 or not np.isfinite(chunk.samples).all():
                    raise RuntimeError("Microphone produced invalid audio or changed sample rate.")
                wav_file.writeframesraw((np.clip(chunk.samples, -1, 1) * 32767).astype("<i2").tobytes())
                frames += len(chunk.samples)
                _update_markers(markers, chunk)
                chunk_count += 1
            progress.flush()
        return markers, frames, chunk_count


def _update_markers(markers: list[MicrophoneChunk], chunk: MicrophoneChunk) -> None:
    marker = MicrophoneChunk(np.empty(0, dtype=np.float32), chunk.sample_rate, chunk.captured_at)
    if not markers or len(markers) == 1:
        markers.append(marker)
    else:
        markers[-1] = marker


def _build_detected_turn(chunks: list[MicrophoneChunk], *, samples: np.ndarray | None = None) -> DetectedTurn:
    if samples is None:
        samples = np.concatenate([chunk.samples for chunk in chunks], axis=0)
    started_at = chunks[0].captured_at
    duration_seconds = len(samples) / float(chunks[0].sample_rate)
    ended_at = max(chunks[-1].captured_at, started_at + timedelta(seconds=duration_seconds))
    return DetectedTurn(
        samples=samples,
        sample_rate=chunks[0].sample_rate,
        started_at=started_at,
        ended_at=ended_at,
    )


def _preview_text(value: str, limit: int = 240) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."
