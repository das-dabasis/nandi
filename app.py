"""Standalone application bootstrap for Nandi."""

from __future__ import annotations

from pathlib import Path
import os
import sqlite3
import threading

from .actions import ActionRouter, FileAction, LocalScriptAction, OpenClawAdapter
from .audio import MicrophoneStream, TurnDetector, list_audio_input_devices
from .config import build_application_paths, ensure_runtime_directories, get_setting
from .conversation import ContextManager, ResponseGenerator, ResponseRouter, TurnOrchestrator
from .llm import CodexCLIProvider, OpenAICompatibleCloudProvider, OllamaLocalProvider
from .local_models import LocalModelManager
from .providers import CredentialStore, ProviderManager, RuntimeEnvironment
from .evolution import EvolutionEngine
from .development.coordinator import DevelopmentCoordinator
from .development.workspace import configure_workspace
from .development.project_change import ProjectChangeEngine
from .development.tasks import DevelopmentTasks
from .development.task_conversation import DevelopmentTaskConversation
from .development.git_backup import GitBackupService
from .logging_config import configure_logging
from .memory import MemorySearchEngine, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from .password import PasswordStore
from .services.conversation_service import LiveConversationService
from .services.dictation_service import DictationService
from .services.manual_recording_service import ManualRecordingService
from .services.memory_service import AssistantMemoryService
from .services.backup_service import MemoryBackupService
from .services.prompt_library_service import VoiceMemoryPromptLibraryService
from .services.search_service import AssistantSearchService
from .services.task_queue_service import AssistantTaskQueueService
from .services.text_chat_service import TextChatService
from .stt import build_default_speech_to_text_provider, preload_speech_to_text_model
from .tts import AssistantSpeaker, build_default_tts_provider


