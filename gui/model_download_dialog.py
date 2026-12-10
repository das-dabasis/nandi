"""Model download controls for Nandi's alternate Tk interface."""

from __future__ import annotations

import queue
import re
import threading
import tkinter as tk
from tkinter import ttk

from ..local_models import LocalModelManager


class ModelDownloadDialog:
    def __init__(self, parent: tk.Tk, manager: LocalModelManager) -> None:
        self.manager = manager
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.cancel: threading.Event | None = None
        self.window = tk.Toplevel(parent)
        self.window.title("Download Model")
        self.window.geometry("480x300")
        self.window.transient(parent)
        self.window.protocol("WM_DELETE_WINDOW", self._close)

        frame = ttk.Frame(self.window, padding=18)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text=f"Storage: {manager.provider.storage}").pack(anchor="w")
        self.status = tk.StringVar(value="Checking Ollama...")
        ttk.Label(frame, textvariable=self.status, wraplength=430).pack(anchor="w", pady=(12, 8))
        self.model = tk.StringVar(value="gemma3:1b")
        self.picker = ttk.Combobox(frame, textvariable=self.model, values=(
            "gemma3:1b", "llama3.2:3b", "qwen2.5:3b", "phi3:mini"))
        self.picker.pack(fill=tk.X)
        buttons = ttk.Frame(frame)
        buttons.pack(anchor="w", pady=12)
        self.download_button = ttk.Button(buttons, text="Download Model", command=self._download)
        self.download_button.pack(side=tk.LEFT)
        self.cancel_button = ttk.Button(buttons, text="Cancel", command=self._cancel, state=tk.DISABLED)
        self.cancel_button.pack(side=tk.LEFT, padx=8)
        self.progress = ttk.Progressbar(frame, maximum=100, mode="determinate")
        self.progress.pack(fill=tk.X)
        self.installed = tk.StringVar(value="")
        ttk.Label(frame, textvariable=self.installed, wraplength=430).pack(anchor="w", pady=(12, 0))
        self._refresh()
        self.window.after(100, self._poll)

    def _refresh(self) -> None:
        threading.Thread(target=lambda: self.events.put(("snapshot", self.manager.provider.inspect())), daemon=True).start()

    def _download(self) -> None:
        model = self.model.get().strip()
        if not model or any(char.isspace() for char in model):
            self.status.set("Enter a valid Ollama model name.")
            return
        self.cancel = threading.Event()
        self.download_button.configure(state=tk.DISABLED)
        self.cancel_button.configure(state=tk.NORMAL)
        self.progress.configure(value=0)
        self.status.set("Starting download...")

        def work() -> None:
            try:
                self.manager.provider.pull(model, lambda value: self.events.put(("progress", value)), self.cancel)
                outcome = f"{model} is ready."
            except Exception as exc:
                outcome = f"Download failed: {exc}"
            self.events.put(("done", outcome))

        threading.Thread(target=work, daemon=True).start()

    def _cancel(self) -> None:
        if self.cancel is not None:
            self.cancel.set()
            self.status.set("Cancelling download...")

    def _poll(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "snapshot":
                    models = payload.get("models", [])
                    self.installed.set("Installed: " + (", ".join(str(item["name"]) for item in models) or "none"))
                    if self.cancel is None and self.status.get() == "Checking Ollama...":
                        self.status.set(str(payload.get("error") or payload.get("status") or "Offline"))
                elif kind == "progress":
                    self.status.set(str(payload))
                    match = re.search(r" (\d+)%$", str(payload))
                    if match:
                        self.progress.configure(value=int(match.group(1)))
                elif kind == "done":
                    self.cancel = None
                    self.download_button.configure(state=tk.NORMAL)
                    self.cancel_button.configure(state=tk.DISABLED)
                    self.status.set(str(payload))
                    self._refresh()
        except queue.Empty:
            pass
        if self.window.winfo_exists():
            self.window.after(100, self._poll)

    def _close(self) -> None:
        if self.cancel is not None:
            self.cancel.set()
        self.window.destroy()
