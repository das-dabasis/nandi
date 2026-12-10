"""Grounded Development queue access for Genie conversations."""

from __future__ import annotations

import re

from .tasks import DevelopmentTasks


class DevelopmentTaskConversation:
    def __init__(self, tasks: DevelopmentTasks | None) -> None:
        self._tasks = tasks

    def snapshot(self) -> str:
        if self._tasks is None:
            return "Development task access is unavailable."
        try:
            tasks = self._tasks.list(include_archived=True)
        except Exception as exc:
            return f"Development task access is unavailable: {exc}"
        if not tasks:
            return "Development queue is empty."
        lines = ["Current Development queue (live database state):"]
        for task in tasks:
            lines.append(
                f"{task['id']} | {task['title']} | {task['status']}"
                f"{' | archived' if task['archived_at'] else ''} | project {task['project_id']}"
                f" | priority {task['priority']} | next: {task['next_step']}"
            )
        return "\n".join(lines)

    def respond(self, request: str) -> str | None:
        text = request.strip()
        queue_request = re.search(
            r"(?:^|\b(?:show|list|what(?:'s| is)|current|read|check)\s+)"
            r"(?:the\s+)?development\s+(?:task\s+)?queue\b"
            r"|^development tasks?(?:\s+queue)?\s*\??$",
            text, re.I,
        )
        detail_request = re.search(
            r"^(?:show|read|check|status|progress|results|details)(?:\s+(?:of|for))?\s+"
            r"development task\s+[^\s?]+|^development task\s+[^\s?]+(?:\s+.*)?$",
            text, re.I,
        )
        action_request = re.match(
            r"^(?:add|create|plan|approve|defer|pause|resume|cancel|archive|restore|verify|rename|move)\s+"
            r"(?:a\s+)?development task\b", text, re.I,
        )
        if not (queue_request or detail_request or action_request):
            return None
        if self._tasks is None:
            return "Development task access is unavailable."
        try:
            return self._respond(text)
        except (OSError, ValueError, RuntimeError) as exc:
            return f"Development task request could not be completed: {exc}"
        except Exception as exc:
            return f"Development task access is unavailable: {exc}"

    def _respond(self, text: str) -> str:
        create = re.match(r"(?:add|create|plan)\s+(?:a\s+)?development task\s*:\s*(.+)", text, re.I | re.S)
        if create:
            task_id = self._tasks.create(goal=create.group(1), project_id="genie", source_conversation=text)
            return f"Development task saved as an idea; approval is required before it can run.\n{self._detail(task_id)}"

        action = re.match(
            r"(?:(approve|defer|pause|resume|cancel|archive|restore|verify|rename|move)\s+)"
            r"(?:development task|task)\s+([^\s:]+)(?:\s+(.*))?$",
            text, re.I | re.S,
        )
        if action is None:
            action = re.match(
                r"development task\s+([^\s:]+)\s+"
                r"(approve|defer|pause|resume|cancel|archive|restore|verify|rename|move)"
                r"(?:\s+(.*))?$", text, re.I | re.S,
            )
            if action:
                task_ref, command, argument = action.groups()
            else:
                task_ref = command = argument = None
        else:
            command, task_ref, argument = action.groups()
        if command:
            task_id = self._resolve(task_ref)
            command = command.lower()
            argument = (argument or "").strip()
            if command == "rename":
                self._tasks.rename(task_id, argument.removeprefix("to "))
            elif command == "move":
                if argument.lower() not in {"up", "down"}:
                    raise ValueError("Move requires 'up' or 'down'.")
                self._tasks.move(task_id, -1 if argument.lower() == "up" else 1)
            elif command == "verify":
                self._tasks.transition(task_id, "verify", verified_results=argument.removeprefix("with results "))
            else:
                if command == "pause" and self._tasks.get(task_id)["status"] == "running":
                    raise ValueError("Stop the active run in Development to pause it safely.")
                self._tasks.transition(task_id, command)
            return f"Development task action '{command}' recorded.\n{self._detail(task_id)}"

        detail = re.search(r"\bdevelopment task\s+([^\s?]+)", text, re.I)
        if detail and detail.group(1).lower() not in {"queue", "list", "status", "history"}:
            return self._detail(self._resolve(detail.group(1)))
        return self.snapshot()

    def _resolve(self, reference: str) -> str:
        tasks = self._tasks.list(include_archived=True)
        matches = [task for task in tasks if task["id"].lower().startswith(reference.lower())]
        if len(matches) != 1:
            raise ValueError("Task ID was not found or is ambiguous; use the ID shown in the queue.")
        return matches[0]["id"]

    def _detail(self, task_id: str) -> str:
        task = self._tasks.get(task_id)
        if task is None:
            raise ValueError("Task was not found.")
        history = self._tasks.sessions(task_id)
        fields = ("id", "title", "project_id", "goal", "criteria", "status", "priority",
                  "necessity", "expected_value", "urgency", "effort", "estimated_tokens",
                  "dependencies", "position", "next_step", "blockers", "verified_results",
                  "archived_at", "updated_at")
        lines = ["Development task:", *(f"{key}: {task[key]}" for key in fields)]
        for session in history[:3]:
            lines.append(
                f"Session {session['id']}: {session['status']} | started {session['started_at']}"
                f" | investigated: {session['investigated']} | changes: {session['changes']}"
                f" | tests: {session['tests']} | blockers: {session['blockers']}"
                f" | next: {session['next_step']} | result: {session['result']}"
            )
        return "\n".join(lines)
