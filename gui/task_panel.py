"""Queued-task inspection widgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import tkinter as tk
from tkinter import scrolledtext, ttk

from ..memory import AssistantTaskRecord
from .theme import SURFACE, INK


class TaskPanel(ttk.Frame):
    """Task queue list and selected task detail view."""

    def __init__(
        self,
        parent,
        *,
        on_refresh: Callable[[], None] | None = None,
        on_cancel_selected: Callable[[], None] | None = None,
        on_archive_selected: Callable[[], None] | None = None,
        on_toggle_archived: Callable[[], None] | None = None,
    ) -> None:  # noqa: ANN001
        super().__init__(parent, style="Surface.TFrame")
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.rowconfigure(3, weight=1)
        self._tasks_by_id: dict[str, AssistantTaskRecord] = {}
        self.show_archived = False

        toolbar = ttk.Frame(self, style="Surface.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        toolbar.columnconfigure(0, weight=1)
        ttk.Label(toolbar, text="Task queue", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Button(
            toolbar,
            text="Refresh",
            command=on_refresh,
            state="normal" if on_refresh is not None else "disabled",
        ).grid(row=0, column=1, padx=(8, 8))
        self.cancel_button = ttk.Button(
            toolbar,
            text="Cancel Pending",
            command=on_cancel_selected,
            state="normal" if on_cancel_selected is not None else "disabled",
        )
        self.cancel_button.grid(row=0, column=2)
        self.archive_button = ttk.Button(toolbar, text="Archive", command=on_archive_selected)
        self.archive_button.grid(row=0, column=3, padx=(8, 0))
        self.archive_button.configure(state="disabled")
        self.toggle_button = ttk.Button(toolbar, text="Archived tasks", command=on_toggle_archived)
        self.toggle_button.grid(row=0, column=4, padx=(8, 0))

        self.tasks_tree = ttk.Treeview(
            self,
            columns=("status", "title"),
            show="headings",
            height=7,
            selectmode="browse",
        )
        self.tasks_tree.heading("status", text="Status")
        self.tasks_tree.heading("title", text="Title")
        self.tasks_tree.column("status", width=75, anchor=tk.W)
        self.tasks_tree.column("title", width=170, anchor=tk.W)
        self.tasks_tree.grid(row=1, column=0, sticky="nsew")

        ttk.Label(self, text="Selected task", style="Section.TLabel").grid(row=2, column=0, sticky="w", pady=(12, 6))
        self.detail_text = scrolledtext.ScrolledText(self, wrap=tk.WORD, state=tk.DISABLED, height=10, width=1,
                                                    background=SURFACE, foreground=INK, relief=tk.FLAT,
                                                    font=("Segoe UI", 10))
        self.detail_text.grid(row=3, column=0, sticky="nsew")

    def load_tasks(self, tasks: Sequence[AssistantTaskRecord]) -> None:
        self._tasks_by_id = {task.id: task for task in tasks}
        self.tasks_tree.delete(*self.tasks_tree.get_children())
        for task in tasks:
            self.tasks_tree.insert(
                "",
                tk.END,
                iid=task.id,
                values=(
                    task.status,
                    task.title,
                ),
            )

    def get_selected_task(self) -> AssistantTaskRecord | None:
        selection = self.tasks_tree.selection()
        if not selection:
            return None
        return self._tasks_by_id.get(selection[0])

    def select_task(self, task_id: str) -> None:
        if not self.tasks_tree.exists(task_id):
            return
        self.tasks_tree.selection_set(task_id)
        self.tasks_tree.focus(task_id)
        self.tasks_tree.see(task_id)

    def set_detail_text(self, value: str) -> None:
        self.detail_text.configure(state=tk.NORMAL)
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, value)
        self.detail_text.configure(state=tk.DISABLED)

    def update_archive_action(self, task: AssistantTaskRecord | None) -> None:
        self.toggle_button.configure(text="Active tasks" if self.show_archived else "Archived tasks")
        self.archive_button.configure(text="Restore" if self.show_archived else "Archive")
        self.archive_button.configure(
            state="normal" if task is not None and (self.show_archived or task.status != "running") else "disabled"
        )
        self.cancel_button.configure(
            state="normal" if task is not None and not self.show_archived and task.status in {"draft", "pending"}
            else "disabled"
        )
