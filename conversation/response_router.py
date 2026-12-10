"""Response routing for memory, local LLM, cloud LLM, and tools."""

from __future__ import annotations

from dataclasses import dataclass
from copy import copy
import logging

from ..actions import ActionRequest, ActionResult, ActionRouter
from ..llm import LLMProvider, LLMRequest, LLMResponse
from ..memory import MemorySearchHit
from .context_manager import AssistantContext
from .response_generator import ResponseGenerator
from ..local_models.manager import LocalModelManager


@dataclass(frozen=True, slots=True)
class RouteDecision:
    """Result of one response routing decision."""

    response_source: str
    answer_text: str
    answer_language: str
    confidence_score: float
    memory_hits: tuple[MemorySearchHit, ...]
    local_model_used: str | None
    cloud_model_used: str | None
    tool_result: ActionResult | None
    metadata: dict[str, object]


@dataclass(frozen=True)
class _PinnedOnlineAnalysis:
    router: "ResponseRouter"

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        return self.router.generate_analysis(request, model_mode="online")


class ResponseRouter:
    """Route one user turn through memory, local, cloud, then tool actions."""

    def __init__(
        self,
        *,
        generator: ResponseGenerator,
        local_provider: LLMProvider | None,
        cloud_provider: LLMProvider | None,
        action_router: ActionRouter,
        fallback_provider: LLMProvider | None = None,
        selected_provider: LLMProvider | None = None,
        local_model_manager: LocalModelManager | None = None,
    ) -> None:
        self._generator = generator
        self._local_provider = local_provider
        self._cloud_provider = cloud_provider
        self._action_router = action_router
        self._fallback_provider = fallback_provider
        self._selected_provider = selected_provider
        self._local_model_manager = local_model_manager

    def is_local_mode(self, override: str | None = None) -> bool:
        return self._local_model_manager is not None and (override or self._local_model_manager.mode) == "local"

    def default_online_analysis_provider(self):
        """Pin Genie's default online analysis path for a queued model-only job.

        Explicit provider selections are pinned by ProviderManager's caller.
        This route reuses Codex/cloud analysis without the offline fallback,
        personal memory lookup, or action routing, even if master mode changes.
        """
        pinned=copy(self)
        pinned._selected_provider=None
        return _PinnedOnlineAnalysis(pinned)

    def generate_analysis(self, request: LLMRequest, *, model_mode: str | None = None) -> LLMResponse | None:
        """Use the master model mode for a model-only report, without action routing.

        Selected providers fail closed, just like chat. The default retains its
        Codex/Ollama/cloud order. Explicit per-request online/local overrides do not
        change the master mode or fall across modes. No memory lookup occurs here.
        """
        if model_mode not in {None, "online", "local"}:
            return None
        if model_mode == "local" and self._local_model_manager is None:
            return None
        if self.is_local_mode(model_mode):
            provider = self._local_model_manager.llm_provider(logging.getLogger(__name__))
            return provider.generate(request) if provider else None
        if self._selected_provider is not None and getattr(self._selected_provider, "active_config", None) is not None:
            if model_mode == "online" and getattr(self._selected_provider.active_config, "kind", "") in {"ollama", "local"}:
                return None
            return self._selected_provider.generate(request)
        candidates = (self._local_provider, self._cloud_provider) if model_mode == "online" else (self._local_provider, self._fallback_provider, self._cloud_provider)
        for provider in candidates:
            if provider is not None:
                response = provider.generate(request)
                if response is not None:
                    return response
        return None

    def route(
        self,
        *,
        session_id: str,
        user_turn_id: str,
        user_text: str,
        preferred_language: str,
        context: AssistantContext,
        memory_hits: tuple[MemorySearchHit, ...],
        conversation_mode: str = "chat",
        model_mode: str | None = None,
    ) -> RouteDecision:
        if self.is_local_mode(model_mode) and conversation_mode != "development":
            model = self._local_model_manager.llm_provider(logging.getLogger(__name__))
            answer = self._call_provider(model, user_text, preferred_language, context, memory_hits,
                                         conversation_mode=conversation_mode)
            greeting = self._generator.greeting_answer(user_text, language=preferred_language) if answer is None else None
            failure = getattr(model, "last_error", "") or self._local_model_manager.last_error
            return RouteDecision(
                response_source="local_llm" if answer else "hybrid",
                answer_text=answer.text if answer else greeting or (
                    f"Local model unavailable: {failure}" if failure else
                    "Local model unavailable. Open Local Models to check Ollama and test the selected model."),
                answer_language=preferred_language, confidence_score=answer.confidence_score if answer else 0.0,
                memory_hits=memory_hits, local_model_used=answer.model_name if answer else None,
                cloud_model_used=None, tool_result=None,
                metadata=answer.metadata if answer else {"route_reason": "greeting" if greeting else "local_model_unavailable",
                                                        "local_error": failure},
            )
        answerable_memory = _answerable_memory_hits(memory_hits)
        if _memory_is_sufficient(answerable_memory):
            return RouteDecision(
                response_source="memory",
                answer_text=self._generator.answer_from_memory(user_text, answerable_memory, language=preferred_language),
                answer_language=preferred_language,
                confidence_score=0.84,
                memory_hits=memory_hits,
                local_model_used=None,
                cloud_model_used=None,
                tool_result=None,
                metadata={"route_reason": "memory_sufficient"},
            )

        if self._selected_provider is not None and getattr(self._selected_provider, "active_config", None) is not None:
            selected_response = self._call_provider(self._selected_provider, user_text, preferred_language,
                                                    context, memory_hits, conversation_mode=conversation_mode)
            if selected_response is not None:
                return RouteDecision(
                    response_source="cloud_llm", answer_text=selected_response.text,
                    answer_language=preferred_language, confidence_score=selected_response.confidence_score,
                    memory_hits=memory_hits, local_model_used=None,
                    cloud_model_used=selected_response.model_name, tool_result=None,
                    metadata=selected_response.metadata,
                )
            return RouteDecision(
                response_source="hybrid", answer_text="The selected AI provider is unavailable. Check its connection in Settings.",
                answer_language=preferred_language, confidence_score=0.0, memory_hits=memory_hits,
                local_model_used=None, cloud_model_used=None, tool_result=None,
                metadata={"route_reason": "selected_provider_unavailable"},
            )

        local_response = self._call_provider(self._local_provider, user_text, preferred_language, context, memory_hits,
                                             conversation_mode=conversation_mode)
        if local_response is None and self._fallback_provider is not None:
            local_response = self._call_provider(self._fallback_provider, user_text, preferred_language, context, memory_hits,
                                                 conversation_mode=conversation_mode)
        if local_response is not None and local_response.confidence_score >= 0.58:
            return RouteDecision(
                response_source="local_llm",
                answer_text=local_response.text,
                answer_language=preferred_language,
                confidence_score=local_response.confidence_score,
                memory_hits=memory_hits,
                local_model_used=local_response.model_name,
                cloud_model_used=None,
                tool_result=None,
                metadata=local_response.metadata,
            )

        cloud_response = self._call_provider(
            self._cloud_provider,
            user_text,
            preferred_language,
            context,
            memory_hits,
            local_draft=local_response.text if local_response is not None else None,
            conversation_mode=conversation_mode,
        )
        if cloud_response is not None and cloud_response.confidence_score >= 0.68:
            return RouteDecision(
                response_source="cloud_llm",
                answer_text=cloud_response.text,
                answer_language=preferred_language,
                confidence_score=cloud_response.confidence_score,
                memory_hits=memory_hits,
                local_model_used=local_response.model_name if local_response is not None else None,
                cloud_model_used=cloud_response.model_name,
                tool_result=None,
                metadata=cloud_response.metadata,
            )

        tool_result = self._action_router.run(
            ActionRequest(
                session_id=session_id,
                turn_id=user_turn_id,
                user_text=user_text,
                preferred_language=preferred_language,
            )
        )
        if tool_result is not None:
            response_source = "hybrid" if memory_hits or local_response or cloud_response else "tool_action"
            return RouteDecision(
                response_source=response_source,
                answer_text=self._generator.answer_from_tool(tool_result, language=preferred_language),
                answer_language=preferred_language,
                confidence_score=0.72 if tool_result.status == "success" else 0.4,
                memory_hits=memory_hits,
                local_model_used=local_response.model_name if local_response is not None else None,
                cloud_model_used=cloud_response.model_name if cloud_response is not None else None,
                tool_result=tool_result,
                metadata={"tool_status": tool_result.status},
            )

        if local_response is not None:
            return RouteDecision(
                response_source="local_llm",
                answer_text=local_response.text,
                answer_language=preferred_language,
                confidence_score=local_response.confidence_score,
                memory_hits=memory_hits,
                local_model_used=local_response.model_name,
                cloud_model_used=None,
                tool_result=None,
                metadata={"route_reason": "local_fallback"},
            )

        cloud_error = getattr(self._cloud_provider, "last_error_kind", None)
        if cloud_error and cloud_error != "missing_key" and not answerable_memory:
            cloud_explanations = {
                "authentication": "OpenAI rejected the API key. Check OPENAI_API_KEY in .env.",
                "connection": "Genie could not connect to OpenAI. Check the internet connection and try again.",
                "request": "OpenAI could not complete the request. Check the configured model and API settings.",
                "invalid_response": "OpenAI returned an invalid response. Try again.",
                "empty_response": "OpenAI returned an empty response. Try again.",
            }
            explanation = cloud_explanations.get(
                cloud_error, "OpenAI could not complete the request. Check its API settings and try again."
            )
            return RouteDecision(
                response_source="hybrid", answer_text=explanation,
                answer_language=preferred_language, confidence_score=0.0,
                memory_hits=memory_hits, local_model_used=None, cloud_model_used=None,
                tool_result=None,
                metadata={"route_reason": "provider_unavailable", "provider_error": cloud_error},
            )

        codex_error = getattr(self._local_provider, "last_error_kind", None)
        if not answerable_memory and codex_error in {"quota", "authentication", "missing", "vibi_authentication"}:
            explanation = {
                "quota": "Codex CLI is connected, but its usage limit has been reached. Try again after your quota resets or start the Ollama fallback.",
                "authentication": "Codex CLI needs you to sign in. Run codex login, then restart Genie.",
                "missing": "Codex CLI was not found. Check that codex.cmd is on PATH, then restart Genie.",
                "vibi_authentication": "Vibi rejected this token. Put a Vibi API token in VNAI_KEY in .env, then restart Genie.",
            }[codex_error]
            return RouteDecision(
                response_source="hybrid", answer_text=explanation,
                answer_language=preferred_language, confidence_score=0.0,
                memory_hits=memory_hits, local_model_used=None, cloud_model_used=None,
                tool_result=None,
                metadata={"route_reason": "provider_unavailable", "provider_error": codex_error},
            )

        return RouteDecision(
            response_source="memory" if answerable_memory else "hybrid",
            answer_text=self._generator.answer_from_memory(user_text, answerable_memory, language=preferred_language)
            if answerable_memory
            else self._generator.greeting_answer(user_text, language=preferred_language)
            or self._generator.fallback_answer(language=preferred_language),
            answer_language=preferred_language,
            confidence_score=0.4 if memory_hits else 0.2,
            memory_hits=memory_hits,
            local_model_used=None,
            cloud_model_used=None,
            tool_result=None,
            metadata={"route_reason": "fallback", "fallback_kind": "memory_partial" if answerable_memory else "generator_only"},
        )

    @staticmethod
    def _call_provider(
        provider: LLMProvider | None,
        user_text: str,
        preferred_language: str,
        context: AssistantContext,
        memory_hits: tuple[MemorySearchHit, ...],
        *,
        local_draft: str | None = None,
        conversation_mode: str = "chat",
    ) -> LLMResponse | None:
        if provider is None:
            return None
        return provider.generate(
            LLMRequest(
                user_text=user_text,
                preferred_language=preferred_language,
                session_context=context.recent_turns_text,
                memory_hits=memory_hits,
                local_draft=local_draft,
                conversation_mode=conversation_mode,
            )
        )


def _memory_is_sufficient(memory_hits: tuple[MemorySearchHit, ...]) -> bool:
    knowledge_hits = _answerable_memory_hits(memory_hits)
    if not knowledge_hits:
        return False
    top_score = knowledge_hits[0].score
    return top_score >= 6.0 or (top_score >= 4.0 and len(knowledge_hits) >= 2)


def _answerable_memory_hits(memory_hits: tuple[MemorySearchHit, ...]) -> tuple[MemorySearchHit, ...]:
    return tuple(
        hit for hit in memory_hits
        if hit.source_kind == "knowledge_memory"
        and hit.metadata.get("domain") not in {"conversation", "personal"}
    )
