from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.atlas_market.lead_alerts import LeadAlerts, validate_feed


def event(identity="a" * 64, **changes):
    result = {"id": identity, "customerId": "fictional-customer", "displayName": "Fictional lead",
              "maskedPhone": "••••5678", "receivedAt": "2026-10-18T10:00:00Z", "messageAt": "2026-10-18T09:59:00Z",
              "newLead": True, "source": "ad_referral", "sourceId": "12345"}
    result.update(changes)
    return result


def feed(*items, cursor=None, more=False):
    return {"version": 1, "items": list(items), "cursor": cursor if cursor is not None else items[-1]["id"] if items else "", "hasMore": more}


class LeadAlertsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.http = Mock()
        self.notify = Mock()
        self.control = LeadAlerts(Path(self.temp.name), lambda: ("https://atlas.meshstocks.workers.dev", "private-test-token"), http=self.http, on_alert=self.notify)

    def tearDown(self):
        self.control.close(); self.temp.cleanup()

    def response(self, value):
        self.http.request.return_value = Mock(status_code=200, json=lambda: value)

    def test_initial_backlog_is_visible_without_beeps_and_new_events_alert_once(self):
        self.response(feed(event())); self.control.refresh()
        self.assertEqual(self.control.dashboard()["unread"], 1); self.notify.assert_not_called()
        self.response(feed(event("b" * 64))); self.control.refresh()
        self.notify.assert_called_once()
        self.response(feed(cursor="b" * 64)); self.control.refresh()
        self.notify.assert_called_once()
        self.control.acknowledge("b" * 64); self.assertEqual(self.control.dashboard()["unread"], 1)
        self.control.set_sound(False)
        fresh = LeadAlerts(Path(self.temp.name), self.control.configuration)
        self.assertFalse(fresh.dashboard()["sound"]); self.assertEqual(fresh.dashboard()["unread"], 1); fresh.close()

    def test_feed_is_fixed_loopback_get_and_errors_keep_saved_leads_private(self):
        self.response(feed(event())); self.control.refresh()
        call = self.http.request.call_args
        self.assertEqual(call.args, ("GET", "http://127.0.0.1:3000/api/genie/lead-alerts"))
        self.assertFalse(call.kwargs["allow_redirects"])
        self.http.request.side_effect = RuntimeError("private-test-token")
        self.control.refresh()
        model = self.control.dashboard()
        self.assertFalse(model["connected"]); self.assertEqual(len(model["items"]), 1)
        self.assertNotIn("private-test-token", str(model))

    def test_malformed_feed_rejected_before_cursor_or_events_are_saved(self):
        for value in (feed(event(maskedPhone="+8801712345678")), feed(event(), cursor="b" * 64), feed(event(), event()), feed(more=True)):
            with self.assertRaises(ValueError): validate_feed(value)
        self.response(feed(event(maskedPhone="+8801712345678"))); self.control.refresh()
        self.assertEqual(self.control.dashboard()["items"], [])

    def test_manual_capture_retries_same_request_and_does_not_store_raw_phone_locally(self):
        self.http.request.side_effect = TimeoutError("private-test-token")
        self.control.capture("Fictional", "01712345678", "Wants a product", "Example", "2026-10-19")
        first = self.http.request.call_args.kwargs["json"]
        self.assertEqual(first["followUpAt"], "2026-10-19T10:00:00+06:00")
        self.assertEqual(first["interest"], "Example")
        self.control.capture("Fictional", "01712345678", "Wants a product", "Example", "2026-10-19")
        self.assertEqual(self.http.request.call_args.kwargs["json"]["requestId"], first["requestId"])
        self.assertNotIn("01712345678", str(self.control.dashboard()))
        self.assertNotIn("private-test-token", str(self.control.dashboard()))

    def test_manual_success_is_confirmed_before_status_and_repeated_click_is_not_resubmitted(self):
        def request(method, url, **kwargs):
            return Mock(status_code=200, json=lambda: {"customerId": "fictional-id", "duplicate": False} if method == "POST" else feed())
        self.http.request.side_effect = request
        self.control.capture("Fictional", "01712345678", "Interested")
        self.assertIn("Saved in Atlas CRM", self.control.manual_status)
        count = self.http.request.call_count
        self.control.capture("Fictional", "01712345678", "Interested")
        self.assertEqual(self.http.request.call_count, count)
        self.control.capture("Fictional", "01712345678", "Interested", follow_up="invalid")
        self.assertIn("YYYY-MM-DD", self.control.manual_status)

    def test_native_enquiry_window_opens_with_api_disconnected(self):
        from PySide6.QtCore import QObject, QUrl, Slot, Signal
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtTest import QTest
        from PySide6.QtQuick import QQuickWindow
        class Bridge(QObject):
            projectIntegrationsChanged = Signal()
            @Slot(result="QVariantMap")
            def leadAlertsDashboard(bridge): return self.control.dashboard()
        app = QApplication.instance() or QApplication([])
        bridge = Bridge(); engine = QQmlApplicationEngine(); engine.rootContext().setContextProperty("bridge", bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/LeadAlerts.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]; window.setProperty("report", self.control.dashboard()); window.show(); QTest.qWait(80)
        self.assertFalse(window.findChild(QObject, "saveManualLead").property("enabled"))
        window.findChild(QObject, "manualLeadPhone").setProperty("text", "01712345678")
        self.assertTrue(window.findChild(QObject, "saveManualLead").property("enabled"))
        window.close()


if __name__ == "__main__": unittest.main()
