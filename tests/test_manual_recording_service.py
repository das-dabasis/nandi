from datetime import UTC, datetime, timedelta
import logging
from pathlib import Path
import tempfile
import threading
import time
import unittest
import wave
from types import SimpleNamespace

import numpy as np

from genie_assistant.actions import ActionRouter
from genie_assistant.audio import MicrophoneChunk
from genie_assistant.conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from genie_assistant.llm import LLMProvider, LLMRequest, LLMResponse
from genie_assistant.memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.conversation_service import ConversationCallbacks
from genie_assistant.services.manual_recording_service import ManualRecordingService
from genie_assistant.services.memory_service import AssistantMemoryService
from genie_assistant.stt import SpeechToTextProvider, TranscriptResult


class _StubProvider(LLMProvider):
    provider_name = "stub"

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        del request
        return LLMResponse(
            text="Recorded answer from the local provider.",
            provider_name="stub-local",
            model_name="local-model",
            confidence_score=0.8,
            metadata={},
        )


class _StubSpeechToTextProvider(SpeechToTextProvider):
    provider_name = "stub-stt"

    def __init__(self) -> None:
        self.last_turn = None

    def transcribe(self, turn, *, language_preference):  # noqa: ANN001
        del language_preference
        self.last_turn = turn
        return TranscriptResult(text="This is one long voice note.", language="bn")


class _StubSpeaker:
    provider_name = "stub-tts"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def speak(self, text: str, *, language: str) -> None:
        self.calls.append((text, language))


class _StubMicrophoneStream:
    def __init__(self, chunks: list[MicrophoneChunk]) -> None:
        self._chunks = list(chunks)
        self.configured_device: int | None = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:  # noqa: ANN001
        del exc_type, exc_value, traceback

    def set_input_device(self, device_index: int | None) -> None:
        self.configured_device = device_index

    def clear_buffer(self) -> None:
        return

    def stop(self) -> None:
        return

    def read_chunk(self, timeout: float = 0.25) -> MicrophoneChunk | None:
        del timeout
        if self._chunks:
            return self._chunks.pop(0)
        time.sleep(0.01)
        return None


