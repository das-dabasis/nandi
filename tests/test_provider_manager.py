"""Provider persistence, credentials, routing, and child environment tests."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import requests

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import AssistantContext, ResponseGenerator, ResponseRouter
from genie_assistant.llm import LLMProvider, LLMRequest, LLMResponse
from genie_assistant.providers import CredentialStore, ProviderManager, RuntimeEnvironment
from genie_assistant.providers.clients import test_connection as check_connection
from genie_assistant.providers.config import ProviderConfig


class _Codex(LLMProvider):
    provider_name = "codex"

    def generate(self, request: LLMRequest) -> LLMResponse:
        return LLMResponse("Codex legacy answer", "codex", "codex-cli", 0.8, {})


class ProviderManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        folder = Path(self.temporary.name)
        self.credentials = CredentialStore(folder / "credentials.json")
        self.path = folder / "providers.json"

    def manager(self) -> ProviderManager:
        return ProviderManager(self.path, self.credentials, logger=logging.getLogger("test"))

    def test_nandi_environment_settings_take_precedence_and_genie_names_remain_supported(self) -> None:
        from genie_assistant.config import get_setting
        with patch.dict(os.environ, {"NANDI_CLOUD_MODEL": "nandi-model", "GENIE_CLOUD_MODEL": "legacy-model"}):
            self.assertEqual(get_setting("GENIE_CLOUD_MODEL"), "nandi-model")
        with patch.dict(os.environ, {"GENIE_CLOUD_MODEL": "legacy-model"}, clear=True):
            self.assertEqual(get_setting("GENIE_CLOUD_MODEL"), "legacy-model")

    def test_persistence_switch_enable_and_remove(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "", "GENIE_CLOUD_MODEL": "", "GENIE_CLOUD_API_BASE": ""}):
            manager = self.manager()
            config = manager.add("Local", "local", "my-model", "http://localhost:1234/v1")
            manager.set_active(config.id)
            loaded = self.manager()
            self.assertEqual(loaded.active_config.model, "my-model")
            loaded.edit(config.id, name="Local", model="other", base_url=config.base_url, enabled=False)
            self.assertIsNone(self.manager().active_config)
            loaded.remove(config.id)
            self.assertEqual(self.manager().list(), [])

    def test_credential_is_not_in_provider_config_or_public_view(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "", "GENIE_CLOUD_MODEL": "", "GENIE_CLOUD_API_BASE": ""}):
            manager = self.manager()
            config = manager.add("OpenAI", "openai", "gpt-4o-mini", credential="secret-value")
            self.assertEqual(self.credentials.get(config.id), "secret-value")
            self.assertNotIn("secret-value", self.path.read_text())
            self.assertNotIn("secret-value", str(config.public(True)))
            self.assertTrue(config.public(True)["has_credential"])
            manager.remove(config.id)
            self.assertFalse(self.credentials.has(config.id))
        if os.name == "nt":
            self.assertNotIn("secret-value", self.credentials.path.read_text())

    def test_environment_migration_keeps_legacy_routing_until_selected(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "migration-secret", "GENIE_CLOUD_API_BASE": "https://example.invalid/v1",
                                  "GENIE_CLOUD_MODEL": "existing-model"}):
            manager = self.manager()
            self.assertIsNone(manager.active_config)
            migrated = manager.list()[0]
            self.assertEqual(migrated.model, "existing-model")
            self.assertEqual(self.credentials.get(migrated.id, migrated.credential_env), "migration-secret")
            self.assertNotIn("migration-secret", self.path.read_text())
            router = ResponseRouter(generator=ResponseGenerator(), local_provider=_Codex(),
                                    cloud_provider=None, fallback_provider=None,
                                    action_router=ActionRouter(actions=()), selected_provider=manager)
            decision = router.route(session_id="s", user_turn_id="t", user_text="hello", preferred_language="en",
                                    context=AssistantContext(session_id="s", recent_turns_text="", memory_summary=""),
                                    memory_hits=())
            self.assertEqual(decision.answer_text, "Codex legacy answer")

    def test_runtime_environment_child_secrets_are_opt_in(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "ambient-key", "ANTHROPIC_API_KEY": "other-key"}):
            config = ProviderConfig("selected", "Local", "local", "local-model", "http://localhost:1234/v1")
            self.credentials.set(config.id, "local-secret")
            builder = RuntimeEnvironment(self.credentials)
            public = builder.build(config)
            self.assertEqual(public["GENIE_PROVIDER"], "local")
            self.assertEqual(public["GENIE_MODEL"], "local-model")
            self.assertEqual(public["OPENAI_BASE_URL"], config.base_url)
            self.assertNotIn("OPENAI_API_KEY", public)
            self.assertNotIn("ANTHROPIC_API_KEY", public)
            private = builder.build(config, include_credentials=True)
            self.assertEqual(private["GENIE_API_KEY"], "local-secret")
            self.assertEqual(private["OPENAI_BASE_URL"], config.base_url)
            result = subprocess.run([sys.executable, "-c", "import os; print(os.environ['GENIE_MODEL'])"],
                                    env=public, capture_output=True, text=True, check=True)
            self.assertEqual(result.stdout.strip(), "local-model")

    def test_connection_error_states(self) -> None:
        config = ProviderConfig("openai", "OpenAI", "openai", "model")
        self.assertEqual(check_connection(config, "")["state"], "authentication_failed")
        for status, expected in [(401, "authentication_failed"), (429, "rate_limited"), (503, "unavailable")]:
            with self.subTest(status=status), patch("genie_assistant.providers.clients.requests.get") as get:
                get.return_value = Mock(status_code=status, ok=False)
                self.assertEqual(check_connection(config, "secret")["state"], expected)
        with patch("genie_assistant.providers.clients.requests.get", side_effect=requests.Timeout):
            self.assertEqual(check_connection(config, "secret")["state"], "timeout")
        with patch("genie_assistant.providers.clients.requests.get", side_effect=requests.ConnectionError):
            self.assertEqual(check_connection(config, "secret")["state"], "unavailable")

    def test_local_endpoint_and_ollama_status(self) -> None:
        local = ProviderConfig("local", "Local", "local", "m", "http://localhost:1234/v1")
        with patch("genie_assistant.providers.clients.requests.get") as get:
            get.return_value = Mock(status_code=200, ok=True, json=lambda: {"data": [{"id": "m"}]})
            self.assertEqual(check_connection(local, "")["state"], "connected")
            self.assertEqual(get.call_args.args[0], "http://localhost:1234/v1/models")
        ollama = ProviderConfig("ollama", "Ollama", "ollama", "gemma3:1b")
        with patch("genie_assistant.llm.local_provider.requests.get") as get:
            get.return_value = Mock(json=lambda: {"models": [{"name": "gemma3:1b"}]})
            self.assertEqual(check_connection(ollama, "")["state"], "connected")

    def test_responses_api_client(self) -> None:
        from genie_assistant.providers.clients import ConfiguredProvider
        config = ProviderConfig("compatible", "Compatible", "compatible", "model",
                                "https://example.invalid/v1", api_style="responses")
        request = LLMRequest(user_text="Hello", preferred_language="en", session_context="", memory_hits=())
        with patch("genie_assistant.providers.clients.requests.post") as post:
            post.return_value = Mock(json=lambda: {"output": [{"content": [{"type": "output_text", "text": "Hi"}]}]})
            answer = ConfiguredProvider(config, "secret", logging.getLogger("test")).generate(request)
            self.assertEqual(answer.text, "Hi")
            self.assertEqual(post.call_args.args[0], "https://example.invalid/v1/responses")
            self.assertIn("You are Nandi (নন্দী)", post.call_args.kwargs["json"]["instructions"])
            self.assertIn("Cultivate the wisdom", post.call_args.kwargs["json"]["instructions"])

    def test_selected_provider_routes_without_codex(self) -> None:
        with patch.dict(os.environ, {"OPENAI_API_KEY": "", "GENIE_CLOUD_MODEL": "", "GENIE_CLOUD_API_BASE": ""}):
            manager = self.manager()
            config = manager.add("Local", "local", "model", "http://localhost:1234/v1")
            manager.set_active(config.id)
            router = ResponseRouter(generator=ResponseGenerator(), local_provider=_Codex(), cloud_provider=None,
                                    fallback_provider=None, action_router=ActionRouter(actions=()),
                                    selected_provider=manager)
            with patch.object(manager, "generate", return_value=LLMResponse(
                "Selected answer", "local", "model", 0.8, {})) as generate:
                decision = router.route(session_id="s", user_turn_id="t", user_text="hello", preferred_language="en",
                                        context=AssistantContext(session_id="s", recent_turns_text="", memory_summary=""),
                                        memory_hits=())
            self.assertEqual(decision.answer_text, "Selected answer")
            generate.assert_called_once()

    def test_codex_environment_is_independent(self) -> None:
        from genie_assistant.llm.codex_provider import codex_environment
        with patch.dict(os.environ, {"CODEX_HOME": "existing-codex-home"}):
            self.assertEqual(codex_environment()["CODEX_HOME"], "existing-codex-home")


if __name__ == "__main__":
    unittest.main()
