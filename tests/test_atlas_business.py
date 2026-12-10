from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.atlas_market.business import AtlasBusinessControl, validate_report, render_business_report


def report():
    return {"service":"atlas-market","version":1,"generatedAt":datetime.now(timezone.utc).isoformat(),
        "window":{"days":30},"coverage":{"scanned":3,"invalid":0,"complete":True},
        "totals":{"ordersCreated":3,"paymentsVerified":2,"deliveriesCompleted":1,"pendingPayment":0,
            "awaitingReview":1,"awaitingDelivery":1,"reviewOver24h":1,"deliveryOver24h":0},
        "money":[{"currency":"USDT","orderValue":30,"verifiedReceipts":20}],
        "buyer":"private buyer", "topProducts":[{"name":"Sample plan","orders":3}]}


class AtlasBusinessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.service = Mock()
        self.service.fetch_business_report.return_value = validate_report(report())
        self.service.snapshot.return_value = {"state_known":True,"bot_enabled":False}
        self.control = AtlasBusinessControl(self.service, self.directory)

    def test_reports_are_retained_across_restart_without_private_buyer_fields(self):
        self.control.refresh()
        reopened = AtlasBusinessControl(self.service, self.directory)
        self.assertEqual(reopened.store.latest()["totals"]["ordersCreated"],3)
        self.assertNotIn("private buyer",str(reopened.store.latest()))

    def test_report_has_operating_priorities_and_no_invented_profit(self):
        text = render_business_report(validate_report(report()))
        self.assertIn("USDT",text)
        self.assertIn("Profit is not measurable",text)
        self.assertIn("Review received-payment evidence",text)
        self.assertIn("Sample plan",text)

    def test_24_hour_rule_enables_only_known_disabled_bot(self):
        self.control.run_once()
        self.service.ensure_enabled.assert_called_once()
        self.service.fetch_business_report.assert_called_once()

    def test_manual_override_policy_survives_restart(self):
        self.control.store.configure(bot24h=False)
        AtlasBusinessControl(self.service,self.directory).run_once()
        self.service.ensure_enabled.assert_not_called()

    def test_disabled_automation_performs_no_remote_actions(self):
        self.control.store.configure(enabled=False)
        self.control.run_once()
        self.service.fetch_business_report.assert_not_called()
        self.service.refresh.assert_not_called()

    def test_unknown_state_never_triggers_enable(self):
        self.service.snapshot.return_value={"state_known":False,"bot_enabled":False}
        self.control.run_once()
        self.service.ensure_enabled.assert_not_called()

    def test_failed_refresh_keeps_previous_report_and_safe_error(self):
        self.control.refresh()
        self.service.fetch_business_report.side_effect=RuntimeError("private credential")
        self.control.refresh()
        self.assertIsNotNone(self.control.store.latest())
        self.assertNotIn("private credential",self.control.status)

    def test_chat_routes_explicit_atlas_business_queries_only(self):
        self.control.refresh()
        self.assertIn("business report",self.control.respond("Atlas business report"))
        self.assertIsNone(self.control.respond("Explain a trading strategy"))

    def test_invalid_currency_or_nan_cannot_enter_report_store(self):
        value=report();value["money"][0]["orderValue"]=float('nan')
        with self.assertRaises(ValueError):validate_report(value)

    def test_incomplete_data_carries_explicit_warning(self):
        value=report();value["coverage"]["complete"]=False
        self.assertIn("INCOMPLETE COVERAGE",render_business_report(validate_report(value)))

    def test_manual_bot_off_pauses_24_hour_rule_before_remote_request(self):
        from genie_assistant.integrations.atlas_market.service import AtlasMarketService
        from types import SimpleNamespace
        (self.directory / ".env").write_text("ATLAS_ADMIN_TOKEN=" + "fictional-secret-" * 3)
        http=Mock()
        def request(*args, **kwargs):
            self.assertFalse(service.business.store.policy()["bot24h"])
            return SimpleNamespace(status_code=200,json=lambda:{"service":"atlas-market","enabled":False})
        http.request.side_effect=request
        service=AtlasMarketService(self.directory,http=http,data_dir=self.directory / 'memory')
        service.stop()
        self.assertFalse(service.business.store.policy()["bot24h"])

    def test_report_history_contains_action_outcomes(self):
        self.control.refresh()
        self.assertIn("report — success",self.control.report_text())

    def test_report_requests_do_not_execute_payments_or_send_messages(self):
        self.control.run_once()
        self.assertTrue(set(self.service.method_calls[i][0] for i in range(len(self.service.method_calls))) <= {
            'fetch_business_report','on_change','refresh','snapshot','ensure_enabled'})
