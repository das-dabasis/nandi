from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from genie_assistant.integrations.atlas_market.ads_reporting import ACCOUNT, AdsReporting


def summary(**changes):
    row = dict(account_id=ACCOUNT, account_name="Chat-Ad account", account_status="ACTIVE", account_currency="BDT",
               spend="50", impressions=1000, reach=700, clicks=40, actions_link_click=20)
    row.update(changes)
    return {"data": [row], "total_rows": 1}


def campaign(name="Campaign A"):
    return {"data": [dict(account_id=ACCOUNT, account_currency="BDT", campaign_id="123", campaign=name,
                         spend="50", impressions=1000, actions_link_click=20)], "total_rows": 1}


class AdsReportingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.http = Mock()
        self.service = AdsReporting(self.directory, http=self.http)

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def ingest(self, account=None, campaigns=None):
        self.service.ingest(account or summary(), campaigns or campaign(), "2026-10-11", "2026-10-17")

    def test_snapshot_survives_restart_and_periods_stay_separate(self):
        self.ingest()
        model = AdsReporting(self.directory).dashboard()
        self.assertEqual(model["metrics"][0]["value"], "BDT 50.00")
        self.assertEqual(model["ctr"], "2.00%")
        self.assertEqual(model["cpc"], "BDT 2.50")
        self.assertFalse(self.service.dashboard(30)["ready"])

    def test_missing_and_zero_metrics_are_distinct(self):
        self.ingest(summary(spend=None, impressions=None, reach=None, clicks=None, actions_link_click=None), {"data": []})
        self.assertTrue(all(m["value"] == "—" for m in self.service.dashboard()["metrics"]))
        self.ingest(summary(spend=0, impressions=0, reach=0, clicks=0, actions_link_click=0), {"data": []})
        model = self.service.dashboard()
        self.assertEqual(model["metrics"][0]["value"], "BDT 0.00")
        self.assertEqual(model["ctr"], "—")

    def test_mismatch_invalid_counts_and_incomplete_reports_rejected(self):
        for changes in [dict(account_id="other"), dict(account_currency=""), dict(spend="NaN"),
                        dict(spend=-1), dict(impressions=1.2), dict(clicks=True)]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.ingest(summary(**changes))
        value = campaign(); value["data"] *= 2; value["total_rows"] = 2
        with self.assertRaises(ValueError): self.ingest(campaigns=value)
        value = summary(); value["total_rows"] = 2
        with self.assertRaises(ValueError): self.ingest(value)
        value = campaign(); value["data"][0]["account_currency"] = "USD"
        with self.assertRaises(ValueError): self.ingest(campaigns=value)

    def test_refresh_uses_only_read_api_and_single_account(self):
        self.service.save_key("private-test-key")
        responses = [Mock(status_code=200), Mock(status_code=200)]
        responses[0].json.return_value = summary()
        responses[1].json.return_value = campaign()
        self.http.request.side_effect = responses
        with patch("genie_assistant.integrations.atlas_market.ads_reporting.today", return_value="2026-10-17"):
            self.service.refresh()
        self.assertEqual(self.http.request.call_count, 2)
        for call in self.http.request.call_args_list:
            self.assertEqual(call.args, ("GET", "https://connectors.windsor.ai/facebook"))
            self.assertEqual(call.kwargs["params"]["select_accounts"], ACCOUNT)
            self.assertFalse(call.kwargs["allow_redirects"])
        self.assertTrue(self.service.dashboard()["ready"])
        self.assertNotIn("private-test-key", str(self.service.dashboard()))

    def test_failed_refresh_retains_report_and_never_displays_exception_secret(self):
        self.ingest()
        self.service.save_key("private-test-key")
        self.http.request.side_effect = RuntimeError("api_key=private-test-key")
        self.service.refresh()
        model = self.service.dashboard()
        self.assertTrue(model["ready"])
        self.assertIn("failed", model["status"])
        self.assertNotIn("private-test-key", str(model))

    def test_missing_key_performs_no_network_io(self):
        with patch.dict("os.environ", {}, clear=True):
            self.service.refresh()
        self.http.request.assert_not_called()

    def test_export_escapes_campaign_names_and_excludes_credentials(self):
        self.ingest(campaigns=campaign('<script>alert("x")</script>'))
        html = self.service.export().read_text(encoding="utf-8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("Print / Save as PDF", html)
        self.assertIn("2026-10-11 to 2026-10-17", html)
        with self.assertRaises(ValueError): self.service.export(30)

    def test_native_window_loads_with_saved_reporting_data(self):
        from PySide6.QtCore import QObject, QUrl, Slot, Signal
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtTest import QTest
        class Bridge(QObject):
            projectIntegrationsChanged = Signal()
            @Slot(int, result="QVariantMap")
            def adsReportingDashboard(bridge, days): return self.service.dashboard(days)
        app = QApplication.instance() or QApplication([])
        self.ingest()
        bridge = Bridge()
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/AdsReporting.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.setProperty("reportData", self.service.dashboard())
        window.show(); QTest.qWait(100)
        self.assertTrue(window.findChild(QObject, "adsReportingExport").property("enabled"))
        window.close()


if __name__ == "__main__": unittest.main()
