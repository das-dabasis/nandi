"""Development dictation uses microphone capture and STT without storing a turn."""

from __future__ import annotations

from datetime import UTC, datetime
import logging
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from genie_assistant.audio.microphone_stream import MicrophoneChunk
from genie_assistant.services.dictation_service import DictationService
from genie_assistant.audio.voice_debug import wav_stats


class _Microphone:
    def __init__(self, chunks):
        self.chunks = list(chunks)
        self.device = None
        self.opened = threading.Event()
        self.chunk_read = threading.Event()

    def set_input_device(self, index):
        self.device = index

    def __enter__(self):
        self.opened.set()
        return self

    def __exit__(self, *_args):
        pass

    def clear_buffer(self):
        pass

    def read_chunk(self, timeout):
        if self.chunks:
            chunk = self.chunks.pop(0)
            self.chunk_read.set()
            return chunk
        return None


class _SpeechToText:
    def __init__(self, text):
        self.text = text
        self.calls = []

    def transcribe(self, turn, *, language_preference):
        self.calls.append((turn, language_preference))
        return SimpleNamespace(text=self.text)


class _LongSpeechToText:
    def __init__(self, recover):
        self.recover = recover
        self.calls = []

    def transcribe(self, turn, *, language_preference):
        self.calls.append((turn.duration_seconds, language_preference))
        if turn.duration_seconds > 10 or not self.recover:
            raise RuntimeError("SpeechRecognition fallback did not return a transcription. en-US: could_not_understand")
        return SimpleNamespace(text=f"section {len(self.calls) - 1}")


class _ShortSpeechToText:
    def __init__(self):
        self.durations = []

    def transcribe(self, turn, *, language_preference):
        self.durations.append(turn.duration_seconds)
        if turn.duration_seconds > 6:
            raise RuntimeError("en-US: could_not_understand")
        return SimpleNamespace(text="Recovered request")