def main() -> int:
    """Run the standalone Nandi personal assistant desktop app."""
    paths = ensure_runtime_directories(build_application_paths())
    backup_service = MemoryBackupService(paths.data_dir, voice_database=_voice_memory_database_path())
    from .qt.password_dialog import unlock_nandi

    password_store = PasswordStore(paths.data_dir / "password.txt")
    if not unlock_nandi(password_store):
        return 0
    try:
        backup_service.apply_pending_restore()
    except Exception as exc:
        backup_service.status = f"Restore failed: {exc}"
        print(backup_service.status)
    logger = configure_logging(paths)
    logger.info("Starting Nandi personal assistant.")
    audio_input_devices = list_audio_input_devices()
    if audio_input_devices:
        logger.info(
            "Available microphone inputs: %s",
            "; ".join(device.display_name for device in audio_input_devices),
        )
    else:
        logger.warning("No microphone input devices were detected.")

    repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=paths.database_path))
    development_store = configure_workspace(paths.database_path, _project_root(), Path("D:/KamaSutra"))
    development_tasks = DevelopmentTasks(paths.database_path)
    memory_service = AssistantMemoryService(repository)
    search_service = AssistantSearchService(repository)
    voice_memory_database = _voice_memory_database_path()
    memory_search = MemorySearchEngine(repository, voice_memory_database_path=voice_memory_database)
    prompt_library_service = VoiceMemoryPromptLibraryService(
        voice_memory_database, state_database_path=paths.database_path
    )

    local_provider = OllamaLocalProvider(logger=logger)
    codex_provider = CodexCLIProvider(logger=logger)
    cloud_provider = OpenAICompatibleCloudProvider(logger=logger)
    credentials = CredentialStore(paths.data_dir / "provider_credentials.json")
    provider_manager = ProviderManager(paths.data_dir / "providers.json", credentials, logger=logger)
    local_model_manager = LocalModelManager(paths.data_dir / "local_models.json")
    runtime_environment = RuntimeEnvironment(credentials)
    action_router = ActionRouter(
        actions=(
            OpenClawAdapter(logger=logger),
            FileAction(base_dir=_project_root()),
            LocalScriptAction(base_dir=_project_root(), runtime_environment=runtime_environment,
                              provider_manager=provider_manager),
        )
    )
    response_router = ResponseRouter(
        generator=ResponseGenerator(),
        local_provider=codex_provider,
        cloud_provider=cloud_provider,
        action_router=action_router,
        fallback_provider=local_provider,
        selected_provider=provider_manager,
        local_model_manager=local_model_manager,
    )
    from .decision_review.service import ReviewService
    try:
        review_service = ReviewService(paths.data_dir / "decision_reviews.sqlite3", provider_manager,
                                       local_model_manager, lambda: None, logger=logger,
                                       online_analysis_factory=response_router.default_online_analysis_provider)
    except (OSError, ValueError, sqlite3.Error) as exc:
        logger.warning("Advisory decision review store unavailable: %s", exc)
        review_service = None
    evolution_engine = EvolutionEngine(root=_project_root())
    from .development.screen_context import DevelopmentScreenContext
    development_screen = DevelopmentScreenContext()
    orchestrator = TurnOrchestrator(
        memory_service=memory_service,
        memory_search=memory_search,
        context_manager=ContextManager(memory_service),
        response_router=response_router,
        evolution_engine=evolution_engine,
        development_coordinator=DevelopmentCoordinator(
            development_store, evolution_engine,
            ProjectChangeEngine(paths.data_dir / "development_checkpoints"),
        ),
        development_tasks=DevelopmentTaskConversation(development_tasks),
        development_screen=development_screen,
    )

    speech_to_text = build_default_speech_to_text_provider(paths.cache_dir, logger=logger)
    if speech_to_text.provider_name == "google-fallback":
        logger.warning(
            "Running on google-fallback speech recognition. Install requirements-local-whisper.txt "
            "inside Nandi/.venv for more reliable Bengali and English transcription."
        )
    else:
        threading.Thread(
            target=preload_speech_to_text_model,
            kwargs={"provider": speech_to_text, "logger": logger},
            daemon=True,
        ).start()
    speaker = AssistantSpeaker(build_default_tts_provider(logger=logger), logger=logger)
    if review_service is not None:
        review_service.on_voice=lambda text:speaker.speak(text,language='en')
    microphone_stream = MicrophoneStream(logger=logger)
    live_service = LiveConversationService(
        memory_service=memory_service,
        orchestrator=orchestrator,
        microphone_stream=microphone_stream,
        turn_detector=TurnDetector(logger=logger),
        speech_to_text=speech_to_text,
        speaker=speaker,
        logger=logger,
    )
    manual_recording_service = ManualRecordingService(
        memory_service=memory_service,
        orchestrator=orchestrator,
        microphone_stream=microphone_stream,
        speech_to_text=speech_to_text,
        speaker=speaker,
        logger=logger,
    )
    dictation_service = DictationService(
        microphone_stream=microphone_stream, speech_to_text=speech_to_text, logger=logger,
        debug_directory=paths.data_dir / "voice_debug",
    )
    text_chat_service = TextChatService(
        memory_service=memory_service,
        orchestrator=orchestrator,
    )
    task_queue_service = AssistantTaskQueueService(
        repository=repository,
        text_chat_service=text_chat_service,
        logger=logger,
        can_process=lambda: not live_service.is_active and not manual_recording_service.is_active,
    )
    task_queue_service.start()
    backup_service.logger = logger
    backup_service.voice_database = voice_memory_database
    backup_service.start()
    git_backup_service = GitBackupService(paths.database_path)
    git_backup_service.start()

    try:
        if get_setting("GENIE_GUI", "qt").strip().lower() == "tk":
            import tkinter as tk
            from .gui import NandiMainWindow

            root = tk.Tk()
            window = NandiMainWindow(
                root,
                live_service=live_service,
                manual_recording_service=manual_recording_service,
                text_chat_service=text_chat_service,
                task_queue_service=task_queue_service,
                prompt_library_service=prompt_library_service,
                search_service=search_service,
                local_provider=local_provider,
                audio_input_devices=audio_input_devices,
                microphone_stream=microphone_stream,
                database_path=str(paths.database_path),
                backup_service=backup_service,
                git_backup_service=git_backup_service,
                development_store=development_store,
                password_store=password_store,
                local_model_manager=local_model_manager,
                logger=logger,
            )
            window.run()
            exit_code = 75 if window.restart_requested else 0
        else:
            from .qt.window import run_qt_app

            exit_code = run_qt_app(services={
                "live_service": live_service,
                "recording_service": manual_recording_service,
                "dictation_service": dictation_service,
                "text_service": text_chat_service,
                "task_service": task_queue_service,
                "search_service": search_service,
                "memory_service": memory_service,
                "backup_service": backup_service,
                "git_backup_service": git_backup_service,
                "prompt_service": prompt_library_service,
                "microphone_stream": microphone_stream,
                "speaker": speaker,
                "audio_devices": audio_input_devices,
                "logger": logger,
                "root": _project_root(),
                "development_store": development_store,
                "development_tasks": development_tasks,
                "development_screen": development_screen,
                "password_store": password_store,
                "provider_manager": provider_manager,
                "local_model_manager": local_model_manager,
                "decision_review_service": review_service,
                "runtime_environment": runtime_environment,
                "enable_trading": False,
            })
    finally:
        git_backup_service.stop()
        backup_service.stop()
        if live_service.is_active:
            live_service.end_conversation()
        if manual_recording_service.is_active:
            manual_recording_service.stop_recording()
        task_queue_service.stop()
        local_model_manager.provider.close()
    logger.info("Nandi assistant closed.")
    if exit_code == 75:
        import subprocess
        import sys
        subprocess.Popen([sys.executable, str(_project_root() / "run_app.py")], cwd=_project_root())
        return 0
    return exit_code


def _project_root() -> Path:
    return Path(__file__).resolve().parent


def _voice_memory_database_path() -> Path:
    configured = os.getenv("NANDI_VOICE_MEMORY_DB_PATH", "").strip()
    if configured:
        return Path(configured).expanduser().resolve()
    configured_data_dir = os.getenv("NANDI_VOICE_MEMORY_APP_DATA_DIR", "").strip()
    if configured_data_dir:
        return Path(configured_data_dir).expanduser().resolve() / "voice_memory.db"
    current_archive = _project_root() / "voice_memory_app" / "data" / "voice_memory.db"
    if current_archive.is_file():
        return current_archive
    saved_archive = Path(__file__).resolve().parent / "data" / "voice_memory_archive.db"
    return saved_archive if saved_archive.is_file() else current_archive
