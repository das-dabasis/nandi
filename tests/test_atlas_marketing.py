from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from genie_assistant.integrations.atlas_market.marketing import MarketingControl, MarketingStore, today


class MarketingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.http = Mock()
        self.control = MarketingControl(self.directory, http=self.http)
        self.cfg = {"META_AD_ACCOUNT_ID": "act_123", "META_PAGE_ID": "456", "META_CAMPAIGN_ID": "789",
                    "META_GRAPH_VERSION": "v99.0", "META_ADS_ACCESS_TOKEN": "private-test-token"}
        self.config_patch = patch.object(self.control, "_config", return_value=self.cfg)
        self.config_patch.start()
        self.addCleanup(self.config_patch.stop)

    def rows(self):
        return {"data": [{"account_id": "123", "campaign_id": "789", "account_currency": "BDT", "spend": "4.50",
                           "impressions": "200", "reach": "120", "inline_link_clicks": "5", "date_start": today(), "date_stop": today(),
                           "unexpected_private_field": "private buyer"}]}

    def respond(self, payload, status=200):
        self.http.request.return_value = Mock(status_code=status, json=lambda: payload)

    def test_draft_is_not_spend_or_fake_zero_customers(self):
        model = self.control.dashboard()
        self.assertEqual(model["budget"], "10.00 USDT")
        self.assertFalse(model["launchAvailable"])
        self.assertFalse(model["hasData"])
        self.assertEqual(model["customers"], "Not measured")
        self.assertTrue(all(metric["value"] == "—" for metric in model["metrics"]))
        self.assertIn("Bangladesh", model["audience"])
        self.assertEqual(len(model["copy"]), 2)
        self.http.request.assert_not_called()

    def test_read_only_meta_insights_and_currency_preserved(self):
        self.respond(self.rows())
        self.control.refresh()
        call = self.http.request.call_args
        self.assertEqual(call.args, ("GET", "https://graph.facebook.com/v99.0/789/insights"))
        self.assertFalse(call.kwargs["allow_redirects"])
        self.assertEqual(call.kwargs["timeout"], 20)
        self.assertNotIn("private-test-token", call.args[1])
        self.assertNotIn("access_token", call.kwargs["params"])
        self.assertEqual(json.loads(call.kwargs["params"]["time_range"]), {"since": today(), "until": today()})
        model = self.control.dashboard()
        self.assertEqual(model["metrics"][0]["value"], "BDT 4.50")
        self.assertEqual(model["ctr"], "2.50%")
        self.assertEqual(model["cpc"], "BDT 0.90")
        self.assertNotIn("private-test-token", str(model))
        self.assertNotIn("private buyer", str(model))

    def test_invalid_or_missing_config_never_sends_request(self):
        for key in ["META_AD_ACCOUNT_ID", "META_CAMPAIGN_ID", "META_GRAPH_VERSION", "META_ADS_ACCESS_TOKEN"]:
            old = self.cfg[key]
            self.cfg[key] = ""
            self.control.refresh()
            self.http.request.assert_not_called()
            self.cfg[key] = old
        self.cfg["META_CAMPAIGN_ID"] = "789/../secret"
        self.control.refresh()
        self.http.request.assert_not_called()

    def test_mismatch_pagination_nonfinite_and_partial_metrics_rejected(self):
        for field, value in [("account_id", "other"), ("campaign_id", "other"), ("spend", "NaN"),
                             ("spend", "-1"), ("reach", "1.5"), ("account_currency", ""),
                             ("date_start", "2020-01-01"), ("date_stop", "2020-01-01")]:
            payload = self.rows(); payload["data"][0][field] = value
            self.respond(payload); self.control.refresh()
            self.assertFalse(self.control.dashboard()["hasData"], field)
        payload = self.rows(); payload["paging"] = {"next": "https://untrusted.invalid/secret"}
        self.respond(payload); self.control.refresh()
        self.assertFalse(self.control.dashboard()["hasData"])
        payload = self.rows(); del payload["data"][0]["inline_link_clicks"]
        self.respond(payload); self.control.refresh()
        self.assertFalse(self.control.dashboard()["hasData"])

    def test_rate_limit_backoff_and_errors_retain_last_snapshot(self):
        self.respond(self.rows()); self.control.refresh()
        self.respond({}, 429); self.control.refresh()
        calls = self.http.request.call_count
        self.control.refresh()
        self.assertEqual(self.http.request.call_count, calls)
        self.assertTrue(self.control.dashboard()["hasData"])
        self.assertIn("waiting", self.control.status)

    def test_empty_response_does_not_replace_actual_spend_with_zero(self):
        self.respond(self.rows()); self.control.refresh()
        self.respond({"data": []}); self.control.refresh()
        self.assertEqual(self.control.dashboard()["metrics"][0]["value"], "BDT 4.50")
        self.assertIn("no performance rows", self.control.status)

    def test_campaign_change_never_reuses_other_campaign_metrics(self):
        self.respond(self.rows()); self.control.refresh()
        self.cfg["META_AD_ACCOUNT_ID"] = "999"
        self.assertFalse(self.control.dashboard()["hasData"])
        self.cfg["META_AD_ACCOUNT_ID"] = "act_123"
        self.cfg["META_CAMPAIGN_ID"] = "111"
        self.assertFalse(self.control.dashboard()["hasData"])

    def test_private_error_text_never_reaches_ui(self):
        self.http.request.side_effect = RuntimeError("private-test-token private buyer")
        self.control.refresh()
        self.assertNotIn("private-test-token", str(self.control.dashboard()))
        self.assertNotIn("private buyer", self.control.status)

    def test_saved_monitor_preference_and_snapshots_survive_restart(self):
        self.respond(self.rows()); self.control.refresh()
        self.control.set_monitor(False)
        store = MarketingStore(self.directory)
        self.assertFalse(store.policy()[1])
        self.assertEqual(store.latest("123:789")[1]["spend"], "4.50")

    def test_page_link_is_persisted_but_does_not_grant_advertising_access(self):
        self.control.store.set_page_url("https://www.facebook.com/chatgtp/")
        model = self.control.dashboard()
        self.assertEqual(model["pageUrl"], "https://www.facebook.com/chatgtp/")
        self.assertFalse(model["launchAvailable"])
        for url in ["https://facebook.com.evil.test/page", "http://facebook.com/page", "https://facebook.com/page?token=secret", "https://secret@facebook.com/page"]:
            with self.assertRaises(ValueError): self.control.store.set_page_url(url)
        self.assertEqual(MarketingStore(self.directory).page_url(), model["pageUrl"])

    def test_stale_snapshot_and_zero_metrics_are_explicit(self):
        payload = self.rows()
        for key in ["spend", "impressions", "reach", "inline_link_clicks"]: payload["data"][0][key] = "0"
        self.respond(payload); self.control.refresh()
        with self.control.store.connect() as db:
            db.execute("UPDATE snapshots SET at=?", ((datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),))
        model = self.control.dashboard()
        self.assertTrue(model["stale"])
        self.assertEqual(model["ctr"], "—")
        self.assertEqual(model["cpc"], "—")
        self.assertEqual(model["metrics"][0]["value"], "BDT 0")

    def test_native_panel_loads_and_shows_draft_without_enabling_launch(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests, QQmlApplicationEngine, QUrl, QTest, QObject
        case = QtInterfaceTests(); case.setUpClass(); case.setUp()
        from types import SimpleNamespace
        case.bridge._atlas_market = SimpleNamespace(marketing=self.control)
        try:
            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty("bridge", case.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/AtlasMarketing.qml")))
            self.assertEqual(len(engine.rootObjects()), 1)
            window = engine.rootObjects()[0]
            window.setProperty("reportData", self.control.dashboard())
            window.show(); QTest.qWait(80)
            self.assertEqual(window.property("reportData")["budget"], "10.00 USDT")
            self.assertTrue(window.findChild(QObject, "atlasMarketingRefresh").property("enabled"))
            window.close()
        finally:
            case.tearDown()
