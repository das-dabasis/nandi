"""Microphone stream wrapper for chunked audio capture."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from collections import deque
import importlib
import logging
import sys
import queue
import threading
import time
from typing import Any, Callable

import numpy as np


@dataclass(frozen=True, slots=True)
class MicrophoneStreamConfig:
    """Configuration for chunked microphone streaming."""

    sample_rate: int = 16_000
    channels: int = 1
    dtype: str = "float32"
    chunk_duration_ms: int = 30
    device: int | None = None

    @property
    def frames_per_chunk(self) -> int:
        return max(1, int(self.sample_rate * self.chunk_duration_ms / 1000))


@dataclass(frozen=True, slots=True)
class AudioInputDeviceInfo:
    """Metadata for one selectable microphone input device."""

    index: int
    name: str
    max_input_channels: int
    default_samplerate: float
    is_default: bool = False

    @property
    def display_name(self) -> str:
        prefix = "Default" if self.is_default else f"Device {self.index}"
        samplerate = int(self.default_samplerate) if self.default_samplerate else 0
        return f"{prefix}: {self.name} ({self.max_input_channels}ch, {samplerate} Hz)"


@dataclass(frozen=True, slots=True)
class MicrophoneChunk:
    """One chunk of microphone audio."""

    samples: np.ndarray
    sample_rate: int
    captured_at: datetime

    @property
    def duration_seconds(self) -> float:
        return len(self.samples) / float(self.sample_rate)


@dataclass(frozen=True, slots=True)
class CaptureDiagnostics:
    received_frames: int
    queued_frames: int
    dropped_frames: int
    dropped_chunks: int
    overflow_count: int
    stream_errors: tuple[str, ...]
    callback_count: int = 0
    source_frames: int = 0
    source_rms: float = 0.0
    source_peak: float = 0.0
    clipping_frames: int = 0


class CaptureProgress:
    """Report the audio actually read by a recording worker each second."""

    def __init__(self, stream: "MicrophoneStream", logger: logging.Logger) -> None:
        self._stream = stream
        self._logger = logger
        self._started = self._interval_started = time.monotonic()
        self._chunks = self._frames = 0
        self._energy = self._peak = 0.0

    def observe(self, chunk: MicrophoneChunk | None) -> None:
        if chunk is not None and len(chunk.samples):
            samples = chunk.samples
            self._chunks += 1
            self._frames += len(samples)
            self._energy += float(np.sum(np.square(samples, dtype=np.float64)))
            self._peak = max(self._peak, float(np.max(np.abs(samples))))
        if time.monotonic() - self._interval_started >= 1.0:
            self.flush()

    def flush(self) -> None:
        now = time.monotonic()
        if not self._chunks and now - self._interval_started < 1.0:
            return
        diagnostics = self._stream.capture_diagnostics() if hasattr(self._stream, "capture_diagnostics") else None
        self._logger.info(
            "Microphone capture t=%.1fs chunks=%s frames=%s rms=%.6f peak=%.6f "
            "stream_active=%s callbacks=%s callback_frames=%s source_frames=%s "
            "source_rms=%.6f source_peak=%.6f clipping_frames=%s dropped_frames=%s "
            "input_overflow=%s callback_status=%s",
            now - self._started, self._chunks, self._frames,
            (self._energy / self._frames) ** 0.5 if self._frames else 0.0,
            self._peak, getattr(self._stream, "is_active", "unknown"),
            getattr(diagnostics, "callback_count", "unknown"),
            getattr(diagnostics, "received_frames", "unknown"),
            getattr(diagnostics, "source_frames", "unknown"),
            getattr(diagnostics, "source_rms", 0.0),
            getattr(diagnostics, "source_peak", 0.0),
            getattr(diagnostics, "clipping_frames", "unknown"),
            getattr(diagnostics, "dropped_frames", "unknown"),
            getattr(diagnostics, "overflow_count", "unknown"),
            getattr(diagnostics, "stream_errors", ()),
        )
        self._interval_started = now
        self._chunks = self._frames = 0
        self._energy = self._peak = 0.0


class MicrophoneStream:
    """Buffered microphone stream for the half-duplex conversation loop."""

    def __init__(
        self,
        config: MicrophoneStreamConfig | None = None,
        *,
        logger: logging.Logger,
    ) -> None:
        self.config = config or MicrophoneStreamConfig()
        self._logger = logger
        self._queue: queue.Queue[MicrophoneChunk] = queue.Queue(
            maxsize=max(1, 60_000 // max(1, self.config.chunk_duration_ms))
        )
        self._stream = None
        self._lock = threading.Lock()
        self._enabled = True
        self._generation = 0
        self._level_callback: Callable[[float], None] | None = None
        self._received_frames = 0
        self._queued_frames = 0
        self._dropped_frames = 0
        self._dropped_chunks = 0
        self._overflow_count = 0
        self._stream_errors: list[str] = []
        self._callback_count = 0
        self._source_rate = self.config.sample_rate
        self._source_frames = self._clipping_frames = 0
        self._source_levels: deque[tuple[int, float, float]] = deque(maxlen=40)

    def capture_diagnostics(self) -> CaptureDiagnostics:
        try:
            recent_levels = tuple(self._source_levels)
        except RuntimeError:
            recent_levels = ()
        recent_frames = sum(item[0] for item in recent_levels)
        return CaptureDiagnostics(
            self._received_frames, self._queued_frames, self._dropped_frames,
            self._dropped_chunks, self._overflow_count, tuple(self._stream_errors),
            self._callback_count,
            self._source_frames,
            (sum(item[1] for item in recent_levels) / recent_frames) ** 0.5
            if recent_frames else 0.0,
            max((item[2] for item in recent_levels), default=0.0),
            self._clipping_frames,
        )

    @property
    def is_active(self) -> bool:
        stream = self._stream
        return bool(stream is not None and getattr(stream, "active", False))

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self._enabled = bool(enabled)
            if not enabled:
                self._generation += 1
        if not enabled:
            self.stop()
            self.clear_buffer()

    def set_level_callback(self, callback: Callable[[float], None] | None) -> None:
        self._level_callback = callback

    def __enter__(self) -> "MicrophoneStream":
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:  # noqa: ANN001
        del exc_type, exc_value, traceback
        self.stop()

    def start(self) -> None:
        with self._lock:
            if not self._enabled:
                raise RuntimeError("Microphone is off.")
            if self._stream is not None:
                return
            self.clear_buffer()
            self._received_frames = self._queued_frames = 0
            self._dropped_frames = self._dropped_chunks = self._overflow_count = 0
            self._stream_errors = []
            self._callback_count = 0
            self._source_frames = self._clipping_frames = 0
            self._source_levels.clear()
            sounddevice = _load_sounddevice()
            device_index = self.config.device
            if device_index is None:
                device_index = _default_input_device_index(sounddevice)
            selected_device = describe_audio_input_device(device_index)
            device_info = _normalize_device_dict(sounddevice.query_devices(device_index))
            source_rate = int(device_info.get("default_samplerate", self.config.sample_rate))
            if source_rate <= 0:
                source_rate = self.config.sample_rate
            self._source_rate = source_rate
            host_api = sounddevice.query_hostapis(int(device_info["hostapi"]))["name"]
            stream = sounddevice.InputStream(
                samplerate=source_rate,
                channels=self.config.channels,
                dtype=self.config.dtype,
                blocksize=max(1, round(source_rate * self.config.chunk_duration_ms / 1000)),
                device=device_index,
                callback=self._callback,
            )
            try:
                stream.start()
            except Exception:
                stream.close()
                raise
            self._stream = stream
            self._logger.info("Microphone stream opened. device=%s host_api=%s source_rate=%s "
                              "output_rate=%s channels=%s", selected_device, host_api,
                              source_rate, self.config.sample_rate, self.config.channels)

    def stop(self) -> None:
        with self._lock:
            stream = self._stream
            self._stream = None
        if stream is None:
            return
        try:
            stream.stop()
        finally:
            stream.close()
        if self._level_callback is not None:
            self._level_callback(0.0)
        self._logger.info("Microphone stream closed.")

    def set_input_device(self, device_index: int | None) -> None:
        if self._stream is not None:
            raise RuntimeError("Cannot change the microphone device while the stream is running.")
        self.config = MicrophoneStreamConfig(
            sample_rate=self.config.sample_rate,
            channels=self.config.channels,
            dtype=self.config.dtype,
            chunk_duration_ms=self.config.chunk_duration_ms,
            device=device_index,
        )

    def read_chunk(self, timeout: float = 0.25) -> MicrophoneChunk | None:
        if not self._enabled:
            return None
        try:
            chunk = self._queue.get(timeout=timeout)
        except queue.Empty:
            return None
        if not self._enabled:
            return None
        if self._level_callback is not None:
            rms = float(np.sqrt(np.mean(chunk.samples * chunk.samples))) if len(chunk.samples) else 0.0
            try:
                self._level_callback(min(1.0, rms * 8.0))
            except Exception:
                self._logger.exception("Microphone level callback failed.")
        return chunk

    def clear_buffer(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        del time_info
        if not self._enabled:
            return
        generation = self._generation
        self._callback_count += 1
        self._source_frames += frames
        output_frames = round(frames * self.config.sample_rate / self._source_rate)
        self._received_frames += output_frames
        if status:
            self._overflow_count += int(bool(getattr(status, "input_overflow", False)))
            description = str(status)
            if description not in self._stream_errors:
                self._stream_errors.append(description)
        try:
            if indata.ndim != 2 or indata.shape != (frames, self.config.channels):
                raise ValueError(f"invalid callback buffer shape {indata.shape}, expected ({frames}, {self.config.channels})")
            source = indata.reshape(-1)
            self._source_levels.append((len(source), float(np.sum(np.square(source, dtype=np.float64))),
                                        float(np.max(np.abs(source))) if len(source) else 0.0))
            self._clipping_frames += int(np.count_nonzero(np.abs(source) >= 0.999))
            samples = _convert_sample_rate(source, self._source_rate, self.config.sample_rate)
            chunk = MicrophoneChunk(samples, self.config.sample_rate, datetime.now(tz=UTC))
            with self._lock:
                if not self._enabled or generation != self._generation:
                    return
                self._queue.put_nowait(chunk)
                self._queued_frames += len(samples)
        except queue.Full:
            self._dropped_frames += len(samples)
            self._dropped_chunks += 1
        except Exception as exc:
            self._dropped_frames += output_frames
            self._dropped_chunks += 1
            description = f"audio callback: {type(exc).__name__}: {exc}"
            if description not in self._stream_errors:
                self._stream_errors.append(description)


def _load_sounddevice():
    try:
        return importlib.import_module("sounddevice")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "The assistant microphone stream requires the 'sounddevice' package. "
            "Install the genie_assistant requirements first."
        ) from exc


def _convert_sample_rate(samples: np.ndarray, source_rate: int, target_rate: int) -> np.ndarray:
    if source_rate == target_rate:
        return samples.copy()
    output_frames = round(len(samples) * target_rate / source_rate)
    if not output_frames:
        return np.empty(0, dtype=np.float32)
    # Smooth high frequencies before reducing the rate; each callback is one fixed-duration block.
    width = max(1, source_rate // target_rate)
    filtered = np.convolve(samples, np.ones(width) / width, mode="same") if width > 1 else samples
    positions = np.arange(output_frames) * source_rate / target_rate
    return np.interp(positions, np.arange(len(samples)), filtered).astype(np.float32)


def list_audio_input_devices() -> tuple[AudioInputDeviceInfo, ...]:
    sounddevice = _load_sounddevice()
    default_input_index = _default_input_device_index(sounddevice)
    devices: list[AudioInputDeviceInfo] = []
    for index, raw_device in enumerate(sounddevice.query_devices()):
        device = _normalize_device_dict(raw_device)
        max_input_channels = int(device.get("max_input_channels", 0))
        if max_input_channels <= 0:
            continue
        devices.append(
            AudioInputDeviceInfo(
                index=index,
                name=str(device.get("name", f"Input {index}")),
                max_input_channels=max_input_channels,
                default_samplerate=float(device.get("default_samplerate", 0.0) or 0.0),
                is_default=index == default_input_index,
            )
        )
    return tuple(devices)


def describe_audio_input_device(device_index: int | None) -> str:
    if device_index is None:
        devices = list_audio_input_devices()
        default_device = next((device for device in devices if device.is_default), None)
        if default_device is None:
            return "System default input device"
        return default_device.display_name
    devices = {device.index: device for device in list_audio_input_devices()}
    if device_index in devices:
        return devices[device_index].display_name
    return f"Device {device_index}"


def _default_input_device_index(sounddevice) -> int | None:  # noqa: ANN001
    if sys.platform == "win32" and hasattr(sounddevice, "query_hostapis"):
        for api in sounddevice.query_hostapis():
            if api["name"] == "Windows WASAPI" and int(api["default_input_device"]) >= 0:
                return int(api["default_input_device"])
    default_device = getattr(sounddevice, "default", None)
    if default_device is None:
        return None
    raw_value = getattr(default_device, "device", None)
    if raw_value is None:
        return None
    if hasattr(raw_value, "__getitem__"):
        try:
            return int(raw_value[0])
        except (TypeError, ValueError, IndexError, KeyError):
            pass
    try:
        return int(raw_value)
    except (TypeError, ValueError):
        return None


def _normalize_device_dict(raw_device: Any) -> dict[str, Any]:
    if hasattr(raw_device, "items"):
        return dict(raw_device.items())
    if isinstance(raw_device, dict):
        return dict(raw_device)
    return {
        "name": getattr(raw_device, "name", "Unknown input"),
        "max_input_channels": getattr(raw_device, "max_input_channels", 0),
        "default_samplerate": getattr(raw_device, "default_samplerate", 0.0),
        "hostapi": getattr(raw_device, "hostapi", 0),
    }
