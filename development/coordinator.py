"""Route project development turns to conversation, inspection, or changes."""

from __future__ import annotations

from dataclasses import dataclass
import re
import threading
from typing import Callable, Sequence

from ..evolution import EvolutionEngine
from ..llm.codex_provider import CodexCLIError, run_codex
from .project_change import ProjectChangeEngine
from .store import DevelopmentEvent, DevelopmentStore, DevelopmentWork, ProjectRecord


ActivityCallback = Callable[[DevelopmentEvent], None]


_WORK_FOLLOWUP = re.compile(
    r"^(?:please\s+)?(?:start|begin)\s+(?:working(?:\s+(?:on|with))?|building|implementing)\s+"
    r"(?:that|this|it|the\s+(?:feature|change))\b",
)

_SHORT_RUN = re.compile(r"^(?:please\s+)?(?:run|do it|do that|do this|go ahead)[.! ]*$")
_ACCESS_BLOCKER = re.compile(r"\b(?:write access|permission|outside (?:the|this) (?:workspace|scope)|blocked)\b", re.I)
_INSPECTION_BLOCKED = re.compile(
    r"(?:could not|couldn['’]t|unable to) inspect.{0,240}(?:blocked|denied|filesystem policy)",
    re.IGNORECASE | re.DOTALL,
)


def _work_status(work: DevelopmentWork) -> str:
    if work.route == "inspection" and work.status == "completed" and _INSPECTION_BLOCKED.search(work.result_summary):
        return "failed"
    return work.status


@dataclass(frozen=True, slots=True)
class DevelopmentOutcome:
    route: str
    answer: str
    success: bool
    metadata: dict[str, object]


def classify_development_request(text: str, prior_turns: Sequence[object] = ()) -> str:
    """Keep simple chat local; choose inspection unless a change is requested."""
    normalized = text.strip().lower()
    if normalized.startswith('implement this approved development task in one bounded session.'):
        return 'change'
    if not normalized:
        return "conversation"
    if re.fullmatch(
        r"what (?:would|should|could) (?:be )?the name of (?:this|that) prompt[?.! ]*",
        normalized,
    ):
        return "conversation"
    if re.fullmatch(r"(?:what(?:'s| is) (?:the )?)?next step[?.! ]*", normalized):
        return "next_step"
    if _SHORT_RUN.fullmatch(normalized):
        recent = prior_turns[-8:]
        assistant = next((str(getattr(turn, "text", "")) for turn in reversed(recent)
                          if getattr(turn, "speaker", "") == "assistant"), "")
        if _ACCESS_BLOCKER.search(assistant):
            return "next_step"
        return "change" if any(
            getattr(turn, "speaker", "") == "user"
            and classify_development_request(str(getattr(turn, "text", ""))) == "change"
            for turn in recent
        ) else "conversation"
    if _WORK_FOLLOWUP.match(normalized):
        has_user_context = any(
            getattr(turn, "speaker", "") == "user"
            and len(str(getattr(turn, "text", "")).split()) >= 3
            for turn in prior_turns[-8:]
        )
        has_proposal = any(
            getattr(turn, "speaker", "") == "assistant"
            and re.search(r"\b(?:feature|change|implement|build|fix|add|button|code|edit|refactor|improv)\w*\b",
                          str(getattr(turn, "text", "")).lower())
            for turn in prior_turns[-8:]
        )
        return "change" if has_user_context and has_proposal else "conversation"
    if re.fullmatch(
        r"(?:where are we|where did we leave off|(?:what(?:'s| is) the )?"
        r"(?:development )?(?:status|progress))(?:[?.! ]*)", normalized,
    ):
        return "status"
    if re.search(
        r"\b(?:go to|open|show|browse|see|view|find)\b.{0,40}\b(?:previous|past|earlier|old)?\s*"
        r"(?:development\s+)?(?:history|chats?|conversations?)\b",
        normalized,
    ) or re.search(r"\b(?:previous|earlier)\s+(?:chat|conversation|history)\b", normalized):
        return "history"
    if re.match(r"^(?:did|have|has)\b", normalized) and not re.search(
        r"\?\s*(?:please\s+)?(?:fix|improve|change|implement|update|modify)\b",
        normalized,
    ):
        if not re.search(r"\b(?:files?|folders?|readme|agents?\.md|adent\.md)\b", normalized):
            return "conversation"
    if re.search(r"\b(continue|finish|resume)\b.{0,50}\b(development|work|feature|fix|change)\b", normalized):
        for turn in reversed(prior_turns):
            if getattr(turn, "speaker", "") == "user":
                previous = classify_development_request(str(getattr(turn, "text", "")))
                return "change" if previous == "change" else "inspection"
        return "inspection"
    if re.match(r"^(how|why|what|which)\b", normalized) and not re.search(
        r"\band\s+(?:then\s+)?(fix|improve|change|implement)\b", normalized,
    ):
        return "inspection"
    if re.search(r"\b(?:i|we)\s+(?:want|need|would like)\b", normalized) and not re.search(
        r"\b(?:want|need|would like)\s+(?:to\s+)?(?:know|understand|discuss|talk|ask|think)\b",
        normalized,
    ) and re.search(r"\b(?:button|menu|control|feature|setting|option|layout|window)\b", normalized):
        return "change"
    if re.search(r"\b(?:make|enable|allow)\b.{0,60}\b(?:edit|write|modify)\b", normalized):
        return "change"
    if re.search(r"\b(fix|fixed|improve|refactor|implement|add|build|create|develop|developed|devlop|devloped|devlopment|modify|change|update|remove|move|upgrade)\b", normalized):
        return "change"
    if re.search(
        r"\b(inspect|analyze|analyse|review|explain|investigate|debug|search|find|read|look at|figure out|open)\b",
        normalized,
    ) or re.search(r"\b(architecture|codebase|source code|repository|project files)\b", normalized):
        return "inspection"
    if re.search(r"\b[\w-]+\.(?:md|py|qml|json|toml|txt|js|ts|yaml|yml)\b", normalized) or re.search(
        r"\b(?:is|are) there\b|\b(?:files?|folders?|directories|readme|instructions)\b", normalized,
    ):
        return "inspection"
    return "conversation"


