"""Verify model isolation and worker lifecycle without sending Facebook messages."""
from __future__ import annotations

import json
import logging
from pathlib import Path
import tempfile
import subprocess
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from genie_assistant.integrations.community_ai.model_bridge import ModelBridge
from genie_assistant.integrations.community_ai.service import CommunityAiService
from genie_assistant.integrations.community_ai.worker import BridgeReplyGenerator
from genie_assistant.llm import LLMResponse
from genie_assistant.development.project_change import ProjectChangeEngine


class CommunityAiTests(unittest.TestCase):
    def bridge(self, mode="local"):
        local = Mock(mode=mode)
        providers = Mock(active_config=None)
        cloud = Mock()
        return ModelBridge(local, providers, cloud)

    def test_local_route_never_calls_online_and_has_no_personal_memory(self):
        bridge = self.bridge()
        local = bridge.local_models.llm_provider.return_value
        local.generate.return_value = LLMResponse("Hello", "ollama", "local-model", 0.8, {})
        self.assertEqual(bridge.generate({"message": "Hi", "draft": "Welcome"})["reply"], "Hello")
        request = local.generate.call_args.args[0]
        self.assertEqual(request.memory_hits, ())
        self.assertEqual(request.conversation_mode, "facebook_reply")
        bridge.cloud.generate.assert_not_called()
        bridge.providers.generate.assert_not_called()

    def test_model_failure_preserves_existing_draft_without_cloud_fallback(self):
        bridge = self.bridge()
        bridge.local_models.llm_provider.return_value.generate.side_effect = RuntimeError("offline")
        self.assertEqual(bridge.generate({"draft": "Existing answer"})["reply"], "Existing answer")
        bridge.cloud.generate.assert_not_called()

    def test_online_uses_selected_provider_and_follows_mode_switch(self):
        bridge = self.bridge("online")
        bridge.providers.active_config = object()
        bridge.providers.generate.return_value = LLMResponse("Selected", "chosen", "model", .8, {})
        self.assertEqual(bridge.generate({})["reply"], "Selected")
        bridge.cloud.generate.assert_not_called()
        bridge.local_models.mode = "local"
        bridge.local_models.llm_provider.return_value = None
        self.assertEqual(bridge.generate({"draft": "Offline draft"})["reply"], "Offline draft")

    def test_bridge_requires_token_and_handles_valid_request(self):
        bridge = self.bridge()
        bridge.local_models.llm_provider.return_value = None
        endpoint = bridge.start()
        self.addCleanup(bridge.close)
        with self.assertRaises(HTTPError) as error:
            urlopen(Request(endpoint, data=b"{}"), timeout=3)
        self.assertEqual(error.exception.code, 403)
        request = Request(endpoint, data=b'{"draft":"Fallback"}', headers={"Authorization": "Bearer " + bridge.token})
        with urlopen(request, timeout=3) as response:
            self.assertEqual(json.load(response)["reply"], "Fallback")

    def test_empty_rule_result_does_not_contact_genie(self):
        original = Mock()
        original.generate.return_value = None
        with patch("genie_assistant.integrations.community_ai.worker.urlopen") as contact:
            self.assertIsNone(BridgeReplyGenerator(original, "unused", "unused").generate(object()))
        contact.assert_not_called()

    def test_setting_and_activity_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            service = CommunityAiService(path, path / "missing", Mock())
            service.set_enabled(False)
            service._record("One reply sent")
            loaded = CommunityAiService(path, path / "other", Mock())
            self.assertFalse(loaded.enabled)
            self.assertEqual(loaded.snapshot()["activity"][0]["summary"], "One reply sent")

    def test_missing_project_does_not_launch_process(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            service = CommunityAiService(path, path / "missing", Mock())
            with patch("subprocess.Popen") as launch:
                service.start()
            launch.assert_not_called()
            self.assertFalse(service.snapshot()["running"])
            self.assertIn("unavailable", service.status)

    def test_project_checkpoint_excludes_virtual_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "venv").mkdir()
            (root / "venv/large.dll").write_bytes(b"dependency")
            (root / "app.py").write_text("pass")
            self.assertEqual(set(ProjectChangeEngine._files(root)), {"app.py"})

    def test_child_worker_uses_bridge_tracks_send_and_stops(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "community"
            package = project / "reply_facebook/auto_reply"
            package.mkdir(parents=True)
            (project / "venv/Scripts").mkdir(parents=True)
            (project / "venv/Scripts/python.exe").touch()
            (project / "reply_facebook/__init__.py").touch()
            (package / "__init__.py").touch()
            (project / "dotenv.py").write_text("def load_dotenv(*args, **kwargs): pass\n")
            memory_package=project / 'reply_intelligence/engines'
            memory_package.mkdir(parents=True)
            (project/'reply_intelligence/__init__.py').touch()
            (memory_package/'__init__.py').touch()
            (project/'journey-fixture.json').write_text('{}')
            (memory_package/'memory_engine.py').write_text(
                "from pathlib import Path\nfrom types import SimpleNamespace as S\n"
                "class MemoryEngine:\n"
                " @staticmethod\n def journey_path_for_conversation(cid): return Path('journey-fixture.json')\n"
                " def __init__(self,**kwargs): pass\n"
                " def load_journey(self,cid):\n"
                "  return S(conversation_id=cid,understanding=S(latest_message_id='one'),current_stage=S(value='greeting'),"
                "context=S(metadata={'last_next_best_action':{'action':'ACKNOWLEDGE'}}),trust=S(allowed_to_continue=True),"
                "reply=S(selected_reply_strategy='stage_default',reply_history=['Draft']),user_profile=S(discovered_interests=[]))\n")
            (package / "worker_lock.py").write_text(
                "class ReplyWorkerLock:\n def __enter__(self): return self\n def __exit__(self,*args): pass\n")
            (package / "reply_generator.py").write_text(
                "from types import SimpleNamespace\ndef build_reply_generator():\n return SimpleNamespace(generate=lambda conversation: 'Draft')\n")
            (package / "pipeline.py").write_text(
                "from dataclasses import dataclass\nfrom types import SimpleNamespace\n"
                "@dataclass\nclass Result:\n sent_count: int = 1\n failed_count: int = 0\n"
                "class Pipeline:\n def __init__(self,generator): self.generator=generator; self._sender=object()\n"
                " def run_once(self,**kwargs):\n"
                "  conversation=SimpleNamespace(page_name='Test Page',page_id='10',customer_id='20',customer_name='Fictional customer',messages=(),latest_customer_message='Hi',conversation_id='test',latest_customer_message_id='one')\n"
                "  reply=self.generator.generate(conversation)\n"
                "  assert reply=='AI answer'\n  return Result()\n"
                "def build_pipeline(*,reply_generator): return Pipeline(reply_generator)\n")
            bridge = self.bridge()
            bridge.local_models.llm_provider.return_value.generate.return_value = LLMResponse(
                '{"stage":"greeting","reply":"AI answer"}', "test", "fake-model", .8, {})
            service = CommunityAiService(root / "data", project, bridge)
            observed = threading.Event()
            def changed():
                for pending in bridge.approvals.pending():
                    self.assertEqual(pending['reply'], 'AI answer')
                    bridge.approvals.decide(pending['id'], True)
                if service.sent:
                    observed.set()
            service.on_change = changed
            original_popen = subprocess.Popen

            def launch(args, **kwargs):
                return original_popen([sys.executable, *args[1:]], **kwargs)

            try:
                with patch("genie_assistant.integrations.community_ai.service.subprocess.Popen", side_effect=launch):
                    service.start()
                    service.start()  # Idempotent while the same worker is alive.
                    self.assertTrue(observed.wait(25), service.snapshot())
                self.assertEqual(service.sent, 1)
                records = [json.loads(line) for line in (project / "genie_reply_history.jsonl").read_text().splitlines()]
                self.assertEqual(records[0]["reply"], "AI answer")
                self.assertEqual(records[0]["status"], "generated")
            finally:
                service.stop()
            self.assertFalse(service.snapshot()["running"])


if __name__ == "__main__":
    unittest.main()
