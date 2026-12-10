"""Transcript panel for live and stored conversation turns."""

from __future__ import annotations

from collections.abc import Callable
import tkinter as tk
from tkinter import scrolledtext, ttk

from .theme import SURFACE, INK, MUTED, ACCENT


class TranscriptPanel(ttk.Frame):
    """Read-only transcript view."""

    def __init__(
        self,
        parent,
        *,
        on_send: Callable[[], None] | None = None,
        on_new_chat: Callable[[], None] | None = None,
        on_queue_task: Callable[[], None] | None = None,
    ) -> None:  # noqa: ANN001
        super().__init__(parent, style="Surface.TFrame", padding=(18, 16))
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self._on_send = on_send
        self._on_new_chat = on_new_chat
        self._on_queue_task = on_queue_task

        heading = ttk.Frame(self, style="Surface.TFrame")
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        heading.columnconfigure(0, weight=1)
        ttk.Label(heading, text="Chat", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self._new_chat_button = ttk.Button(heading, text="New Chat", command=self._on_new_chat)
        self._new_chat_button.grid(row=0, column=1)

        self._text = scrolledtext.ScrolledText(self, wrap=tk.WORD, state=tk.DISABLED, height=20, width=1,
                                              background=SURFACE, foreground=INK, relief=tk.FLAT,
                                              font=("Segoe UI", 11), padx=8, pady=10,
                                              selectbackground="#cce9df", spacing3=8)
        self._text.grid(row=1, column=0, sticky="nsew")
        self._text.tag_configure("user_header", foreground=MUTED, font=("Segoe UI Semibold", 9))
        self._text.tag_configure("assistant_header", foreground=ACCENT, font=("Segoe UI Semibold", 9))
        self._text.tag_configure("message_body", foreground=INK, spacing1=4, spacing3=10)

        composer_frame = ttk.Frame(self, style="Surface.TFrame")
        composer_frame.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        composer_frame.columnconfigure(0, weight=1)

        self._composer = scrolledtext.ScrolledText(composer_frame, wrap=tk.WORD, height=4, width=1,
                                                  background="#f8faf9", foreground=INK,
                                                  relief=tk.SOLID, borderwidth=1,
                                                  font=("Segoe UI", 11), padx=10, pady=8)
        self._composer.grid(row=0, column=0, sticky="ew")
        self._composer.bind("<Return>", self._on_return_pressed)

        footer = ttk.Frame(composer_frame, style="Surface.TFrame")
        footer.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        footer.columnconfigure(1, weight=1)
        ttk.Label(footer, text="Task title", style="Muted.TLabel").grid(row=0, column=0, padx=(0, 8))
        self._task_title = ttk.Entry(footer, width=22)
        self._task_title.grid(row=0, column=1, sticky="w")

        self._send_button = ttk.Button(
            footer,
            text="Send",
            style="Primary.TButton",
            command=self._on_send,
        )
        self._send_button.grid(row=0, column=3, padx=(8, 0))

        self._queue_button = ttk.Button(
            footer,
            text="Queue Task",
            command=self._on_queue_task,
        )
        self._queue_button.grid(row=0, column=2, padx=(8, 0))

        self.set_reply_text("")
        self.set_composer_enabled(True)

    def clear(self) -> None:
        self.set_reply_text("")
        self.set_text("")
        self.clear_task_title()

    def append_turn(self, speaker: str, text: str, *, source: str | None = None) -> None:
        prefix = "NANDI" if speaker.lower() == "assistant" else "YOU"
        if source and speaker.lower() == "assistant":
            prefix += f"  /  {source}"
        self._text.configure(state=tk.NORMAL)
        header_tag = "assistant_header" if speaker.lower() == "assistant" else "user_header"
        self._text.insert(tk.END, prefix + "\n", header_tag)
        self._text.insert(tk.END, text.strip() + "\n\n", "message_body")
        self._text.see(tk.END)
        self._text.configure(state=tk.DISABLED)

    def set_turns(self, turns) -> None:  # noqa: ANN001
        self.set_text("")
        for turn in turns:
            source = str(turn.metadata.get("response_source", turn.source_type)) if turn.speaker == "assistant" else None
            self.append_turn(turn.speaker, turn.text, source=source)

    def set_text(self, value: str) -> None:
        self._text.configure(state=tk.NORMAL)
        self._text.delete("1.0", tk.END)
        self._text.insert(tk.END, value)
        self._text.configure(state=tk.DISABLED)

    def set_reply_text(self, value: str, *, source: str | None = None) -> None:
        if not value.strip():
            content = "No assistant reply yet."
        elif source:
            content = f"Source: {source}\n\n{value.strip()}"
        else:
            content = value.strip()

        self._latest_reply = content

    def composer_text(self) -> str:
        return self._composer.get("1.0", tk.END).strip()

    def clear_composer(self) -> None:
        self._composer.delete("1.0", tk.END)

    def focus_composer(self) -> None:
        self._composer.focus_set()

    def task_title(self) -> str:
        return self._task_title.get().strip()

    def clear_task_title(self) -> None:
        self._task_title.delete(0, tk.END)

    def set_composer_enabled(self, is_enabled: bool) -> None:
        composer_state = tk.NORMAL if is_enabled else tk.DISABLED
        button_state = tk.NORMAL if is_enabled else tk.DISABLED
        self._composer.configure(state=composer_state)
        self._task_title.configure(state="normal" if is_enabled else "disabled")
        self._send_button.configure(state=button_state if self._on_send is not None else tk.DISABLED)
        self._new_chat_button.configure(state=button_state if self._on_new_chat is not None else tk.DISABLED)
        self._queue_button.configure(state=button_state if self._on_queue_task is not None else tk.DISABLED)

    def _on_return_pressed(self, event) -> str | None:  # noqa: ANN001
        if event.state & 0x0001:
            return None
        if self._on_send is not None and str(self._composer.cget("state")) != tk.DISABLED:
            self._on_send()
        return "break"
