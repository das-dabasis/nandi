"""Checkpointed Codex edits for a registered non-Genie Git project."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import threading
from typing import Callable
import zipfile

from ..evolution import EvolutionResult
from ..llm.codex_provider import CodexCLIError, run_codex
from .store import ProjectRecord
from .project_setup import prepare_project
from .repository_lock import RepositoryBusyError, RepositoryUnavailableError, repository_operation


MAX_CHECKPOINT_BYTES = 100_000_000
MAX_CHECKPOINT_FILES = 10_000


class ProjectChangeEngine:
    def __init__(self, checkpoint_root: Path, timeout: int = 900) -> None:
        self.checkpoint_root = checkpoint_root
        self.timeout = timeout

    @staticmethod
    def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-c", f"safe.directory={root.as_posix()}", *args],
            cwd=root, capture_output=True, text=True, encoding="utf-8",
            errors="replace", check=False, timeout=60,
        )

    @staticmethod
    def _files(root: Path) -> dict[str, Path]:
        files: dict[str, Path] = {}
        size = 0
        for path in root.rglob("*"):
            relative = path.relative_to(root)
            if any(part in {".git", ".venv", "venv", "__pycache__"} for part in relative.parts) or path.is_symlink() or not path.is_file():
                continue
            size += path.stat().st_size
            if size > MAX_CHECKPOINT_BYTES or len(files) >= MAX_CHECKPOINT_FILES:
                raise ValueError("Project exceeds the 100 MB / 10,000 file checkpoint limit.")
            files[relative.as_posix()] = path
        return files

    def run(
        self, project: ProjectRecord, request: str, prior_turns: tuple[object, ...] = (),
        on_event: Callable[[dict[str, object]], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> EvolutionResult:
        if not project.path.is_dir():
            return EvolutionResult(False, "The selected project directory is unavailable.")
        if cancel_event is not None and cancel_event.is_set():
            return EvolutionResult(False, "Development run stopped before project preparation.")
        try:
            prepared = prepare_project(project.path)
            if prepared.initialized and on_event is not None:
                on_event({"kind": "project_prepared", "summary": "Initialized local Git repository; continuing development",
                          "details": {"project_path": str(prepared.root)}})
            with repository_operation(project.path):
                return self._run_locked(project, request, prior_turns, on_event, cancel_event)
        except RepositoryBusyError as exc:
            return EvolutionResult(False, str(exc))
        except RepositoryUnavailableError:
            return EvolutionResult(False, "Select the Git repository root before editing this project.")
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            return EvolutionResult(False, f"Project preparation or development failed: {exc}")

    def _run_locked(
        self, project: ProjectRecord, request: str, prior_turns: tuple[object, ...] = (),
        on_event: Callable[[dict[str, object]], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> EvolutionResult:
        root = project.path.resolve()
        if not root.is_dir():
            return EvolutionResult(False, "The selected project directory is unavailable.")
        git_root = self._git(root, "rev-parse", "--show-toplevel")
        if git_root.returncode or Path(git_root.stdout.strip()).resolve() != root:
            return EvolutionResult(False, "Select the Git repository root before editing this project.")
        before_status = self._git(root, "status", "--porcelain", "--untracked-files=all")
        before_diff = self._git(root, "diff", "--binary")
        before_check = self._git(root, "diff", "--check")
        if before_status.returncode or before_diff.returncode:
            return EvolutionResult(False, "Could not inspect the project's Git state.")
        try:
            files = self._files(root)
            hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in files.items()}
        except (OSError, ValueError) as exc:
            return EvolutionResult(False, f"Project cannot be checkpointed: {exc}")

        checkpoint_dir = self.checkpoint_root / project.id
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        checkpoint = checkpoint_dir / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".zip")
        with zipfile.ZipFile(checkpoint, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, path in files.items():
                archive.write(path, name)
            archive.writestr("checkpoint.json", json.dumps({
                "project_id": project.id, "project_path": str(root), "request": request,
                "git_status_before": before_status.stdout,
                "git_diff_sha256_before": hashlib.sha256(before_diff.stdout.encode()).hexdigest(),
                "file_hashes_before": hashes,
            }, indent=2))
        if on_event is not None:
            on_event({"kind": "checkpoint", "summary": "Project checkpoint created",
                      "details": {"path": str(checkpoint)}})

        context = "\n".join(
            f"{getattr(turn, 'speaker', 'user')}: {getattr(turn, 'text', '')}"
            for turn in prior_turns[-8:]
        )
        prompt = (
            "Implement the user's requested change in this selected project. Inspect the code first. "
            "Edit only files under this project root; preserve existing user changes. "
            "Do not delete unrelated files or use destructive Git commands. Run relevant tests, "
            "inspect the diff, and report files changed and test results.\n"
            f"Project: {project.name}\nRecent development conversation:\n{context or '(none)'}\n"
            f"Request: {request}"
        )
        error = None
        try:
            kwargs = {"on_event": on_event} if on_event is not None else {}
            if cancel_event is not None:
                kwargs["cancel_event"] = cancel_event
            summary = run_codex(prompt, development=True, cwd=root, timeout=self.timeout, **kwargs)
        except CodexCLIError as exc:
            summary = ""
            error = f"Codex {exc.kind} failure: {exc}"
        if cancel_event is not None and cancel_event.is_set():
            return EvolutionResult(False, f"Development run stopped. Checkpoint: {checkpoint}", checkpoint)

        try:
            after_files = self._files(root)
            changed = tuple(sorted(
                name for name in hashes.keys() | after_files.keys()
                if hashes.get(name) != (
                    hashlib.sha256(after_files[name].read_bytes()).hexdigest()
                    if name in after_files else None
                )
            ))
        except (OSError, ValueError) as exc:
            return EvolutionResult(False, f"Could not verify project files after Codex: {exc}. Checkpoint: {checkpoint}", checkpoint)
        after_status = self._git(root, "status", "--porcelain", "--untracked-files=all")
        after_diff = self._git(root, "diff", "--binary")
        after_check = self._git(root, "diff", "--check")
        if after_status.returncode or after_diff.returncode:
            return EvolutionResult(False, f"Could not verify project Git state. Checkpoint: {checkpoint}", checkpoint, changed)
        new_issues = set(after_check.stdout.splitlines()) - set(before_check.stdout.splitlines())
        if new_issues:
            return EvolutionResult(False, f"New Git diff errors: {', '.join(sorted(new_issues))[:800]}. Checkpoint: {checkpoint}", checkpoint, changed)
        if error:
            return EvolutionResult(False, f"{error} Checkpoint: {checkpoint}", checkpoint, changed)
        if not changed:
            return EvolutionResult(False, f"Codex finished without changing project files. {summary}", checkpoint)
        if on_event is not None:
            on_event({"kind": "files_changed", "summary": f"{len(changed)} project file(s) changed",
                      "details": {"paths": list(changed)}})
        return EvolutionResult(
            True,
            f"Project change completed. Changed: {', '.join(changed)}. {summary} "
            f"Git diff check passed. Independent project tests are not configured. Checkpoint: {checkpoint}",
            checkpoint, changed,
        )
