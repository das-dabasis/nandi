"""Session and inspection widgets."""

from __future__ import annotations

import tkinter as tk
from tkinter import scrolledtext, ttk

from .theme import SURFACE, INK


class SessionPanel(ttk.Frame):
    """Recent sessions and selected session detail view."""

    def __init__(self, parent, *, detail_parent=None) -> None:  # noqa: ANN001
        super().__init__(parent, style="Surface.TFrame", padding=12)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)

        ttk.Label(self, text="Conversations", style="Section.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 12))

        self.sessions_tree = ttk.Treeview(
            self,
            columns=("title",),
            show="headings",
            height=8,
            selectmode="browse",
        )
        self.sessions_tree.heading("title", text="Title")
        self.sessions_tree.column("title", width=210, anchor=tk.W)
        self.sessions_tree.grid(row=1, column=0, sticky="nsew")

        detail_host = detail_parent or self
        if detail_parent is None:
            self.rowconfigure(3, weight=1)
        else:
            detail_host.columnconfigure(0, weight=1)
            detail_host.rowconfigure(1, weight=1)
        ttk.Label(detail_host, text="Session details", style="Section.TLabel").grid(
            row=2 if detail_parent is None else 0, column=0, sticky="w", pady=(12, 6)
        )
        self.detail_text = scrolledtext.ScrolledText(detail_host, wrap=tk.WORD, state=tk.DISABLED,
                                                    height=16, width=1, background=SURFACE, foreground=INK,
                                                    relief=tk.FLAT, font=("Segoe UI", 10))
        self.detail_text.grid(row=3 if detail_parent is None else 1, column=0, sticky="nsew")

    def set_detail_text(self, value: str) -> None:
        self.detail_text.configure(state=tk.NORMAL)
        self.detail_text.delete("1.0", tk.END)
        self.detail_text.insert(tk.END, value)
        self.detail_text.configure(state=tk.DISABLED)
