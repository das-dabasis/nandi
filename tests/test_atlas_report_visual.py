from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest

from genie_assistant.tests.test_atlas_business import report
from genie_assistant.integrations.atlas_market.report_visual import dashboard_model, render_dashboard_html, export_dashboard


class AtlasVisualReportTests(unittest.TestCase):
    def test_dashboard_uses_existing_totals_and_keeps_currencies_separate(self):
        value = report()
        value["money"].append({"currency":"USD","orderValue":100,"verifiedReceipts":0})
        model = dashboard_model(value)
        self.assertEqual([row["value"] for row in model["metrics"]], [3,2,1,2])
        self.assertEqual([row["currency"] for row in model["money"]], ["USDT","USD"])
        self.assertIn("not available", " ".join(model["limitations"]))
        self.assertNotIn("conversion rate", str(model))

    def test_zero_values_do_not_create_artificial_bar_segments(self):
        value = report()
        for key in value["totals"]: value["totals"][key] = 0
        value["money"] = [{"currency":"USD","orderValue":0,"verifiedReceipts":0}]
        value["topProducts"] = []
        model = dashboard_model(value)
        self.assertTrue(all(row["fraction"] == 0 for row in model["queues"]))
        self.assertEqual(model["money"][0]["receiptFraction"], 0)
        self.assertIn("No payment-review", model["summary"])

    def test_stale_and_incomplete_reports_show_explicit_warnings(self):
        value = report(); value["coverage"]["complete"] = False
        now = datetime.fromisoformat(value["generatedAt"]) + timedelta(hours=2)
        html = render_dashboard_html(value, now=now)
        self.assertIn("Incomplete coverage", html)
        self.assertIn("older than 30 minutes", html)

    def test_untrusted_product_names_are_escaped_and_private_fields_excluded(self):
        value = report(); value["topProducts"][0]["name"] = '<script>alert("unsafe")</script>'
        html = render_dashboard_html(value)
        self.assertNotIn('<script>', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('private buyer', html)
        self.assertNotIn('fetch(', html)
        self.assertNotIn('https://', html)

    def test_export_is_a_standalone_printable_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            path = export_dashboard(report(), Path(directory))
            html = path.read_text(encoding="utf-8")
            self.assertIn('<!doctype html>', html)
            self.assertIn('Print / Save as PDF', html)
            self.assertIn('@media print', html)
            self.assertIn('No USD/USDT conversion', html)

    def test_empty_report_has_honest_empty_state_and_cannot_be_exported(self):
        self.assertFalse(dashboard_model(None)["ready"])
        with self.assertRaises(ValueError): render_dashboard_html(None)

    def test_activity_and_backlog_use_distinct_scopes(self):
        html = render_dashboard_html(report())
        self.assertIn('Active queues across all dates', html)
        self.assertIn('not a customer conversion funnel', html)
        self.assertIn('Order value includes unpaid orders', html)

    def test_native_visual_window_loads_and_matches_the_report_data(self):
        from genie_assistant.tests.test_qt_interface import QtInterfaceTests, QQmlApplicationEngine, QUrl, QTest, QObject
        case = QtInterfaceTests()
        case.setUpClass()
        case.setUp()
        from types import SimpleNamespace
        case.bridge._atlas_market = SimpleNamespace(business=SimpleNamespace(
            store=SimpleNamespace(latest=lambda: report()), status="Test report"))
        try:
            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty('bridge', case.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'qt/qml/AtlasBusinessReport.qml')))
            self.assertEqual(len(engine.rootObjects()), 1)
            window = engine.rootObjects()[0]
            model = dashboard_model(report())
            window.setProperty('reportData', model)
            window.show()
            QTest.qWait(60)
            self.assertEqual(window.property('reportData')['metrics'][0]['value'], 3)
            self.assertTrue(window.findChild(QObject, 'atlasVisualExport').property('enabled'))
            window.close()
        finally:
            case.tearDown()
