"""Adapter for an external OpenClaw-style action gateway."""

from __future__ import annotations

import logging
import os
import re

import requests

from .base_action import ActionRequest, ActionResult, AssistantAction
from ..config import get_setting


class OpenClawAdapter(AssistantAction):
    """Adapter that forwards explicit action requests to an OpenClaw-like gateway."""

    tool_name = "openclaw_adapter"

    def __init__(self, *, logger: logging.Logger, endpoint: str | None = None) -> None:
        self._logger = logger
        self._endpoint = endpoint or get_setting("GENIE_OPENCLAW_ENDPOINT").strip()

    def supports(self, request: ActionRequest) -> bool:
        if not self._endpoint:
            return False
        return bool(re.search(r"\bopenclaw\b", request.user_text.strip(), re.IGNORECASE))

    def execute(self, request: ActionRequest) -> ActionResult:
        payload = {
            "session_id": request.session_id,
            "turn_id": request.turn_id,
            "user_text": request.user_text,
            "preferred_language": request.preferred_language,
        }
        try:
            response = requests.post(self._endpoint, json=payload, timeout=30)
            response.raise_for_status()
            data = response.json()
        except Exception as exc:
            self._logger.info("OpenClaw adapter failed: %s", exc)
            return ActionResult(
                tool_name=self.tool_name,
                output_text=f"OpenClaw adapter failed: {exc}",
                status="error",
                input_payload=payload,
                output_payload={"error": str(exc)},
            )

        output_text = str(data.get("output_text", data)).strip()
        return ActionResult(
            tool_name=self.tool_name,
            output_text=output_text,
            status=str(data.get("status", "success")),
            input_payload=payload,
            output_payload=data if isinstance(data, dict) else {"raw": output_text},
        )
