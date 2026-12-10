"""Automatic end-of-turn detection for half-duplex conversations."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import logging
import math
import os
import threading
from typing import Callable

from ..config import get_setting

import numpy as np

from .microphone_stream import MicrophoneChunk, MicrophoneStream
from .vad import EnergyVoiceActivityDetector, VoiceActivityConfig


def _default_end_silence_seconds() -> float:
    raw = get_setting("GENIE_VOICE_END_SILENCE_SECONDS", "4.5")
    try:
        seconds = float(raw)
    except ValueError:
        return 4.5
    return seconds if math.isfinite(seconds) and seconds > 0 else 4.5


@dataclass(frozen=True, slots=True)
class TurnDetectorConfig:
    """Configuration for automatic turn detection."""

    min_speech_seconds: float = 0.24
    end_silence_seconds: float = field(default_factory=_default_end_silence_seconds)
    max_turn_seconds: float = 60.0
    warmup_chunks: int = 10
    pre_roll_chunks: int = 12
    listening_log_interval_seconds: float = 4.0
    silent_input_rms: float = 0.0003
    silent_input_recovery_seconds: float = 2.5


@dataclass(frozen=True, slots=True)
class DetectedTurn:
    """Detected user utterance audio."""

    samples: np.ndarray
    sample_rate: int
    started_at: datetime
    ended_at: datetime
    debug_wav_callback: Callable[[bytes], None] | None = None

    @property
    def duration_seconds(self) -> float:
        return len(self.samples) / float(self.sample_rate)


class TurnDetector:
    """Listen for one utterance, return when the user stops speaking."""

    def __init__(
        self,
        config: TurnDetectorConfig | None = None,
        *,
        vad: EnergyVoiceActivityDetector | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self.config = config or TurnDetectorConfig()
        self._vad = vad or EnergyVoiceActivityDetector(VoiceActivityConfig())
        self._logger = logger
        self._previous_peak_rms = 0.0

    def listen_for_turn(
        self,
        stream: MicrophoneStream,
        *,
        stop_event: threading.Event,
        finish_event: threading.Event | None = None,
    ) -> DetectedTurn | None:
        self._vad.reset()
        pre_roll: deque[MicrophoneChunk] = deque(maxlen=self.config.pre_roll_chunks)
        active_chunks: list[MicrophoneChunk] = []
        speech_duration = 0.0
        silence_duration = 0.0
        total_duration = 0.0
        turn_started_at: datetime | None = None
        listened_duration = 0.0
        peak_rms = 0.0
        last_threshold = self._vad.config.min_rms_threshold
        last_listening_log_at: datetime | None = None
        warmup_rms_values: list[float] = []
        warmup_chunks_remaining = max(0, int(self.config.warmup_chunks))
        silent_input_duration = 0.0
        recovery_attempted = False

        while not stop_event.is_set():
            chunk = stream.read_chunk(timeout=0.25)
            if chunk is None:
                if finish_event is not None and finish_event.is_set():
                    break
                continue

            if warmup_chunks_remaining > 0:
                pre_roll.append(chunk)
                listened_duration += chunk.duration_seconds
                chunk_rms = _chunk_rms(chunk)
                peak_rms = max(peak_rms, chunk_rms)
                warmup_rms_values.append(chunk_rms)
                warmup_chunks_remaining -= 1
                if warmup_chunks_remaining == 0:
                    last_threshold = self._apply_warmup_calibration(warmup_rms_values)
                    if self._logger is not None:
                        self._logger.info(
                            "Audio floor calibrated. noise_floor=%.4f threshold=%.4f chunks=%s",
                            self._vad.noise_floor,
                            last_threshold,
                            len(warmup_rms_values),
                        )
                if finish_event is not None and finish_event.is_set():
                    break
                continue

            measurement = self._vad.measure(chunk)
            is_speech = measurement.is_speech

            if turn_started_at is None and self._previous_peak_rms >= 0.02 and not recovery_attempted:
                silent_input_duration = (
                    silent_input_duration + chunk.duration_seconds
                    if measurement.rms <= self.config.silent_input_rms else 0.0
                )
                if silent_input_duration >= self.config.silent_input_recovery_seconds:
                    recovery_attempted = True
                    if self._logger is not None:
                        self._logger.warning("Microphone input stayed near digital silence after speech; reopening input stream.")
                    stream.stop()
                    if stop_event.is_set():
                        return None
                    stream.start()
                    self._vad.reset()
                    pre_roll.clear()
                    warmup_rms_values.clear()
                    warmup_chunks_remaining = max(0, int(self.config.warmup_chunks))
                    continue
            pre_roll.append(chunk)
            listened_duration += chunk.duration_seconds
            peak_rms = max(peak_rms, measurement.rms)
            last_threshold = measurement.threshold

            if turn_started_at is None:
                if not is_speech:
                    if finish_event is not None and finish_event.is_set():
                        break
                    if self._logger is not None and (
                        last_listening_log_at is None
                        or (chunk.captured_at - last_listening_log_at).total_seconds()
                        >= self.config.listening_log_interval_seconds
                    ):
                        self._logger.info(
                            "Listening for speech... rms=%.4f threshold=%.4f peak=%.4f",
                            measurement.rms,
                            measurement.threshold,
                            peak_rms,
                        )
                        last_listening_log_at = chunk.captured_at
                    continue
                if self._logger is not None:
                    self._logger.info(
                        "Speech detected. rms=%.4f threshold=%.4f",
                        measurement.rms,
                        measurement.threshold,
                    )
                turn_started_at = pre_roll[0].captured_at
                active_chunks.extend(pre_roll)
                total_duration = sum(item.duration_seconds for item in pre_roll)
                speech_duration = chunk.duration_seconds
                silence_duration = 0.0
                if finish_event is not None and finish_event.is_set():
                    break
                continue

            active_chunks.append(chunk)
            total_duration += chunk.duration_seconds
            if is_speech:
                speech_duration += chunk.duration_seconds
                silence_duration = 0.0
            else:
                silence_duration += chunk.duration_seconds

            if total_duration >= self.config.max_turn_seconds:
                break
            if finish_event is not None and finish_event.is_set():
                break
            if silence_duration >= self.config.end_silence_seconds:
                if speech_duration >= self.config.min_speech_seconds:
                    break
                if self._logger is not None:
                    self._logger.info("Discarding short speech trigger after %.2fs of speech.", speech_duration)
                active_chunks.clear()
                turn_started_at = None
                speech_duration = silence_duration = total_duration = 0.0

        if turn_started_at is None or not active_chunks or speech_duration < self.config.min_speech_seconds:
            if self._logger is not None and listened_duration > 0.0:
                self._logger.info(
                    "No speech turn detected before stop. listened=%.2fs peak_rms=%.4f threshold=%.4f",
                    listened_duration,
                    peak_rms,
                    last_threshold,
                )
            return None

        samples = np.concatenate([chunk.samples for chunk in active_chunks], axis=0)
        self._previous_peak_rms = peak_rms
        detected_turn = DetectedTurn(
            samples=samples,
            sample_rate=active_chunks[0].sample_rate,
            started_at=turn_started_at,
            ended_at=active_chunks[-1].captured_at,
        )
        if self._logger is not None:
            self._logger.info(
                "Turn captured. duration=%.2fs speech=%.2fs trailing_silence=%.2fs peak_rms=%.4f",
                detected_turn.duration_seconds,
                speech_duration,
                silence_duration,
                peak_rms,
            )
        return detected_turn

    def _apply_warmup_calibration(self, rms_values: list[float]) -> float:
        if not rms_values:
            self._vad.reset()
            return self._vad.config.min_rms_threshold

        estimated_floor = float(np.median(np.asarray(rms_values, dtype=np.float32)))
        estimated_floor = min(estimated_floor, self._vad.config.max_adaptive_threshold)
        self._vad.reset(noise_floor=estimated_floor)
        return max(
            self._vad.config.min_rms_threshold,
            min(
                max(
                    self._vad.config.min_rms_threshold,
                    self._vad.noise_floor * self._vad.config.speech_multiplier,
                    self._vad.noise_floor + self._vad.config.speech_offset,
                ),
                self._vad.config.max_adaptive_threshold,
            ),
        )


def _chunk_rms(chunk: MicrophoneChunk) -> float:
    if len(chunk.samples) == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(chunk.samples))))
