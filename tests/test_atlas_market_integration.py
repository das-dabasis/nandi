from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from genie_assistant.integrations.atlas_market.service import AtlasMarketService


class AtlasMarketTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / ".env").write_text("ATLAS_WORKER_URL=https://atlas.meshstocks.workers.dev\nATLAS_ADMIN_TOKEN=" + "fictional-secret-" * 3)
        self.http = Mock()
        self.http.request.return_value = SimpleNamespace(status_code=200, json=lambda: {"service": "atlas-market", "enabled": False})
        self.service = AtlasMarketService(self.root, http=self.http)

    def test_startup_does_not_make_network_requests(self):
        self.assertFalse(self.service.snapshot()["state_known"])
        self.http.request.assert_not_called()

    def test_refresh_and_enable_confirm_remote_state(self):
        self.service.refresh()
        self.assertTrue(self.service.snapshot()["state_known"])
        self.http.request.return_value.json = lambda: {"service": "atlas-market", "enabled": True}
        self.service.start()
        self.assertTrue(self.service.snapshot()["bot_enabled"])
        args, kwargs = self.http.request.call_args
        self.assertEqual(args[0], "POST")
        self.assertEqual(kwargs["json"], {"enabled": True})
        self.assertFalse(kwargs["allow_redirects"])

    def test_stop_disables_without_using_telegram_api(self):
        self.service.stop()
        self.assertFalse(self.service.snapshot()["bot_enabled"])
        self.assertEqual(self.http.request.call_args.kwargs["json"], {"enabled": False})
        self.assertIn("/api/admin/bot-state", self.http.request.call_args.args[1])

    def test_unknown_or_rejected_state_is_not_reported_as_running(self):
        self.http.request.return_value = SimpleNamespace(status_code=401)
        self.service.refresh()
        self.assertFalse(self.service.snapshot()["state_known"])
        self.assertIn("admin credential", self.service.snapshot()["last_error"])

    def test_exceptions_cannot_leak_secrets(self):
        self.http.request.side_effect = RuntimeError("private token and raw URL")
        self.service.start()
        self.assertNotIn("private token", str(self.service.snapshot()))

    def test_redirect_or_hello_world_is_not_a_success(self):
        self.http.request.return_value = SimpleNamespace(status_code=302)
        self.service.refresh()
        self.assertFalse(self.service.snapshot()["state_known"])
        self.http.request.return_value = SimpleNamespace(status_code=200, json=lambda: {"hello": "world"})
        self.service.refresh()
        self.assertFalse(self.service.snapshot()["state_known"])

    def test_invalid_worker_origin_never_receives_credential(self):
        with patch.dict("os.environ", {"ATLAS_WORKER_URL": "https://other.invalid"}):
            self.service.refresh()
        self.http.request.assert_not_called()

    def test_busy_operation_does_not_send_duplicate_request(self):
        with self.service._operation:
            self.service.start()
        self.http.request.assert_not_called()