class DictationServiceTests(unittest.TestCase):
    def test_cancel_during_transcription_discards_result(self):
        entered = threading.Event()
        release = threading.Event()

        class BlockingSpeechToText:
            provider_name = "blocked-stt"

            def transcribe(self, turn, *, language_preference):
                entered.set()
                release.wait(2)
                return SimpleNamespace(text="Other people talking")

        microphone = _Microphone([MicrophoneChunk(
            np.full(32000, 0.02, dtype=np.float32), 16000, datetime.now(UTC)
        )])
        service = DictationService(microphone_stream=microphone,
                                  speech_to_text=BlockingSpeechToText(),
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(entered.wait(2))
        service.cancel()
        release.set()
        self.assertTrue(finished.wait(2))
        self.assertEqual(results, [(None, None)])

    def test_inactive_stream_fails_before_transcription(self):
        class InactiveMicrophone(_Microphone):
            is_active = False

        microphone = InactiveMicrophone([])
        stt = _SpeechToText("unused")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(finished.wait(2))
        self.assertEqual(results[0][0], None)
        self.assertIn("MICROPHONE_STREAM_LOST", results[0][1])
        self.assertEqual(stt.calls, [])

    def test_sixty_second_capture_is_saved_before_transcription(self):
        samples = np.full(60 * 16000, 0.01, dtype=np.float32)
        samples[:5 * 16000] = 0
        samples[-5 * 16000:] = 0
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])

        class InspectingSTT:
            provider_name = "test"

            def transcribe(self, turn, *, language_preference):
                self.assert_raw_exists()
                turn.debug_wav_callback(self.wav_bytes(turn))
                return SimpleNamespace(text="Complete sixty second request")

        with TemporaryDirectory() as directory:
            from genie_assistant.audio.voice_debug import samples_to_wav

            stt = InspectingSTT()
            store_dir = Path(directory)
            stt.assert_raw_exists = lambda: self.assertEqual(len(list((store_dir / "raw").glob("*.wav"))), 1)
            stt.wav_bytes = lambda turn: samples_to_wav(turn.samples, turn.sample_rate)
            service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                      logger=logging.getLogger("dictation-test"), debug_directory=store_dir)
            finished = threading.Event()
            results = []
            service.start(language_preference="English", input_device_index=None,
                          on_finished=lambda text, error: (results.append((text, error)), finished.set()))
            self.assertTrue(microphone.chunk_read.wait(2))
            service.stop()
            self.assertTrue(finished.wait(5), results)
            self.assertEqual(results, [("Complete sixty second request", None)])
            for kind in ("raw", "prepared"):
                path = service.debug_store.latest(kind)
                self.assertIsNotNone(path)
                frames, rate, channels, duration, _, _ = wav_stats(path.read_bytes())
                self.assertEqual((frames, rate, channels, duration), (960000, 16000, 1, 60.0))
                if kind == "raw":
                    self.assertEqual(path.read_bytes()[44:], samples.tobytes())

    def test_full_conversational_recordings_reach_recognizer(self):
        for seconds in (2, 10, 30):
            with self.subTest(seconds=seconds):
                samples = np.full(seconds * 16000, 0.0008 if seconds == 2 else 0.006,
                                  dtype=np.float32)
                if seconds == 30:
                    samples[10 * 16000:11 * 16000] = 0
                    samples[21 * 16000:23 * 16000] = 0
                microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
                stt = _SpeechToText("Natural speech")
                service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                          logger=logging.getLogger("dictation-test"))
                finished = threading.Event()
                results = []
                service.start(language_preference="English", input_device_index=None,
                              on_finished=lambda text, error: (results.append((text, error)), finished.set()))
                self.assertTrue(microphone.chunk_read.wait(2))
                service.stop()
                self.assertTrue(finished.wait(2))
                self.assertEqual(results, [("Natural speech", None)])
                self.assertEqual(len(stt.calls[0][0].samples), len(samples))

    def test_stop_drains_buffered_tail_and_next_recording_is_ready(self):
        class _BufferedMicrophone(_Microphone):
            def read_chunk(self, timeout):
                if self.chunks and not self.chunk_read.is_set():
                    return super().read_chunk(timeout)
                if timeout == 0:
                    return super().read_chunk(timeout)
                threading.Event().wait(0.01)
                return None

        first = MicrophoneChunk(np.full(16000, 0.01, dtype=np.float32), 16000, datetime.now(UTC))
        second = MicrophoneChunk(np.full(16000, 0.02, dtype=np.float32), 16000, datetime.now(UTC))
        microphone = _BufferedMicrophone([first, second])
        stt = _SpeechToText("Done")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        for _ in range(2):
            finished = threading.Event()
            result = []
            service.start(language_preference=None, input_device_index=None,
                          on_finished=lambda text, error: (result.append((text, error)), finished.set()))
            self.assertTrue(microphone.chunk_read.wait(2))
            service.stop()
            self.assertTrue(finished.wait(2))
            self.assertEqual(result, [("Done", None)])
            self.assertEqual(len(stt.calls[-1][0].samples), 32000)
            microphone.chunks = [first, second]
            microphone.chunk_read.clear()

    def test_capture_loss_is_not_sent_to_transcription(self):
        chunk = MicrophoneChunk(np.full(16000, 0.02, dtype=np.float32), 16000, datetime.now(UTC))
        microphone = _Microphone([chunk])
        microphone.capture_diagnostics = lambda: SimpleNamespace(
            received_frames=16000, dropped_frames=100, overflow_count=0, stream_errors=(),
        )
        stt = _SpeechToText("unused")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        result = []
        service.start(language_preference=None, input_device_index=None,
                      on_finished=lambda text, error: (result.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIn("MICROPHONE_ERROR", result[0][1])
        self.assertEqual(stt.calls, [])

    def test_empty_backend_failure_and_timeout_have_distinct_errors(self):
        class _FailingSpeechToText:
            def __init__(self, failure):
                self.failure = failure

            def transcribe(self, turn, *, language_preference):
                if self.failure is not None:
                    raise self.failure
                return SimpleNamespace(text="")

        for failure, code in ((None, "EMPTY_TRANSCRIPTION"),
                              (RuntimeError("backend unavailable"), "TRANSCRIPTION_ERROR"),
                              (TimeoutError("backend timed out"), "TIMEOUT")):
            with self.subTest(code=code):
                chunk = MicrophoneChunk(np.full(16000, 0.02, dtype=np.float32),
                                        16000, datetime.now(UTC))
                microphone = _Microphone([chunk])
                service = DictationService(microphone_stream=microphone,
                                          speech_to_text=_FailingSpeechToText(failure),
                                          logger=logging.getLogger("dictation-test"))
                finished = threading.Event()
                result = []
                service.start(language_preference=None, input_device_index=None,
                              on_finished=lambda text, error: (result.append((text, error)), finished.set()))
                self.assertTrue(microphone.chunk_read.wait(2))
                service.stop()
                self.assertTrue(finished.wait(2))
                self.assertTrue(result[0][1].startswith(code), result)
                if code == "TIMEOUT":
                    self.assertIn("Check your connection and try again", result[0][1])

    def test_stop_transcribes_captured_audio(self):
        chunk = MicrophoneChunk(np.ones(480, dtype=np.float32), 16000, datetime.now(UTC))
        microphone = _Microphone([chunk])
        stt = _SpeechToText("  Change the layout  ")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                   logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=3,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.opened.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertEqual(results, [("Change the layout", None)])
        self.assertEqual(microphone.device, 3)
        self.assertEqual(stt.calls[0][1], "en")
        self.assertEqual(len(stt.calls[0][0].samples), 480)
        self.assertFalse(service.is_active)

    def test_empty_capture_reports_error_without_transcription(self):
        microphone = _Microphone([])
        stt = _SpeechToText("unused")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                   logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="Auto", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.opened.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][0])
        self.assertIn("No audio", results[0][1])
        self.assertEqual(stt.calls, [])

    def test_long_unrecognized_dictation_recovers_from_short_sections(self):
        samples = np.ones(20 * 16000, dtype=np.float32) * 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _LongSpeechToText(recover=True)
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertEqual(results, [("section 1 section 2 section 3", None)])
        self.assertEqual([round(duration) for duration, _ in stt.calls], [20, 8, 8, 4])

    def test_long_unrecognized_dictation_reports_retry_guidance(self):
        samples = np.ones(20 * 16000, dtype=np.float32) * 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _LongSpeechToText(recover=False)
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][0])
        self.assertIn("SPEECH_NOT_RECOGNIZED", results[0][1])
        self.assertEqual([round(duration) for duration, _ in stt.calls], [20, 8, 4])

    def test_quiet_recording_edges_are_preserved_for_transcription(self):
        samples = np.concatenate((np.zeros(2 * 16000, dtype=np.float32),
                                  np.ones(4 * 16000, dtype=np.float32) * 0.02,
                                  np.zeros(12 * 16000, dtype=np.float32)))
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _SpeechToText("Request")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertEqual(results, [("Request", None)])
        self.assertAlmostEqual(stt.calls[0][0].duration_seconds, 18.0, delta=0.1)

    def test_short_trim_failure_retries_speech_from_full_recording(self):
        class _RecoveringSpeechToText:
            def __init__(self):
                self.durations = []

            def transcribe(self, turn, *, language_preference):
                self.durations.append(turn.duration_seconds)
                if turn.duration_seconds < 2:
                    raise RuntimeError("en-US: could_not_understand")
                return SimpleNamespace(text="Recovered request")

        samples = np.full(20 * 16000, 0.002, dtype=np.float32)
        samples[9 * 16000:10 * 16000] = 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _RecoveringSpeechToText()
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertEqual(results, [("Recovered request", None)])
        self.assertEqual(stt.durations, [20.0])

    def test_silent_capture_reports_microphone_guidance_without_stt(self):
        samples = np.zeros(5 * 16000, dtype=np.float32)
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _SpeechToText("unused")
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][0])
        self.assertIn("selected microphone", results[0][1])
        self.assertEqual(stt.calls, [])

    def test_speech_then_silent_source_reports_stream_loss_when_stt_fails(self):
        class TailMicrophone(_Microphone):
            def read_chunk(self, timeout):
                chunk = super().read_chunk(timeout)
                if chunk is not None and not self.chunks:
                    self.last_chunk_read.set()
                return chunk

        strong = np.full(480, 0.04, dtype=np.float32)
        quiet = np.full(480, 0.0001, dtype=np.float32)
        chunks = [MicrophoneChunk(strong, 16000, datetime.now(UTC)) for _ in range(100)]
        chunks += [MicrophoneChunk(quiet, 16000, datetime.now(UTC)) for _ in range(220)]
        microphone = TailMicrophone(chunks)
        microphone.last_chunk_read = threading.Event()
        stt = _LongSpeechToText(recover=False)
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.last_chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][0])
        self.assertIn("MICROPHONE_STREAM_LOST", results[0][1])
        self.assertEqual(len(stt.calls), 1)

    def test_shorter_sections_recover_failed_long_recording(self):
        samples = np.ones(20 * 16000, dtype=np.float32) * 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _ShortSpeechToText()
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][1])
        self.assertIn("Recovered request", results[0][0])
        self.assertEqual(round(stt.durations[0]), 20)
        self.assertTrue(all(duration <= 6 for duration in stt.durations[4:]))

    def test_nine_second_recording_recovers_from_short_sections(self):
        samples = np.ones(9 * 16000, dtype=np.float32) * 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _ShortSpeechToText()
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertEqual(results, [("Recovered request Recovered request", None)])
        self.assertEqual([round(duration) for duration in stt.durations], [9, 4, 5])

    def test_nine_second_recording_reports_error_after_failed_sections(self):
        samples = np.ones(9 * 16000, dtype=np.float32) * 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _LongSpeechToText(recover=False)
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][0])
        self.assertIn("SPEECH_NOT_RECOGNIZED", results[0][1])
        self.assertEqual([round(duration) for duration, _ in stt.calls], [9, 4])

    def test_short_unrecognized_dictation_does_not_retry_sections(self):
        samples = np.ones(5 * 16000, dtype=np.float32) * 0.1
        microphone = _Microphone([MicrophoneChunk(samples, 16000, datetime.now(UTC))])
        stt = _LongSpeechToText(recover=False)
        service = DictationService(microphone_stream=microphone, speech_to_text=stt,
                                  logger=logging.getLogger("dictation-test"))
        finished = threading.Event()
        results = []
        service.start(language_preference="English", input_device_index=None,
                      on_finished=lambda text, error: (results.append((text, error)), finished.set()))
        self.assertTrue(microphone.chunk_read.wait(2))
        service.stop()
        self.assertTrue(finished.wait(2))
        self.assertIsNone(results[0][0])
        self.assertIn("SPEECH_NOT_RECOGNIZED", results[0][1])
        self.assertEqual(len(stt.calls), 1)
