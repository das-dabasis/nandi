"""File inspection action for reading and listing files."""

from __future__ import annotations

from pathlib import Path
import re

from .base_action import ActionRequest, ActionResult, AssistantAction


class FileAction(AssistantAction):
    """File-system inspection action for assistant requests."""

    tool_name = "file_action"

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir

    def supports(self, request: ActionRequest) -> bool:
        text = request.user_text.strip().lower()
        return bool(
            re.search(r"\b(read|show|open)\s+file\b", text)
            or re.search(r"\b(find|list)\s+files?\b", text)
        )

    def execute(self, request: ActionRequest) -> ActionResult:
        lowered = request.user_text.strip().lower()
        if re.search(r"\b(find|list)\s+files?\b", lowered):
            return self._list_files(request)
        return self._read_file(request)

    def _read_file(self, request: ActionRequest) -> ActionResult:
        match = re.search(r"\b(?:read|show|open)\s+file\s+(?P<path>.+)$", request.user_text.strip(), re.IGNORECASE)
        path_text = match.group("path").strip() if match else ""
        path = self._resolve_path(path_text)
        if path is None or not path.is_file():
            return ActionResult(
                tool_name=self.tool_name,
                output_text=f"File not found: {path_text}",
                status="error",
                input_payload={"path": path_text},
                output_payload={"error": "file_not_found"},
            )

        content = path.read_text(encoding="utf-8", errors="replace")
        preview = content if len(content) <= 2400 else content[:2397].rstrip() + "..."
        return ActionResult(
            tool_name=self.tool_name,
            output_text=f"Contents of {path}:\n{preview}",
            status="success",
            input_payload={"path": str(path)},
            output_payload={"path": str(path), "preview_length": len(preview)},
        )

    def _list_files(self, request: ActionRequest) -> ActionResult:
        match = re.search(r"\b(?:find|list)\s+files?\s+(?P<pattern>.+)$", request.user_text.strip(), re.IGNORECASE)
        pattern = match.group("pattern").strip() if match else "*"
        files = sorted(self._base_dir.rglob(pattern))[:25]
        output = "\n".join(str(path) for path in files) if files else f"No files matched pattern: {pattern}"
        return ActionResult(
            tool_name=self.tool_name,
            output_text=output,
            status="success" if files else "empty",
            input_payload={"pattern": pattern},
            output_payload={"count": len(files)},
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