class ManualRecordingServiceTests(unittest.TestCase):
    def test_repeated_long_capture_cycles_keep_all_frames(self):
        service = ManualRecordingService(
            memory_service=None, orchestrator=None, microphone_stream=None,
            speech_to_text=None, speaker=None,
            logger=logging.getLogger("genie_assistant.tests.manual_recording"),
        )
        with tempfile.TemporaryDirectory() as tmp_dir:
            for cycle in range(3):
                chunks = [MicrophoneChunk(np.full(480, 0.1, dtype=np.float32), 16000,
                                          datetime.now(UTC)) for _ in range(1000)]
                stream = _StubMicrophoneStream(chunks)
                service._stop_event.set()
                wav_path = Path(tmp_dir) / f"capture-{cycle}.wav"
                markers, frames, count = service._collect_chunks(stream, wav_path)
                with wave.open(str(wav_path), "rb") as wav_file:
                    self.assertEqual(wav_file.getnframes(), 480000)
                self.assertEqual((frames, count, len(markers)), (480000, 1000, 2))

    def test_lost_frames_are_reported_and_not_transcribed(self):
        class _Memory:
            def start_session(self, title, metadata):
                return SimpleNamespace(id="loss-test")

            def end_session(self, session_id):
                pass

        class _LossyStream(_StubMicrophoneStream):
            def capture_diagnostics(self):
                return SimpleNamespace(received_frames=960, dropped_frames=480,
                                       dropped_chunks=1, overflow_count=0, stream_errors=())

        stream = _LossyStream([MicrophoneChunk(np.ones(480, dtype=np.float32), 16000,
                                               datetime.now(UTC))])
        stt = _StubSpeechToTextProvider()
        errors = []
        finished = threading.Event()
        service = ManualRecordingService(
            memory_service=_Memory(), orchestrator=None, microphone_stream=stream,
            speech_to_text=stt, speaker=_StubSpeaker(),
            logger=logging.getLogger("genie_assistant.tests.manual_recording"),
        )
        service.start_recording(language_preference="English", callbacks=ConversationCallbacks(
            on_session_started=lambda value: None, on_session_ended=lambda value: finished.set(),
            on_status_changed=lambda value: None, on_user_turn=lambda value: None,
            on_assistant_turn=lambda turn, source: None, on_error=errors.append,
        ))
        service.stop_recording()
        self.assertTrue(finished.wait(2))
        self.assertIn("audio was lost", errors[0])
        self.assertIsNone(stt.last_turn)

    def test_stop_drains_queued_audio_before_transcription(self):
        class _Memory:
            def start_session(self, title, metadata):
                return SimpleNamespace(id="drain-test")

            def end_session(self, session_id):
                pass

        chunks = [MicrophoneChunk(np.full(480, index / 200, dtype=np.float32), 16000,
                                  datetime.now(UTC)) for index in range(1, 101)]
        stream = _StubMicrophoneStream(chunks)
        stt = _StubSpeechToTextProvider()
        errors = []
        finished = threading.Event()
        service = ManualRecordingService(
            memory_service=_Memory(), orchestrator=SimpleNamespace(process_user_turn=lambda **kwargs:
                SimpleNamespace(user_turn=None, assistant_turn=SimpleNamespace(language="bn"),
                                response_source="local", answer_text="ok")),
            microphone_stream=stream, speech_to_text=stt, speaker=_StubSpeaker(),
            logger=logging.getLogger("genie_assistant.tests.manual_recording"),
        )
        service.start_recording(language_preference="English", callbacks=ConversationCallbacks(
            on_session_started=lambda value: None, on_session_ended=lambda value: finished.set(),
            on_status_changed=lambda value: None, on_user_turn=lambda value: None,
            on_assistant_turn=lambda turn, source: None, on_error=errors.append,
        ))
        service.stop_recording()
        self.assertTrue(finished.wait(2))
        self.assertEqual(errors, [])
        self.assertEqual(len(stt.last_turn.samples), 48000)
        self.assertAlmostEqual(stt.last_turn.samples[-1], 0.5, delta=0.001)

    def test_unclear_recording_reports_retry_without_gui_error(self):
        class _FailingSpeechToText(SpeechToTextProvider):
            provider_name = "failing-stt"

            def transcribe(self, turn, *, language_preference):  # noqa: ANN001
                raise RuntimeError("could_not_understand")

        class _Memory:
            def start_session(self, title, metadata):  # noqa: ANN001
                return SimpleNamespace(id="recording-session")

            def end_session(self, session_id):  # noqa: ANN001
                pass

        class _OneChunkStream(_StubMicrophoneStream):
            def read_chunk(self, timeout=0.25):  # noqa: ANN001
                chunk = super().read_chunk(timeout=timeout)
                if chunk is not None:
                    service._stop_event.set()
                return chunk

        stream = _OneChunkStream([MicrophoneChunk(
            samples=np.full(1600, 0.1, dtype=np.float32), sample_rate=16_000,
            captured_at=datetime.now(UTC),
        )])
        speaker = _StubSpeaker()
        notices: list[str] = []
        errors: list[str] = []
        service = ManualRecordingService(
            memory_service=_Memory(), orchestrator=None,  # type: ignore[arg-type]
            microphone_stream=stream, speech_to_text=_FailingSpeechToText(),
            speaker=speaker, logger=logging.getLogger("genie_assistant.tests.manual_recording"),
        )
        service.start_recording(
            language_preference="English",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None, on_session_ended=lambda value: None,
                on_status_changed=lambda value: None, on_user_turn=lambda value: None,
                on_assistant_turn=lambda turn, source: notices.append(turn.text),
                on_error=errors.append,
            ),
        )
        assert service._worker is not None
        service._worker.join(timeout=2)
        self.assertFalse(service._worker.is_alive())
        self.assertFalse(errors)
        self.assertEqual(notices, ["I could not transcribe that clearly. Please say it again."])
        self.assertEqual(speaker.calls[0][1], "en")

    def test_stop_recording_transcribes_and_persists_one_recorded_turn(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            repository = SQLiteAssistantStore(
                SQLiteAssistantStoreConfig(database_path=Path(tmp_dir) / "genie_assistant.db")
            )
            memory_service = AssistantMemoryService(repository)
            orchestrator = TurnOrchestrator(
                memory_service=memory_service,
                memory_search=MemorySearchEngine(repository),
                context_manager=ContextManager(memory_service),
                response_router=ResponseRouter(
                    generator=ResponseGenerator(),
                    local_provider=_StubProvider(),
                    cloud_provider=None,
                    action_router=ActionRouter(actions=()),
                ),
            )
            started_at = datetime(2026, 3, 15, 10, 0, tzinfo=UTC)
            microphone_stream = _StubMicrophoneStream(
                chunks=[
                    MicrophoneChunk(
                        samples=np.full(1600, 0.25, dtype=np.float32),
                        sample_rate=16_000,
                        captured_at=started_at,
                    ),
                    MicrophoneChunk(
                        samples=np.full(1600, 0.15, dtype=np.float32),
                        sample_rate=16_000,
                        captured_at=started_at + timedelta(milliseconds=100),
                    ),
                ]
            )
            speech_to_text = _StubSpeechToTextProvider()
            speaker = _StubSpeaker()
            service = ManualRecordingService(
                memory_service=memory_service,
                orchestrator=orchestrator,
                microphone_stream=microphone_stream,  # type: ignore[arg-type]
                speech_to_text=speech_to_text,
                speaker=speaker,  # type: ignore[arg-type]
                logger=logging.getLogger("genie_assistant.tests.manual_recording"),
            )

            statuses: list[str] = []
            errors: list[str] = []
            finished = threading.Event()
            recording_started = threading.Event()

            def on_status_changed(value: str) -> None:
                statuses.append(value)
                if value == "Recording":
                    recording_started.set()

            session_id = service.start_recording(
                language_preference="Bengali",
                input_device_index=7,
                callbacks=ConversationCallbacks(
                    on_session_started=lambda value: None,
                    on_session_ended=lambda value: finished.set(),
                    on_status_changed=on_status_changed,
                    on_user_turn=lambda value: None,
                    on_assistant_turn=lambda value, source: None,
                    on_error=lambda value: errors.append(value),
                ),
            )

            self.assertTrue(recording_started.wait(timeout=1.0))
            service.stop_recording()
            self.assertTrue(finished.wait(timeout=2.0))

            session = repository.get_session(session_id)
            turns = repository.get_session_turns(session_id)

        self.assertFalse(service.is_active)
        self.assertFalse(errors)
        self.assertEqual(microphone_stream.configured_device, 7)
        self.assertIn("Recording", statuses)
        self.assertIn("Processing", statuses)
        self.assertIn("Speaking", statuses)
        self.assertEqual(len(turns), 2)
        self.assertEqual(turns[0].speaker, "user")
        self.assertEqual(turns[0].source_type, "recording")
        self.assertEqual(turns[0].language, "bn")
        self.assertEqual(turns[1].speaker, "assistant")
        self.assertEqual(speaker.calls, [("Recorded answer from the local provider.", "bn")])
        self.assertIsNotNone(speech_to_text.last_turn)
        assert speech_to_text.last_turn is not None
        self.assertGreater(speech_to_text.last_turn.duration_seconds, 0.0)
        self.assertIsNotNone(session)
        assert session is not None
        self.assertEqual(session.metadata["conversation_mode"], "recording")
        self.assertEqual(session.metadata["language_preference"], "bn")
        self.assertIsNotNone(session.ended_at)


if __name__ == "__main__":
    unittest.main()
