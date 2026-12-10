import logging
import threading
import unittest
from types import SimpleNamespace

import numpy as np

from genie_assistant.audio import DetectedTurn
from genie_assistant.services.conversation_service import ConversationCallbacks, LiveConversationService


class _FakeSession:
    def __init__(self, session_id: str) -> None:
        self.id = session_id


class _FakeMemoryService:
    def __init__(self) -> None:
        self.started = 0
        self.ended: list[str] = []

    def start_session(self, title: str, metadata: dict[str, object]):  # noqa: ANN001
        del title, metadata
        self.started += 1
        return _FakeSession("session-001")

    def end_session(self, session_id: str) -> None:
        self.ended.append(session_id)

    def get_session(self, session_id: str):
        return _FakeSession(session_id) if session_id == "saved-session" else None


class _FakeMicrophoneStream:
    def __init__(self) -> None:
        self.cleared = 0
        self.starts = 0
        self.stops = 0
        self.selected_device_index = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:  # noqa: ANN001
        del exc_type, exc_value, traceback
        self.stop()

    def start(self) -> None:
        self.starts += 1

    def stop(self) -> None:
        self.stops += 1

    def clear_buffer(self) -> None:
        self.cleared += 1

    def set_input_device(self, device_index: int | None) -> None:
        self.selected_device_index = device_index


class _FakeTurnDetector:
    def __init__(self, turn: DetectedTurn) -> None:
        self._turn = turn
        self._calls = 0

    def listen_for_turn(self, stream, *, stop_event: threading.Event, finish_event=None):  # noqa: ANN001
        del stream
        self._calls += 1
        if self._calls == 1:
            return self._turn
        stop_event.set()
        return None


class _TwoTurnDetector:
    def __init__(self, turn: DetectedTurn, count: int = 2) -> None:
        self.turn = turn
        self.count = count
        self.calls = 0

    def listen_for_turn(self, stream, *, stop_event: threading.Event, finish_event=None):  # noqa: ANN001
        del stream
        self.calls += 1
        if self.calls <= self.count:
            return self.turn
        stop_event.set()
        return None


class _FailingSpeechToText:
    provider_name = "failing-stt"

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None):  # noqa: ANN001
        del turn, language_preference
        raise RuntimeError("could_not_understand")


class _BlankSpeechToText:
    provider_name = "blank-stt"

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None):  # noqa: ANN001
        del turn, language_preference
        from genie_assistant.stt import TranscriptResult

        return TranscriptResult(text="   ", language="en")


class _SuccessfulSpeechToText:
    provider_name = "fake-stt"

    def transcribe(self, turn: DetectedTurn, *, language_preference: str | None):  # noqa: ANN001
        del turn, language_preference
        from genie_assistant.stt import TranscriptResult

        return TranscriptResult(text="Can you hear me?", language="en")


class _AnsweringOrchestrator:
    def process_user_turn(self, *, session_id: str, user_text: str, language: str):
        return SimpleNamespace(
            session_id=session_id, user_turn=SimpleNamespace(speaker="user", text=user_text),
            assistant_turn=SimpleNamespace(speaker="assistant", text="Yes, I heard you.", language=language),
            response_source="local_llm", answer_text="Yes, I heard you.",
        )


class _FakeSpeaker:
    provider_name = "fake-tts"

    def __init__(self) -> None:
        self.spoken: list[tuple[str, str]] = []

    def speak(self, text: str, *, language: str) -> None:
        self.spoken.append((text, language))


class _UnusedOrchestrator:
    def process_user_turn(self, *, session_id: str, user_text: str, language: str):  # noqa: ANN001
        raise AssertionError("process_user_turn should not run when transcription fails")


