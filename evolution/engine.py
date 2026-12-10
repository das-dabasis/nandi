"""Guarded Codex development runs for Genie source only."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import logging
import re
import subprocess
import threading
import sys
import zipfile
from typing import Callable

from ..llm.codex_provider import CodexCLIError, project_root, run_codex, stop_process_tree


_LOGGER = logging.getLogger("genie_assistant")


def is_evolution_request(text: str) -> bool:
    """Require an imperative development request aimed at Genie itself."""
    normalized = re.sub(r"^(?:hey\s+)?genie[,!:]?\s*", "", text.strip(), flags=re.I)
    if re.fullmatch(
        r"(?:(?:please\s+)?(?:can|could|would)\s+you\s+)?"
        r"(?:change|modify|update|improve|evolve)\s+"
        r"(?:yourself|your\s+code|genie)[.!?]*",
        normalized, re.I,
    ):
        return False
    if _is_edit_followup(normalized):
        return False
    if re.match(r"^(?:(?:please|can you|could you)\s+)?use codex to (?:fix|improve|modify|add|implement|build|evolve|upgrade)\b", normalized, re.I):
        return True
    if re.match(
        r"^(?:(?:please|can you|could you|would you)\s+)?"
        r"(?:make|set|open|resize|redesign)\s+"
        r"(?:(?:your|the|genie's|genie)\s+)?(?:gui|interface|window)\b",
        normalized, re.I,
    ):
        return True
    return bool(re.match(
        r"^(?:(?:please|can you|could you|would you)\s+)?"
        r"(?:improve|fix|modify|update|change|refactor|extend|add|implement|build|evolve|upgrade|edit|redesign)\b"
        r".{0,180}\b(?:your|you|yourself|genie|genie's|genie_assistant|speech recognition|memory retrieval|interface|gui|window|own code)\b",
        normalized, re.I | re.S,
    ))


def _is_edit_followup(text: str) -> bool:
    return bool(re.fullmatch(
        r"(?:(?:please|plese)\s+)?(?:change|edit|modify|update)\s+"
        r"(?:(?:your|the|genie's|genie)\s+)?code[.!?]?",
        text.strip(), re.I,
    ))


def resolve_evolution_request(text: str, prior_turns: list[object] | tuple[object, ...]) -> str | None:
    """Resolve an explicit edit follow-up against a concrete prior user request."""
    if is_evolution_request(text):
        return text
    recent = prior_turns[-8:]
    normalized = re.sub(r"^(?:hey\s+)?genie[,!:]?\s*", "", text.strip(), flags=re.I)
    edit_followup = _is_edit_followup(normalized)
    confirmed_edit = bool(
        normalized.lower().strip(" .!?") in {"yes", "yes please", "do it"}
        and recent
        and getattr(recent[-1], "speaker", "") == "assistant"
        and "?" in getattr(recent[-1], "text", "")
        and re.search(r"\b(?:change|changing|edit|editing|modify|modifying|update|updating)\b.{0,80}\b(?:code|gui|interface|window)\b",
                      getattr(recent[-1], "text", ""), re.I)
        and any(_is_edit_followup(getattr(turn, "text", "")) for turn in recent
                if getattr(turn, "speaker", "") == "user")
    )
    if not edit_followup and not confirmed_edit:
        return None
    for turn in reversed(recent):
        prior_text = getattr(turn, "text", "")
        if getattr(turn, "speaker", "") == "user" and is_evolution_request(prior_text):
            return prior_text
    return None


@dataclass(frozen=True, slots=True)
class EvolutionResult:
    success: bool
    message: str
    checkpoint: Path | None = None
    changed_files: tuple[str, ...] = ()
    restart_required: bool = False


class EvolutionEngine:
    def __init__(self, *, root: Path | None = None, timeout: int = 900) -> None:
        self.root = (root or project_root()).resolve()
        self.source_dir = (self.root if (self.root / "app.py").is_file() else
                           next((self.root / name for name in ("Nandi", "genie_assistant")
                                 if (self.root / name).is_dir()), self.root))
        self.source_prefix = (self.source_dir.relative_to(self.root).as_posix().rstrip("/") + "/"
                              if self.source_dir != self.root else "")
        self.timeout = timeout

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-c", f"safe.directory={self.root.as_posix()}", *args],
            cwd=self.root, capture_output=True, text=True, encoding="utf-8",
            errors="replace", check=False, timeout=60,
        )

    def _source_files(self) -> dict[str, str]:
        from ..development.git_backup import EXCLUDED_DIRS, eligible_source
        import os
        base = self.source_dir
        result = {}
        for directory, folders, files in os.walk(base):
            folders[:] = [name for name in folders if name.lower() not in EXCLUDED_DIRS
                          and not name.lower().startswith(".venv") and not (Path(directory) / name).is_symlink()]
            for name in files:
                path = Path(directory) / name
                relative = path.relative_to(self.root).as_posix()
                if path.is_symlink() or not eligible_source(relative):
                    continue
                result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        return result

    def _outside_untracked(self) -> dict[str, str]:
        status = self._git("status", "--porcelain", "-z", "--untracked-files=all")
        if status.returncode:
            raise RuntimeError(f"Could not inspect untracked files: {status.stderr.strip()}")
        result = {}
        for entry in status.stdout.split("\0"):
            if not entry.startswith("?? "):
                continue
            name = entry[3:].replace("\\", "/")
            if self.source_prefix and name.startswith(self.source_prefix):
                continue
            path = self.root / name
            if path.is_file():
                result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        return result

    def run(
        self, request: str, *, explicit: bool = False, prior_turns: tuple[object, ...] = (),
        on_event: Callable[[dict[str, object]], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> EvolutionResult:
        from ..development.repository_lock import RepositoryBusyError, RepositoryUnavailableError, repository_operation
        if not request.strip() or (not explicit and not is_evolution_request(request)):
            return EvolutionResult(False, "No explicit Genie development request was detected.")
        try:
            from ..development.project_setup import prepare_project
            prepare_project(self.root)
            with repository_operation(self.root):
                return self._run_locked(request, explicit=explicit, prior_turns=prior_turns,
                                        on_event=on_event, cancel_event=cancel_event)
        except (RepositoryBusyError, RepositoryUnavailableError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
            return EvolutionResult(False, str(exc))

    def _run_locked(
        self, request: str, *, explicit: bool = False, prior_turns: tuple[object, ...] = (),
        on_event: Callable[[dict[str, object]], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> EvolutionResult:
        if not request.strip() or (not explicit and not is_evolution_request(request)):
            return EvolutionResult(False, "No explicit Genie development request was detected.")
        _LOGGER.info("Development run started.")
        status = self._git("status", "--porcelain", "--untracked-files=all")
        if status.returncode:
            return EvolutionResult(False, f"Git status failed: {status.stderr.strip()}")
        before_diff = self._git("diff", "--binary")
        if before_diff.returncode:
            return EvolutionResult(False, f"Git diff failed: {before_diff.stderr.strip()}")
        outside_before = self._git("diff", "--binary", "--", *(
            (f":(exclude){self.source_prefix.rstrip('/')}",) if self.source_prefix else ()
        )) if self.source_prefix else subprocess.CompletedProcess([], 0, "", "")
        if outside_before.returncode:
            return EvolutionResult(False, f"Outside-scope Git diff failed: {outside_before.stderr.strip()}")
        before_files = self._source_files()
        outside_untracked_before = self._outside_untracked()
        checkpoint_dir = self.source_dir / "data" / "evolution_checkpoints"
        checkpoint_dir.mkdir(parents=True, exist_ok=True)
        checkpoint = checkpoint_dir / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".zip")
        with zipfile.ZipFile(checkpoint, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name in before_files:
                archive.write(self.root / name, name)
            archive.writestr("checkpoint.json", json.dumps({
                "request": request, "git_status_before": status.stdout,
                "git_diff_sha256_before": hashlib.sha256(before_diff.stdout.encode()).hexdigest(),
                "file_hashes_before": before_files,
                "outside_untracked_hashes_before": outside_untracked_before,
            }, indent=2))
        _LOGGER.info("Development checkpoint created: %s", checkpoint.name)
        if on_event is not None:
            on_event({"kind": "checkpoint", "summary": "Source checkpoint created",
                      "details": {"path": str(checkpoint)}})
        context = "\n".join(
            f"{getattr(turn, 'speaker', 'user')}: {getattr(turn, 'text', '')}"
            for turn in prior_turns[-8:]
        )
        prompt = (
            "You are implementing an explicit user-requested improvement to Nandi.\n"
            f"Request: {request}\n"
            f"Recent development conversation:\n{context or '(none)'}\n"
            "Work from this repository root for context. Inspect existing Nandi code first. "
            f"You may edit ONLY {self.source_prefix or '.'} source and tests. Do not touch other modules, "
            "global configuration, or the existing user changes. Preserve current behavior and Voice Memory. "
            "Add focused tests, run relevant tests and import/startup checks, inspect the final git diff, "
            "and report exactly what changed and any failures. Do not use destructive Git commands."
        )
        error = None
        try:
            _LOGGER.info("Codex development run is working.")
            kwargs = {"on_event": on_event} if on_event is not None else {}
            if cancel_event is not None:
                kwargs["cancel_event"] = cancel_event
            summary = run_codex(prompt, development=True, timeout=self.timeout, **kwargs)
        except CodexCLIError as exc:
            summary = ""
            error = f"Codex {exc.kind} failure: {exc}"
        if cancel_event is not None and cancel_event.is_set():
            return EvolutionResult(False, f"Development run stopped. Checkpoint: {checkpoint}", checkpoint)
        after_files = self._source_files()
        changed = tuple(sorted(name for name in before_files.keys() | after_files.keys() if before_files.get(name) != after_files.get(name)))
        after_status = self._git("status", "--porcelain", "--untracked-files=all")
        after_diff = self._git("diff", "--binary")
        if after_status.returncode or after_diff.returncode:
            return EvolutionResult(False, "Could not verify Git state after Codex. Inspect the worktree manually.", checkpoint, changed)
        # Git status detects new paths; the diff comparison also catches edits to already dirty files.
        new_status_lines = set(after_status.stdout.splitlines()) - set(status.stdout.splitlines())
        outside = ([line for line in new_status_lines
                    if self.source_prefix not in line.replace("\\", "/")]
                   if self.source_prefix else [])
        outside_after = self._git("diff", "--binary", "--", *(
            (f":(exclude){self.source_prefix.rstrip('/')}",) if self.source_prefix else ()
        )) if self.source_prefix else subprocess.CompletedProcess([], 0, "", "")
        if outside_after.returncode or outside_after.stdout != outside_before.stdout:
            outside.append("tracked files outside Genie differ from the pre-run state")
        if self._outside_untracked() != outside_untracked_before:
            outside.append("untracked files outside Genie differ from the pre-run state")
        if outside:
            return EvolutionResult(False, "Unexpected changes outside Genie were detected; inspect Git status and diff. " + ", ".join(outside) + f". Genie files changed: {', '.join(changed) or '(none)'}. Checkpoint: {checkpoint}", checkpoint, changed)
        if error:
            return EvolutionResult(False, f"{error} Checkpoint: {checkpoint}", checkpoint, changed)
        if not changed:
            return EvolutionResult(False, f"Codex reported completion but no Genie source changed. {summary}", checkpoint)
        _LOGGER.info("Codex finished. Validating %s changed Genie file(s).", len(changed))
        if on_event is not None:
            on_event({"kind": "files_changed", "summary": f"{len(changed)} Genie file(s) changed",
                      "details": {"paths": list(changed)}})
        diff_check = self._git("diff", "--check", "--", self.source_prefix.rstrip("/") or ".")
        if diff_check.returncode:
            return EvolutionResult(False, f"Genie diff check failed: {diff_check.stdout[-800:]}. Checkpoint: {checkpoint}", checkpoint, changed)
        validations = [
            [sys.executable, "-m", "unittest", "discover", "-s", str(self.source_dir / "tests"), "-p", "test_*.py"],
            [sys.executable, "-c", "import genie_assistant.app; import genie_assistant.evolution"],
        ]
        for command in validations:
            if cancel_event is not None and cancel_event.is_set():
                return EvolutionResult(False, f"Development run stopped. Checkpoint: {checkpoint}", checkpoint, changed)
            if on_event is not None:
                on_event({"kind": "command", "summary": "Running validation",
                          "details": {"command": command}})
            try:
                if cancel_event is None:
                    result = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=180, check=False)
                else:
                    import time
                    process = subprocess.Popen(
                        command, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                        **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if sys.platform == "win32"
                           else {"start_new_session": True}),
                    )
                    deadline = time.monotonic() + 180
                    while True:
                        if cancel_event.is_set():
                            stop_process_tree(process)
                            process.communicate()
                            return EvolutionResult(False, f"Development run stopped. Checkpoint: {checkpoint}", checkpoint, changed)
                        try:
                            stdout, stderr = process.communicate(timeout=min(0.1, max(0.001, deadline - time.monotonic())))
                            result = subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
                            break
                        except subprocess.TimeoutExpired:
                            if time.monotonic() >= deadline:
                                stop_process_tree(process)
                                raise
            except (OSError, subprocess.TimeoutExpired) as exc:
                return EvolutionResult(False, f"Validation failed: {exc}. Genie files changed: {', '.join(changed)}. Checkpoint: {checkpoint}", checkpoint, changed)
            if result.returncode:
                if on_event is not None:
                    on_event({"kind": "error", "summary": "Validation failed",
                              "details": {"output": (result.stdout + result.stderr)[-4000:]}})
                return EvolutionResult(False, f"Validation failed: {(result.stdout + result.stderr)[-800:]}. Genie files changed: {', '.join(changed)}. Checkpoint: {checkpoint}", checkpoint, changed)
            if on_event is not None:
                on_event({"kind": "test_result", "summary": "Validation passed",
                          "details": {"command": command, "output": (result.stdout + result.stderr)[-4000:]}})
        _LOGGER.info("Development validation passed; restart Genie to load changes.")
        return EvolutionResult(True, f"Genie update validated. Changed: {', '.join(changed)}. {summary} Restart Genie to load the changes. Checkpoint: {checkpoint}", checkpoint, changed, True)
