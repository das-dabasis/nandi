"""Response source badge widget."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


_COLORS = {
    "memory": "#2f855a",
    "local_llm": "#2b6cb0",
    "cloud_llm": "#b7791f",
    "evolution": "#2f855a",
    "tool_action": "#c05621",
    "hybrid": "#6b46c1",
    "unknown": "#4a5568",
}


class SourceBadge(ttk.Frame):
    """Colored source indicator for the current assistant response."""

    def __init__(self, parent) -> None:  # noqa: ANN001
        super().__init__(parent, style="Surface.TFrame")
        self._label = tk.Label(self, text="Source: -", fg="white", bg=_COLORS["unknown"], padx=10, pady=4)
        self._label.pack(fill=tk.X, expand=True)

    def set_source(self, source: str | None) -> None:
        normalized = (source or "unknown").strip().lower() or "unknown"
        color = _COLORS.get(normalized, _COLORS["unknown"])
        self._label.configure(text=f"Source: {normalized}", bg=color)