class DevelopmentCoordinator:
    def __init__(
        self, store: DevelopmentStore, self_engine: EvolutionEngine,
        project_engine: ProjectChangeEngine | None = None,
    ) -> None:
        self._store = store
        self._self_engine = self_engine
        self._project_engine = project_engine

    def conversation_context(
        self, project_id: str, session_id: str, request: str,
        prior_turns: Sequence[object],
    ) -> str:
        project = self._store.get_project(project_id)
        project_name = project.name if project is not None else project_id
        recent = "\n".join(
            f"{getattr(turn, 'speaker', 'user')}: {str(getattr(turn, 'text', ''))[:1200]}"
            for turn in prior_turns[-8:]
        )
        recalled = self._store.relevant_turns(project_id, request, exclude_session_id=session_id)
        latest = self._store.latest_work(project_id)
        progress = (
            f"{latest.route} {_work_status(latest)}: {latest.request[:500]}. "
            f"Result: {latest.result_summary[:500] or '(no result recorded)'}"
            if latest is not None else "(none recorded)"
        )
        return (
            f"Current interface: Nandi Development chat. Selected project: {project_name}.\n"
            f"Selected project root: {project.path if project else '(unavailable)'}.\n"
            f"Current Development conversation:\n{recent or '(none)'}\n"
            f"Relevant earlier chats for this project (may be outdated):\n"
            f"{chr(10).join(recalled) or '(none)'}\n"
            f"Latest recorded development work for this project: {progress}"
        )

    def handle(
        self, *, session_id: str, project_id: str, request: str,
        prior_turns: Sequence[object] = (), on_activity: ActivityCallback | None = None,
        cancel_event: threading.Event | None = None,
        run_conversation: bool = False,
    ) -> DevelopmentOutcome | None:
        route = classify_development_request(request, prior_turns)
        if route == "conversation":
            if not run_conversation:
                return None
            route = "inspection"
        project = self._store.get_project(project_id)
        if project is None or not project.path.is_dir():
            return DevelopmentOutcome(route, "The selected project directory is unavailable.", False, {})
        allowed_roots = self._store.allowed_roots
        if allowed_roots is not None and project.path.resolve() not in allowed_roots:
            return DevelopmentOutcome(route, "Development is limited to Nandi and KamaSutra.", False, {})
        if route == "status":
            latest = self._store.latest_work(project.id)
            if latest is None:
                answer = "No work record is available for this project. Earlier chats may still be available in Development history."
            else:
                state = "started; no result was recorded" if latest.status == "running" else _work_status(latest)
                answer = (
                    f"Latest {latest.route} work ({state}): {latest.request[:500]}\n"
                    f"Result: {latest.result_summary[:1000] or 'No result recorded.'}"
                )
            return DevelopmentOutcome("status", answer, True, {"project_id": project.id})
        if route == "next_step":
            latest = self._store.latest_work(project.id)
            recent_reply = next((str(getattr(turn, "text", "")) for turn in reversed(prior_turns[-8:])
                                 if getattr(turn, "speaker", "") == "assistant"), "")
            if latest is None:
                answer = (
                    "No Development work result is recorded for this project. "
                    + (f"The previous reply reported an access blocker: {recent_reply[:500]} "
                       "Resolve that access before rerunning."
                       if _ACCESS_BLOCKER.search(recent_reply) else "Specify the change to run.")
                )
            elif latest.status == "running":
                answer = "The latest Development run has no recorded result yet. Check its status before starting more work."
            elif _work_status(latest) == "completed":
                answer = f"Latest completed work: {latest.result_summary or 'No result recorded.'}"
            else:
                answer = (
                    f"The latest Development run is {_work_status(latest)}. "
                    f"Recorded result: {latest.result_summary or 'No result recorded.'} "
                    + ("Resolve its blocker before rerunning; the selected project and write access "
                       "must cover every destination in the request."
                       if _ACCESS_BLOCKER.search(latest.result_summary) else
                       "Review the recorded failure before rerunning.")
                )
            return DevelopmentOutcome("next_step", answer, True, {"project_id": project.id})

        def publish(kind: str, summary: str, details: dict[str, object] | None = None) -> None:
            event = self._store.add_event(session_id, project.id, kind, summary, details)
            if on_activity is not None:
                on_activity(event)

        publish("request", f"{route.title()} request for {project.name}", {"project_path": str(project.path)})
        if route == "history":
            earlier = self._store.recent_conversations(project.id, exclude_session_id=session_id)
            listing = "\n".join(f"- {title} ({when})" for title, when in earlier)
            answer = (
                f"Opened Development history for {project.name}. Recent conversations:\n{listing}"
                if earlier else f"Opened Development history for {project.name}. No earlier Development chats are stored for this project."
            )
            publish("result", "Development history opened", {"conversation_count": len(earlier)})
            return DevelopmentOutcome("history", answer, True, {"project_id": project.id})
        previous_work = self._store.latest_work(project.id)
        work = self._store.start_work(session_id, project.id, request, route)

        def complete(outcome: DevelopmentOutcome) -> DevelopmentOutcome:
            self._store.finish_work(work.id, success=outcome.success, summary=outcome.answer,
                                    cancelled=bool(cancel_event and cancel_event.is_set()))
            return outcome

        if route == "inspection":
            try:
                return complete(self._inspect(
                    project, session_id, request, prior_turns, publish, previous_work, cancel_event,
                ))
            except Exception as exc:
                self._store.finish_work(work.id, success=False, summary=f"Inspection failed: {exc}")
                raise
        from .access import full_access_enabled
        if not full_access_enabled():
            message = "Development is in Read-only mode. Select Full access in Development to make code changes."
            publish("limitation", message)
            return complete(DevelopmentOutcome("change", message, False, {}))
        if project.is_genie:
            publish("checkpoint", "Preparing a Genie source checkpoint")
            change_request = (
                f"Implement the feature discussed in the recent Development conversation. "
                f"The user's follow-up is: {request}"
                if _WORK_FOLLOWUP.match(request.strip().lower()) else request
            )
            try:
                result = self._self_engine.run(
                    change_request, explicit=True, prior_turns=tuple(prior_turns),
                    cancel_event=cancel_event,
                    on_event=lambda event: publish(
                        str(event.get("kind", "activity")), str(event.get("summary", "")),
                        event.get("details") if isinstance(event.get("details"), dict) else {},
                    ),
                )
            except Exception as exc:
                self._store.finish_work(work.id, success=False, summary=f"Genie change failed: {exc}")
                raise
            if cancel_event is not None and cancel_event.is_set():
                return complete(DevelopmentOutcome("change", "Development run stopped.", False, {}))
            publish(
                "result", "Genie change completed" if result.success else "Genie change failed",
                {"success": result.success, "changed_files": list(result.changed_files),
                 "checkpoint": str(result.checkpoint) if result.checkpoint else ""},
            )
            return complete(DevelopmentOutcome(
                "change", result.message, result.success,
                {"changed_files": list(result.changed_files), "restart_required": result.restart_required,
                 "checkpoint": str(result.checkpoint) if result.checkpoint else None},
            ))
        if self._project_engine is None:
            message = "Project editing is unavailable in this Genie configuration."
            publish("limitation", message)
            return complete(DevelopmentOutcome("change", message, False, {"project_id": project.id}))
        try:
            result = self._project_engine.run(
                project,
                (f"Implement the feature discussed in the recent Development conversation. "
                 f"The user's follow-up is: {request}")
                if _WORK_FOLLOWUP.match(request.strip().lower()) else request,
                tuple(prior_turns),
                cancel_event=cancel_event,
                on_event=lambda event: publish(
                    str(event.get("kind", "activity")), str(event.get("summary", "")),
                    event.get("details") if isinstance(event.get("details"), dict) else {},
                ),
            )
        except Exception as exc:
            self._store.finish_work(work.id, success=False, summary=f"Project change failed: {exc}")
            raise
        if cancel_event is not None and cancel_event.is_set():
            return complete(DevelopmentOutcome("change", "Development run stopped.", False, {}))
        publish(
            "result", "Project change completed" if result.success else "Project change failed",
            {"success": result.success, "changed_files": list(result.changed_files),
             "checkpoint": str(result.checkpoint) if result.checkpoint else ""},
        )
        return complete(DevelopmentOutcome(
            "change", result.message, result.success,
            {"project_id": project.id, "changed_files": list(result.changed_files),
             "checkpoint": str(result.checkpoint) if result.checkpoint else None},
        ))

    def _inspect(
        self, project: ProjectRecord, session_id: str, request: str, prior_turns: Sequence[object],
        publish: Callable[[str, str, dict[str, object] | None], None],
        previous_work: DevelopmentWork | None,
        cancel_event: threading.Event | None,
    ) -> DevelopmentOutcome:
        context = "\n".join(
            f"{getattr(turn, 'speaker', 'user')}: {getattr(turn, 'text', '')}"
            for turn in prior_turns[-8:]
        )
        recalled = self._store.relevant_turns(project.id, request, exclude_session_id=session_id)
        progress = (
            f"{previous_work.route} {previous_work.status}: {previous_work.request[:500]}. "
            f"Result: {previous_work.result_summary[:500] or '(no result recorded)'}"
            if previous_work is not None else "(none recorded)"
        )
        prompt = (
            "Perform a read-only inspection of the selected local project. Answer the user's question "
            "with concrete evidence and file paths. Do not edit files. Do not reveal hidden reasoning. "
            "Report what you inspected, findings, uncertainties, and useful next steps.\n"
            f"Authoritative workspace root for this turn: {project.path}. The process cwd is this root. "
            "Older chat claims about paths, permissions, or failed inspection are historical and may be stale; "
            "check the current workspace before repeating them. "
            "For conversational messages, answer naturally using this project's context. "
            "For project facts or file-existence questions, use tools to verify current files. "
            "AGENTS.md is the conventional coding-agent instruction filename. When the user says "
            "agent.md or ADENT.MD, check AGENTS.md as well as the literal name and explain any correction.\n"
            f"Project: {project.name}\nRecent conversation:\n{context or '(none)'}\n"
            f"Relevant earlier project chat (may be outdated):\n{chr(10).join(recalled) or '(none)'}\n"
            f"Latest recorded work: {progress}\n"
            f"Request: {request}"
        )
        publish("plan", "Inspecting project files without making changes", {"project_path": str(project.path)})

        def on_codex_event(event: dict[str, object]) -> None:
            publish(
                str(event.get("kind", "activity")), str(event.get("summary", "")),
                event.get("details") if isinstance(event.get("details"), dict) else {},
            )

        try:
            answer = run_codex(prompt, cwd=project.path, timeout=300, on_event=on_codex_event, project_access=True,
                               **({"cancel_event": cancel_event} if cancel_event is not None else {}))
        except CodexCLIError as exc:
            if exc.kind == "cancelled":
                return DevelopmentOutcome("inspection", "Development run stopped.", False, {})
            message = f"Project inspection could not complete: {exc}"
            publish("error", message)
            return DevelopmentOutcome("inspection", message, False, {"error_kind": exc.kind})
        if _INSPECTION_BLOCKED.search(answer):
            publish("error", "Project inspection was blocked")
            return DevelopmentOutcome("inspection", answer, False, {"project_id": project.id})
        publish("result", "Project inspection completed")
        return DevelopmentOutcome("inspection", answer, True, {"project_id": project.id})
