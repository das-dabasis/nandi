import unittest
from unittest.mock import Mock

from genie_assistant.actions import ActionResult, ActionRouter, AssistantAction
from genie_assistant.conversation import AssistantContext, ResponseGenerator, ResponseRouter
from genie_assistant.llm import LLMProvider, LLMRequest, LLMResponse
from genie_assistant.memory import MemorySearchHit


class _StubProvider(LLMProvider):
    provider_name = "stub"

    def __init__(self, response: LLMResponse | None) -> None:
        self._response = response

    def generate(self, request: LLMRequest) -> LLMResponse | None:
        del request
        return self._response


class _StubAction(AssistantAction):
    tool_name = "stub_action"

    def __init__(self, supported: bool, result: ActionResult | None) -> None:
        self._supported = supported
        self._result = result

    def supports(self, request) -> bool:  # noqa: ANN001
        del request
        return self._supported

    def execute(self, request) -> ActionResult:  # noqa: ANN001
        del request
        return self._result  # type: ignore[return-value]


class GenieAssistantRoutingTests(unittest.TestCase):
    def test_local_mode_answers_simple_greeting_without_a_model(self):
        manager = Mock(mode="local")
        manager.llm_provider.return_value = None
        online = Mock()
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=online,
            fallback_provider=online, cloud_provider=online,
            action_router=ActionRouter(actions=()), local_model_manager=manager,
        )

        decision = router.route(
            session_id="session-001", user_turn_id="turn-001", user_text="hi",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )

        self.assertEqual(decision.answer_text, "Hi, I'm Nandi. What would you like to accomplish?")
        self.assertEqual(decision.metadata["route_reason"], "greeting")
        online.generate.assert_not_called()

    def test_online_mode_answers_simple_greeting_when_providers_are_unavailable(self):
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=None, cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )

        decision = router.route(
            session_id="session-001", user_turn_id="turn-001", user_text="Hello, Nandi!",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )

        self.assertEqual(decision.answer_text, "Hi, I'm Nandi. What would you like to accomplish?")

    def test_greeting_fallback_does_not_answer_substantive_question(self):
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=None, cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )

        decision = router.route(
            session_id="session-001", user_turn_id="turn-001", user_text="Hi, explain risk",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )

        self.assertNotIn("What would you like to accomplish", decision.answer_text)

    def test_old_conversation_answer_is_context_not_a_direct_reply(self):
        old_answer = MemorySearchHit(
            source_kind="knowledge_memory", record_id="old-answer",
            title="Can you", content="What do you need to record?",
            language="en", score=20.0, metadata={"domain": "conversation"},
        )
        router = ResponseRouter(
            generator=ResponseGenerator(),
            local_provider=_StubProvider(LLMResponse(
                text="A relevant new reply.", provider_name="codex", model_name="codex-cli",
                confidence_score=0.8, metadata={},
            )),
            cloud_provider=None, action_router=ActionRouter(actions=()),
        )
        decision = router.route(
            session_id="session-001", user_turn_id="turn-001",
            user_text="Can you help?", preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(old_answer,),
        )
        self.assertEqual(decision.answer_text, "A relevant new reply.")
        self.assertEqual(decision.response_source, "local_llm")

    def test_direct_research_memory_does_not_repeat_neighboring_chat(self):
        chat = MemorySearchHit(
            source_kind="knowledge_memory", record_id="chat", title="Chat",
            content="Unrelated old answer.", language="en", score=20.0,
            metadata={"domain": "conversation"},
        )
        research = MemorySearchHit(
            source_kind="knowledge_memory", record_id="research", title="Research",
            content="Liquidity sweeps can precede reversals.", language="en", score=8.0,
            metadata={"domain": "market_structure"},
        )
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=None, cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )
        decision = router.route(
            session_id="session-001", user_turn_id="turn-001", user_text="Liquidity sweeps?",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(chat, research),
        )
        self.assertEqual(decision.response_source, "memory")
        self.assertIn("Liquidity sweeps", decision.answer_text)
        self.assertNotIn("Unrelated old answer", decision.answer_text)

    def test_memory_route_wins_before_models(self):
        router = ResponseRouter(
            generator=ResponseGenerator(),
            local_provider=_StubProvider(
                LLMResponse(
                    text="Local answer",
                    provider_name="stub-local",
                    model_name="local-model",
                    confidence_score=0.95,
                    metadata={},
                )
            ),
            cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )
        memory_hits = (
            MemorySearchHit(
                source_kind="knowledge_memory",
                record_id="memory-001",
                title="Stored note",
                content="Stored note says liquidity reclaim often confirms the move.",
                language=None,
                score=7.0,
                metadata={},
            ),
        )

        decision = router.route(
            session_id="session-001",
            user_turn_id="turn-001",
            user_text="What do you know about liquidity reclaim?",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=memory_hits,
        )

        self.assertEqual(decision.response_source, "memory")
        self.assertIn("Based on stored memory", decision.answer_text)

    def test_local_route_wins_before_cloud_when_memory_is_weak(self):
        router = ResponseRouter(
            generator=ResponseGenerator(),
            local_provider=_StubProvider(
                LLMResponse(
                    text="Local model answer",
                    provider_name="stub-local",
                    model_name="local-model",
                    confidence_score=0.7,
                    metadata={},
                )
            ),
            cloud_provider=_StubProvider(
                LLMResponse(
                    text="Cloud answer",
                    provider_name="stub-cloud",
                    model_name="cloud-model",
                    confidence_score=0.9,
                    metadata={},
                )
            ),
            action_router=ActionRouter(actions=()),
        )

        decision = router.route(
            session_id="session-001",
            user_turn_id="turn-001",
            user_text="Explain the pattern",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )

        self.assertEqual(decision.response_source, "local_llm")
        self.assertEqual(decision.local_model_used, "local-model")

    def test_tool_route_happens_after_models_fail(self):
        router = ResponseRouter(
            generator=ResponseGenerator(),
            local_provider=_StubProvider(None),
            cloud_provider=_StubProvider(None),
            action_router=ActionRouter(
                actions=(
                    _StubAction(
                        supported=True,
                        result=ActionResult(
                            tool_name="stub_action",
                            output_text="Tool completed.",
                            status="success",
                            input_payload={},
                            output_payload={},
                        ),
                    ),
                )
            ),
        )

        decision = router.route(
            session_id="session-001",
            user_turn_id="turn-001",
            user_text="read file README.md",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )

        self.assertEqual(decision.response_source, "tool_action")
        self.assertIsNotNone(decision.tool_result)

    def test_plain_fallback_is_not_labeled_local_llm(self):
        router = ResponseRouter(
            generator=ResponseGenerator(),
            local_provider=None,
            cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )

        decision = router.route(
            session_id="session-001",
            user_turn_id="turn-001",
            user_text="Say something generic.",
            preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )

        self.assertEqual(decision.response_source, "hybrid")
        self.assertEqual(decision.metadata["fallback_kind"], "generator_only")

    def test_codex_quota_is_reported_when_other_providers_are_unavailable(self):
        codex = _StubProvider(None)
        codex.last_error_kind = "quota"
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=codex,
            fallback_provider=_StubProvider(None), cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )
        decision = router.route(
            session_id="session-001", user_turn_id="turn-001",
            user_text="Hello Genie", preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )
        self.assertEqual(decision.metadata["provider_error"], "quota")
        self.assertIn("usage limit", decision.answer_text)

    def test_codex_quota_still_allows_ollama_fallback(self):
        codex = _StubProvider(None)
        codex.last_error_kind = "quota"
        ollama = _StubProvider(LLMResponse(
            text="Ollama answered", provider_name="ollama", model_name="local-model",
            confidence_score=0.9, metadata={},
        ))
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=codex,
            fallback_provider=ollama, cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )
        decision = router.route(
            session_id="session-001", user_turn_id="turn-001",
            user_text="Hello Genie", preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )
        self.assertEqual(decision.answer_text, "Ollama answered")

    def test_vibi_authentication_error_requests_vibi_token(self):
        codex = _StubProvider(None)
        codex.last_error_kind = "vibi_authentication"
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=codex,
            fallback_provider=_StubProvider(None), cloud_provider=None,
            action_router=ActionRouter(actions=()),
        )
        decision = router.route(
            session_id="session-001", user_turn_id="turn-001",
            user_text="Hi", preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )
        self.assertIn("Vibi API token", decision.answer_text)
        self.assertIn("VNAI_KEY", decision.answer_text)

    def test_cloud_failure_is_reported_instead_of_codex_authentication(self):
        codex = _StubProvider(None)
        codex.last_error_kind = "authentication"
        cloud = _StubProvider(None)
        cloud.last_error_kind = "connection"
        router = ResponseRouter(
            generator=ResponseGenerator(), local_provider=codex,
            fallback_provider=_StubProvider(None), cloud_provider=cloud,
            action_router=ActionRouter(actions=()),
        )
        decision = router.route(
            session_id="session-001", user_turn_id="turn-001",
            user_text="Tumhen Pikachu account", preferred_language="en",
            context=AssistantContext(session_id="session-001", recent_turns_text="", memory_summary=""),
            memory_hits=(),
        )
        self.assertIn("connect to OpenAI", decision.answer_text)
        self.assertEqual(decision.metadata["provider_error"], "connection")


if __name__ == "__main__":
    unittest.main()
