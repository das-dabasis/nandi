"""Conversation controls and status bar."""

from __future__ import annotations

import os
import tkinter as tk
from tkinter import ttk

from .source_badge import SourceBadge
from ..config import get_setting

_LOCAL_LLM_COLORS = {
    "checking": "#4a5568",
    "online": "#2f855a",
    "offline": "#c53030",
    "model_missing": "#b7791f",
}
_LANGUAGE_OPTIONS = ("Auto", "English", "Bengali")
_DEFAULT_LANGUAGE = get_setting("GENIE_DEFAULT_LANGUAGE", "English").strip().title()


class ConversationControls(ttk.Frame):
    """Top control bar for the live assistant."""

    def __init__(
        self,
        parent,
        *,
        on_start,
        on_end,
        on_finish_turn=None,
        on_record_toggle,
        on_microphone_toggle,
        on_open_voice_memory_app=None,
        on_open_prompt_library=None,
    ) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.configure(style="Toolbar.TFrame", padding=(16, 12))
        self.columnconfigure(6, weight=1)
        self._microphone_options: dict[str, int | None] = {}

        ttk.Label(self, text="Nandi", style="Brand.TLabel").grid(row=0, column=0, sticky="w", padx=(0, 24))
        status_strip = ttk.Frame(self, style="Toolbar.TFrame")
        status_strip.grid(row=0, column=1, columnspan=8, sticky="e")
        ttk.Label(status_strip, text="Status", style="Muted.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.status_label = ttk.Label(status_strip, text="Idle", style="Surface.TLabel")
        self.status_label.pack(side=tk.LEFT, padx=(0, 14))
        self.source_badge = SourceBadge(status_strip)
        self.source_badge.pack(side=tk.LEFT, padx=(0, 14))
        ttk.Label(status_strip, text="Ollama fallback", style="Muted.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        self.local_llm_label = tk.Label(status_strip, text="Checking", fg="white",
                                        bg=_LOCAL_LLM_COLORS["checking"], padx=7, pady=3)
        self.local_llm_label.pack(side=tk.LEFT)
        self.session_label = ttk.Label(self, text="-", style="Muted.TLabel")

        self.start_button = ttk.Button(self, text="Start Conversation", style="Primary.TButton", command=on_start)
        self.start_button.grid(row=1, column=0, padx=(0, 8), pady=(14, 0))

        self.end_button = ttk.Button(self, text="End Conversation", command=on_end, state="disabled")
        self.end_button.grid(row=1, column=1, sticky="w", padx=(0, 8), pady=(14, 0))

        self.finish_button = ttk.Button(self, text="Send Voice", command=on_finish_turn, state="disabled")
        self.finish_button.grid(row=2, column=1, sticky="w", padx=(0, 8), pady=(8, 0))

        self.record_button = ttk.Button(self, text="Start Recording", command=on_record_toggle)
        self.record_button.grid(row=1, column=2, padx=(0, 14), pady=(14, 0))

        self.microphone_button = ttk.Button(self, text="Microphone On", command=on_microphone_toggle)
        self.microphone_button.grid(row=2, column=0, padx=(0, 8), pady=(8, 0))

        self.voice_memory_button = ttk.Button(
            self,
            text="Voice Memory App",
            command=on_open_voice_memory_app,
        )
        self.voice_memory_button.grid(row=2, column=8, padx=(8, 0), pady=(8, 0))
        if on_open_voice_memory_app is None:
            self.voice_memory_button.configure(state="disabled")

        self.prompt_library_button = ttk.Button(
            self,
            text="Prompt Library",
            command=on_open_prompt_library,
        )
        self.prompt_library_button.grid(row=2, column=7, padx=(8, 0), pady=(8, 0))
        if on_open_prompt_library is None:
            self.prompt_library_button.configure(state="disabled")

        ttk.Label(self, text="Language", style="Surface.TLabel").grid(row=1, column=3, padx=(0, 6), pady=(14, 0))
        self.language_combo = ttk.Combobox(self, values=_LANGUAGE_OPTIONS, state="readonly", width=12)
        self.language_combo.set(_DEFAULT_LANGUAGE if _DEFAULT_LANGUAGE in _LANGUAGE_OPTIONS else "English")
        self.language_combo.grid(row=1, column=4, padx=(0, 14), pady=(14, 0))

        ttk.Label(self, text="Mic", style="Surface.TLabel").grid(row=1, column=5, padx=(0, 6), pady=(14, 0))
        self.microphone_combo = ttk.Combobox(self, state="readonly", width=27)
        self.microphone_combo.grid(row=1, column=6, sticky="ew", pady=(14, 0))

    def set_microphone_options(self, options: list[tuple[str, int | None]], *, selected_label: str | None = None) -> None:
        self._microphone_options = {label: value for label, value in options}
        labels = [label for label, _ in options]
        self.microphone_combo.configure(values=labels)
        if selected_label in self._microphone_options:
            self.microphone_combo.set(selected_label)
        elif labels:
            self.microphone_combo.set(labels[0])
        else:
            self.microphone_combo.set("No microphone inputs")

    def selected_microphone_index(self) -> int | None:
        label = self.microphone_combo.get().strip()
        return self._microphone_options.get(label)

    def set_running(self, is_running: bool) -> None:
        self.set_activity_state("conversation" if is_running else None)

    def set_microphone_enabled(self, enabled: bool) -> None:
        self._microphone_enabled = enabled
        self.microphone_button.configure(text="Microphone On" if enabled else "Microphone Off")
        self.set_activity_state("conversation" if self.end_button.cget("state") == "normal" else
                                "recording" if self.record_button.cget("text") == "Stop Recording" else None)

    def set_activity_state(self, mode: str | None) -> None:
        normalized_mode = mode if mode in {"conversation", "recording"} else None
        is_active = normalized_mode is not None
        combo_state = "disabled" if is_active else "readonly"

        self.start_button.configure(state="disabled" if is_active else "normal")
        self.end_button.configure(state="normal" if normalized_mode == "conversation" else "disabled")
        self.set_finish_enabled(False)
        self.record_button.configure(
            text="Stop Recording" if normalized_mode == "recording" else "Start Recording",
            state="disabled" if normalized_mode == "conversation" else "normal",
        )
        self.language_combo.configure(state=combo_state)
        self.microphone_combo.configure(state=combo_state)
        if getattr(self, "_microphone_enabled", True) is False:
            self.start_button.configure(state="disabled")
            self.record_button.configure(state="disabled")

    def set_finish_enabled(self, enabled: bool) -> None:
        self.finish_button.configure(state="normal" if enabled else "disabled")

    def set_local_llm_status(self, status_text: str, *, state: str) -> None:
        normalized_state = state if state in _LOCAL_LLM_COLORS else "checking"
        self.local_llm_label.configure(
            text=status_text,
            bg=_LOCAL_LLM_COLORS[normalized_state],
        )
