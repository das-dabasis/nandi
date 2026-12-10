"""Codex CLI transport and conversational provider."""

from __future__ import annotations

import logging
import json
import os
import signal
from collections import deque
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable

from .base_provider import LLMProvider, LLMRequest, LLMResponse
from ..system_identity import build_system_instructions
from ..config import get_setting
from .codex_events import public_codex_event
from ..development.access import full_access_enabled


class CodexCLIError(RuntimeError):
    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message)
        self.kind = kind


VIBI_CODEX_CONFIG = """model_provider = "vibi"
model = "gpt-6-sol"
model_reasoning_effort = "medium"
network_access = "enabled"

[model_providers.vibi]
name = "Vibi"
base_url = "https://api.vibi.top/v1"
wire_api = "responses"
env_key = "VNAI_KEY"
"""


def project_root() -> Path:
    package_root = Path(__file__).resolve().parents[1]
    for candidate in (package_root, *package_root.parents):
        if (candidate / ".git").exists():
            return candidate
    return package_root


def codex_environment() -> dict[str, str]:
    environment = os.environ.copy()
    configured_home = get_setting("GENIE_CODEX_HOME").strip()
    if configured_home:
        profile = (project_root() / configured_home).resolve()
        environment["CODEX_HOME"] = str(profile)
        profile.mkdir(parents=True, exist_ok=True)
        config_path = profile / "config.toml"
        if not config_path.exists():
            try:
                with config_path.open("x", encoding="utf-8", newline="\n") as config_file:
                    config_file.write(VIBI_CODEX_CONFIG)
            except FileExistsError:
                pass
        elif profile.is_relative_to(project_root()):
            # Migrate only Nandi-owned profiles, preserving custom providers and keys.
            config = config_path.read_text(encoding="utf-8")
            updated = config.replace('base_url = "https://vibi.top/v1"',
                                     'base_url = "https://api.vibi.top/v1"')
            if updated != config:
                config_path.write_text(updated, encoding="utf-8")
    elif not environment.get("CODEX_HOME"):
        profile = Path.home() / ".codex-cli"
        if profile.is_dir():
            environment["CODEX_HOME"] = str(profile)
    return environment


