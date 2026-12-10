from datetime import UTC, datetime, timedelta
import logging
import threading
import unittest
from unittest.mock import patch

import numpy as np

from genie_assistant.audio import MicrophoneChunk, TurnDetector
from genie_assistant.audio.turn_detector import TurnDetectorConfig
from genie_assistant.audio.microphone_stream import MicrophoneStream, _default_input_device_index


class _FakeMicrophoneStream:
    def __init__(self, chunks, stop_event: threading.Event):
        self._chunks = list(chunks)
        self._stop_event = stop_event
        self.restarts = 0

    def stop(self) -> None:
        self.restarts += 1

    def start(self) -> None:
        pass

    def read_chunk(self, timeout: float = 0.25):  # noqa: ANN001
        del timeout
        if self._chunks:
            return self._chunks.pop(0)
        self._stop_event.set()
        return None


class GenieAssistantAudioTurnDetectionTests(unittest.TestCase):
    def test_short_follow_up_is_returned_as_a_separate_turn(self):
        stop_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        amplitudes = ([0.006] * 10 + [0.025] * 14 + [0.006] * 170
                      + [0.006] * 10 + [0.025] * 10 + [0.006] * 170)
        stream = _FakeMicrophoneStream(
            [_build_chunk(level, 16_000, start_time, index)
             for index, level in enumerate(amplitudes)], stop_event,
        )
        detector = TurnDetector()

        first = detector.listen_for_turn(stream, stop_event=stop_event)
        second = detector.listen_for_turn(stream, stop_event=stop_event)

        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        assert first is not None and second is not None
        self.assertLess(first.ended_at, second.started_at)
        self.assertLess(second.duration_seconds, 5.5)
        self.assertFalse(stop_event.is_set())

    def test_brief_noise_trigger_does_not_hold_following_speech_open(self):
        stop_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        amplitudes = ([0.006] * 10 + [0.025] * 2 + [0.006] * 170
                      + [0.025] * 12 + [0.006] * 170)
        stream = _FakeMicrophoneStream(
            [_build_chunk(level, 16_000, start_time, index)
             for index, level in enumerate(amplitudes)], stop_event,
        )

        turn = TurnDetector().listen_for_turn(stream, stop_event=stop_event)

        self.assertIsNotNone(turn)
        assert turn is not None
        self.assertGreater(turn.started_at, start_time + timedelta(seconds=2))
        self.assertLess(turn.duration_seconds, 5.5)

    def test_thirty_second_turn_survives_sentence_pause(self):
        stop_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        amplitudes = ([0.0001] * 10 + [0.006] * 400 + [0.0001] * 50
                      + [0.006] * 600 + [0.0001] * 70)
        stream = _FakeMicrophoneStream(
            [_build_chunk(level, 16_000, start_time, index)
             for index, level in enumerate(amplitudes)], stop_event,
        )
        turn = TurnDetector(config=TurnDetectorConfig(end_silence_seconds=2.0)).listen_for_turn(
            stream, stop_event=stop_event,
        )
        self.assertIsNotNone(turn)
        assert turn is not None
        self.assertGreater(turn.duration_seconds, 31)
        self.assertLess(turn.duration_seconds, 34)
        self.assertFalse(stop_event.is_set())

    def test_default_turn_waits_through_a_pause_and_allows_longer_speech(self):
        stop_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        amplitudes = (
            [0.0001] * 10 + [0.02] * 15 + [0.0001] * 149
            + [0.02] * 15 + [0.0001] * 170
        )
        stream = _FakeMicrophoneStream(
            [_build_chunk(level, 16_000, start_time, index) for index, level in enumerate(amplitudes)],
            stop_event,
        )

        turn = TurnDetector().listen_for_turn(stream, stop_event=stop_event)

        self.assertIsNotNone(turn)
        assert turn is not None
        self.assertGreater(turn.duration_seconds, 9.5)
        self.assertLess(turn.duration_seconds, 10.5)
        self.assertFalse(stop_event.is_set())

    def test_default_submits_after_four_and_a_half_seconds_of_silence(self):
        self.assertEqual(TurnDetectorConfig().end_silence_seconds, 4.5)
        stop_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        levels = [0.0001] * 10 + [0.02] * 15 + [0.0001] * 170
        stream = _FakeMicrophoneStream(
            [_build_chunk(level, 16_000, start_time, index) for index, level in enumerate(levels)],
            stop_event,
        )

        turn = TurnDetector().listen_for_turn(stream, stop_event=stop_event)

        self.assertIsNotNone(turn)
        assert turn is not None
        last_speech_sample = np.flatnonzero(np.isclose(turn.samples, 0.02))[-1]
        trailing_silence = (len(turn.samples) - last_speech_sample - 1) / turn.sample_rate
        self.assertGreaterEqual(trailing_silence, 4.5)
        self.assertLessEqual(trailing_silence, 4.53)
        self.assertFalse(stop_event.is_set())

    def test_end_silence_timeout_can_be_configured(self):
        with patch.dict("os.environ", {"GENIE_VOICE_END_SILENCE_SECONDS": "6.0"}):
            self.assertEqual(TurnDetectorConfig().end_silence_seconds, 6.0)
        with patch.dict("os.environ", {"GENIE_VOICE_END_SILENCE_SECONDS": "invalid"}):
            self.assertEqual(TurnDetectorConfig().end_silence_seconds, 4.5)

    def test_manual_finish_submits_speech_before_silence_timeout(self):
        stop_event = threading.Event()
        finish_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)

        class _FinishStream(_FakeMicrophoneStream):
            def read_chunk(self, timeout: float = 0.25):
                chunk = super().read_chunk(timeout)
                if len(self._chunks) == 22:
                    finish_event.set()
                return chunk

        levels = [0.0001] * 10 + [0.02] * 15 + [0.0001] * 25
        stream = _FinishStream(
            [_build_chunk(level, 16_000, start_time, index) for index, level in enumerate(levels)],
            stop_event,
        )
        turn = TurnDetector().listen_for_turn(
            stream, stop_event=stop_event, finish_event=finish_event,
        )

        self.assertIsNotNone(turn)
        assert turn is not None
        self.assertLess(turn.duration_seconds, 1.0)
        self.assertFalse(stop_event.is_set())

    def test_manual_finish_without_speech_does_not_submit(self):
        stop_event = threading.Event()
        finish_event = threading.Event()
        finish_event.set()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        stream = _FakeMicrophoneStream([_build_chunk(0.0001, 16_000, start_time, 0)], stop_event)
        self.assertIsNone(TurnDetector().listen_for_turn(
            stream, stop_event=stop_event, finish_event=finish_event,
        ))

    def test_near_silent_input_after_a_turn_is_reopened_once(self):
        stop_event = threading.Event()
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        amplitudes = [0.0001] * 6 + [0.02] * 14 + [0.0001] * 22
        chunks = [_build_chunk(level, 16_000, start_time, index) for index, level in enumerate(amplitudes)]
        stream = _FakeMicrophoneStream(chunks, stop_event)
        detector = TurnDetector(config=TurnDetectorConfig(
            warmup_chunks=1, pre_roll_chunks=2,
            silent_input_recovery_seconds=0.12,
            end_silence_seconds=0.5,
        ))
        detector._previous_peak_rms = 0.2
        self.assertIsNotNone(detector.listen_for_turn(stream, stop_event=stop_event))
        self.assertEqual(stream.restarts, 1)

    def test_microphone_reopen_discards_stale_audio(self):
        class _InputStream:
            def start(self):
                pass

            def stop(self):
                pass

            def close(self):
                pass

        class _SoundDevice:
            default = type("Default", (), {"device": [1, 0]})()

            @staticmethod
            def query_devices(_index):
                return {"default_samplerate": 16000, "hostapi": 0}

            @staticmethod
            def query_hostapis(index=None):
                apis = [{"name": "MME", "default_input_device": 1}]
                return apis if index is None else apis[index]

            @staticmethod
            def InputStream(**kwargs):
                return _InputStream()

        stream = MicrophoneStream(logger=logging.getLogger("genie_assistant.tests"))
        stream._queue.put(_build_chunk(0.02, 16_000, datetime.now(UTC), 0))
        with patch("genie_assistant.audio.microphone_stream._load_sounddevice", return_value=_SoundDevice()), patch(
            "genie_assistant.audio.microphone_stream.describe_audio_input_device", return_value="Fake mic"
        ):
            stream.start()
            self.assertIsNone(stream.read_chunk(timeout=0.0))
            stream.stop()

    def test_turn_detector_captures_moderate_volume_speech(self):
        stop_event = threading.Event()
        sample_rate = 16_000
        start_time = datetime(2026, 3, 14, 18, 30, tzinfo=UTC)
        chunks = []

        for index in range(6):
            chunks.append(_build_chunk(0.0004, sample_rate, start_time, index))
        for index in range(6, 20):
            chunks.append(_build_chunk(0.0060, sample_rate, start_time, index))
        for index in range(20, 52):
            chunks.append(_build_chunk(0.0004, sample_rate, start_time, index))

        detector = TurnDetector()
        stream = _FakeMicrophoneStream(chunks, stop_event)

        detected_turn = detector.listen_for_turn(stream, stop_event=stop_event)

        self.assertIsNotNone(detected_turn)
        assert detected_turn is not None
        self.assertGreaterEqual(detected_turn.duration_seconds, 1.0)
        self.assertEqual(detected_turn.sample_rate, sample_rate)

    def test_default_input_device_index_supports_sounddevice_pair_like_values(self):
        class _DefaultDevice:
            device = [1, 3]

        class _FakeSoundDevice:
            default = _DefaultDevice()

        self.assertEqual(_default_input_device_index(_FakeSoundDevice()), 1)

    def test_turn_detector_calibrates_noise_floor_before_accepting_speech(self):
        stop_event = threading.Event()
        sample_rate = 16_000
        start_time = datetime(2026, 3, 15, 1, 0, tzinfo=UTC)
        chunks = []

        for index in range(10):
            chunks.append(_build_chunk(0.0120, sample_rate, start_time, index))
        for index in range(10, 20):
            chunks.append(_build_chunk(0.0120, sample_rate, start_time, index))
        for index in range(20, 30):
            chunks.append(_build_chunk(0.0300, sample_rate, start_time, index))
        for index in range(30, 54):
            chunks.append(_build_chunk(0.0004, sample_rate, start_time, index))

        detector = TurnDetector(
            config=TurnDetectorConfig(
                warmup_chunks=10,
                pre_roll_chunks=2,
            )
        )
        stream = _FakeMicrophoneStream(chunks, stop_event)

        detected_turn = detector.listen_for_turn(stream, stop_event=stop_event)

        self.assertIsNotNone(detected_turn)
        assert detected_turn is not None
        self.assertGreaterEqual(detected_turn.started_at, start_time + timedelta(milliseconds=18 * 30))
        self.assertLess(detected_turn.duration_seconds, 1.2)


def _build_chunk(amplitude: float, sample_rate: int, start_time: datetime, index: int) -> MicrophoneChunk:
    samples = np.full(int(sample_rate * 0.03), amplitude, dtype=np.float32)
    captured_at = start_time + timedelta(milliseconds=index * 30)
    return MicrophoneChunk(samples=samples, sample_rate=sample_rate, captured_at=captured_at)


if __name__ == "__main__":
    unittest.main()
