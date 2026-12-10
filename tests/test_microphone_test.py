"""Standalone recorder saves only frames delivered by sounddevice."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

from genie_assistant.tools import microphone_test


class StandaloneMicrophoneTest(unittest.TestCase):
    def test_no_callbacks_produce_empty_failed_wav_without_padding(self):
        class SilentStream:
            active = True

            def __init__(self, **_kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.active = False

            def stop(self):
                self.active = False

        device = {"name": "Test input", "default_samplerate": 48000,
                  "max_input_channels": 1}
        with TemporaryDirectory() as directory, patch.object(
            microphone_test, "input_devices", return_value=[(9, device, "Windows WASAPI")]
        ), patch.object(microphone_test.sd, "check_input_settings"), patch.object(
            microphone_test.sd, "InputStream", SilentStream
        ):
            path, success = microphone_test.record(9, 0.05, Path(directory), None, countdown=0)
            with sf.SoundFile(path) as wav:
                self.assertEqual(wav.samplerate, 48000)
                self.assertEqual(len(wav), 0)
            self.assertFalse(success)

    def test_analysis_reads_late_second_from_original_wav(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "raw.wav"
            samples = np.concatenate((np.full(48000, 0.04, dtype=np.float32),
                                      np.full(48000, 0.0001, dtype=np.float32),
                                      np.full(48000, 0.07, dtype=np.float32)))
            sf.write(path, samples, 48000, subtype="FLOAT")
            levels = microphone_test.one_second_levels(path)
            self.assertEqual(len(levels), 3)
            self.assertLess(levels[1][0], 0.0005)
            self.assertGreater(levels[2][0], 0.06)


if __name__ == "__main__":
    unittest.main()
