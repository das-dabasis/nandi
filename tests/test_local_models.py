"""Local mode isolation, model state, and Ollama management."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import requests

from genie_assistant.actions import ActionRouter
from genie_assistant.conversation import AssistantContext, ResponseGenerator, ResponseRouter
from genie_assistant.llm import LLMResponse
from genie_assistant.local_models import LocalModelManager, OllamaProvider
from genie_assistant.local_models.storage import prepare_storage


class LocalModelsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.manager = LocalModelManager(root / "settings.json", root=root / "models")

    def test_mode_and_tested_model_persist(self):
        self.manager.provider.test = Mock(return_value={"ok": True, "response": "Hello", "seconds": 1, "error": ""})
        with self.assertRaises(ValueError):
            self.manager.set_active("gemma3:1b")
        self.manager.test_model("gemma3:1b", "Hello")
        self.manager.set_active("gemma3:1b")
        self.manager.set_mode("local")
        restored = LocalModelManager(self.manager.path, root=self.manager.root)
        self.assertEqual((restored.mode, restored.selected_model), ("local", "gemma3:1b"))
        self.assertEqual(json.loads(self.manager.path.read_text())["ollama_models"], str(self.manager.provider.storage))
        self.assertEqual(self.manager.provider.storage, self.manager.root / "Models")

    def test_compute_mode_persists_and_requires_new_inference(self):
        self.manager.provider.test = Mock(return_value={"ok": True, "response": "Hello", "seconds": 1, "error": ""})
        self.manager.test_model("gemma3:1b", "Hello")
        self.manager.set_compute_mode("cpu")
        self.assertEqual(LocalModelManager(self.manager.path, root=self.manager.root).compute_mode, "cpu")
        self.assertEqual(self.manager.provider.compute_mode, "cpu")
        with self.assertRaisesRegex(ValueError, "Test this model"):
            self.manager.set_active("gemma3:1b")

    def test_first_successful_local_test_activates_chat_model(self):
        self.manager.set_mode("local")
        self.manager.provider.test = Mock(return_value={"ok": True, "response": "Hello", "seconds": 1, "error": ""})
        self.manager.test_model("gemma3:1b", "Hello")

        self.assertEqual(self.manager.selected_model, "gemma3:1b")
        self.assertEqual(LocalModelManager(self.manager.path, root=self.manager.root).selected_model, "gemma3:1b")
        self.assertEqual(self.manager.llm_provider(Mock()).model_name, "gemma3:1b")

        with patch.object(self.manager.provider, "generate", return_value="Hello from chat") as generate:
            router = ResponseRouter(generator=ResponseGenerator(), local_provider=None, cloud_provider=None,
                                    action_router=ActionRouter(actions=()), local_model_manager=self.manager)
            result = router.route(session_id="s", user_turn_id="t", user_text="Hi", preferred_language="en",
                                  context=AssistantContext(session_id="s", recent_turns_text="", memory_summary=""),
                                  memory_hits=())
        self.assertEqual((result.response_source, result.answer_text), ("local_llm", "Hello from chat"))
        self.assertEqual(generate.call_args.args[0], "gemma3:1b")

        self.manager.test_model("phi3:mini", "Hello")
        self.assertEqual(self.manager.selected_model, "gemma3:1b")
        self.manager.set_active("phi3:mini")
        self.assertEqual(self.manager.selected_model, "phi3:mini")

    def test_failed_local_test_does_not_activate_chat_model(self):
        self.manager.set_mode("local")
        self.manager.provider.test = Mock(return_value={"ok": False, "response": "", "seconds": 1, "error": "Failed"})
        self.manager.test_model("gemma3:1b", "Hello")
        with patch.object(self.manager.provider, "available_models", return_value=[]):
            self.assertIsNone(self.manager.llm_provider(Mock()))
        self.assertEqual(self.manager.selected_model, "")

    def test_local_chat_discovers_installed_model_and_saves_after_reply(self):
        self.manager.set_mode("local")
        with patch.object(self.manager.provider, "available_models", return_value=["phi3:mini", "gemma3:1b"]), \
                patch.object(self.manager.provider, "generate", return_value="A local reply") as generate:
            router = ResponseRouter(generator=ResponseGenerator(), local_provider=None, cloud_provider=None,
                                    action_router=ActionRouter(actions=()), local_model_manager=self.manager)
            result = router.route(session_id="s", user_turn_id="t", user_text="Explain this",
                                  preferred_language="en",
                                  context=AssistantContext(session_id="s", recent_turns_text="Earlier question",
                                                           memory_summary=""), memory_hits=())
        self.assertEqual(result.answer_text, "A local reply")
        self.assertEqual(result.local_model_used, "gemma3:1b")
        self.assertIn("Earlier question", generate.call_args.args[1])
        self.assertEqual(LocalModelManager(self.manager.path, root=self.manager.root).selected_model, "gemma3:1b")

    def test_local_chat_reports_startup_failure_without_online_fallback(self):
        self.manager.set_mode("local")
        online = Mock()
        with patch.object(self.manager.provider, "available_models", side_effect=RuntimeError("Ollama is not installed")):
            router = ResponseRouter(generator=ResponseGenerator(), local_provider=online,
                                    fallback_provider=online, cloud_provider=online,
                                    action_router=ActionRouter(actions=()), local_model_manager=self.manager)
            result = router.route(session_id="s", user_turn_id="t", user_text="Explain this",
                                  preferred_language="en",
                                  context=AssistantContext(session_id="s", recent_turns_text="",
                                                           memory_summary=""), memory_hits=())
        self.assertIn("Ollama is not installed", result.answer_text)
        online.generate.assert_not_called()

    def test_local_chat_failure_does_not_select_unresponsive_model(self):
        self.manager.set_mode("local")
        with patch.object(self.manager.provider, "available_models", return_value=["gemma3:1b"]), \
                patch.object(self.manager.provider, "generate", side_effect=RuntimeError("runner crashed")):
            router = ResponseRouter(generator=ResponseGenerator(), local_provider=None, cloud_provider=None,
                                    action_router=ActionRouter(actions=()), local_model_manager=self.manager)
            result = router.route(session_id="s", user_turn_id="t", user_text="Explain this",
                                  preferred_language="en",
                                  context=AssistantContext(session_id="s", recent_turns_text="",
                                                           memory_summary=""), memory_hits=())
        self.assertIn("runner crashed", result.answer_text)
        self.assertEqual(self.manager.selected_model, "")

    def test_switching_to_local_activates_previously_tested_model(self):
        self.manager.provider.test = Mock(return_value={"ok": True, "response": "Hello", "seconds": 1, "error": ""})
        self.manager.test_model("gemma3:1b", "Hello")
        self.assertEqual(self.manager.selected_model, "")

        self.manager.set_mode("local")
        self.assertEqual(self.manager.llm_provider(Mock()).model_name, "gemma3:1b")
        self.assertEqual(LocalModelManager(self.manager.path, root=self.manager.root).selected_model, "gemma3:1b")

    def test_auto_uses_cpu_when_nvidia_unavailable_and_reuses_server(self):
        provider = self.manager.provider
        process = Mock()
        process.poll.return_value = None
        process.stdout = None
        with patch.object(provider, "hardware", return_value={"adapters": ["AMD Radeon R7 M260", "Intel HD Graphics"],
                                                              "nvidia_usable": False}), \
                patch.object(provider, "executable", return_value="ollama.exe"), \
                patch.object(provider, "_tags", side_effect=[requests.ConnectionError(), [{"name": "gemma3:1b"}],
                                                         [{"name": "gemma3:1b"}]]), \
                patch("genie_assistant.local_models.ollama.prepare_storage"), \
                patch("genie_assistant.local_models.ollama.configured_models_environment", return_value=str(provider.storage)), \
                patch("genie_assistant.local_models.ollama.subprocess.Popen", return_value=process) as launch:
            provider.ensure_running()
            provider.ensure_running()
            self.assertEqual(launch.call_count, 1)
            self.assertEqual(launch.call_args.kwargs["env"]["OLLAMA_LLM_LIBRARY"], "cpu_avx2")
            self.assertEqual(launch.call_args.kwargs["env"]["OLLAMA_MODELS"], str(provider.storage))
            self.assertTrue(provider._storage_verified())
        provider.close()

    def test_api_error_includes_model_failure_and_server_output(self):
        provider = self.manager.provider
        response = Mock(ok=False, status_code=500)
        response.json.return_value = {"error": "llama-server process has terminated: 0xe06d7363"}
        provider._owned_server = Mock()
        provider._server_lines.append("runner crash NTSTATUS 0xe06d7363")
        with patch("genie_assistant.local_models.ollama.requests.post", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "runner crash NTSTATUS") as raised:
                provider._generate("gemma3:1b", "Hello")
        self.assertIn("llama-server process has terminated", str(raised.exception))
        provider._owned_server.poll.return_value = 1
        provider.close()

    def test_auto_retries_failed_gpu_inference_once_on_cpu(self):
        provider = self.manager.provider
        provider._server_mode = "gpu"
        provider.ensure_running = Mock()
        provider._tags = Mock(return_value=[{"name": "gemma3:1b"}])
        provider._storage_verified = Mock(return_value=True)
        provider.close = Mock()
        provider._generate = Mock(side_effect=[RuntimeError("GPU runner crashed"), {"response": "CPU works"}])
        result = provider.test("gemma3:1b", "Hello")
        self.assertTrue(result["ok"])
        self.assertEqual(result["response"], "CPU works")
        self.assertEqual(provider._generate.call_count, 2)
        self.assertFalse(provider._start_cpu_fallback)

    def test_storage_preflight_creates_e_layout_and_checks_space(self):
        with patch("genie_assistant.local_models.storage.shutil.disk_usage") as usage:
            usage.return_value.free = 10 * 1024 ** 3
            prepare_storage(self.manager.root)
            for name in ("Ollama", "Models", "Whisper", "Downloads", "Temp", "Cache"):
                self.assertTrue((self.manager.root / name).is_dir())
            usage.return_value.free = 1024
            with self.assertRaisesRegex(RuntimeError, "Insufficient space"):
                prepare_storage(self.manager.root)

    def test_missing_drive_blocks_before_installer_download(self):
        provider = OllamaProvider(Path("Z:/drive-that-does-not-exist/Models"))
        with patch("genie_assistant.local_models.ollama.requests.get") as download:
            with self.assertRaisesRegex(RuntimeError, "drive is unavailable"):
                provider.install(Mock())
            download.assert_not_called()

    def test_installer_requests_e_paths_and_verifies_result(self):
        provider = self.manager.provider
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=None)
        response.headers = {"Content-Length": "4"}
        response.iter_content.return_value = [b"MZok"]
        with patch("genie_assistant.local_models.ollama.prepare_storage"), \
                patch("genie_assistant.local_models.ollama.configure_models_environment"), \
                patch("genie_assistant.local_models.ollama.shutil.disk_usage") as usage, \
                patch("genie_assistant.local_models.ollama.requests.get", return_value=response), \
                patch("genie_assistant.local_models.ollama.subprocess.run") as run:
            usage.return_value.free = 10 * 1024 ** 3
            run.return_value.returncode = 0
            for folder in ("Downloads", "Temp", "Cache"):
                (self.manager.root / folder).mkdir(parents=True, exist_ok=True)
            with self.assertRaisesRegex(RuntimeError, "did not place ollama.exe"):
                provider.install(Mock())
            args, kwargs = run.call_args
            self.assertEqual(args[0][1:], ["/SILENT", f"/DIR={self.manager.root / 'Ollama'}"])
            self.assertEqual(kwargs["env"]["OLLAMA_MODELS"], str(provider.storage))
            self.assertEqual(kwargs["env"]["TEMP"], str(self.manager.root / "Temp"))

    def test_pull_checks_disk_before_contacting_server(self):
        provider = self.manager.provider
        with patch("genie_assistant.local_models.ollama.prepare_storage", side_effect=RuntimeError("no E: space")), \
                patch.object(provider, "ensure_running") as server:
            with self.assertRaisesRegex(RuntimeError, "no E: space"):
                provider.pull("gemma3:1b", Mock(), threading.Event())
            server.assert_not_called()

    def test_delete_requires_verified_server(self):
        provider = self.manager.provider
        provider.ensure_running = Mock()
        with patch.object(provider, "_storage_verified", return_value=False), \
                patch("genie_assistant.local_models.ollama.requests.delete") as delete:
            with self.assertRaisesRegex(RuntimeError, "unverified"):
                provider.delete("gemma3:1b")
            delete.assert_not_called()
        with patch.object(provider, "_storage_verified", return_value=True), \
                patch("genie_assistant.local_models.ollama.requests.delete") as delete:
            provider.delete("gemma3:1b")
            self.assertEqual(delete.call_args.kwargs["json"], {"name": "gemma3:1b"})

    def test_local_route_never_calls_online_providers_or_tools(self):
        self.manager.mode = "local"
        self.manager.selected_model = "gemma3:1b"
        provider = Mock()
        provider.generate.return_value = LLMResponse("Local answer", "ollama", "gemma3:1b", 0.9, {})
        self.manager.llm_provider = Mock(return_value=provider)
        online = Mock()
        router = ResponseRouter(generator=ResponseGenerator(), local_provider=online,
                                fallback_provider=online, cloud_provider=online,
                                selected_provider=online, action_router=ActionRouter(actions=()),
                                local_model_manager=self.manager)
        result = router.route(session_id="s", user_turn_id="t", user_text="Hello", preferred_language="en",
                              context=AssistantContext(session_id="s", recent_turns_text="", memory_summary=""), memory_hits=())
        self.assertEqual(result.answer_text, "Local answer")
        self.assertEqual(result.response_source, "local_llm")
        online.generate.assert_not_called()
        provider.generate.return_value = None
        result = router.route(session_id="s", user_turn_id="t", user_text="Explain risk", preferred_language="en",
                              context=AssistantContext(session_id="s", recent_turns_text="", memory_summary=""), memory_hits=())
        self.assertIn("Local model unavailable", result.answer_text)
        online.generate.assert_not_called()

    def test_pull_requires_verified_storage(self):
        provider = OllamaProvider(self.manager.root / "Ollama")
        provider.ensure_running = Mock()
        with patch("genie_assistant.local_models.ollama.prepare_storage"), \
                patch.object(provider, "_storage_verified", return_value=False), \
                patch("genie_assistant.local_models.ollama.requests.post") as post:
            with self.assertRaisesRegex(RuntimeError, "storage is unverified"):
                provider.pull("gemma3:1b", Mock(), threading.Event())
            post.assert_not_called()

    def test_cancelled_pull_closes_stream(self):
        provider = OllamaProvider(self.manager.root / "Ollama")
        provider.ensure_running = Mock()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=None)
        response.iter_lines.return_value = iter([b'{"status":"downloading","total":100,"completed":20}'])
        cancel = threading.Event()
        cancel.set()
        with patch("genie_assistant.local_models.ollama.prepare_storage"), \
                patch.object(provider, "_storage_verified", return_value=True), \
                patch("genie_assistant.local_models.ollama.requests.post", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                provider.pull("gemma3:1b", Mock(), cancel)
        response.close.assert_called_once()

    def test_pull_reports_progress_and_requires_installed_model(self):
        provider = OllamaProvider(self.manager.root / "Ollama")
        provider.ensure_running = Mock()
        response = Mock()
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=None)
        response.iter_lines.return_value = iter([b'{"status":"downloading","total":100,"completed":40}'])
        progress = Mock()
        with patch("genie_assistant.local_models.ollama.prepare_storage"), \
                patch.object(provider, "_storage_verified", return_value=True), \
                patch("genie_assistant.local_models.ollama.requests.post", return_value=response):
            provider._tags = Mock(return_value=[])
            with self.assertRaisesRegex(RuntimeError, "did not report"):
                provider.pull("gemma3:1b", progress, threading.Event())
            progress.assert_called_with("downloading 40%")
            provider._tags.return_value = [{"name": "gemma3:1b"}]
            provider.pull("gemma3:1b", progress, threading.Event())
            provider._tags.return_value = [{"name": "gemma3:latest"}]
            provider.pull("gemma3", progress, threading.Event())

    def test_model_prompt_reports_response_and_failure(self):
        provider = OllamaProvider(self.manager.root / "Ollama")
        provider.ensure_running = Mock()
        provider._tags = Mock(return_value=[{"name": "gemma3:1b"}])
        response = Mock()
        response.json.return_value = {"response": "Hello from local model"}
        with patch.object(provider, "_storage_verified", return_value=True), \
                patch("genie_assistant.local_models.ollama.requests.post", return_value=response) as post:
            result = provider.test("gemma3:1b", "Say hello")
        self.assertTrue(result["ok"])
        self.assertEqual(result["response"], "Hello from local model")
        self.assertGreaterEqual(result["seconds"], 0)
        self.assertEqual(post.call_args.kwargs["json"]["model"], "gemma3:1b")
        response.json.return_value = {"error": "model failed to load"}
        with patch.object(provider, "_storage_verified", return_value=True), \
                patch("genie_assistant.local_models.ollama.requests.post", return_value=response):
            failed = provider.test("gemma3:1b", "Say hello")
        self.assertFalse(failed["ok"])
        self.assertIn("failed to load", failed["error"])

    def test_chat_starts_ollama_and_uses_installed_model(self):
        provider = self.manager.provider
        with patch.object(provider, "_ensure_running") as start, \
                patch.object(provider, "_tags", return_value=[{"name": "gemma3:1b"}]), \
                patch.object(provider, "_generate", return_value={"response": "Local answer"}) as generate:
            self.assertEqual(provider.generate("gemma3:1b", "Question"), "Local answer")
            start.assert_called_once()
            generate.assert_called_once_with("gemma3:1b", "Question")
            with self.assertRaisesRegex(RuntimeError, "not installed"):
                provider.generate("missing:latest", "Question")