def run_codex(
    prompt: str, *, development: bool = False, timeout: int = 180,
    cwd: Path | None = None, on_event: Callable[[dict[str, object]], None] | None = None,
    cancel_event: threading.Event | None = None,
    project_access: bool = False,
) -> str:
    if cancel_event is not None and cancel_event.is_set():
        raise CodexCLIError("cancelled", "Development run stopped.")
    executable = get_setting("GENIE_CODEX_EXECUTABLE") or shutil.which("codex.cmd" if os.name == "nt" else "codex")
    if not executable and os.name == "nt":
        profile = codex_environment().get("CODEX_HOME")
        profiles = [Path(profile)] if profile else []
        profiles.append(Path.home() / ".codex-cli")
        for candidate in profiles:
            profile_executable = candidate / ".sandbox-bin" / "codex.exe"
            if profile_executable.is_file():
                executable = str(profile_executable)
                break
    if not executable:
        raise CodexCLIError("missing", "Codex CLI was not found. Add codex to PATH or set GENIE_CODEX_EXECUTABLE.")
    workdir = (cwd or project_root()).resolve()
    full_access = (development or project_access) and full_access_enabled()
    with tempfile.TemporaryDirectory(prefix="genie-codex-") as temporary:
        final_file = Path(temporary) / "final.txt"
        command = [
            executable, "exec", "--cd", str(workdir),
            "-c", 'approval_policy="never"',
            "--sandbox", "danger-full-access" if full_access else "read-only",
            "--output-last-message", str(final_file), "-",
        ]
        if os.name == "nt" and not full_access:
            command[2:2] = ["-c", 'windows.sandbox="unelevated"']
        if on_event is not None or cancel_event is not None:
            command.insert(2, "--json")
        if not development:
            command.insert(2, "--skip-git-repo-check")
        try:
            if on_event is None and cancel_event is None:
                result = subprocess.run(
                    command, input=prompt, text=True, capture_output=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                    cwd=workdir, check=False, env=codex_environment(),
                )
                returncode = result.returncode
                diagnostic = (result.stderr + "\n" + result.stdout).strip()
            else:
                returncode, diagnostic = _run_codex_stream(
                    command, prompt, workdir, timeout, on_event, cancel_event,
                )
        except FileNotFoundError as exc:
            raise CodexCLIError("missing", "Codex CLI executable is missing.") from exc
        except subprocess.TimeoutExpired as exc:
            raise CodexCLIError("timeout", f"Codex timed out after {timeout} seconds.") from exc
        if cancel_event is not None and cancel_event.is_set():
            raise CodexCLIError("cancelled", "Development run stopped.")
        if returncode:
            kind = "endpoint" if re.search(r"410 Gone|Use https://api\.vibi\.top", diagnostic, re.I) else (
                "quota" if re.search(r"quota|usage limit|rate limit|credits exhausted", diagnostic, re.I) else (
                "authentication" if re.search(r"auth|login|unauthorized|401", diagnostic, re.I) else "process"
            ))
            if kind == "endpoint":
                message = "The configured Vibi API address has retired. Update Nandi's Codex profile and use a key issued by the current Vibi service."
            elif kind == "quota":
                message = "Codex usage limit reached. Try again after your Codex quota resets."
            elif kind == "authentication":
                message = ("Vibi rejected Nandi's saved key. Set VNAI_KEY in Nandi's private .env file to a key issued by the current Vibi service, then restart Nandi."
                           if get_setting("GENIE_CODEX_HOME").strip() else
                           "Codex authentication failed. Sign in using the Codex CLI.")
            else:
                message = f"Codex CLI exited with code {returncode}. Check the active Codex profile."
            raise CodexCLIError(kind, message)
        answer = final_file.read_text(encoding="utf-8").strip() if final_file.exists() else ""
        if not answer:
            raise CodexCLIError("empty", "Codex returned no final assistant message.")
        return answer


