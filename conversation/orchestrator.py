"""Orchestrate one assistant turn end-to-end."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
import threading

from ..memory import KnowledgeMemoryDraft, MemorySearchEngine, ResponseEventDraft, ToolEventDraft
from ..services.memory_service import AssistantMemoryService
from ..evolution import EvolutionEngine, EvolutionResult, resolve_evolution_request
from ..development.coordinator import ActivityCallback, DevelopmentCoordinator
from ..development.task_conversation import DevelopmentTaskConversation
from ..development.screen_context import DevelopmentScreenContext
from ..text_quality import is_generic_fallback_text
from .context_manager import AssistantContext, ContextManager
from .response_router import ResponseRouter


_LOGGER = logging.getLogger("genie_assistant")

@dataclass(frozen=True, slots=True)
class OrchestratedTurnResult:
    """Stored artifacts from one user/assistant exchange."""

    session_id: str
    user_turn: object
    assistant_turn: object
    response_event: object
    tool_event: object | None
    response_source: str
    answer_text: str
    memory_hit_count: int


class TurnOrchestrator:
    """Process one user turn through routing and persistence."""

    def __init__(
        self,
        *,
        memory_service: AssistantMemoryService,
        memory_search: MemorySearchEngine,
        context_manager: ContextManager,
        response_router: ResponseRouter,
        evolution_engine: EvolutionEngine | None = None,
        development_coordinator: DevelopmentCoordinator | None = None,
        development_tasks: DevelopmentTaskConversation | None = None,
        development_screen: DevelopmentScreenContext | None = None,
        business_control: object | None = None,
    ) -> None:
        self._memory_service = memory_service
        self._memory_search = memory_search
        self._context_manager = context_manager
        self._response_router = response_router
        self._evolution_engine = evolution_engine
        self._development_coordinator = development_coordinator
        self._development_tasks = development_tasks
        self._development_screen = development_screen
        self._business_control = business_control
        self._lock = threading.Lock()

    def process_user_turn(
        self,
        *,
        session_id: str,
        user_text: str,
        language: str,
        user_source_type: str = "stt",
        development_mode: bool = False,
        on_development_event: ActivityCallback | None = None,
        cancel_event: threading.Event | None = None,
        model_mode: str | None = None,
    ) -> OrchestratedTurnResult:
        with self._lock:
            turns = self._memory_service.get_session_turns(session_id)
            session = self._memory_service.get_session(session_id)
            user_turn_index = len(turns) + 1
            assistant_turn_index = user_turn_index + 1
            if not turns:
                preserve_title = bool(session.metadata.get("preserve_title")) if session is not None else False
                if not preserve_title:
                    self._memory_service.update_session_title(session_id, _session_title(user_text))

            memory_hits = tuple(self._memory_search.search(user_text, limit=6))
            context = self._context_manager.build(session_id, memory_hits)
            task_reply = None
            screen_reply = self._development_screen.answer(user_text) if self._development_screen else None
            if screen_reply is None and self._development_tasks is not None:
                task_reply = self._development_tasks.respond(user_text)
                if task_reply is None and not development_mode:
                    context = AssistantContext(
                        session_id=context.session_id,
                        recent_turns_text=context.recent_turns_text + "\n\n" + self._development_tasks.snapshot(),
                        memory_summary=context.memory_summary,
                    )
            if (development_mode and task_reply is None and screen_reply is None and self._evolution_engine is None
                    and self._development_coordinator is None):
                raise RuntimeError("Development runner is unavailable.")
            if development_mode and screen_reply is None and self._development_coordinator is not None:
                # Keep Development conversation evidence within its selected project.
                memory_hits = tuple(hit for hit in memory_hits if hit.metadata.get("domain") == "personal")
                project_id = str(session.metadata.get("project_id", "genie")) if session else "genie"
                context = AssistantContext(
                    session_id=session_id,
                    recent_turns_text=self._development_coordinator.conversation_context(
                        project_id, session_id, user_text, turns,
                    ),
                    memory_summary="\n".join(f"{hit.title}: {hit.content}" for hit in memory_hits[:5]),
                )

            user_turn = self._memory_service.add_turn(
                session_id=session_id,
                speaker="user",
                text=user_text,
                language=language,
                turn_index=user_turn_index,
                source_type=user_source_type,
                metadata={},
            )
            personal_fact = _personal_fact_to_remember(user_text)
            if personal_fact:
                saved_memory = self._memory_service.add_knowledge_memory(
                    KnowledgeMemoryDraft(
                        memory_type="personal_fact", domain="personal",
                        title=_session_title(personal_fact), content=personal_fact,
                        summary=personal_fact, tags=("personal", language),
                        source_type="user", source_ref=user_turn.id,
                        importance_score=1.0,
                    )
                )
            development_outcome = None
            if development_mode and self._development_coordinator is not None and task_reply is None and screen_reply is None:
                development_outcome = self._development_coordinator.handle(
                    session_id=session_id,
                    project_id=str(session.metadata.get("project_id", "genie")) if session else "genie",
                    request=user_text, prior_turns=turns,
                    on_activity=on_development_event,
                    cancel_event=cancel_event,
                    run_conversation=True,
                )
            development_request = (
                user_text if development_mode and self._development_coordinator is None and screen_reply is None
                else resolve_evolution_request(user_text, turns) if not development_mode and self._evolution_engine
                and not self._response_router.is_local_mode(model_mode)
                else None
            )
            business_reply = self._business_control.respond(user_text) if self._business_control and not development_mode else None
            from ..services.mailbox import mailbox_reply
            mail_reply = mailbox_reply(user_text) if not development_mode else None
            if mail_reply is not None:
                from .response_router import RouteDecision

                decision = RouteDecision(
                    response_source="tool_action", answer_text=mail_reply,
                    answer_language=language, confidence_score=1.0, memory_hits=(),
                    local_model_used=None, cloud_model_used=None, tool_result=None,
                    metadata={"source": "mailbox"},
                )
            elif business_reply is not None:
                from .response_router import RouteDecision
                decision = RouteDecision(response_source="tool_action", answer_text=business_reply,
                    answer_language=language, confidence_score=1.0, memory_hits=(), local_model_used=None,
                    cloud_model_used=None, tool_result=None, metadata={"source": "atlas_business"})
            elif screen_reply is not None:
                from .response_router import RouteDecision

                decision = RouteDecision(
                    response_source="development_screen", answer_text=screen_reply,
                    answer_language=language, confidence_score=1.0,
                    memory_hits=(), local_model_used=None, cloud_model_used=None,
                    tool_result=None, metadata={"source": "development_screen"},
                )
            elif task_reply is not None:
                from .response_router import RouteDecision

                decision = RouteDecision(
                    response_source="development_tasks", answer_text=task_reply,
                    answer_language=language, confidence_score=1.0,
                    memory_hits=(), local_model_used=None, cloud_model_used=None,
                    tool_result=None, metadata={"source": "development_tasks"},
                )
            elif development_outcome is not None:
                from .response_router import RouteDecision

                decision = RouteDecision(
                    response_source=f"development_{development_outcome.route}",
                    answer_text=development_outcome.answer,
                    answer_language=language,
                    confidence_score=0.8 if development_outcome.success else 0.2,
                    memory_hits=memory_hits, local_model_used=None, cloud_model_used=None,
                    tool_result=None,
                    metadata={"success": development_outcome.success, **development_outcome.metadata},
                )
            elif development_request is not None:
                from .response_router import RouteDecision

                try:
                    if development_mode:
                        evolution = self._evolution_engine.run(
                            development_request, explicit=True, prior_turns=tuple(turns),
                        )
                    else:
                        evolution = self._evolution_engine.run(development_request)
                except Exception as exc:
                    evolution = EvolutionResult(False, f"Genie development could not complete: {exc}")
                decision = RouteDecision(
                    response_source="evolution", answer_text=evolution.message,
                    answer_language=language, confidence_score=0.8 if evolution.success else 0.2,
                    memory_hits=memory_hits, local_model_used=None, cloud_model_used=None,
                    tool_result=None,
                    metadata={"success": evolution.success, "restart_required": evolution.restart_required,
                              "changed_files": list(evolution.changed_files),
                              "checkpoint": str(evolution.checkpoint) if evolution.checkpoint else None},
                )
            elif personal_fact:
                from .response_router import RouteDecision

                decision = RouteDecision(
                    response_source="memory",
                    answer_text="I'll remember that." if not language.startswith("bn") else "\u0986\u09ae\u09bf \u098f\u099f\u09be \u09ae\u09a8\u09c7 \u09b0\u09be\u0996\u09ac\u0964",
                    answer_language=language, confidence_score=1.0,
                    memory_hits=memory_hits, local_model_used=None, cloud_model_used=None,
                    tool_result=None, metadata={"saved_memory_id": saved_memory.id},
                )
            else:
                decision = self._response_router.route(
                    session_id=session_id,
                    user_turn_id=user_turn.id,
                    user_text=user_text,
                    preferred_language=language,
                    context=context,
                    memory_hits=memory_hits,
                    conversation_mode="development" if development_mode else "chat",
                    model_mode=model_mode,
                )

            if development_mode and cancel_event is not None and cancel_event.is_set():
                from .response_router import RouteDecision

                decision = RouteDecision(
                    response_source="development_cancelled", answer_text="Development run stopped.",
                    answer_language=language, confidence_score=0.0, memory_hits=(),
                    local_model_used=None, cloud_model_used=None, tool_result=None,
                    metadata={"cancelled": True},
                )

            model_used = decision.cloud_model_used or decision.local_model_used
            _LOGGER.info(
                "Assistant response selected. source=%s model=%s",
                decision.response_source, model_used or "none",
            )

            assistant_turn = self._memory_service.add_turn(
                session_id=session_id,
                speaker="assistant",
                text=decision.answer_text,
                language=decision.answer_language,
                turn_index=assistant_turn_index,
                source_type=decision.response_source,
                metadata={
                    "response_source": decision.response_source,
                    "memory_hit_ids": [hit.record_id for hit in decision.memory_hits],
                    "model_used": model_used,
                },
            )
            response_event = self._memory_service.add_response_event(
                ResponseEventDraft(
                    session_id=session_id,
                    user_turn_id=user_turn.id,
                    assistant_turn_id=assistant_turn.id,
                    response_source=decision.response_source,
                    memory_hit_count=len(decision.memory_hits),
                    local_model_used=decision.local_model_used,
                    cloud_model_used=decision.cloud_model_used,
                    tool_used=decision.tool_result.tool_name if decision.tool_result else None,
                    confidence_score=decision.confidence_score,
                    metadata=decision.metadata,
                )
            )
            tool_event = None
            if decision.tool_result is not None:
                tool_event = self._memory_service.add_tool_event(
                    ToolEventDraft(
                        session_id=session_id,
                        turn_id=user_turn.id,
                        tool_name=decision.tool_result.tool_name,
                        input_payload=decision.tool_result.input_payload,
                        output_payload=decision.tool_result.output_payload,
                        status=decision.tool_result.status,
                    )
                )

            if _should_promote_to_knowledge_memory(decision):
                self._memory_service.add_knowledge_memory(
                    KnowledgeMemoryDraft(
                        memory_type="assistant_reply",
                        domain="conversation",
                        title=_session_title(user_text),
                        content=decision.answer_text,
                        summary=_summary(decision.answer_text),
                        tags=(
                            "conversation",
                            language,
                            decision.response_source,
                        ),
                        source_type=decision.response_source,
                        source_ref=assistant_turn.id,
                        importance_score=max(0.35, min(1.0, decision.confidence_score)),
                    )
                )

            return OrchestratedTurnResult(
                session_id=session_id,
                user_turn=user_turn,
                assistant_turn=assistant_turn,
                response_event=response_event,
                tool_event=tool_event,
                response_source=decision.response_source,
                answer_text=decision.answer_text,
                memory_hit_count=len(decision.memory_hits),
            )


def _session_title(value: str) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= 60:
        return compact
    return compact[:57].rstrip() + "..."


def _personal_fact_to_remember(text: str) -> str | None:
    match = re.match(r"^(?:(?:hey\s+)?(?:genie|nandi)[,!:]?\s*)?(?:please\s+)?remember(?:\s+that)?\s+(.+)$", text.strip(), re.I | re.S)
    if match is None:
        return None
    fact = " ".join(match.group(1).split()).strip(" .")
    if fact.lower().startswith("to "):
        return None
    return fact[:500] if fact else None


def _summary(value: str) -> str:
    compact = " ".join(part.strip() for part in value.splitlines() if part.strip())
    if len(compact) <= 220:
        return compact
    return compact[:217].rstrip() + "..."


def _should_promote_to_knowledge_memory(decision) -> bool:  # noqa: ANN001
    if not decision.answer_text.strip():
        return False
    if is_generic_fallback_text(decision.answer_text):
        return False
    if decision.response_source in {"memory", "hybrid"}:
        return False
    if decision.response_source == "evolution":
        return False
    if decision.response_source in {"development_tasks", "development_screen"}:
        return False
    if decision.response_source == "local_llm" and decision.local_model_used is None:
        return False
    if decision.confidence_score < 0.55:
        return False
    return True
