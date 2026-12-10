"""Alternate Tk controls for the same code backup service."""
from __future__ import annotations

import queue
import tkinter as tk
from tkinter import ttk

from ..development.git_backup import GitBackupService
from ..development.store import DevelopmentStore


class GitBackupDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, service: GitBackupService, catalog: DevelopmentStore) -> None:
        super().__init__(parent)
        self.title("GitHub code backup")
        self.geometry("700x620")
        self._service = service
        self._projects = catalog.list_projects()
        self._events: queue.Queue[dict] = queue.Queue()
        self._snapshot: dict = {}
        self._busy = False
        self._project = ttk.Combobox(self, values=[p.name for p in self._projects], state="readonly")
        self._project.pack(fill="x", padx=18, pady=12)
        self._project.bind("<<ComboboxSelected>>", lambda event: self._run("inspect"))
        self._remote = ttk.Combobox(self, state="readonly")
        self._remote.pack(fill="x", padx=18)
        self._remote.bind("<<ComboboxSelected>>", lambda event: self._render())
        ttk.Label(self, text="Midnight Bangladesh time, while Nandi is running.\nEnable once per repository, branch and remote.").pack(padx=18, pady=12)
        self._buttons = []
        for label, action in (("Enable nightly for this branch", "authorize"), ("Commit and push now", "sync"),
                              ("Disable nightly for this branch", "disable"), ("Refresh", "inspect")):
            button = ttk.Button(self, text=label, command=lambda selected=action: self._run(selected))
            button.pack(padx=18, pady=4)
            self._buttons.append(button)
        self._text = tk.Text(self, wrap="word", height=16)
        self._text.pack(fill="both", expand=True, padx=18, pady=12)
        self.after(150, self._poll)
        if self._projects:
            self._project.current(0)
            self._run("inspect")

    def _run(self, action: str) -> None:
        if self._busy or self._project.current() < 0:
            return
        root = self._projects[self._project.current()].path
        remote = self._remote.get()
        snapshot = self._snapshot
        self._busy = True
        self._project.configure(state="disabled")
        self._remote.configure(state="disabled")
        for button in self._buttons:
            button.configure(state="disabled")
        def work() -> None:
            try:
                if action == "authorize":
                    self._service.authorize(root, remote, expected_branch=snapshot.get("branch", ""),
                                            expected_url=snapshot.get("destinations", {}).get(remote, ""))
                elif action == "sync":
                    self._service.sync_current(root)
                elif action == "disable":
                    for policy in snapshot.get("policies", []):
                        if policy["branch"] == snapshot.get("branch"):
                            self._service.disable(policy["id"])
                result = self._service.snapshot(root)
            except Exception as exc:
                result = {"status": str(exc), "root": str(root)}
            self._events.put(result)
        self._service.submit(work)

    def _poll(self) -> None:
        if not self.winfo_exists():
            return
        try:
            self._snapshot = self._events.get_nowait()
            self._busy = False
            self._project.configure(state="readonly")
            self._remote.configure(state="readonly", values=self._snapshot.get("remotes", []))
            if self._snapshot.get("remotes"):
                self._remote.current(0)
            for button in self._buttons:
                button.configure(state="normal")
            self._render()
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _render(self) -> None:
        snapshot = self._snapshot
        lines = ["Repository: " + snapshot.get("root", ""), "Branch: " + snapshot.get("branch", ""),
                 "Destination: " + snapshot.get("destinations", {}).get(self._remote.get(), ""),
                 "Status: " + snapshot.get("status", ""), "",
                 "Runtime data and environments are excluded. Staged changes defer backup.", ""]
        for policy in snapshot.get("policies", []):
            lines.extend([policy["branch"] + " → " + policy["remote"],
                          "Last local checkpoint: " + (policy["last_local"] or "None"),
                          "Last verified remote backup: " + (policy["last_remote"] or "None"), ""])
        for operation in snapshot.get("history", []):
            lines.append(operation["started_at"] + " · " + operation["phase"] + " · " + operation["message"])
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        self._text.insert("end", "\n".join(lines))
        self._text.configure(state="disabled")
