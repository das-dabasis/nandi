"""Development voice capture snapshots and bounded retention."""

from __future__ import annotations

from datetime import datetime
import io
from pathlib import Path
import struct
import wave

import numpy as np


class VoiceDebugStore:
    def __init__(self, directory: Path, *, retention: int = 20) -> None:
        self.directory = Path(directory)
        self.retention = max(1, retention)

    def new_recording(self) -> str:
        self.directory.joinpath("raw").mkdir(parents=True, exist_ok=True)
        self.directory.joinpath("prepared").mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("voice_%Y-%m-%d_%H-%M-%S_%f")
        self._prune()
        return stamp

    def save_raw(self, recording: str, samples: np.ndarray, rate: int) -> Path:
        return self._write("raw", recording, raw_float_wav(samples, rate))

    def save_prepared(self, recording: str, wav_bytes: bytes) -> Path:
        return self._write("prepared", recording, wav_bytes)

    def latest(self, kind: str) -> Path | None:
        if kind not in {"raw", "prepared"}:
            raise ValueError("Unknown recording kind")
        files = sorted(self.directory.joinpath(kind).glob("voice_*_" + kind + ".wav"))
        return files[-1] if files else None

    def _write(self, kind: str, recording: str, data: bytes) -> Path:
        path = self.directory / kind / f"{recording}_{kind}.wav"
        path.write_bytes(data)
        return path

    def _prune(self) -> None:
        raw_files = sorted(self.directory.joinpath("raw").glob("voice_*_raw.wav"))
        for old in raw_files[:max(0, len(raw_files) - self.retention + 1)]:
            old.unlink()
            self.directory.joinpath("prepared", old.name.replace("_raw.wav", "_prepared.wav")).unlink(missing_ok=True)


def wav_stats(data: bytes) -> tuple[int, int, int, float, float, float]:
    format_code = struct.unpack_from("<H", data, 20)[0]
    if format_code == 3:
        channels, rate = struct.unpack_from("<HI", data, 22)
        pcm = np.frombuffer(data, dtype="<f4", offset=44)
        frames = pcm.size // channels
    else:
        with wave.open(io.BytesIO(data), "rb") as wav:
            frames, rate, channels = wav.getnframes(), wav.getframerate(), wav.getnchannels()
            pcm = np.frombuffer(wav.readframes(frames), dtype="<i2").astype(np.float32) / 32767
    rms = float(np.sqrt(np.mean(pcm * pcm))) if pcm.size else 0.0
    peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
    return frames, rate, channels, frames / rate, rms, peak


def raw_float_wav(samples: np.ndarray, rate: int) -> bytes:
    """Write IEEE float WAV without changing the captured float32 samples."""
    sample_bytes = np.asarray(samples, dtype="<f4").tobytes()
    fmt = struct.pack("<HHIIHH", 3, 1, rate, rate * 4, 4, 32)
    return (b"RIFF" + struct.pack("<I", 36 + len(sample_bytes)) + b"WAVE"
            + b"fmt " + struct.pack("<I", 16) + fmt
            + b"data" + struct.pack("<I", len(sample_bytes)) + sample_bytes)


def samples_to_wav(samples: np.ndarray, rate: int) -> bytes:
    """Encode captured float samples as playable PCM without trimming or gain."""
    pcm = (np.clip(samples, -1.0, 1.0) * 32767).astype("<i2")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())
    return output.getvalue()