class GenieAssistantLiveConversationServiceTests(unittest.TestCase):
    def test_manual_finish_processes_turn_and_keeps_session_until_end(self):
        turn = DetectedTurn(np.full(1600, 0.02, dtype=np.float32), 16000,
                            None, None)  # type: ignore[arg-type]
        listening = threading.Event()
        processed = threading.Event()

        class _ManualDetector:
            def listen_for_turn(self, stream, *, stop_event, finish_event=None):
                listening.set()
                while not stop_event.is_set() and not finish_event.wait(0.01):
                    pass
                return turn

        service = LiveConversationService(
            memory_service=_FakeMemoryService(), orchestrator=_AnsweringOrchestrator(),
            microphone_stream=_FakeMicrophoneStream(), turn_detector=_ManualDetector(),
            speech_to_text=_SuccessfulSpeechToText(), speaker=_FakeSpeaker(),
            logger=logging.getLogger("genie_assistant.tests"),
            post_speaking_cooldown_seconds=0.0,
        )
        service.start_conversation(language_preference="English", callbacks=ConversationCallbacks(
            on_session_started=lambda value: None, on_session_ended=lambda value: None,
            on_status_changed=lambda value: None,
            on_user_turn=lambda value: processed.set(),
            on_assistant_turn=lambda value, source: None,
            on_error=lambda value: self.fail(value),
        ))
        try:
            self.assertTrue(listening.wait(2))
            self.assertTrue(service.finish_turn())
            self.assertTrue(processed.wait(2))
            self.assertTrue(service.is_active)
        finally:
            service.end_conversation()
            assert service._worker is not None
            service._worker.join(timeout=2)
        self.assertFalse(service.is_active)

    def test_end_during_transcription_discards_result(self):
        started = threading.Event()
        release = threading.Event()
        turn = DetectedTurn(np.ones(1600, dtype=np.float32), 16000,
                            None, None)  # type: ignore[arg-type]

        class _BlockingSpeechToText:
            provider_name = "blocked-stt"

            def transcribe(self, turn, *, language_preference):
                started.set()
                release.wait(2)
                return SimpleNamespace(text="Background conversation", language="en")

        class _Detector:
            def listen_for_turn(self, stream, *, stop_event, finish_event=None):
                return turn

        speaker = _FakeSpeaker()
        service = LiveConversationService(
            memory_service=_FakeMemoryService(), orchestrator=_UnusedOrchestrator(),
            microphone_stream=_FakeMicrophoneStream(), turn_detector=_Detector(),
            speech_to_text=_BlockingSpeechToText(), speaker=speaker,
            logger=logging.getLogger("genie_assistant.tests"),
        )
        user_turns = []
        service.start_conversation(language_preference="English", callbacks=ConversationCallbacks(
            on_session_started=lambda value: None, on_session_ended=lambda value: None,
            on_status_changed=lambda value: None, on_user_turn=user_turns.append,
            on_assistant_turn=lambda value, source: None,
            on_error=lambda value: self.fail(value),
        ))
        self.assertTrue(started.wait(2))
        service.end_conversation()
        release.set()
        service._worker.join(timeout=2)
        self.assertFalse(service.is_active)
        self.assertEqual(user_turns, [])
        self.assertEqual(speaker.spoken, [])

    def test_backend_exception_does_not_end_following_voice_turn(self):
        class _IntermittentSpeechToText:
            provider_name = "intermittent-stt"

            def __init__(self):
                self.calls = 0

            def transcribe(self, turn, *, language_preference):
                self.calls += 1
                if self.calls == 1:
                    raise ValueError("decoder failure")
                return SimpleNamespace(text="Can you hear me?", language="en")

        turn = DetectedTurn(np.full(1600, 0.02, dtype=np.float32), 16000,
                            None, None)  # type: ignore[arg-type]
        stt = _IntermittentSpeechToText()
        user_turns = []
        errors = []
        service = LiveConversationService(
            memory_service=_FakeMemoryService(), orchestrator=_AnsweringOrchestrator(),
            microphone_stream=_FakeMicrophoneStream(), turn_detector=_TwoTurnDetector(turn),
            speech_to_text=stt, speaker=_FakeSpeaker(),
            logger=logging.getLogger("genie_assistant.tests"),
            post_speaking_cooldown_seconds=0.0,
        )
        service.start_conversation(
            language_preference="English",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None, on_session_ended=lambda value: None,
                on_status_changed=lambda value: None,
                on_user_turn=lambda value: user_turns.append(value),
                on_assistant_turn=lambda value, source: None,
                on_error=lambda value: errors.append(value),
            ),
        )
        assert service._worker is not None
        service._worker.join(timeout=2.0)
        self.assertEqual(stt.calls, 2)
        self.assertEqual(len(user_turns), 1)
        self.assertFalse(errors)

    def test_ending_voice_discards_partial_turn_without_transcribing(self):
        class _StoppedDetector:
            def listen_for_turn(self, stream, *, stop_event, finish_event=None):  # noqa: ANN001
                del stream
                stop_event.set()
                return DetectedTurn(
                    samples=np.full(1600, 0.02, dtype=np.float32), sample_rate=16_000,
                    started_at=None, ended_at=None,  # type: ignore[arg-type]
                )

        microphone_stream = _FakeMicrophoneStream()
        speaker = _FakeSpeaker()
        service = LiveConversationService(
            memory_service=_FakeMemoryService(), orchestrator=_UnusedOrchestrator(),
            microphone_stream=microphone_stream, turn_detector=_StoppedDetector(),
            speech_to_text=_FailingSpeechToText(), speaker=speaker,
            logger=logging.getLogger("genie_assistant.tests"),
            post_speaking_cooldown_seconds=0.0,
        )
        assistant_events: list[str] = []
        service.start_conversation(
            language_preference="English",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None,
                on_session_ended=lambda value: None,
                on_status_changed=lambda value: None,
                on_user_turn=lambda value: self.fail("Partial turn was processed"),
                on_assistant_turn=lambda value, source: assistant_events.append(value.text),
                on_error=lambda value: self.fail(value),
            ),
        )
        assert service._worker is not None
        service._worker.join(timeout=2.0)
        self.assertFalse(service._worker.is_alive())
        self.assertEqual(assistant_events, [])
        self.assertEqual(speaker.spoken, [])

    def test_repeated_transcription_failures_speak_retry_only_once(self):
        turn = DetectedTurn(
            samples=np.full(1600, 0.02, dtype=np.float32), sample_rate=16_000,
            started_at=None, ended_at=None,  # type: ignore[arg-type]
        )
        microphone_stream = _FakeMicrophoneStream()
        speaker = _FakeSpeaker()
        service = LiveConversationService(
            memory_service=_FakeMemoryService(), orchestrator=_UnusedOrchestrator(),
            microphone_stream=microphone_stream,
            turn_detector=_TwoTurnDetector(turn, count=3),
            speech_to_text=_FailingSpeechToText(), speaker=speaker,
            logger=logging.getLogger("genie_assistant.tests"),
            post_speaking_cooldown_seconds=0.0,
        )
        assistant_events: list[str] = []
        service.start_conversation(
            language_preference="English",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None,
                on_session_ended=lambda value: None,
                on_status_changed=lambda value: None,
                on_user_turn=lambda value: None,
                on_assistant_turn=lambda value, source: assistant_events.append(value.text),
                on_error=lambda value: self.fail(value),
            ),
        )
        assert service._worker is not None
        service._worker.join(timeout=2.0)
        self.assertFalse(service._worker.is_alive())
        self.assertEqual(len(assistant_events), 1)
        self.assertEqual(len(speaker.spoken), 1)
        self.assertEqual((microphone_stream.starts, microphone_stream.stops), (2, 2))

    def test_transcription_failure_prompts_user_and_keeps_loop_nonfatal(self):
        turn = DetectedTurn(
            samples=np.full(1600, 0.02, dtype=np.float32),
            sample_rate=16_000,
            started_at=None,  # type: ignore[arg-type]
            ended_at=None,  # type: ignore[arg-type]
        )
        microphone_stream = _FakeMicrophoneStream()
        speaker = _FakeSpeaker()
        service = LiveConversationService(
            memory_service=_FakeMemoryService(),
            orchestrator=_UnusedOrchestrator(),
            microphone_stream=microphone_stream,
            turn_detector=_FakeTurnDetector(turn),
            speech_to_text=_FailingSpeechToText(),
            speaker=speaker,
            logger=logging.getLogger("genie_assistant.tests"),
            post_speaking_cooldown_seconds=0.0,
        )
        statuses: list[str] = []
        assistant_events: list[tuple[str, str]] = []
        errors: list[str] = []

        session_id = service.start_conversation(
            language_preference="Bengali",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None,
                on_session_ended=lambda value: None,
                on_status_changed=lambda value: statuses.append(value),
                on_user_turn=lambda value: None,
                on_assistant_turn=lambda value, source: assistant_events.append((value.text, source)),
                on_error=lambda value: errors.append(value),
            ),
        )
        assert session_id == "session-001"
        assert service._worker is not None
        service._worker.join(timeout=2.0)

        self.assertFalse(errors)
        self.assertEqual(len(assistant_events), 1)
        self.assertEqual(assistant_events[0][1], "unknown")
        self.assertIn("আবার বলুন", assistant_events[0][0])
        self.assertEqual(speaker.spoken[0][1], "bn")
        self.assertIn("Processing", statuses)
        self.assertIn("Speaking", statuses)
        self.assertEqual(statuses[-1], "Idle")
        self.assertEqual(microphone_stream.cleared, 1)
        self.assertEqual((microphone_stream.starts, microphone_stream.stops), (2, 2))
        self.assertIsNone(microphone_stream.selected_device_index)

    def test_blank_transcription_prompts_retry_instead_of_crashing(self):
        turn = DetectedTurn(
            samples=np.full(1600, 0.02, dtype=np.float32),
            sample_rate=16_000,
            started_at=None,  # type: ignore[arg-type]
            ended_at=None,  # type: ignore[arg-type]
        )
        microphone_stream = _FakeMicrophoneStream()
        speaker = _FakeSpeaker()
        service = LiveConversationService(
            memory_service=_FakeMemoryService(),
            orchestrator=_UnusedOrchestrator(),
            microphone_stream=microphone_stream,
            turn_detector=_FakeTurnDetector(turn),
            speech_to_text=_BlankSpeechToText(),
            speaker=speaker,
            logger=logging.getLogger("genie_assistant.tests"),
            post_speaking_cooldown_seconds=0.0,
        )
        assistant_events: list[tuple[str, str]] = []
        errors: list[str] = []

        session_id = service.start_conversation(
            language_preference="English",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None,
                on_session_ended=lambda value: None,
                on_status_changed=lambda value: None,
                on_user_turn=lambda value: None,
                on_assistant_turn=lambda value, source: assistant_events.append((value.text, source)),
                on_error=lambda value: errors.append(value),
            ),
        )
        assert session_id == "session-001"
        assert service._worker is not None
        service._worker.join(timeout=2.0)

        self.assertFalse(errors)
        self.assertEqual(assistant_events[0][1], "unknown")
        self.assertIn("Please say it again", assistant_events[0][0])
        self.assertEqual(speaker.spoken[0][0], "I could not transcribe that clearly. Please say it again.")

    def test_existing_session_receives_voice_reply_without_creating_session(self):
        turn = DetectedTurn(
            samples=np.full(1600, 0.02, dtype=np.float32), sample_rate=16_000,
            started_at=None, ended_at=None,  # type: ignore[arg-type]
        )
        memory = _FakeMemoryService()

        class _TrackingOrchestrator(_AnsweringOrchestrator):
            session_ids: list[str] = []

            def process_user_turn(self, *, session_id: str, user_text: str, language: str):
                self.session_ids.append(session_id)
                return super().process_user_turn(
                    session_id=session_id, user_text=user_text, language=language,
                )

        orchestrator = _TrackingOrchestrator()
        service = LiveConversationService(
            memory_service=memory, orchestrator=orchestrator,
            microphone_stream=_FakeMicrophoneStream(), turn_detector=_FakeTurnDetector(turn),
            speech_to_text=_SuccessfulSpeechToText(), speaker=_FakeSpeaker(),
            logger=logging.getLogger("genie_assistant.tests"), post_speaking_cooldown_seconds=0.0,
        )
        started: list[str] = []
        replies: list[str] = []
        callbacks = ConversationCallbacks(
            on_session_started=started.append, on_session_ended=lambda value: None,
            on_status_changed=lambda value: None, on_user_turn=lambda value: None,
            on_assistant_turn=lambda value, source: replies.append(value.text),
            on_error=lambda value: self.fail(value),
        )
        with self.assertRaisesRegex(ValueError, "not found"):
            service.start_conversation(language_preference="English", callbacks=callbacks,
                                       session_id="missing-session")
        self.assertEqual(memory.started, 0)
        self.assertEqual(service.start_conversation(
            language_preference="English", callbacks=callbacks, session_id="saved-session",
        ), "saved-session")
        assert service._worker is not None
        service._worker.join(timeout=2.0)
        self.assertFalse(service._worker.is_alive())
        self.assertEqual(memory.started, 0)
        self.assertEqual(started, ["saved-session"])
        self.assertEqual(memory.ended, ["saved-session"])
        self.assertEqual(orchestrator.session_ids, ["saved-session"])
        self.assertEqual(replies, ["Yes, I heard you."])

    def test_two_voice_turns_keep_one_session_and_reopen_microphone_after_speech(self):
        turn = DetectedTurn(
            samples=np.full(1600, 0.02, dtype=np.float32), sample_rate=16_000,
            started_at=None, ended_at=None,  # type: ignore[arg-type]
        )
        microphone_stream = _FakeMicrophoneStream()
        speaker = _FakeSpeaker()
        detector = _TwoTurnDetector(turn)
        service = LiveConversationService(
            memory_service=_FakeMemoryService(), orchestrator=_AnsweringOrchestrator(),
            microphone_stream=microphone_stream, turn_detector=detector,
            speech_to_text=_SuccessfulSpeechToText(), speaker=speaker,
            logger=logging.getLogger("genie_assistant.tests"), post_speaking_cooldown_seconds=0.0,
        )
        statuses: list[str] = []
        assistant_events: list[str] = []
        errors: list[str] = []
        service.start_conversation(
            language_preference="English",
            callbacks=ConversationCallbacks(
                on_session_started=lambda value: None, on_session_ended=lambda value: None,
                on_status_changed=statuses.append, on_user_turn=lambda value: None,
                on_assistant_turn=lambda turn, source: assistant_events.append(turn.text),
                on_error=errors.append,
            ),
        )
        assert service._worker is not None
        service._worker.join(timeout=2.0)
        self.assertFalse(service._worker.is_alive())
        self.assertFalse(errors)
        self.assertEqual(detector.calls, 3)
        self.assertEqual(len(assistant_events), 2)
        self.assertEqual(len(speaker.spoken), 2)
        self.assertEqual(statuses.count("Listening"), 3)
        self.assertEqual((microphone_stream.starts, microphone_stream.stops), (3, 3))


if __name__ == "__main__":
    unittest.main()
