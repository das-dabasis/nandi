"""Public activity extracted from Codex JSONL without model reasoning."""

from __future__ import annotations

from typing import Any


def public_codex_event(raw: dict[str, Any]) -> dict[str, object] | None:
    event_type = raw.get("type")
    item = raw.get("item") if isinstance(raw.get("item"), dict) else {}
    item_type = item.get("type")
    if event_type == "turn.started":
        return {"kind": "activity", "summary": "Codex is processing the project request", "details": {}}
    if event_type in {"item.started", "item.completed"} and item_type in {"mcp_tool_call", "web_search"}:
        name = str(item.get("tool") or item.get("type"))
        return {"kind": "activity", "summary": ("Starting " if event_type == "item.started" else "Finished ") + name, "details": {}}

    if event_type == "item.completed" and item_type == "agent_message":
        text = str(item.get("text") or "").strip()
        if text:
            return {"kind": "assistant_message", "summary": text[:12000], "details": {}}

    if event_type == "thread.started":
        return {
            "kind": "codex_session", "summary": "Codex session started",
            "details": {"thread_id": str(raw.get("thread_id", ""))},
        }
    if event_type == "item.started" and item_type == "command_execution":
        command = str(item.get("command", ""))[:500]
        return {"kind": "command", "summary": command or "Command started", "details": {"command": command}}
    if event_type == "item.completed" and item_type == "command_execution":
        command = str(item.get("command", ""))[:500]
        code = item.get("exit_code")
        return {
            "kind": "command_result", "summary": f"Command finished (exit {code})",
            "details": {"command": command, "exit_code": code,
                        "output": str(item.get("aggregated_output", ""))[-4000:]},
        }
    if event_type == "item.completed" and item_type == "file_change":
        changes = item.get("changes") if isinstance(item.get("changes"), list) else []
        paths = [str(change.get("path", "")) for change in changes if isinstance(change, dict)]
        return {
            "kind": "files_changed",
            "summary": ", ".join(paths[:8]) or "Files changed",
            "details": {"paths": paths},
        }
    if event_type == "turn.completed":
        usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else {}
        summary = "Codex turn completed"
        if usage:
            summary += f" · {usage.get('input_tokens', 0)} input / {usage.get('output_tokens', 0)} output tokens"
        return {"kind": "codex_complete", "summary": summary, "details": {"usage": usage}}
    if event_type in {"turn.failed", "error"}:
        error = raw.get("error") or raw.get("message")
        message = error.get("message", "") if isinstance(error, dict) else str(error or "")
        if event_type == "error" and str(message).lower().startswith("reconnecting"):
            return {"kind": "activity", "summary": "Provider connection interrupted; Codex is retrying", "details": {}}
        return {"kind": "error", "summary": str(message)[:500] or "Codex reported an error", "details": {}}
    return None
