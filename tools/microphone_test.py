"""Independent, native-rate sounddevice microphone capture diagnostic.

Run with the Genie virtual environment. This module does not import Genie.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import queue
import sys
import time

import numpy as np
import sounddevice as sd
import soundfile as sf


def input_devices() -> list[tuple[int, dict, str]]:
    apis = sd.query_hostapis()
    return [
        (index, device, apis[device["hostapi"]]["name"])
        for index, device in enumerate(sd.query_devices())
        if device["max_input_channels"] > 0
    ]


def list_devices() -> None:
    default_index = sd.default.device[0]
    print(f"System default input index: {default_index}")
    for index, device, api in input_devices():
        marker = " [SYSTEM DEFAULT]" if index == default_index else ""
        print(f"{index:>3} | {api:<20} | {device['name']} | "
              f"inputs={device['max_input_channels']} | "
              f"native_rate={device['default_samplerate']:.0f} Hz{marker}")


def one_second_levels(path: Path) -> list[tuple[float, float]]:
    levels: list[tuple[float, float]] = []
    with sf.SoundFile(path) as wav:
        while True:
            samples = wav.read(wav.samplerate, dtype="float32", always_2d=False)
            if not len(samples):
                break
            levels.append((float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))),
                           float(np.max(np.abs(samples)))))
    return levels


def analyze(path: Path) -> None:
    with sf.SoundFile(path) as wav:
        print(f"WAV: {path.resolve()}")
        print(f"rate={wav.samplerate} channels={wav.channels} subtype={wav.subtype} "
              f"frames={len(wav)} duration={len(wav) / wav.samplerate:.2f}s")
    levels = one_second_levels(path)
    for second, (rms, peak) in enumerate(levels):
        print(f"wav t={second:>3}-{second + 1:<3}s rms={rms:.6f} peak={peak:.6f}")
    if levels:
        strongest = max(rms for rms, _ in levels)
        quiet_after_voice = [second for second, (rms, _) in enumerate(levels)
                             if second > 2 and strongest >= 0.01 and rms < 0.0005]
        if quiet_after_voice:
            print(f"WARNING: near-silent seconds after stronger input: {quiet_after_voice}. "
                  "Compare these seconds with when you were speaking.")


def record(device_index: int, seconds: float, output_dir: Path, rate: int | None,
           countdown: int = 3) -> tuple[Path, bool]:
    devices = {index: (device, api) for index, device, api in input_devices()}
    if device_index not in devices:
        raise ValueError(f"Device {device_index} is not an available input device. Use --list.")
    device, api = devices[device_index]
    sample_rate = rate or int(device["default_samplerate"])
    if sample_rate <= 0 or seconds <= 0:
        raise ValueError("Sample rate and duration must be positive.")
    sd.check_input_settings(device=device_index, channels=1, dtype="float32",
                            samplerate=sample_rate)
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"sounddevice_test_{datetime.now():%Y-%m-%d_%H-%M-%S_%f}.wav"
    print(f"Recording device={device_index} name={device['name']!r} api={api} "
          f"channels=1 rate={sample_rate} Hz requested={seconds:g}s", flush=True)
    print(f"Saving unprocessed float32 samples to {path.resolve()}", flush=True)
    for remaining in range(countdown, 0, -1):
        print(f"Starting in {remaining}...", flush=True)
        time.sleep(1)

    chunks: queue.Queue[np.ndarray] = queue.Queue(maxsize=2048)
    state = {"callbacks": 0, "frames": 0, "dropped": 0, "overflows": 0,
             "statuses": set(), "callback_error": None, "last_callback": time.monotonic()}

    def callback(indata, frames, _time_info, status) -> None:
        state["callbacks"] += 1
        state["frames"] += frames
        state["last_callback"] = time.monotonic()
        if status:
            state["statuses"].add(str(status))
            state["overflows"] += int(bool(getattr(status, "input_overflow", False)))
        try:
            if indata.shape != (frames, 1):
                raise ValueError(f"Unexpected input shape: {indata.shape}")
            chunks.put_nowait(indata[:, 0].copy())
        except queue.Full:
            state["dropped"] += frames
        except Exception as exc:
            state["callback_error"] = f"{type(exc).__name__}: {exc}"

    written = interval_frames = interval_callbacks = 0
    interval_energy = interval_peak = 0.0
    failed = False
    with sf.SoundFile(path, mode="w", samplerate=sample_rate, channels=1,
                      subtype="FLOAT", format="WAV") as wav:
        with sd.InputStream(device=device_index, channels=1, samplerate=sample_rate,
                            dtype="float32", callback=callback) as stream:
            started = next_report = state["last_callback"] = time.monotonic()
            last_report_callbacks = 0
            while time.monotonic() - started < seconds:
                try:
                    samples = chunks.get(timeout=0.05)
                except queue.Empty:
                    samples = None
                if samples is not None:
                    wav.write(samples)
                    written += len(samples)
                    interval_frames += len(samples)
                    interval_energy += float(np.sum(np.square(samples, dtype=np.float64)))
                    interval_peak = max(interval_peak, float(np.max(np.abs(samples))))
                now = time.monotonic()
                if now - next_report >= 1:
                    callbacks = state["callbacks"]
                    interval_callbacks = callbacks - last_report_callbacks
                    print(f"t={now - started:5.1f}s frames={interval_frames:>7} "
                          f"callbacks={interval_callbacks:>4} total_frames={written:>8} "
                          f"rms={(interval_energy / interval_frames) ** 0.5 if interval_frames else 0:.6f} "
                          f"peak={interval_peak:.6f} active={stream.active} "
                          f"overflows={state['overflows']} dropped={state['dropped']} "
                          f"status={sorted(state['statuses'])}", flush=True)
                    next_report = now
                    last_report_callbacks = callbacks
                    interval_frames = 0
                    interval_energy = interval_peak = 0.0
                if state["callback_error"] or not stream.active or now - state["last_callback"] > 2:
                    failed = True
                    break
            stream.stop()
            while not chunks.empty():
                samples = chunks.get_nowait()
                wav.write(samples)
                written += len(samples)
    actual_seconds = written / sample_rate
    failed |= bool(state["dropped"] or state["overflows"] or state["statuses"]
                   or state["callback_error"] or actual_seconds < seconds - min(0.5, seconds * 0.1))
    print(f"Captured {written} real frames ({actual_seconds:.2f}s), "
          f"callbacks={state['callbacks']}, dropped={state['dropped']}, "
          f"overflows={state['overflows']}, callback_error={state['callback_error']}", flush=True)
    print("CAPTURE FAILED: incomplete or interrupted audio" if failed else
          "Stream completed; check the per-second levels and listen for continuous speech",
          flush=True)
    analyze(path)
    return path, not failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="List valid input devices")
    parser.add_argument("--device", default="default", help="Input device index, or default")
    parser.add_argument("--seconds", type=float, default=30.0, help="Recording duration (default: 30)")
    parser.add_argument("--rate", type=int, help="Override native device sample rate")
    parser.add_argument("--countdown", type=int, default=3, help="Seconds before capture starts (default: 3)")
    parser.add_argument("--output-dir", type=Path, default=Path(__file__).resolve().parents[1] / "voice_debug")
    parser.add_argument("--analyze", type=Path, help="Inspect per-second levels in an existing WAV")
    args = parser.parse_args()
    if args.list:
        list_devices()
        return 0
    if args.analyze:
        analyze(args.analyze)
        return 0
    try:
        device_index = sd.default.device[0] if args.device == "default" else int(args.device)
        if args.countdown < 0:
            raise ValueError("Countdown must not be negative.")
        _, success = record(device_index, args.seconds, args.output_dir, args.rate, args.countdown)
    except (OSError, ValueError, sd.PortAudioError) as exc:
        print(f"CAPTURE FAILED: {exc}", file=sys.stderr)
        return 1
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
