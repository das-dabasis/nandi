"""Local script execution action."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..providers import ProviderManager, RuntimeEnvironment

from .base_action import ActionRequest, ActionResult, AssistantAction
from ..config import get_setting


class LocalScriptAction(AssistantAction):
    """Run a local script when explicitly requested and enabled."""

    tool_name = "local_script_action"

    def __init__(self, base_dir: Path, *, runtime_environment: RuntimeEnvironment | None = None,
                 provider_manager: ProviderManager | None = None) -> None:
        self._base_dir = base_dir
        self._runtime_environment = runtime_environment
        self._provider_manager = provider_manager

    def supports(self, request: ActionRequest) -> bool:
        if get_setting("GENIE_ALLOW_SCRIPT_ACTIONS", "0").strip() != "1":
            return False
        return bool(re.search(r"\b(?:run|execute)\s+script\s+", request.user_text.strip(), re.IGNORECASE))

    def execute(self, request: ActionRequest) -> ActionResult:
        match = re.search(
            r"\b(?:run|execute)\s+script\s+(?P<path>\S+)(?:\s+(?P<args>.*))?$",
            request.user_text.strip(),
            re.IGNORECASE,
        )
        script_text = match.group("path").strip() if match else ""
        args_text = match.group("args").strip() if match and match.group("args") else ""
        path = self._resolve_path(script_text)
        if path is not None and path.name.casefold()=='genie_trading_worker.py':
            return ActionResult(tool_name=self.tool_name,status='error',
                output_text='Use the Kuberas Lotus Trading desktop controls for runtime actions.',
                input_payload={'path':script_text},output_payload={'error':'desktop_trading_controls_required'})
        if path is None or not path.is_file():
            return ActionResult(
                tool_name=self.tool_name,
                output_text=f"Script not found: {script_text}",
                status="error",
                input_payload={"path": script_text, "args": args_text},
                output_payload={"error": "script_not_found"},
            )

        if path.suffix.lower() not in {".py", ".bat", ".cmd", ".ps1"}:
            return ActionResult(
                tool_name=self.tool_name,
                output_text=f"Script type is not allowed: {path.suffix}",
                status="error",
                input_payload={"path": str(path)},
                output_payload={"error": "unsupported_script_type"},
            )

        command = self._build_command(path, args_text)
        completed = subprocess.run(
            command,
            cwd=str(self._base_dir),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=self._runtime_environment.build(self._provider_manager.active_config) if self._runtime_environment and self._provider_manager else None,
        )
        output = (completed.stdout or completed.stderr or "").strip()
        if len(output) > 2400:
            output = output[:2397].rstrip() + "..."
        status = "success" if completed.returncode == 0 else "error"
        return ActionResult(
            tool_name=self.tool_name,
            output_text=output or f"Script finished with exit code {completed.returncode}.",
            status=status,
            input_payload={"command": command},
            output_payload={"returncode": completed.returncode},
        )

    def _resolve_path(self, value: str) -> Path | None:
        if not value:
            return None
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = (self._base_dir / candidate).resolve()
        else:
            candidate = candidate.resolve()
        return candidate

    @staticmethod
    def _build_command(path: Path, args_text: str) -> list[str]:
        args = args_text.split() if args_text else []
        if path.suffix.lower() == ".py":
            return ["python", str(path), *args]
        if path.suffix.lower() == ".ps1":
            return ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(path), *args]
        return [str(path), *args]
