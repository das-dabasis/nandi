from datetime import UTC, datetime, timedelta
import io
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

import numpy as np

from genie_assistant.audio.turn_detector import DetectedTurn
from genie_assistant.stt import speech_to_text as stt


class GenieAssistantSpeechToTextHeuristicsTests(unittest.TestCase):
    def test_local_whisper_blocks_download_when_drive_missing(self):
        config = stt.WhisperRuntimeConfig("small", "auto", "int8",
                                          Path("Z:/drive-that-does-not-exist/Whisper"))
        provider = stt.WhisperProvider(config, logger=Mock())
        with patch.object(stt.importlib, "import_module") as importer:
            with self.assertRaisesRegex(RuntimeError, "drive is unavailable"):
                provider._load_model()
            importer.assert_not_called()

    def test_google_preparation_preserves_silent_edges(self):
        samples = np.zeros(60 * 16000, dtype=np.float32)
        samples[20 * 16000:33 * 16000] = 0.02
        now = datetime.now(UTC)
        turn = DetectedTurn(samples, 16000, now - timedelta(seconds=60), now)
        wav_bytes, stats = stt._turn_to_wav_bytes(turn)
        with wave.open(io.BytesIO(wav_bytes), "rb") as reader:
            self.assertEqual(reader.getnframes(), 60 * 16000)
        self.assertEqual(stats["duration_seconds"], 60.0)

    def test_google_fallback_recovers_quiet_speech_masked_by_a_peak(self):
        class UnknownValueError(Exception):
            pass

        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        class Recognizer:
            calls = []

            def record(self, source):
                return source.stream.read()

            def recognize_google(self, audio, *, language):
                with wave.open(io.BytesIO(audio), "rb") as reader:
                    samples = np.frombuffer(reader.readframes(reader.getnframes()), dtype=np.int16)
                rms = float(np.sqrt(np.mean(np.square(samples.astype(np.float32) / 32767))))
                self.calls.append((language, rms))
                if rms < 0.03:
                    raise UnknownValueError()
                return "  recovered request  "

        samples = (0.005 * np.sin(2 * np.pi * 220 * np.arange(16000 * 3) / 16000)).astype(np.float32)
        samples[1000] = 0.85
        now = datetime.now(UTC)
        turn = DetectedTurn(samples, 16000, now - timedelta(seconds=3), now)
        module = SimpleNamespace(Recognizer=Recognizer, AudioFile=AudioFile,
                                 UnknownValueError=UnknownValueError)
        with patch.object(stt.importlib, "import_module", return_value=module):
            provider = stt.GoogleFallbackProvider(logger=Mock())

        result = provider.transcribe(turn, language_preference="English")

        self.assertEqual(result, stt.TranscriptResult("recovered request", "en"))
        self.assertEqual([call[0] for call in Recognizer.calls], ["en-US", "en-US"])
        self.assertGreater(Recognizer.calls[1][1], Recognizer.calls[0][1] * 1.5)

    def test_google_fallback_does_not_retry_service_errors(self):
        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        recognizer = Mock()
        recognizer.recognize_google.side_effect = RuntimeError("service unavailable")
        module = SimpleNamespace(Recognizer=lambda: recognizer, AudioFile=AudioFile,
                                 UnknownValueError=ValueError)
        with patch.object(stt.importlib, "import_module", return_value=module):
            provider = stt.GoogleFallbackProvider(logger=Mock())
        now = datetime.now(UTC)
        turn = DetectedTurn(np.full(16000, 0.005, dtype=np.float32), 16000,
                            now - timedelta(seconds=1), now)

        with self.assertRaisesRegex(RuntimeError, "service unavailable"):
            provider.transcribe(turn, language_preference="English")
        self.assertEqual(recognizer.recognize_google.call_count, 1)

    def test_google_fallback_uses_short_operation_timeout_and_stops_timeout_retries(self):
        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        class Recognizer:
            instances = []

            def __init__(self):
                self.operation_timeout = None
                self.calls = 0
                self.instances.append(self)

            def record(self, source):
                return source.stream.read()

            def recognize_google(self, _audio, *, language):
                self.calls += 1
                raise OSError("[WinError 10060] connection timed out")

        module = SimpleNamespace(Recognizer=Recognizer, AudioFile=AudioFile,
                                 UnknownValueError=ValueError)
        with patch.object(stt.importlib, "import_module", return_value=module), \
             patch.dict(os.environ, {"GENIE_STT_NETWORK_TIMEOUT_SECONDS": "2"}):
            provider = stt.GoogleFallbackProvider(logger=Mock())

        now = datetime.now(UTC)
        turn = DetectedTurn(np.full(16000, 0.01, dtype=np.float32), 16000,
                            now - timedelta(seconds=1), now)
        with self.assertRaises(TimeoutError):
            provider.transcribe(turn, language_preference="Auto")

        self.assertEqual(Recognizer.instances[0].operation_timeout, 2.0)
        self.assertEqual(Recognizer.instances[0].calls, 1)

    def test_google_fallback_timeout_default_and_override(self):
        module = SimpleNamespace(Recognizer=Mock)
        with patch.object(stt.importlib, "import_module", return_value=module):
            with patch.dict(os.environ, {}, clear=True):
                self.assertEqual(stt.GoogleFallbackProvider(logger=Mock())._operation_timeout, 10.0)
            with patch.dict(os.environ, {"GENIE_STT_NETWORK_TIMEOUT_SECONDS": "25"}):
                self.assertEqual(stt.GoogleFallbackProvider(logger=Mock())._operation_timeout, 25.0)
            with patch.dict(os.environ, {"GENIE_STT_NETWORK_TIMEOUT_SECONDS": "invalid"}):
                self.assertEqual(stt.GoogleFallbackProvider(logger=Mock())._operation_timeout, 10.0)

    def test_google_fallback_cancel_aborts_before_next_language_retry(self):
        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        class UnknownValueError(Exception):
            pass

        recognizer = Mock()
        recognizer.record.side_effect = lambda source: source.stream.read()
        module = SimpleNamespace(Recognizer=lambda: recognizer, AudioFile=AudioFile,
                                 UnknownValueError=UnknownValueError)
        with patch.object(stt.importlib, "import_module", return_value=module):
            provider = stt.GoogleFallbackProvider(logger=Mock())
        def cancel_during_recognition(_audio, *, language):
            provider.cancel()
            raise UnknownValueError()

        recognizer.recognize_google.side_effect = cancel_during_recognition
        now = datetime.now(UTC)
        turn = DetectedTurn(np.full(16000, 0.01, dtype=np.float32), 16000,
                            now - timedelta(seconds=1), now)

        with self.assertRaises(TimeoutError):
            provider.transcribe(turn, language_preference="Auto")
        self.assertEqual(recognizer.recognize_google.call_count, 1)

    def test_google_fallback_stops_when_focused_retry_times_out(self):
        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        class UnknownValueError(Exception):
            pass

        recognizer = Mock()
        recognizer.record.side_effect = lambda source: source.stream.read()
        recognizer.recognize_google.side_effect = [UnknownValueError(),
                                                  OSError("[WinError 10060] connection timed out")]
        module = SimpleNamespace(Recognizer=lambda: recognizer, AudioFile=AudioFile,
                                 UnknownValueError=UnknownValueError)
        with patch.object(stt.importlib, "import_module", return_value=module):
            provider = stt.GoogleFallbackProvider(logger=Mock())
        samples = np.zeros(20 * 16000, dtype=np.float32)
        samples[5 * 16000:12 * 16000] = 0.1
        now = datetime.now(UTC)
        turn = DetectedTurn(samples, 16000, now - timedelta(seconds=20), now)

        with self.assertRaises(TimeoutError):
            provider.transcribe(turn, language_preference="English")
        self.assertEqual(recognizer.recognize_google.call_count, 2)

    def test_google_fallback_retries_long_recording_without_quiet_edges(self):
        class UnknownValueError(Exception):
            pass

        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        class Recognizer:
            durations = []

            def record(self, source):
                return source.stream.read()

            def recognize_google(self, audio, *, language):
                with wave.open(io.BytesIO(audio), "rb") as reader:
                    duration = reader.getnframes() / reader.getframerate()
                self.durations.append(duration)
                if duration > 10:
                    raise UnknownValueError()
                return "complete request"

        samples = np.zeros(20 * 16000, dtype=np.float32)
        samples[5 * 16000:12 * 16000] = 0.1
        now = datetime.now(UTC)
        turn = DetectedTurn(samples, 16000, now - timedelta(seconds=20), now)
        module = SimpleNamespace(Recognizer=Recognizer, AudioFile=AudioFile,
                                 UnknownValueError=UnknownValueError)
        with patch.object(stt.importlib, "import_module", return_value=module):
            provider = stt.GoogleFallbackProvider(logger=Mock())

        result = provider.transcribe(turn, language_preference="English")

        self.assertEqual(result, stt.TranscriptResult("complete request", "en"))
        self.assertEqual(Recognizer.durations, [20.0, 8.0])

    def test_google_fallback_boosts_focused_quiet_speech_after_peak(self):
        class UnknownValueError(Exception):
            pass

        class AudioFile:
            def __init__(self, stream):
                self.stream = stream

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                pass

        class Recognizer:
            calls = []

            def record(self, source):
                return source.stream.read()

            def recognize_google(self, audio, *, language):
                with wave.open(io.BytesIO(audio), "rb") as reader:
                    duration = reader.getnframes() / reader.getframerate()
                    samples = np.frombuffer(reader.readframes(reader.getnframes()), dtype=np.int16)
                rms = float(np.sqrt(np.mean(np.square(samples.astype(np.float32) / 32767))))
                self.calls.append((duration, rms))
                if duration > 5 or rms < 0.025:
                    raise UnknownValueError()
                return "recognized speech"

        samples = np.zeros(20 * 16000, dtype=np.float32)
        samples[:3 * 16000] = 0.005 * np.sin(2 * np.pi * 220 * np.arange(3 * 16000) / 16000)
        samples[1000] = 0.85
        now = datetime.now(UTC)
        turn = DetectedTurn(samples, 16000, now - timedelta(seconds=20), now)
        module = SimpleNamespace(Recognizer=Recognizer, AudioFile=AudioFile,
                                 UnknownValueError=UnknownValueError)
        with patch.object(stt.importlib, "import_module", return_value=module):
            provider = stt.GoogleFallbackProvider(logger=Mock())

        result = provider.transcribe(turn, language_preference="English")

        self.assertEqual(result.text, "recognized speech")
        self.assertEqual(len(Recognizer.calls), 3)
        self.assertLess(Recognizer.calls[-1][0], 5)
        self.assertGreater(Recognizer.calls[-1][1], Recognizer.calls[-2][1] * 1.5)

    def test_speech_focused_retry_preserves_internal_pause(self):
        samples = np.zeros(16 * 16000, dtype=np.float32)
        samples[3 * 16000:6 * 16000] = 0.1
        samples[9 * 16000:12 * 16000] = 0.1
        now = datetime.now(UTC)
        turn = DetectedTurn(samples, 16000, now - timedelta(seconds=16), now)

        focused = stt._speech_focused_turn(turn)

        self.assertIsNotNone(focused)
        self.assertEqual(len(focused.samples), 10 * 16000)
        self.assertTrue(np.all(focused.samples[4 * 16000:6 * 16000] == 0))

    def test_bengali_retry_triggers_for_mixed_script_noise(self):
        text = "বলব Province�଴ିପবସবସবିসবି regime"
        self.assertTrue(stt._should_retry_for_bengali(text, "en", None))

    def test_low_quality_bengali_transcript_is_rejected(self):
        attempt = stt._TranscriptionAttempt(
            text="বর� targetingমাাবর সবাব াামনবববฤ আবর",
            detected_language="bn",
            language_probability=0.81,
            avg_logprob=-0.52,
            compression_ratio=1.3,
            no_speech_prob=0.09,
            segment_count=1,
        )
        self.assertTrue(
            stt._is_unusable_transcription_attempt(
                attempt,
                language="bn",
                requested_language="bn",
                turn_duration_seconds=4.2,
            )
        )

    def test_cjk_mixed_script_transcript_is_rejected(self):
        attempt = stt._TranscriptionAttempt(
            text="য《妳ouldn'taste me create you? 我會不會..爸爸呀",
            detected_language="bn",
            language_probability=0.74,
            avg_logprob=-0.38,
            compression_ratio=1.4,
            no_speech_prob=0.06,
            segment_count=1,
        )
        self.assertTrue(
            stt._is_unusable_transcription_attempt(
                attempt,
                language="bn",
                requested_language="bn",
                turn_duration_seconds=3.5,
            )
        )

    def test_plain_transliterated_bengali_is_not_rejected(self):
        attempt = stt._TranscriptionAttempt(
            text="Tumi ki amar kotha shunte pachcho",
            detected_language="bn",
            language_probability=0.78,
            avg_logprob=-0.45,
            compression_ratio=1.2,
            no_speech_prob=0.05,
            segment_count=1,
        )
        self.assertFalse(
            stt._is_unusable_transcription_attempt(
                attempt,
                language="bn",
                requested_language="bn",
                turn_duration_seconds=2.0,
            )
        )

    def test_low_confidence_bengali_nonsense_is_rejected(self):
        attempt = stt._TranscriptionAttempt(
            text="ডরচুেকাগোনেকিস্র করচুরচেকরচেঞেগে",
            detected_language="bn",
            language_probability=0.36,
            avg_logprob=-1.02,
            compression_ratio=1.35,
            no_speech_prob=0.18,
            segment_count=1,
        )
        self.assertTrue(
            stt._is_unusable_transcription_attempt(
                attempt,
                language="bn",
                requested_language="bn",
                turn_duration_seconds=8.0,
            )
        )

    def test_fallback_provider_uses_backup_when_primary_returns_empty(self):
        class _EmptyProvider:
            provider_name = "primary"

            def transcribe(self, turn, *, language_preference):  # noqa: ANN001
                del turn, language_preference
                return stt.TranscriptResult(text="", language="bn")

        class _BackupProvider:
            provider_name = "backup"

            def transcribe(self, turn, *, language_preference):  # noqa: ANN001
                del turn, language_preference
                return stt.TranscriptResult(text="Recovered transcript", language="en")

        provider = stt.FallbackSpeechToTextProvider(
            _EmptyProvider(),
            fallback_providers=(_BackupProvider(),),
            logger=Mock(),
        )

        result = provider.transcribe(turn=Mock(), language_preference="English")

        self.assertEqual(result.text, "Recovered transcript")
        self.assertEqual(result.language, "en")

    def test_fallback_provider_uses_backup_when_primary_raises(self):
        class _FailingProvider:
            provider_name = "primary"

            def transcribe(self, turn, *, language_preference):  # noqa: ANN001
                del turn, language_preference
                raise RuntimeError("primary_failed")

        class _BackupProvider:
            provider_name = "backup"

            def transcribe(self, turn, *, language_preference):  # noqa: ANN001
                del turn, language_preference
                return stt.TranscriptResult(text="Recovered after error", language="bn")

        provider = stt.FallbackSpeechToTextProvider(
            _FailingProvider(),
            fallback_providers=(_BackupProvider(),),
            logger=Mock(),
        )

        result = provider.transcribe(turn=Mock(), language_preference="Bengali")

        self.assertEqual(result.text, "Recovered after error")
        self.assertEqual(result.language, "bn")


if __name__ == "__main__":
    unittest.main()
