"""Capture callbacks report loss without blocking the audio thread."""

import logging
import unittest
from unittest.mock import patch

import numpy as np

from genie_assistant.audio.microphone_stream import (
    CaptureProgress, MicrophoneStream, MicrophoneStreamConfig, _default_input_device_index,
)


class MicrophoneStreamTests(unittest.TestCase):
    def test_off_discards_buffer_and_rejects_capture_until_on(self):
        stream = MicrophoneStream(logger=logging.getLogger("microphone-test"))
        stream._callback(np.ones((480, 1), dtype=np.float32), 480, None, None)
        stream.set_enabled(False)
        self.assertIsNone(stream.read_chunk(timeout=0))
        stream._callback(np.ones((480, 1), dtype=np.float32), 480, None, None)
        self.assertIsNone(stream.read_chunk(timeout=0))
        with self.assertRaisesRegex(RuntimeError, "Microphone is off"):
            stream.start()
        stream.set_enabled(True)
        self.assertTrue(stream.enabled)

    def test_windows_default_uses_wasapi_at_native_rate(self):
        opened = []

        class FakeInputStream:
            active = True

            def __init__(self, **kwargs):
                opened.append(kwargs)

            def start(self):
                pass

            def stop(self):
                self.active = False

            def close(self):
                pass

        class FakeSoundDevice:
            default = type("Default", (), {"device": [1, 3]})()
            InputStream = FakeInputStream

            @staticmethod
            def query_hostapis(index=None):
                apis = [{"name": "MME", "default_input_device": 1},
                        {"name": "Windows WASAPI", "default_input_device": 9}]
                return apis if index is None else apis[index]

            @staticmethod
            def query_devices(index=None):
                device = {"name": "Realtek Microphone", "max_input_channels": 2,
                          "default_samplerate": 48000, "hostapi": 1}
                return [device] * 10 if index is None else device

        with patch("genie_assistant.audio.microphone_stream.sys.platform", "win32"), patch(
            "genie_assistant.audio.microphone_stream._load_sounddevice", return_value=FakeSoundDevice
        ):
            self.assertEqual(_default_input_device_index(FakeSoundDevice), 9)
            stream = MicrophoneStream(logger=logging.getLogger("microphone-test"))
            stream.start()
            self.assertEqual(opened[0]["device"], 9)
            self.assertEqual(opened[0]["samplerate"], 48000)
            for seconds in (10, 30, 60):
                stream.clear_buffer()
                stream._received_frames = stream._queued_frames = stream._source_frames = 0
                for index in range(seconds * 1000 // 30):
                    level = 0.04 if index < 100 else 0.08
                    stream._callback(np.full((1440, 1), level, dtype=np.float32), 1440, None, None)
                chunks = []
                while (chunk := stream.read_chunk(timeout=0)) is not None:
                    chunks.append(chunk)
                expected = seconds * 1000 // 30 * 480
                self.assertEqual(sum(len(chunk.samples) for chunk in chunks), expected)
                self.assertEqual(stream.capture_diagnostics().received_frames, expected)
                self.assertGreater(float(np.mean(chunks[-1].samples)), 0.07)
            stream.stop()

    def test_bounded_queue_reports_dropped_frames_and_defers_level(self):
        stream = MicrophoneStream(
            MicrophoneStreamConfig(chunk_duration_ms=30000), logger=logging.getLogger("microphone-test")
        )
        levels = []
        stream.set_level_callback(levels.append)
        samples = np.ones((4, 1), dtype=np.float32) * 0.1
        for _ in range(3):
            stream._callback(samples, 4, None, None)
        diagnostics = stream.capture_diagnostics()
        self.assertEqual(diagnostics.received_frames, 12)
        self.assertEqual(diagnostics.queued_frames, 8)
        self.assertEqual(diagnostics.dropped_frames, 4)
        self.assertEqual(diagnostics.dropped_chunks, 1)
        self.assertEqual(levels, [])
        self.assertIsNotNone(stream.read_chunk(timeout=0))
        self.assertEqual(len(levels), 1)

    def test_input_overflow_is_visible_in_diagnostics(self):
        stream = MicrophoneStream(logger=logging.getLogger("microphone-test"))
        status = type("Status", (), {"input_overflow": True, "__bool__": lambda self: True,
                                     "__str__": lambda self: "input overflow"})()
        stream._callback(np.zeros((4, 1), dtype=np.float32), 4, None, status)
        diagnostics = stream.capture_diagnostics()
        self.assertEqual(diagnostics.overflow_count, 1)
        self.assertEqual(diagnostics.stream_errors, ("input overflow",))

    def test_callback_reports_source_silence_and_clipping(self):
        stream = MicrophoneStream(logger=logging.getLogger("microphone-test"))
        stream._callback(np.ones((480, 1), dtype=np.float32), 480, None, None)
        self.assertEqual(stream.capture_diagnostics().clipping_frames, 480)
        for _ in range(40):
            stream._callback(np.zeros((480, 1), dtype=np.float32), 480, None, None)
        diagnostics = stream.capture_diagnostics()
        self.assertEqual(diagnostics.callback_count, 41)
        self.assertEqual(diagnostics.source_frames, 19680)
        self.assertEqual(diagnostics.source_rms, 0.0)
        self.assertEqual(diagnostics.source_peak, 0.0)

    def test_thirty_seconds_of_callbacks_retain_late_voice_and_report_levels(self):
        logger = logging.getLogger("microphone-progress-test")
        stream = MicrophoneStream(logger=logger)
        first = np.full((480, 1), 0.04, dtype=np.float32)
        last = np.full((480, 1), 0.08, dtype=np.float32)
        for index in range(1000):
            stream._callback(first if index < 500 else last, 480, None, None)
        with patch("genie_assistant.audio.microphone_stream.time.monotonic", return_value=0.0) as clock:
            progress = CaptureProgress(stream, logger)
            with self.assertLogs(logger, level="INFO") as logs:
                for _ in range(1000):
                    chunk = stream.read_chunk(timeout=0)
                    progress.observe(chunk)
                clock.return_value = 1.0
                progress.flush()
        self.assertEqual(stream.capture_diagnostics().callback_count, 1000)
        self.assertEqual(stream.capture_diagnostics().received_frames, 480000)
        self.assertIn("chunks=1000 frames=480000", logs.output[0])
        self.assertIn("rms=0.063246", logs.output[0])
        self.assertIsNotNone(chunk)
        self.assertAlmostEqual(float(chunk.samples[0]), 0.08, places=5)

    def test_malformed_callback_buffer_is_reported_as_loss(self):
        stream = MicrophoneStream(logger=logging.getLogger("microphone-test"))
        stream._callback(np.ones((4, 2), dtype=np.float32), 4, None, None)
        diagnostics = stream.capture_diagnostics()
        self.assertEqual(diagnostics.callback_count, 1)
        self.assertEqual(diagnostics.dropped_frames, 4)
        self.assertIn("invalid callback buffer shape", diagnostics.stream_errors[0])
        self.assertIsNone(stream.read_chunk(timeout=0))


if __name__ == "__main__":
    unittest.main()