def _run_codex_stream(
    command: list[str], prompt: str, workdir: Path, timeout: int,
    on_event: Callable[[dict[str, object]], None] | None,
    cancel_event: threading.Event | None = None,
) -> tuple[int, str]:
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
        cwd=workdir, env=codex_environment(),
        **({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}),
    )
    assert process.stdin is not None and process.stdout is not None
    recent_output: deque[str] = deque(maxlen=100)

    def read_events() -> None:
        for line in process.stdout:
            recent_output.append(line)
            try:
                raw = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(raw, dict):
                continue
            event = public_codex_event(raw)
            if event is not None and on_event is not None:
                try:
                    on_event(event)
                except Exception as exc:
                    logging.getLogger("genie_assistant").warning("Codex activity callback failed: %s", exc)

    reader = threading.Thread(target=read_events, name="genie-codex-events", daemon=True)
    reader.start()
    try:
        try:
            process.stdin.write(prompt)
            process.stdin.close()
        except BrokenPipeError:
            # A startup failure can close stdin before the prompt is written.
            pass
        started = time.monotonic()
        deadline = started + timeout
        next_update = started + 15
        while True:
            if cancel_event is not None and cancel_event.is_set():
                stop_process_tree(process)
                process.wait()
                raise CodexCLIError("cancelled", "Development run stopped.")
            try:
                returncode = process.wait(timeout=min(0.1 if cancel_event is not None else 1.0,
                                                     max(0.001, deadline - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                now = time.monotonic()
                if now >= deadline:
                    raise
                if on_event is not None and now >= next_update:
                    try:
                        on_event({"kind": "activity", "summary": f"Codex is running; waiting for its next update ({int(now - started)} seconds)", "details": {}})
                    except Exception:
                        logging.getLogger("genie_assistant").warning("Could not publish Codex status update.")
                    next_update = now + 15
    except subprocess.TimeoutExpired as exc:
        stop_process_tree(process)
        process.wait()
        raise CodexCLIError("timeout", f"Codex timed out after {timeout} seconds.") from exc
    finally:
        reader.join(timeout=5)
    return returncode, "".join(recent_output).strip()


def stop_process_tree(process: subprocess.Popen[str]) -> None:
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                       capture_output=True, check=False)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


class CodexCLIProvider(LLMProvider):
    provider_name = "codex"

    def __init__(self, *, logger: logging.Logger, timeout: int = 180) -> None:
        self._logger = logger
        self._timeout = timeout
        self._request_state = threading.local()

    @property
    def last_error_kind(self) -> str | None:
        return getattr(self._request_state, "error_kind", None)

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        self._request_state.error_kind = None
        memories = "\n".join(f"- {hit.title}: {hit.content}" for hit in request.memory_hits[:5]) or "(none)"
        interface_guidance = (
            "The user is already in Nandi's Development chat. This message is conversational; "
            "a separate writable Development runner handles code change requests. "
            "Do not tell the user to open Development or click Run change. "
            "Use the project and conversation context below. Do not claim a code change occurred "
            "unless a stored result confirms it. A read-only conversational turn does not mean "
            "the Development workspace is read-only. This conversational call does not edit files; "
            "never claim you attempted an edit or received a sandbox error without an actual tool error. "
            if request.conversation_mode == "development" else
            "This turn is conversational. Nandi handles explicit code-edit requests through a separate "
            "development runner. Do not edit files in this conversational turn, and do not claim that "
            "Nandi cannot edit its own code. Nandi has a Development view in its GUI: open it "
            "with the </> title-bar button, or More tools then Development in compact mode. "
            "Describe the Nandi code change there and select Send. If the user asks "
            "generally about possible future code changes, ask for a specific improvement to Nandi. "
        )
        prompt = (
            build_system_instructions("Answer the user's request directly and concisely.") + " "
            f"{interface_guidance}"
            "If asked whether Nandi already changed its code, use verified results in the "
            "conversation; if none are available, say that you cannot verify a change. "
            "Nandi receives spoken user requests through its microphone and speech-to-text pipeline. "
            "When a user asks whether you can hear them, acknowledge their transcribed speech; "
            "never claim Nandi cannot hear audio when their speech was transcribed. "
            "This is one person's assistant. Use relevant prior user statements and memories "
            "to maintain continuity, but do not repeat unrelated old answers.\n"
            f"Reply language: {request.preferred_language}\n"
            f"Recent conversation:\n{request.session_context or '(none)'}\n"
            f"Relevant stored memory:\n{memories}\n"
            f"User request:\n{request.user_text}"
        )
        analysis_only = request.conversation_mode in {"decision_review", "browser_summary"}
        if analysis_only:
            # The review already supplies its versioned structured prompt.
            # Do not mix chat persona, memory or development guidance into it.
            prompt = request.user_text
            if request.conversation_mode == "browser_summary":
                prompt = (
                    f"Reply language: {request.preferred_language}. Do not call tools.\n"
                    f"User question: {request.user_text}\n\n{request.session_context}"
                )
        try:
            self._logger.info("Codex conversation started.")
            if analysis_only:
                # Retain the existing read-only transport, without exposing the
                # project's working directory or repository instructions.
                with tempfile.TemporaryDirectory(prefix="genie-review-") as directory:
                    answer = run_codex(prompt, timeout=self._timeout, cwd=Path(directory))
            else:
                answer = run_codex(prompt, timeout=self._timeout)
        except CodexCLIError as exc:
            error_kind = (
                "vibi_authentication"
                if exc.kind == "authentication" and get_setting("GENIE_CODEX_HOME").strip()
                else exc.kind
            )
            self._request_state.error_kind = error_kind
            self._logger.warning("Codex conversation unavailable (%s): %s", error_kind, exc)
            return None
        self._logger.info("Codex conversation completed.")
        return LLMResponse(
            text=answer, provider_name=self.provider_name, model_name="codex-cli",
            confidence_score=0.8, metadata={"provider": "codex-cli"},
        )
