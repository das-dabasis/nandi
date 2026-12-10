"""Simple energy-based VAD for half-duplex turn detection."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .microphone_stream import MicrophoneChunk


@dataclass(frozen=True, slots=True)
class VoiceActivityConfig:
    """Configuration for energy-based voice detection."""

    min_rms_threshold: float = 0.003
    speech_multiplier: float = 1.8
    speech_offset: float = 0.0015
    adaptation_rate: float = 0.12
    max_adaptive_threshold: float = 0.015


@dataclass(frozen=True, slots=True)
class VoiceActivityMeasurement:
    """One VAD measurement for a microphone chunk."""

    rms: float
    threshold: float
    noise_floor: float
    is_speech: bool


class EnergyVoiceActivityDetector:
    """Adaptive RMS-based voice activity detector."""

    def __init__(self, config: VoiceActivityConfig | None = None) -> None:
        self.config = config or VoiceActivityConfig()
        self._noise_floor = self.config.min_rms_threshold / 3

    @property
    def noise_floor(self) -> float:
        return self._noise_floor

    def reset(self, *, noise_floor: float | None = None) -> None:
        baseline = self.config.min_rms_threshold / 3
        if noise_floor is None:
            self._noise_floor = baseline
            return
        self._noise_floor = max(baseline, float(noise_floor))

    def measure(self, chunk: MicrophoneChunk) -> VoiceActivityMeasurement:
        rms = float(np.sqrt(np.mean(np.square(chunk.samples)))) if len(chunk.samples) else 0.0
        adaptive_threshold = max(
            self.config.min_rms_threshold,
            self._noise_floor * self.config.speech_multiplier,
            self._noise_floor + self.config.speech_offset,
        )
        threshold = max(
            self.config.min_rms_threshold,
            min(adaptive_threshold, self.config.max_adaptive_threshold),
        )
        is_speech = rms >= threshold
        if not is_speech:
            self._noise_floor = ((1.0 - self.config.adaptation_rate) * self._noise_floor) + (
                self.config.adaptation_rate * rms
            )
        return VoiceActivityMeasurement(
            rms=rms,
            threshold=threshold,
            noise_floor=self._noise_floor,
            is_speech=is_speech,
        )

    def is_speech(self, chunk: MicrophoneChunk) -> bool:
        return self.measure(chunk).is_speech
