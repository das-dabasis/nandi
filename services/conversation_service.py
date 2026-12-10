"""Live half-duplex conversation loop service."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import threading
import time
from typing import Callable

from ..audio import MicrophoneStream, TurnDetector
from ..conversation import TurnOrchestrator
from ..services.memory_service import AssistantMemoryService
from ..stt import SpeechToTextProvider, normalize_language_choice
from ..tts import AssistantSpeaker


@dataclass(frozen=True, slots=True)
class ConversationCallbacks:
    """UI callbacks for the live conversation loop."""

    on_session_started: Callable[[str], None]
    on_session_ended: Callable[[str], None]
    on_status_changed: Callable[[str], None]
    on_user_turn: Callable[[object], None]
    on_assistant_turn: Callable[[object, str], None]
    on_error: Callable[[str], None]


@dataclass(frozen=True, slots=True)
class AssistantNoticeTurn:
    """Ephemeral assistant message shown in the UI when a turn is not stored."""

    text: str
    language: str


class LiveConversationService:
    """Manage one continuous half-duplex conversation session."""

    def __init__(
        self,
        *,
        memory_service: AssistantMemoryService,
        orchestrator: TurnOrchestrator,
        microphone_stream: MicrophoneStream,
        turn_detector: TurnDetector,
        speech_to_text: SpeechToTextProvider,
        speaker: AssistantSpeaker,
        logger: logging.Logger,
        post_speaking_cooldown_seconds: float = 1.5,
    ) -> None:
        self._memory_service = memory_service
        self._orchestrator = orchestrator
        self._microphone_stream = microphone_stream
        self._turn_detector = turn_detector
        self._speech_to_text = speech_to_text
        self._speaker = speaker
        self._logger = logger
        self._post_speaking_cooldown_seconds = max(0.0, float(post_speaking_cooldown_seconds))
        self._worker: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._finish_turn_event = threading.Event()
        self._listening = threading.Event()
        self._session_id: str | None = None

    @property
    def session_id(self) -> str | None:
        return self._session_id

    @property
    def is_active(self) -> bool:
        return self._worker is not None and self._worker.is_alive()

    @property
    def is_listening(self) -> bool:
        return self.is_active and self._listening.is_set()

    @property
    def speech_provider_name(self) -> str:
        return self._speech_to_text.provider_name

    @property
    def tts_provider_name(self) -> str:
        return self._speaker.provider_name

    def start_conversation(
        self,
        *,
        language_preference: str | None,
        input_device_index: int | None = None,
        callbacks: ConversationCallbacks,
        session_id: str | None = None,
    ) -> str:
        if self.is_active:
            raise RuntimeError("A conversation session is already running.")

        if session_id is not None and self._memory_service.get_session(session_id) is None:
            raise ValueError("Conversation session was not found.")

        self._stop_event = threading.Event()
        self._finish_turn_event.clear()
        self._microphone_stream.set_input_device(input_device_index)
        if session_id is None:
            session = self._memory_service.start_session(
                title="New conversation",
                metadata={
                    "language_preference": normalize_language_choice(language_preference) or "auto",
                    "input_device_index": input_device_index,
                },
            )
            session_id = session.id
        self._session_id = session_id
        callbacks.on_session_started(session_id)

        self._worker = threading.Thread(
            target=self._run_loop,
            args=(session_id, language_preference, callbacks),
            daemon=True,
        )
        self._worker.start()
        return session_id

    def end_conversation(self) -> None:
        self._stop_event.set()
        self._finish_turn_event.set()
        cancel = getattr(self._speech_to_text, "cancel", None)
        if callable(cancel):
            cancel()

    def finish_turn(self) -> bool:
        if not self.is_listening or self._stop_event.is_set():
            return False
        self._finish_turn_event.set()
        return True

    def _run_loop(
        self,
        session_id: str,
        language_preference: str | None,
        callbacks: ConversationCallbacks,
    ) -> None:
        requested_language = normalize_language_choice(language_preference)
        language_hint = requested_language
        retry_prompt_spoken = False
        try:
            with self._microphone_stream as stream:
                callbacks.on_status_changed("Listening")
                while not self._stop_event.is_set():
                    self._finish_turn_event.clear()
                    self._listening.set()
                    try:
                        turn = self._turn_detector.listen_for_turn(
                            stream, stop_event=self._stop_event, finish_event=self._finish_turn_event,
                        )
                    finally:
                        self._listening.clear()
                    if self._stop_event.is_set():
                        break
                    if turn is None:
                        callbacks.on_status_changed("Listening")
                        continue

                    callbacks.on_status_changed("Processing")
                    self._logger.info(
                        "Live voice transcription started session=%s device=%s duration=%.2fs "
                        "frames=%s bytes=%s rate=%s channels=1 provider=%s",
                        session_id, getattr(getattr(stream, "config", None), "device", "unknown"),
                        turn.duration_seconds, len(turn.samples), turn.samples.nbytes,
                        turn.sample_rate, self._speech_to_text.provider_name,
                    )
                    try:
                        transcript = self._speech_to_text.transcribe(turn, language_preference=language_hint)
                    except Exception as exc:
                        failure_type = ("SPEECH_NOT_RECOGNIZED" if "could_not_understand" in str(exc)
                                        else "TIMEOUT" if isinstance(exc, TimeoutError)
                                        else "TRANSCRIPTION_ERROR")
                        self._logger.warning("Live voice transcription failed type=%s error=%s: %s",
                                             failure_type, type(exc).__name__, exc)
                        retry_language = language_hint or "en"
                        if self._stop_event.is_set():
                            break
                        if not retry_prompt_spoken:
                            self._handle_retry_prompt(
                                stream=stream, callbacks=callbacks, language=retry_language,
                            )
                            retry_prompt_spoken = True
                        else:
                            callbacks.on_status_changed("Listening")
                        continue

                    transcript_text = transcript.text.strip()
                    if self._stop_event.is_set():
                        break
                    if not transcript_text:
                        self._logger.warning("Live voice transcription failed type=EMPTY_TRANSCRIPTION.")
                        retry_language = transcript.language or language_hint or "en"
                        if self._stop_event.is_set():
                            break
                        if not retry_prompt_spoken:
                            self._handle_retry_prompt(
                                stream=stream, callbacks=callbacks, language=retry_language,
                            )
                            retry_prompt_spoken = True
                        else:
                            callbacks.on_status_changed("Listening")
                        continue
                    retry_prompt_spoken = False
                    self._logger.info("Live voice transcription succeeded characters=%s", len(transcript_text))
                    self._logger.info(
                        "Transcription result language=%s text=%s",
                        transcript.language or requested_language or "unknown",
                        _preview_text(transcript_text),
                    )
                    if requested_language is None:
                        next_hint = _next_auto_language_hint(transcript.language)
                        if next_hint is not None and next_hint != language_hint:
                            self._logger.info("Auto language hint updated to %s.", next_hint)
                            language_hint = next_hint
                    result = self._orchestrator.process_user_turn(
                        session_id=session_id,
                        user_text=transcript_text,
                        language=transcript.language or requested_language or "en",
                    )
                    if self._stop_event.is_set():
                        break
                    callbacks.on_user_turn(result.user_turn)
                    callbacks.on_assistant_turn(result.assistant_turn, result.response_source)

                    callbacks.on_status_changed("Speaking")
                    self._speak_and_resume(
                        stream=stream, callbacks=callbacks,
                        text=result.answer_text, language=result.assistant_turn.language,
                    )
        except Exception as exc:
            if not self._stop_event.is_set():
                self._logger.exception("Conversation loop failed.")
                callbacks.on_error(str(exc))
        finally:
            self._listening.clear()
            self._memory_service.end_session(session_id)
            callbacks.on_status_changed("Idle")
            callbacks.on_session_ended(session_id)
            self._session_id = None

    def _handle_retry_prompt(
        self,
        *,
        stream: MicrophoneStream,
        callbacks: ConversationCallbacks,
        language: str,
    ) -> None:
        retry_prompt = _transcription_retry_prompt(language)
        callbacks.on_assistant_turn(
            AssistantNoticeTurn(text=retry_prompt, language=language),
            "unknown",
        )
        callbacks.on_status_changed("Speaking")
        self._speak_and_resume(stream=stream, callbacks=callbacks, text=retry_prompt, language=language)

    def _speak_and_resume(
        self, *, stream: MicrophoneStream, callbacks: ConversationCallbacks,
        text: str, language: str,
    ) -> None:
        stream.stop()
        stream.clear_buffer()
        self._speaker.speak(text, language=language)
        if self._post_speaking_cooldown_seconds > 0.0 and not self._stop_event.is_set():
            time.sleep(self._post_speaking_cooldown_seconds)
        if not self._stop_event.is_set():
            stream.start()
            callbacks.on_status_changed("Listening")


def _transcription_retry_prompt(language: str) -> str:
    if language.startswith("bn"):
        return "আমি কথাটি পরিষ্কারভাবে ধরতে পারিনি। অনুগ্রহ করে আবার বলুন।"
    return "I could not transcribe that clearly. Please say it again."


def _preview_text(value: str, limit: int = 240) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


def _next_auto_language_hint(language_code: str | None) -> str | None:
    normalized = normalize_language_choice(language_code)
    if normalized in {"bn", "hi"}:
        return "bn"
    if normalized == "en":
        return "en"
    return None
