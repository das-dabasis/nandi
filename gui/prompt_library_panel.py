"""Prompt library inspection and batch-queue widgets."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import tkinter as tk
from tkinter import scrolledtext, ttk

from ..services.prompt_library_service import VoiceMemoryPromptExecutionState, VoiceMemoryPromptRecord


class PromptLibraryPanel(ttk.Frame):
    """Saved Voice Memory prompts and Nandi execution state."""

    def __init__(
        self,
        parent,
        *,
        on_refresh: Callable[[], None] | None = None,
        on_execute_selected: Callable[[], None] | None = None,
        on_archive_selected: Callable[[], None] | None = None,
        on_edit_selected: Callable[[], None] | None = None,
        on_toggle_archived: Callable[[], None] | None = None,
    ) -> None:  # noqa: ANN001
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(3, weight=1)
        self._prompts_by_id: dict[str, VoiceMemoryPromptRecord] = {}
        self._can_queue = on_execute_selected is not None
        self.show_archived = False

        toolbar = ttk.Frame(self)
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        toolbar.columnconfigure(0, weight=1)
        ttk.Label(toolbar, text="Voice Memory Prompt Library").grid(row=0, column=0, sticky="w")
        ttk.Button(
            toolbar,
            text="Refresh",
            command=on_refresh,
            state="normal" if on_refresh is not None else "disabled",
        ).grid(row=0, column=1, padx=(8, 8))
        self.queue_button = ttk.Button(
            toolbar,
            text="Queue Selected",
            command=on_execute_selected,
            state="normal" if on_execute_selected is not None else "disabled",
        )
        self.queue_button.grid(row=0, column=2)
        self.archive_button = ttk.Button(toolbar, text="Archive", command=on_archive_selected, state="disabled")
        self.archive_button.grid(row=0, column=3, padx=(8, 0))
        self.edit_button = ttk.Button(toolbar, text="Edit", command=on_edit_selected, state="disabled")
        self.edit_button.grid(row=0, column=4, padx=(8, 0))
        self.toggle_button = ttk.Button(toolbar, text="Archived prompts", command=on_toggle_archived)
        self.toggle_button.grid(row=0, column=5, padx=(8, 0))

        self.prompts_tree = ttk.Treeview(
            self,
            columns=("timestamp", "language", "status", "title"),
            show="headings",
            height=14,
            selectmode="extended",
        )
        self.prompts_tree.heading("timestamp", text="Timestamp")
        self.prompts_tree.heading("language", text="Language")
        self.prompts_tree.heading("status", text="Latest Status")
        self.prompts_tree.heading("title", text="Prompt")
        self.prompts_tree.column("timestamp", width=170, anchor=tk.W)
        self.prompts_tree.column("language", width=90, anchor=tk.W)
        self.prompts_tree.column("status", width=110, anchor=tk.W)
        self.prompts_tree.column("title", width=680, anchor=tk.W)
        self.prompts_tree.grid(row=1, column=0, sticky="nsew")

        ttk.Label(self, text="Selected Prompt Detail").grid(row=2, column=0, sticky="w", pady=(12, 6))
        self.detail_text = scrolledtext.ScrolledText(self, wrap=tk.WORD, state=tk.DISABLED, height=14)
        self.detail_text.grid(row=3, column=0, sticky="nsew")

    def load_prompts(
        self,
        prompts: Sequence[VoiceMemoryPromptRecord],
        *,
        execution_index: Mapping[str, VoiceMemoryPromptExecutionState],
    ) -> None:
        self._prompts_by_id = {prompt.id: prompt for prompt in prompts}
        self.prompts_tree.delete(*self.prompts_tree.get_children())
        for prompt in prompts:
            execution = execution_index.get(prompt.id)
            status = execution.status if execution is not None else "ready"
            self.prompts_tree.insert(
                "",
                tk.END,
                iid=prompt.id,
                values=(
                    prompt.timestamp.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
                    prompt.language,
                    status,
                    prompt.title,
                ),
            )

    def selected_prompt_ids(self) -> tuple[str, ...]:
        return tuple(str(item_id) for item_id in self.prompts_tree.selection())

    def update_archive_action(self) -> None:
        self.archive_button.configure(text="Restore" if self.show_archived else "Archive")
        self.archive_button.configure(state="normal" if self.selected_prompt_ids() else "disabled")
        self.edit_button.configure(state="normal" if len(self.selected_prompt_ids()) == 1 and not self.show_archived else "disabled")
        self.toggle_button.configure(text="Saved prompts" if self.show_archived else "Archived prompts")
        self.queue_button.configure(state="normal" if self._can_queue and not self.show_archived else "disabled")

    def select_prompts(self, prompt_ids: Sequence[str]) -> None:
        existing_ids = tuple(prompt_id for prompt_id in prompt_ids if self.prompts_tree.exists(prompt_id))
        if not existing_ids:
            return
        self.prompts_tree.selection_set(existing_ids)
        self.prompts_tree.focus(existing_ids[0])
        self.prompts_tree.see(existing_ids[0])

    def get_selected_prompts_in_display_order(self) -> tuple[VoiceMemoryPromptRecord, ...]:
        selected_ids = set(self.selected_prompt_ids())
        if not selected_ids:
            return ()
        prompts: list[VoiceMemoryPromptRecord] = []
        for item_id in self.prompts_tree.get_children():
            if item_id in selected_ids and item_id in self._prompts_by_id:
                prompts.append(self._prompts_by_id[item_id])
        return tuple(prompts)

    def set_detail_text(self, value: str) -> None:
        self.detail_text.configure(state=tk.NORMAL)
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, value)
        self.detail_text.configure(state=tk.DISABLED)
