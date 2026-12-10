from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from genie_assistant.development.store import DevelopmentStore
from genie_assistant.integrations.registry import IntegrationRegistry
from genie_assistant.integrations.community_ai.service import CommunityAiService
from genie_assistant.integrations.community_ai.worker import failure_reason


class IntegrationRegistryTests(unittest.TestCase):
    def test_catalog_survives_restart_and_does_not_start_unconnected_projects(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "other"
            project.mkdir()
            store = DevelopmentStore(root / "genie.db", root)
            registry = IntegrationRegistry(store)
            added = registry.add_project(str(project))
            self.assertEqual(registry.add_project(str(project)).id, added.id)
            loaded = IntegrationRegistry(DevelopmentStore(root / "genie.db", root))
            rows = loaded.snapshots()
            self.assertEqual(len(rows), 1)
            self.assertFalse(rows[0]["connected"])
            self.assertFalse(rows[0]["running"])
            self.assertIsNone(loaded.service(rows[0]["id"]))
            self.assertEqual(loaded.project_path(rows[0]["id"]), project)
            self.assertEqual(rows[0]["id"], added.id)

    def test_runtime_state_is_live_and_connected_project_is_not_duplicated(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "community"
            project.mkdir()
            store = DevelopmentStore(root / "genie.db", root)
            store.add_project(project)
            state = {"running": False, "sent": 0, "status": "Stopped"}
            service = SimpleNamespace(project=project, snapshot=lambda: dict(state))
            registry = IntegrationRegistry(store)
            registry.register("community", "Community AI", "Facebook replies", service)
            self.assertEqual(len(registry.snapshots()), 1)
            state.update(running=True, sent=3, status="Monitoring Facebook")
            self.assertEqual(registry.snapshots()[0]["sent"], 3)
            self.assertTrue(registry.snapshots()[0]["running"])

    def test_failed_check_does_not_claim_success_and_totals_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service = CommunityAiService(root, root / "community", Mock())
            service._consume_event({"kind": "ready"})
            self.assertEqual(service.last_check, "")
            service._consume_event({"kind": "poll", "sent": 0, "failed": 1, "checked": False})
            self.assertEqual(service.last_check, "")
            self.assertIn("Attention", service.status)
            service._consume_event({"kind": "poll", "sent": 2, "failed": 0, "checked": True})
            self.assertTrue(service.last_check)
            self.assertTrue(service.last_reply)
            loaded = CommunityAiService(root, root / "community", Mock())
            self.assertEqual(loaded.total_sent, 2)
            self.assertEqual(loaded.total_failed, 1)
            self.assertEqual(loaded.last_reply, service.last_reply)
            self.assertEqual(loaded.sent, 0)

    def test_invalid_project_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            registry = IntegrationRegistry(DevelopmentStore(root / "genie.db", root))
            for path in ("", str(root), str(root / "missing")):
                with self.assertRaises(ValueError):
                    registry.add_project(path)

    def test_failure_reason_excludes_raw_request_and_credentials(self):
        self.assertEqual(failure_reason("(#10) Message failed because another app is controlling this thread"),
                         "Another Facebook app controls this conversation.")
        self.assertEqual(failure_reason("Connection failed https://example.com?access_token=secret"),
                         "A network connection failed.")
