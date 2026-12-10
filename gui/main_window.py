"""Main desktop window for Nandi."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from ..services.backup_service import MemoryBackupService
from ..development.git_backup import GitBackupService
from ..development.store import DevelopmentStore

from ..audio import AudioInputDeviceInfo, MicrophoneStream, describe_audio_input_device
from ..llm import LocalLLMStatus, OllamaLocalProvider
from ..local_models import LocalModelManager
from ..password import PasswordStore
from ..services.conversation_service import ConversationCallbacks, LiveConversationService
from ..services.manual_recording_service import ManualRecordingService
from ..services.prompt_library_service import (
    VoiceMemoryPromptExecutionState,
    VoiceMemoryPromptLibraryService,
    VoiceMemoryPromptRecord,
    build_prompt_execution_index,
)
from ..services.task_queue_service import AssistantTaskQueueService
from ..services.search_service import AssistantSearchService
from ..services.text_chat_service import TextChatResult, TextChatService
from ..stt import display_language_name
from .controls import ConversationControls
from .prompt_library_panel import PromptLibraryPanel
from .session_panel import SessionPanel
from .task_panel import TaskPanel
from .transcript_panel import TranscriptPanel
from .theme import apply_theme, CANVAS, SURFACE, INK


@dataclass(frozen=True, slots=True)
class _UiEvent:
    kind: str
    payload: object


class NandiMainWindow:
    """Standalone Tk UI for Nandi."""

    def __init__(
        self,
        root: tk.Tk,
        *,
        live_service: LiveConversationService,
        manual_recording_service: ManualRecordingService,
        text_chat_service: TextChatService,
        task_queue_service: AssistantTaskQueueService,
        prompt_library_service: VoiceMemoryPromptLibraryService,
        search_service: AssistantSearchService,
        local_provider: OllamaLocalProvider,
        audio_input_devices: tuple[AudioInputDeviceInfo, ...],
        microphone_stream: MicrophoneStream,
        database_path: str,
        logger: logging.Logger,
        password_store: PasswordStore | None = None,
        local_model_manager: LocalModelManager | None = None,
        backup_service: MemoryBackupService | None = None,
        git_backup_service: GitBackupService | None = None,
        development_store: DevelopmentStore | None = None,
    ) -> None:
        self._root = root
        self._backup_service = backup_service
        self._git_backup_service = git_backup_service
        self._development_store = development_store
        self.restart_requested = False
        self._live_service = live_service
        self._manual_recording_service = manual_recording_service
        self._text_chat_service = text_chat_service
        self._task_queue_service = task_queue_service
        self._prompt_library_service = prompt_library_service
        self._search_service = search_service
        self._local_provider = local_provider
        self._audio_input_devices = audio_input_devices
        self._microphone_stream = microphone_stream
        self._microphone_enabled = True
        self._database_path = database_path
        self._logger = logger
        self._password_store = password_store or PasswordStore(Path(database_path).parent / "password.txt")
        self._local_model_manager = local_model_manager
        self._events: queue.Queue[_UiEvent] = queue.Queue()
        self._active_session_id: str | None = None
        self._active_mode: str | None = None
        self._text_chat_session_id: str | None = None
        self._last_local_llm_state: tuple[str, str] | None = None
        self._local_llm_poll_inflight = False
        self._text_request_inflight = False
        self._task_status_by_id: dict[str, str] = {}
        self._task_poll_initialized = False
        self._voice_memory_prompts: tuple[VoiceMemoryPromptRecord, ...] = ()
        self._archived_voice_memory_prompts: tuple[VoiceMemoryPromptRecord, ...] = ()
        self._prompt_execution_index: dict[str, VoiceMemoryPromptExecutionState] = {}
        self._prompt_library_error: str | None = None
        self._prompt_library_window: tk.Toplevel | None = None
        self._prompt_library_panel: PromptLibraryPanel | None = None
        self._prompt_library_window_geometry = "1180x760"
        self._voice_memory_process: subprocess.Popen[str] | None = None

        self._configure_window()
        self._build_layout()
        self._refresh_sessions()
        self._refresh_tasks()
        self._refresh_prompt_library()
        self._schedule_local_llm_status_poll(0)
        self._schedule_task_queue_poll(0)
        self._root.after(150, self._process_events)

    def run(self) -> None:
        self._root.mainloop()

    def _configure_window(self) -> None:
        self._root.title("Nandi Assistant")
        self._root.minsize(1100, 690)
        self._root.state("zoomed")
        self._root.configure(background=CANVAS)
        style = ttk.Style(self._root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        apply_theme(style)
        menu = tk.Menu(self._root)
        settings = tk.Menu(menu, tearoff=False)
        settings.add_command(label="Download Model", command=self._open_model_download)
        settings.add_command(label="Change Password", command=self._change_password)
        settings.add_command(label="Back up memory now", command=self._backup_memory)
        settings.add_command(label="Backup status", command=self._show_backup_status)
        settings.add_command(label="Open backup folder", command=self._open_backup_folder)
        settings.add_command(label="Restore memory backup…", command=self._restore_memory)
        settings.add_command(label="Restart Nandi", command=self._restart_genie)
        settings.add_command(label="GitHub code backup", command=self._open_git_backup)
        menu.add_cascade(label="Settings", menu=settings)
        self._root.configure(menu=menu)

    def _backup_memory(self) -> None:
        if self._backup_service is not None:
            self._backup_service.request_backup()
            messagebox.showinfo("Memory backup", "Backup requested. Check Settings → Backup status for the result.", parent=self._root)

    def _open_git_backup(self) -> None:
        from .git_backup_dialog import GitBackupDialog
        if self._git_backup_service is not None and self._development_store is not None:
            GitBackupDialog(self._root, self._git_backup_service, self._development_store)

    def _restore_memory(self) -> None:
        if self._backup_service is None:
            return
        selected = filedialog.askopenfilename(parent=self._root, title="Choose a Nandi backup", filetypes=[("Nandi backups", "*.zip")])
        if selected:
            try:
                self._backup_service.queue_restore(Path(selected))
                messagebox.showinfo("Memory backup", self._backup_service.status, parent=self._root)
            except Exception as exc:
                messagebox.showerror("Memory backup", str(exc), parent=self._root)

    def _restart_genie(self) -> None:
        self.restart_requested = True
        self._root.destroy()

    def _show_backup_status(self) -> None:
        status = self._backup_service.status if self._backup_service else "Backups unavailable"
        messagebox.showinfo("Memory backup", status, parent=self._root)

    def _open_backup_folder(self) -> None:
        import os
        if self._backup_service is not None and self._backup_service.destination.is_dir():
            os.startfile(self._backup_service.destination)
        else:
            messagebox.showinfo("Memory backup", "Run a backup first to create the backup folder.", parent=self._root)

    def _open_model_download(self) -> None:
        from .model_download_dialog import ModelDownloadDialog

        if self._local_model_manager is None:
            messagebox.showerror("Download Model", "Local models are unavailable.", parent=self._root)
            return
        ModelDownloadDialog(self._root, self._local_model_manager)

    def _change_password(self) -> None:
        password = simpledialog.askstring("Change Password", "New password", show="*", parent=self._root)
        if password is None:
            return
        try:
            self._password_store.save(password)
        except (OSError, ValueError) as exc:
            messagebox.showerror("Change Password", str(exc), parent=self._root)
        else:
            messagebox.showinfo("Change Password", "Password changed", parent=self._root)

    def _build_layout(self) -> None:
        container = ttk.Frame(self._root, padding=12)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(0, minsize=220)
        container.columnconfigure(1, weight=1, minsize=470)
        container.columnconfigure(2, minsize=310)
        container.rowconfigure(1, weight=1)

        self._controls = ConversationControls(
            container,
            on_start=self._start_conversation,
            on_end=self._end_conversation,
            on_finish_turn=self._finish_voice_turn,
            on_record_toggle=self._toggle_recording,
            on_microphone_toggle=self._toggle_microphone,
            on_open_voice_memory_app=self._launch_voice_memory_app,
            on_open_prompt_library=self._open_prompt_library_window,
        )
        self._controls.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 12))
        self._configure_microphone_options()

        inspector = ttk.Notebook(container)
        inspector.grid(row=1, column=2, sticky="nsew")
        tasks_tab = ttk.Frame(inspector, style="Surface.TFrame", padding=10)
        memory_tab = ttk.Frame(inspector, style="Surface.TFrame", padding=12)
        details_tab = ttk.Frame(inspector, style="Surface.TFrame", padding=12)
        activity_tab = ttk.Frame(inspector, style="Surface.TFrame", padding=12)
        inspector.add(tasks_tab, text="Tasks")
        inspector.add(memory_tab, text="Memory")
        inspector.add(details_tab, text="Details")
        inspector.add(activity_tab, text="Activity")
        for tab in (tasks_tab, memory_tab, activity_tab):
            tab.columnconfigure(0, weight=1)
            tab.rowconfigure(0, weight=1)

        self._session_panel = SessionPanel(container, detail_parent=details_tab)
        self._session_panel.grid(row=1, column=0, sticky="nsew", padx=(0, 12))
        self._session_panel.sessions_tree.bind("<<TreeviewSelect>>", self._on_session_selected)

        self._transcript_panel = TranscriptPanel(
            container,
            on_send=self._send_text_message,
            on_new_chat=self._start_new_text_chat,
            on_queue_task=self._queue_task_from_composer,
        )
        self._transcript_panel.grid(row=1, column=1, sticky="nsew", padx=(0, 12))

        self._task_panel = TaskPanel(
            tasks_tab,
            on_refresh=self._refresh_tasks,
            on_cancel_selected=self._cancel_selected_task,
            on_archive_selected=self._archive_selected_task,
            on_toggle_archived=self._toggle_archived_tasks,
        )
        self._task_panel.grid(row=0, column=0, sticky="nsew")
        self._task_panel.tasks_tree.bind("<<TreeviewSelect>>", self._on_task_selected)

        search_frame = ttk.Frame(memory_tab, style="Surface.TFrame")
        search_frame.grid(row=0, column=0, sticky="nsew")
        search_frame.columnconfigure(0, weight=1)
        search_frame.rowconfigure(1, weight=1)

        search_bar = ttk.Frame(search_frame, style="Surface.TFrame")
        search_bar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        search_bar.columnconfigure(0, weight=1)

        self._search_var = tk.StringVar()
        ttk.Label(search_bar, text="Search memory", style="Section.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
        )
        ttk.Entry(search_bar, textvariable=self._search_var).grid(row=1, column=0, sticky="ew", padx=(0, 8))
        ttk.Button(search_bar, text="Search", command=self._run_memory_search).grid(row=1, column=1)

        self._search_results = tk.Text(search_frame, wrap=tk.WORD, height=16, width=1, background=SURFACE,
                                       foreground=INK, relief=tk.FLAT, font=("Segoe UI", 10))
        self._search_results.configure(state=tk.DISABLED)
        self._search_results.grid(row=1, column=0, sticky="nsew")

        status_frame = ttk.Frame(activity_tab, style="Surface.TFrame")
        status_frame.grid(row=0, column=0, sticky="nsew")
        status_frame.columnconfigure(0, weight=1)
        status_frame.rowconfigure(1, weight=1)
        ttk.Label(status_frame, text="Activity", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 10)
        )

        self._status_log = tk.Text(status_frame, wrap=tk.WORD, height=12, width=1, background=SURFACE,
                                   foreground=INK, relief=tk.FLAT, font=("Segoe UI", 10))
        self._status_log.configure(state=tk.DISABLED)
        self._status_log.grid(row=1, column=0, sticky="nsew")

        self._append_status(f"Speech backend: {self._live_service.speech_provider_name}")
        self._append_status(f"TTS backend: {self._live_service.tts_provider_name}")
        self._append_status(f"Microphone inputs detected: {len(self._audio_input_devices)}")
        self._append_status(f"Voice Memory prompt DB: {self._prompt_library_service.database_path}")
        self._append_status(f"Database: {self._database_path}")
        self._controls.set_local_llm_status("Checking", state="checking")

    def _start_conversation(self) -> None:
        if not self._microphone_enabled:
            return
        if self._text_request_inflight:
            messagebox.showinfo("Assistant Busy", "Wait for the current typed message to finish before starting voice conversation.")
            return
        if self._task_queue_service.is_processing:
            messagebox.showinfo(
                "Task Queue Active",
                "Wait for the current queued task to finish before starting a live voice conversation.",
            )
            return
        if self._manual_recording_service.is_active:
            messagebox.showinfo("Recording Active", "Stop the current recording before starting the live conversation mode.")
            return
        selected_input_device = self._controls.selected_microphone_index()
        try:
            session_id = self._live_service.start_conversation(
                language_preference=self._controls.language_combo.get(),
                input_device_index=selected_input_device,
                callbacks=ConversationCallbacks(
                    on_session_started=lambda value: self._events.put(_UiEvent("session_started", value)),
                    on_session_ended=lambda value: self._events.put(_UiEvent("session_ended", value)),
                    on_status_changed=lambda value: self._events.put(_UiEvent("status_changed", value)),
                    on_user_turn=lambda value: self._events.put(_UiEvent("user_turn", value)),
                    on_assistant_turn=lambda value, source: self._events.put(
                        _UiEvent("assistant_turn", {"turn": value, "source": source})
                    ),
                    on_error=lambda value: self._events.put(_UiEvent("error", value)),
                ),
            )
        except Exception as exc:
            self._logger.exception("Failed to start conversation.")
            messagebox.showerror("Conversation Error", str(exc))
            return

        self._active_session_id = session_id
        self._active_mode = "conversation"
        self._controls.session_label.configure(text=session_id)
        self._controls.set_activity_state("conversation")
        self._controls.source_badge.set_source(None)
        self._transcript_panel.set_composer_enabled(False)
        self._transcript_panel.clear()
        self._append_status(f"Conversation started: {session_id}")
        self._append_status(f"Selected microphone: {describe_audio_input_device(selected_input_device)}")

    def _end_conversation(self) -> None:
        self._live_service.end_conversation()
        self._append_status("Ending conversation after the current turn.")

    def _finish_voice_turn(self) -> None:
        if self._live_service.finish_turn():
            self._append_status("Sending captured voice.")

    def _toggle_recording(self) -> None:
        if self._manual_recording_service.is_active:
            self._stop_recording()
            return
        self._start_recording()

    def _start_recording(self) -> None:
        if not self._microphone_enabled:
            return
        if self._text_request_inflight:
            messagebox.showinfo("Assistant Busy", "Wait for the current typed message to finish before starting a recording.")
            return
        if self._task_queue_service.is_processing:
            messagebox.showinfo(
                "Task Queue Active",
                "Wait for the current queued task to finish before starting a recording.",
            )
            return
        if self._live_service.is_active:
            messagebox.showinfo("Voice Conversation Active", "End the live voice conversation before starting a long recording.")
            return

        selected_input_device = self._controls.selected_microphone_index()
        try:
            session_id = self._manual_recording_service.start_recording(
                language_preference=self._controls.language_combo.get(),
                input_device_index=selected_input_device,
                callbacks=ConversationCallbacks(
                    on_session_started=lambda value: self._events.put(_UiEvent("session_started", value)),
                    on_session_ended=lambda value: self._events.put(_UiEvent("session_ended", value)),
                    on_status_changed=lambda value: self._events.put(_UiEvent("status_changed", value)),
                    on_user_turn=lambda value: self._events.put(_UiEvent("user_turn", value)),
                    on_assistant_turn=lambda value, source: self._events.put(
                        _UiEvent("assistant_turn", {"turn": value, "source": source})
                    ),
                    on_error=lambda value: self._events.put(_UiEvent("error", value)),
                ),
            )
        except Exception as exc:
            self._logger.exception("Failed to start manual recording.")
            messagebox.showerror("Recording Error", str(exc))
            return

        self._active_session_id = session_id
        self._active_mode = "recording"
        self._controls.session_label.configure(text=session_id)
        self._controls.set_activity_state("recording")
        self._controls.source_badge.set_source(None)
        self._transcript_panel.set_composer_enabled(False)
        self._transcript_panel.clear()
        self._append_status(f"Recording started: {session_id}")
        self._append_status(f"Selected microphone: {describe_audio_input_device(selected_input_device)}")

    def _stop_recording(self) -> None:
        self._manual_recording_service.stop_recording()
        self._append_status("Recording stopped. Processing captured speech.")

    def _toggle_microphone(self) -> None:
        self._microphone_enabled = not self._microphone_enabled
        self._microphone_stream.set_enabled(self._microphone_enabled)
        if not self._microphone_enabled:
            if self._live_service.is_active:
                self._live_service.end_conversation()
            if self._manual_recording_service.is_active:
                self._manual_recording_service.cancel_recording()
        self._controls.set_activity_state(self._active_mode)
        self._controls.set_microphone_enabled(self._microphone_enabled)
        self._controls.status_label.configure(text="Idle" if self._microphone_enabled else "Microphone off")
        self._append_status("Microphone on" if self._microphone_enabled else "Microphone off")

    def _process_events(self) -> None:
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                break

            if event.kind == "session_started":
                self._handle_session_started(str(event.payload))
            elif event.kind == "session_ended":
                self._handle_session_ended(str(event.payload))
            elif event.kind == "status_changed":
                self._handle_status_changed(str(event.payload))
            elif event.kind == "user_turn":
                if self._microphone_enabled:
                    self._handle_user_turn(event.payload)
            elif event.kind == "assistant_turn":
                if self._microphone_enabled:
                    self._handle_assistant_turn(event.payload)
            elif event.kind == "error":
                self._handle_error(str(event.payload))
            elif event.kind == "local_llm_status":
                self._handle_local_llm_status(event.payload)
            elif event.kind == "typed_chat_completed":
                self._handle_typed_chat_completed(event.payload)
            elif event.kind == "typed_chat_failed":
                self._handle_typed_chat_failed(str(event.payload))

        self._root.after(150, self._process_events)

    def _handle_session_started(self, session_id: str) -> None:
        self._controls.session_label.configure(text=session_id)

    def _handle_session_ended(self, session_id: str) -> None:
        ended_mode = self._active_mode
        self._controls.set_activity_state(None)
        self._controls.status_label.configure(text="Idle" if self._microphone_enabled else "Microphone off")
        if not self._text_request_inflight:
            self._transcript_panel.set_composer_enabled(True)
        if ended_mode == "recording":
            self._append_status(f"Recording session ended: {session_id}")
        else:
            self._append_status(f"Conversation ended: {session_id}")
        self._refresh_sessions(select_id=session_id)
        self._active_session_id = None
        self._active_mode = None

    def _handle_status_changed(self, status: str) -> None:
        if not self._microphone_enabled:
            return
        self._controls.status_label.configure(text=status)
        self._controls.set_finish_enabled(self._active_mode == "conversation" and status == "Listening")
        self._append_status(f"Status: {status}")

    def _handle_user_turn(self, turn) -> None:  # noqa: ANN001
        self._transcript_panel.append_turn("user", turn.text)
        self._append_status(f"User ({display_language_name(turn.language)}): {_preview(turn.text)}")

    def _handle_assistant_turn(self, payload) -> None:  # noqa: ANN001
        turn = payload["turn"]
        source = payload["source"]
        self._transcript_panel.append_turn("assistant", turn.text, source=source)
        self._transcript_panel.set_reply_text(turn.text, source=source)
        self._controls.source_badge.set_source(source)
        self._append_status(f"Assistant [{source}]: {_preview(turn.text)}")
        self._refresh_sessions(select_id=self._active_session_id)

    def _handle_error(self, message: str) -> None:
        self._controls.set_activity_state(None)
        if not self._text_request_inflight:
            self._transcript_panel.set_composer_enabled(True)
        self._append_status(f"Error: {message}")
        messagebox.showerror("Assistant Error", message)

    def _refresh_sessions(self, *, select_id: str | None = None) -> None:
        sessions = self._search_service.recent_sessions(limit=30)
        tree = self._session_panel.sessions_tree
        tree.delete(*tree.get_children())
        for session in sessions:
            tree.insert(
                "",
                tk.END,
                iid=session.id,
                values=(session.title,),
            )
        if select_id and tree.exists(select_id):
            tree.selection_set(select_id)
            tree.focus(select_id)
            tree.see(select_id)
        elif tree.get_children():
            first_id = tree.get_children()[0]
            tree.selection_set(first_id)
            tree.focus(first_id)
        self._on_session_selected()

    def _on_session_selected(self, _event=None) -> None:  # noqa: ANN001
        tree = self._session_panel.sessions_tree
        selection = tree.selection()
        if not selection:
            return
        session_id = selection[0]
        session = self._search_service.get_session(session_id)
        turns = self._search_service.get_session_turns(session_id)
        response_events = self._search_service.recent_response_events(session_id=session_id, limit=20)
        tool_events = self._search_service.recent_tool_events(session_id=session_id, limit=20)
        detail = [
            f"Session: {session.id if session else session_id}",
            f"Title: {session.title if session else '-'}",
            f"Mode: {session.metadata.get('conversation_mode', 'voice') if session else '-'}",
            f"Preferred language: {session.metadata.get('language_preference', '-') if session else '-'}",
            f"Started: {session.started_at.isoformat() if session else '-'}",
            f"Ended: {session.ended_at.isoformat() if session and session.ended_at else '-'}",
            "",
            "Turns:",
        ]
        for turn in turns:
            detail.append(f"- #{turn.turn_index} {turn.speaker} [{turn.language}] {turn.text}")
        detail.append("")
        detail.append("Response Events:")
        for event in response_events:
            detail.append(
                f"- {event.response_source} memory_hits={event.memory_hit_count} local={event.local_model_used or '-'} cloud={event.cloud_model_used or '-'} tool={event.tool_used or '-'}"
            )
        detail.append("")
        detail.append("Tool Events:")
        for event in tool_events:
            detail.append(f"- {event.tool_name} status={event.status}")
        self._session_panel.set_detail_text("\n".join(detail))
        self._transcript_panel.set_turns(turns)
        latest_assistant_turn = next((turn for turn in reversed(turns) if turn.speaker == "assistant"), None)
        if latest_assistant_turn is not None:
            source = str(latest_assistant_turn.metadata.get("response_source", latest_assistant_turn.source_type))
            self._transcript_panel.set_reply_text(latest_assistant_turn.text, source=source)
        else:
            self._transcript_panel.set_reply_text("")

    def _refresh_tasks(self, *, select_id: str | None = None) -> None:
        tasks = tuple(self._search_service.recent_tasks(limit=200))
        self._prompt_execution_index = build_prompt_execution_index(
            self._search_service.recent_tasks(limit=200, archived=None)
        )
        selected_task = self._task_panel.get_selected_task()
        selected_task_id = select_id or (selected_task.id if selected_task is not None else None)
        shown = self._search_service.recent_tasks(limit=40, archived=True) if self._task_panel.show_archived else tasks[:40]
        self._task_panel.load_tasks(shown)
        if selected_task_id and self._task_panel.tasks_tree.exists(selected_task_id):
            self._task_panel.select_task(selected_task_id)
        elif self._task_panel.tasks_tree.get_children():
            first_id = self._task_panel.tasks_tree.get_children()[0]
            self._task_panel.tasks_tree.selection_set(first_id)
            self._task_panel.tasks_tree.focus(first_id)
        self._on_task_selected()
        self._refresh_prompt_library_view()

    def _refresh_prompt_library(self) -> None:
        selected_prompt_ids = (
            self._prompt_library_panel.selected_prompt_ids() if self._prompt_library_panel is not None else ()
        )
        try:
            self._voice_memory_prompts = tuple(self._prompt_library_service.recent_prompts(limit=120))
            self._archived_voice_memory_prompts = tuple(
                self._prompt_library_service.recent_prompts(limit=120, archived=True)
            )
            self._prompt_library_error = None
        except Exception as exc:
            self._logger.exception("Voice Memory prompt library refresh failed.")
            self._voice_memory_prompts = ()
            self._archived_voice_memory_prompts = ()
            self._prompt_library_error = str(exc)
            self._append_status(f"Prompt library refresh failed: {exc}")
        self._refresh_prompt_library_view(select_ids=selected_prompt_ids)

    def _refresh_prompt_library_view(self, *, select_ids: tuple[str, ...] | None = None) -> None:
        if self._prompt_library_panel is None:
            return

        selected_prompt_ids = select_ids or self._prompt_library_panel.selected_prompt_ids()
        self._prompt_library_panel.load_prompts(
            self._archived_voice_memory_prompts if self._prompt_library_panel.show_archived
            else self._voice_memory_prompts,
            execution_index=self._prompt_execution_index,
        )
        if selected_prompt_ids:
            self._prompt_library_panel.select_prompts(selected_prompt_ids)
        elif self._prompt_library_panel.prompts_tree.get_children():
            first_id = self._prompt_library_panel.prompts_tree.get_children()[0]
            self._prompt_library_panel.prompts_tree.selection_set(first_id)
            self._prompt_library_panel.prompts_tree.focus(first_id)
        self._on_prompt_selected()

    def _on_task_selected(self, _event=None) -> None:  # noqa: ANN001
        task = self._task_panel.get_selected_task()
        self._task_panel.update_archive_action(task)
        if task is None:
            self._task_panel.set_detail_text("")
            return
        self._task_panel.set_detail_text(_render_task_detail(task))

    def _on_prompt_selected(self, _event=None) -> None:  # noqa: ANN001
        if self._prompt_library_panel is None:
            return
        self._prompt_library_panel.update_archive_action()
        selected_prompts = self._prompt_library_panel.get_selected_prompts_in_display_order()
        if not selected_prompts:
            if self._prompt_library_error:
                self._prompt_library_panel.set_detail_text(self._prompt_library_error)
            elif not (self._archived_voice_memory_prompts if self._prompt_library_panel.show_archived
                      else self._voice_memory_prompts):
                self._prompt_library_panel.set_detail_text(
                    "No archived prompts." if self._prompt_library_panel.show_archived else
                    f"No prompt entries were found in {self._prompt_library_service.database_path}."
                )
            else:
                self._prompt_library_panel.set_detail_text("")
            return
        if len(selected_prompts) == 1:
            prompt = selected_prompts[0]
            execution = self._prompt_execution_index.get(prompt.id)
            self._prompt_library_panel.set_detail_text(_render_prompt_detail(prompt, execution))
            return
        self._prompt_library_panel.set_detail_text(
            _render_prompt_batch_detail(selected_prompts, self._prompt_execution_index)
        )

    def _queue_task_from_composer(self) -> None:
        instructions_text = self._transcript_panel.composer_text()
        if not instructions_text:
            self._append_status("Queued task ignored because the task form is empty.")
            return

        title = self._transcript_panel.task_title()
        language_preference = self._controls.language_combo.get()
        try:
            submission = self._task_queue_service.submit_task(
                title=title,
                instructions_text=instructions_text,
                language_preference=language_preference,
                task_type="structured_prompt",
            )
        except Exception as exc:
            self._logger.exception("Task submission failed.")
            messagebox.showerror("Task Queue Error", str(exc))
            return

        self._transcript_panel.clear_composer()
        self._transcript_panel.clear_task_title()
        self._transcript_panel.focus_composer()
        self._append_status(f"Task queued: {submission.task.title} ({submission.task.id})")
        self._refresh_tasks(select_id=submission.task.id)

    def _execute_selected_prompts(self) -> None:
        if self._prompt_library_panel.show_archived:
            return
        selected_prompts = self._prompt_library_panel.get_selected_prompts_in_display_order()
        if not selected_prompts:
            messagebox.showinfo("Prompt Library", "Select one or more prompts first.")
            return

        skipped_titles: list[str] = []
        queued_prompt_ids: list[str] = []
        last_task_id: str | None = None
        for prompt in selected_prompts:
            execution = self._prompt_execution_index.get(prompt.id)
            if execution is not None and execution.status in {"pending", "running"}:
                skipped_titles.append(prompt.title)
                continue

            try:
                submission = self._task_queue_service.submit_task(
                    title=prompt.title,
                    instructions_text=prompt.text,
                    language_preference=prompt.language,
                    task_type="voice_memory_prompt",
                    metadata={
                        "task_origin": "voice_memory_prompt_library",
                        "voice_memory_prompt_id": prompt.id,
                        "voice_memory_prompt_session_id": prompt.session_id,
                        "voice_memory_prompt_source_type": prompt.source_type,
                        "voice_memory_prompt_database": str(self._prompt_library_service.database_path),
                    },
                )
            except Exception as exc:
                self._logger.exception("Prompt submission from library failed.")
                messagebox.showerror("Prompt Library", str(exc))
                break

            queued_prompt_ids.append(prompt.id)
            last_task_id = submission.task.id
            self._append_status(f"Prompt queued: {prompt.title} ({submission.task.id})")

        if skipped_titles:
            self._append_status(
                "Prompt queue skipped because execution is already active: " + "; ".join(skipped_titles)
            )
        if last_task_id is not None:
            self._refresh_tasks(select_id=last_task_id)
            self._refresh_prompt_library_view(select_ids=tuple(queued_prompt_ids))

    def _toggle_archived_prompts(self) -> None:
        self._prompt_library_panel.show_archived = not self._prompt_library_panel.show_archived
        self._refresh_prompt_library_view(select_ids=())

    def _archive_selected_prompts(self) -> None:
        panel = self._prompt_library_panel
        prompt_ids = panel.selected_prompt_ids()
        if not prompt_ids:
            return
        try:
            for prompt_id in prompt_ids:
                if panel.show_archived:
                    self._prompt_library_service.restore_prompt(prompt_id)
                else:
                    self._prompt_library_service.archive_prompt(prompt_id)
            self._refresh_prompt_library()
        except Exception as exc:
            self._logger.exception("Prompt archive update failed.")
            messagebox.showerror("Prompt Library", str(exc))

    def _edit_selected_prompt(self) -> None:
        selected = self._prompt_library_panel.get_selected_prompts_in_display_order()
        if self._prompt_library_panel.show_archived or len(selected) != 1:
            return
        prompt = selected[0]
        dialog = tk.Toplevel(self._prompt_library_window)
        dialog.title("Edit saved prompt")
        dialog.geometry("620x420")
        dialog.transient(self._prompt_library_window)
        dialog.grab_set()
        editor = tk.Text(dialog, wrap=tk.WORD)
        editor.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)
        editor.insert("1.0", prompt.text)
        buttons = ttk.Frame(dialog)
        buttons.pack(fill=tk.X, padx=12, pady=(0, 12))

        def save() -> None:
            try:
                if not self._prompt_library_service.edit_prompt(prompt.id, editor.get("1.0", "end-1c")):
                    raise ValueError("Prompt could not be found or is archived.")
            except Exception as exc:
                messagebox.showerror("Prompt Library", str(exc), parent=dialog)
                return
            dialog.destroy()
            self._refresh_prompt_library()

        ttk.Button(buttons, text="Cancel", command=dialog.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text="Save", command=save).pack(side=tk.RIGHT, padx=(0, 8))
        editor.focus_set()

    def _open_prompt_library_window(self) -> None:
        if self._prompt_library_window is not None and self._prompt_library_window.winfo_exists():
            self._prompt_library_window.deiconify()
            self._prompt_library_window.lift()
            self._prompt_library_window.focus_force()
            self._refresh_prompt_library_view()
            return

        window = tk.Toplevel(self._root)
        window.title("Prompt Library")
        window.geometry(self._prompt_library_window_geometry)
        window.minsize(900, 620)
        window.protocol("WM_DELETE_WINDOW", self._close_prompt_library_window)

        container = ttk.Frame(window, padding=12)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(0, weight=1)
        container.rowconfigure(0, weight=1)

        panel = PromptLibraryPanel(
            container,
            on_refresh=self._refresh_prompt_library,
            on_execute_selected=self._execute_selected_prompts,
            on_archive_selected=self._archive_selected_prompts,
            on_edit_selected=self._edit_selected_prompt,
            on_toggle_archived=self._toggle_archived_prompts,
        )
        panel.grid(row=0, column=0, sticky="nsew")
        panel.prompts_tree.bind("<<TreeviewSelect>>", self._on_prompt_selected)

        self._prompt_library_window = window
        self._prompt_library_panel = panel
        self._refresh_prompt_library_view()

    def _close_prompt_library_window(self) -> None:
        if self._prompt_library_window is None:
            return
        if self._prompt_library_window.winfo_exists():
            self._prompt_library_window_geometry = self._prompt_library_window.geometry()
            self._prompt_library_window.destroy()
        self._prompt_library_window = None
        self._prompt_library_panel = None

    def _launch_voice_memory_app(self) -> None:
        launcher_script = _voice_memory_launcher_script()
        active_process = self._voice_memory_process
        if active_process is not None and active_process.poll() is None:
            self._append_status("Voice Memory app is already running.")
            return

        try:
            self._voice_memory_process = subprocess.Popen(
                [sys.executable, str(launcher_script)],
                cwd=str(launcher_script.parent),
            )
        except Exception as exc:
            self._logger.exception("Failed to launch Voice Memory app.")
            messagebox.showerror("Voice Memory App", str(exc))
            return

        self._append_status(f"Launched Voice Memory app via {launcher_script.name}.")

    def _cancel_selected_task(self) -> None:
        task = self._task_panel.get_selected_task()
        if task is None:
            messagebox.showinfo("Task Queue", "Select a queued task first.")
            return
        try:
            cancelled = self._task_queue_service.cancel_task(task.id)
        except Exception as exc:
            messagebox.showinfo("Task Queue", str(exc))
            return
        self._append_status(f"Task cancelled: {cancelled.title} ({cancelled.id})")
        self._refresh_tasks(select_id=cancelled.id)

    def _toggle_archived_tasks(self) -> None:
        self._task_panel.show_archived = not self._task_panel.show_archived
        self._refresh_tasks()

    def _archive_selected_task(self) -> None:
        task = self._task_panel.get_selected_task()
        if task is None:
            return
        try:
            if self._task_panel.show_archived:
                self._task_queue_service.restore_task(task.id)
            else:
                self._task_queue_service.archive_task(task.id)
        except Exception as exc:
            messagebox.showinfo("Task Queue", str(exc))
            return
        self._refresh_tasks()

    def _start_new_text_chat(self) -> None:
        if self._live_service.is_active:
            messagebox.showinfo(
                "Voice Conversation Active",
                "End the live voice conversation before starting a typed chat.",
            )
            return
        if self._manual_recording_service.is_active:
            messagebox.showinfo(
                "Recording Active",
                "Stop the current recording before starting a typed chat.",
            )
            return
        if self._text_request_inflight:
            return

        previous_session_id = self._text_chat_session_id
        if previous_session_id is not None:
            self._text_chat_service.end_session(previous_session_id)
            self._refresh_sessions(select_id=previous_session_id)

        self._text_chat_session_id = None
        self._controls.session_label.configure(text="-")
        self._controls.source_badge.set_source(None)
        self._controls.status_label.configure(text="Idle")
        self._transcript_panel.clear()
        self._transcript_panel.clear_composer()
        self._transcript_panel.clear_task_title()
        self._transcript_panel.focus_composer()
        self._append_status("Typed chat reset. A new session will be created on the next sent message.")

    def _send_text_message(self) -> None:
        if self._live_service.is_active:
            messagebox.showinfo(
                "Voice Conversation Active",
                "End the live voice conversation before sending typed chat messages.",
            )
            return
        if self._manual_recording_service.is_active:
            messagebox.showinfo(
                "Recording Active",
                "Stop the current recording before sending typed chat messages.",
            )
            return
        if self._task_queue_service.is_processing:
            messagebox.showinfo(
                "Task Queue Active",
                "The queued task worker is running. Queue this request as a task or wait for the current task to finish.",
            )
            return
        if self._text_request_inflight:
            return

        message = self._transcript_panel.composer_text()
        if not message:
            self._append_status("Typed chat ignored because the chat box is empty.")
            return

        language_preference = self._controls.language_combo.get()
        self._text_request_inflight = True
        self._controls.status_label.configure(text="Sending")
        self._transcript_panel.set_composer_enabled(False)
        self._append_status(f"Typed message queued: {_preview(message)}")

        def worker() -> None:
            try:
                result = self._text_chat_service.send_message(
                    text=message,
                    language_preference=language_preference,
                    session_id=self._text_chat_session_id,
                )
            except Exception as exc:
                self._logger.exception("Typed chat failed.")
                self._events.put(_UiEvent("typed_chat_failed", str(exc)))
                return
            self._events.put(_UiEvent("typed_chat_completed", result))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_typed_chat_completed(self, result: TextChatResult) -> None:
        self._text_request_inflight = False
        if not self._live_service.is_active:
            self._transcript_panel.set_composer_enabled(True)
        self._transcript_panel.clear_composer()
        self._transcript_panel.clear_task_title()
        self._transcript_panel.focus_composer()
        self._text_chat_session_id = result.session_id
        self._controls.session_label.configure(text=result.session_id)
        self._controls.status_label.configure(text="Idle")
        self._controls.source_badge.set_source(result.response_source)
        if result.created_new_session:
            self._append_status(f"Typed chat session started: {result.session_id}")
        self._append_status(
            f"User (text/{display_language_name(result.user_turn.language)}): {_preview(result.user_turn.text)}"
        )
        self._append_status(f"Assistant [{result.response_source}]: {_preview(result.answer_text)}")
        self._refresh_sessions(select_id=result.session_id)

    def _handle_typed_chat_failed(self, message: str) -> None:
        self._text_request_inflight = False
        if not self._live_service.is_active:
            self._transcript_panel.set_composer_enabled(True)
            self._transcript_panel.focus_composer()
        self._controls.status_label.configure(text="Idle")
        self._append_status(f"Typed chat error: {message}")
        messagebox.showerror("Chat Error", message)

    def _run_memory_search(self) -> None:
        query = self._search_var.get().strip()
        if not query:
            self._set_search_results("Enter a search query.")
            return
        knowledge = self._search_service.search_knowledge(query, limit=10)
        turns = self._search_service.search_turns(query, limit=10)
        lines = ["Knowledge Memory:"]
        if knowledge:
            for item in knowledge:
                lines.append(f"- {item.title} [{item.domain}] {item.summary}")
        else:
            lines.append("- No knowledge memory matches.")
        lines.append("")
        lines.append("Conversation Turns:")
        if turns:
            for turn in turns:
                lines.append(f"- {turn.session_id} #{turn.turn_index} {turn.speaker}: {turn.text}")
        else:
            lines.append("- No conversation turns match.")
        self._set_search_results("\n".join(lines))
        self._append_status(f"Memory search completed for query={query!r}.")

    def _set_search_results(self, value: str) -> None:
        self._search_results.configure(state=tk.NORMAL)
        self._search_results.delete("1.0", tk.END)
        self._search_results.insert(tk.END, value)
        self._search_results.configure(state=tk.DISABLED)

    def _append_status(self, message: str) -> None:
        log_line = _format_gui_log_line("INFO", self._logger.name, message)
        self._status_log.configure(state=tk.NORMAL)
        self._status_log.insert(tk.END, log_line + "\n")
        self._status_log.see(tk.END)
        self._status_log.configure(state=tk.DISABLED)
        self._logger.info(message)

    def _configure_microphone_options(self) -> None:
        if not self._audio_input_devices:
            self._controls.set_microphone_options([], selected_label=None)
            return
        options = [(device.display_name, device.index) for device in self._audio_input_devices]
        selected_label = next((device.display_name for device in self._audio_input_devices if device.is_default), None)
        self._controls.set_microphone_options(options, selected_label=selected_label)

    def _schedule_task_queue_poll(self, delay_ms: int = 1_500) -> None:
        self._root.after(delay_ms, self._poll_task_queue)

    def _poll_task_queue(self) -> None:
        tasks = tuple(self._search_service.recent_tasks(limit=200))
        previous_status_by_id = self._task_status_by_id
        self._task_status_by_id = {task.id: task.status for task in tasks}
        self._prompt_execution_index = build_prompt_execution_index(
            self._search_service.recent_tasks(limit=200, archived=None)
        )

        selected_task = self._task_panel.get_selected_task()
        selected_task_id = selected_task.id if selected_task is not None else None
        shown = self._search_service.recent_tasks(limit=40, archived=True) if self._task_panel.show_archived else tasks[:40]
        self._task_panel.load_tasks(shown)
        if selected_task_id is not None and self._task_panel.tasks_tree.exists(selected_task_id):
            self._task_panel.select_task(selected_task_id)
        elif self._task_panel.tasks_tree.get_children():
            first_id = self._task_panel.tasks_tree.get_children()[0]
            self._task_panel.tasks_tree.selection_set(first_id)
            self._task_panel.tasks_tree.focus(first_id)
        self._on_task_selected()
        self._refresh_prompt_library_view()

        if self._task_poll_initialized:
            for task in tasks:
                previous_status = previous_status_by_id.get(task.id)
                if previous_status == task.status:
                    continue
                self._log_task_status_change(task)
        else:
            self._task_poll_initialized = True

        self._schedule_task_queue_poll()

    def _log_task_status_change(self, task) -> None:  # noqa: ANN001
        if task.status == "running":
            self._append_status(f"Task running: {task.title} ({task.id})")
            return
        if task.status == "completed":
            self._append_status(f"Task completed: {task.title} ({task.id})")
            if task.session_id:
                self._refresh_sessions(select_id=task.session_id)
            return
        if task.status == "failed":
            message = task.error_message or "Unknown task error."
            self._append_status(f"Task failed: {task.title} ({task.id}) - {message}")
            return
        if task.status == "cancelled":
            self._append_status(f"Task cancelled: {task.title} ({task.id})")
            return

    def _schedule_local_llm_status_poll(self, delay_ms: int = 15_000) -> None:
        self._root.after(delay_ms, self._poll_local_llm_status)

    def _poll_local_llm_status(self) -> None:
        if self._local_llm_poll_inflight:
            self._schedule_local_llm_status_poll()
            return
        self._local_llm_poll_inflight = True

        def worker() -> None:
            status = self._local_provider.check_status()
            self._events.put(_UiEvent("local_llm_status", status))

        threading.Thread(target=worker, daemon=True).start()

    def _handle_local_llm_status(self, status: LocalLLMStatus) -> None:
        self._local_llm_poll_inflight = False
        label = {
            "online": "Online",
            "offline": "Offline",
            "model_missing": "Model Missing",
        }.get(status.state, "Checking")
        self._controls.set_local_llm_status(label, state=status.state)

        state_key = (status.state, status.model_name)
        if state_key != self._last_local_llm_state:
            self._append_status(f"Local LLM status: {status.message}")
            self._last_local_llm_state = state_key
        self._schedule_local_llm_status_poll()


def _preview(value: str, limit: int = 160) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


def _format_gui_log_line(level: str, logger_name: str, message: str) -> str:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return f"{timestamp} | {level} | {logger_name} | {message.rstrip()}"


def _render_task_detail(task) -> str:  # noqa: ANN001
    lines = [
        f"Task: {task.id}",
        f"Title: {task.title}",
        f"Type: {task.task_type}",
        f"Language: {task.preferred_language}",
        f"Status: {task.status}",
        f"Queued: {task.created_at.isoformat()}",
        f"Updated: {task.updated_at.isoformat()}",
        f"Started: {task.started_at.isoformat() if task.started_at else '-'}",
        f"Completed: {task.completed_at.isoformat() if task.completed_at else '-'}",
        f"Cancelled: {task.cancelled_at.isoformat() if task.cancelled_at else '-'}",
        f"Heartbeat: {task.last_heartbeat_at.isoformat() if task.last_heartbeat_at else '-'}",
        f"Session: {task.session_id or '-'}",
        f"User turn: {task.user_turn_id or '-'}",
        f"Assistant turn: {task.assistant_turn_id or '-'}",
        f"Result summary: {task.result_summary or '-'}",
        f"Error: {task.error_message or '-'}",
        "",
        "Instructions:",
        task.instructions_text,
    ]
    return "\n".join(lines)


def _render_prompt_detail(
    prompt: VoiceMemoryPromptRecord,
    execution: VoiceMemoryPromptExecutionState | None,
) -> str:
    lines = [
        f"Prompt: {prompt.id}",
        f"Session: {prompt.session_id}",
        f"Language: {prompt.language}",
        f"Source type: {prompt.source_type}",
        f"Timestamp: {prompt.timestamp.isoformat()}",
        f"Created: {prompt.created_at.isoformat()}",
        f"Tags: {', '.join(prompt.tags) if prompt.tags else '-'}",
        "",
        "Latest Execution:",
    ]
    if execution is None:
        lines.append("- Not queued yet from Nandi.")
    else:
        lines.extend(
            [
                f"- Task: {execution.task_id}",
                f"- Task type: {execution.task_type}",
                f"- Status: {execution.status}",
                f"- Updated: {execution.updated_at.isoformat()}",
                f"- Session: {execution.session_id or '-'}",
                f"- Result summary: {execution.result_summary or '-'}",
                f"- Error: {execution.error_message or '-'}",
            ]
        )
    lines.extend(["", "Prompt Text:", prompt.text])
    return "\n".join(lines)


def _render_prompt_batch_detail(
    prompts: tuple[VoiceMemoryPromptRecord, ...],
    execution_index: dict[str, VoiceMemoryPromptExecutionState],
) -> str:
    lines = [f"Selected prompts: {len(prompts)}", "", "Queue order:"]
    for index, prompt in enumerate(prompts, start=1):
        execution = execution_index.get(prompt.id)
        status = execution.status if execution is not None else "ready"
        lines.append(f"{index}. {prompt.title} [{status}]")
    return "\n".join(lines)


def _voice_memory_launcher_script() -> Path:
    return Path(__file__).resolve().parents[2] / "run_voice_memory_app.py"
