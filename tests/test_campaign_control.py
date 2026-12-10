from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.atlas_market.ads_reporting import ACCOUNT
from genie_assistant.integrations.atlas_market.campaign_actions import CampaignActions, CampaignError, SOURCE, result_id
from genie_assistant.integrations.atlas_market.campaign_control import CampaignControl


def catalog():
    specs = {
        "create_campaign": {"name": "string", "objective": "string", "status": "string", "special_ad_categories": "array", "is_adset_budget_sharing_enabled": "boolean"},
        "duplicate_adset": {"adset_id": "string", "campaign_id": "string", "deep_copy": "boolean", "status_option": "string"},
        "update_adset": {"adset_id": "string", "name": "string", "start_time": "string", "end_time": "string"},
        "set_adset_budget": {"adset_id": "string", "budget_type": "string", "amount": "integer"},
        "create_ad": {"adset_id": "string", "name": "string", "status": "string", "creative": "object"},
        "enable_ad": {"ad_id": "string"}, "enable_adset": {"adset_id": "string"},
        "enable_campaign": {"campaign_id": "string"}, "pause_campaign": {"campaign_id": "string"},
    }
    return {name: {"type": "object", "additionalProperties": False,
                   "properties": {k: {"type": t} for k, t in fields.items()}, "required": list(fields)}
            for name, fields in specs.items()}


class CampaignControlTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = datetime(2026, 10, 18, 10, tzinfo=timezone.utc)
        self.http = Mock()
        credentials = Mock()
        credentials.get.return_value = "secret-test-key"
        self.control = CampaignControl(Path(self.temp.name), credentials, http=self.http, clock=lambda: self.now)
        self.credentials = credentials
        self.responses = []
        self.fail = ""

        def request(method, url, **kwargs):
            self.responses.append((method, url, kwargs))
            if method == "GET":
                data = ([{"id": k, "schema": v} for k, v in catalog().items()] if url.endswith("/actions") else
                        {"data": [{"account_id": ACCOUNT, "account_currency": "USD", "account_status": "ACTIVE", "effective_status": "ACTIVE", **SOURCE}], "total_rows": 1})
            else:
                action = kwargs["json"]["action"]
                if action == self.fail:
                    raise TimeoutError("api_key=secret-test-key")
                ids = {"create_campaign": "900000001", "duplicate_adset": "900000002", "create_ad": "900000003"}
                data = {"result": {"id": ids[action]}} if action in ids else {"result": {"success": True}}
            response = Mock(status_code=200)
            response.json.return_value = data
            return response
        self.http.request.side_effect = request

    def tearDown(self):
        self.temp.cleanup()

    def run_data(self): return self.control.dashboard()["runs"][0]
    def writes(self): return [r[2]["json"] for r in self.responses if r[0] == "POST"]

    def test_plan_is_local_validated_and_persistent(self):
        identity = self.control.plan()
        self.http.request.assert_not_called()
        fresh = CampaignControl(Path(self.temp.name), self.credentials)
        self.assertEqual(fresh.dashboard()["runs"][0]["id"], identity)
        self.assertEqual(self.run_data()["estimatedTotal"], "USD 1.15")
        for budget, days in [(50, 1), (100, 3), (901, 1), (100, 0), (True, 1), (100.0, 1)]:
            with self.subTest(budget=budget, days=days), self.assertRaises(CampaignError):
                self.control.plan(budget, days)

    def test_prepare_preserves_creative_and_targeting_and_never_activates(self):
        identity = self.control.plan()
        self.control.prepare(identity)
        self.assertEqual(self.run_data()["state"], "ready")
        writes = self.writes()
        self.assertEqual(len(writes), 5)
        self.assertTrue(all(w["account"] == ACCOUNT for w in writes))
        self.assertFalse(any(w["action"].startswith("enable") for w in writes))
        self.assertEqual(writes[1]["params"]["adset_id"], SOURCE["adset_id"])
        self.assertEqual(writes[1]["params"]["status_option"], "paused")
        self.assertFalse(writes[1]["params"]["deep_copy"])
        self.assertEqual(writes[3]["params"], {"adset_id": "900000002", "budget_type": "lifetime", "amount": 100})
        self.assertEqual(writes[4]["params"]["creative"], {"creative_id": SOURCE["creative_id"]})
        self.assertEqual(writes[2]["params"]["end_time"], self.run_data()["end"])
        self.assertTrue(all(r[2]["allow_redirects"] is False for r in self.responses))

    def test_publish_requires_approval_and_activates_campaign_last_once(self):
        identity = self.control.plan()
        self.control.prepare(identity)
        with self.assertRaises(CampaignError): self.control.publish(identity)
        self.assertEqual(len(self.writes()), 5)
        self.control.publish(identity, True)
        self.assertEqual([w["action"] for w in self.writes()][-3:], ["enable_ad", "enable_adset", "enable_campaign"])
        self.assertEqual(self.run_data()["state"], "submitted")
        self.control.publish(identity, True)
        self.control.prepare(identity)
        self.assertEqual(len(self.writes()), 8)
        with self.assertRaises(CampaignError): self.control.plan()
        self.control.pause(identity)
        self.assertEqual(self.run_data()["state"], "paused")
        self.control.plan()

    def test_unknown_create_stops_without_retries_after_restart(self):
        identity = self.control.plan()
        self.fail = "duplicate_adset"
        self.control.prepare(identity)
        self.assertEqual(self.run_data()["state"], "uncertain")
        self.assertNotIn("secret-test-key", str(self.control.dashboard()))
        fresh = CampaignControl(Path(self.temp.name), self.credentials, http=self.http)
        fresh.prepare(identity)
        fresh.publish(identity, True)
        self.assertEqual(len(self.writes()), 2)
        self.assertEqual(self.control.dashboard()["receipts"][0]["state"], "pending")
        with self.assertRaises(CampaignError): self.control.plan()
        self.control.pause(identity)
        self.assertEqual(self.run_data()["state"], "paused")

    def test_missing_entity_id_is_not_guessed_or_activated(self):
        identity = self.control.plan()
        self.control.actions.execute = Mock(return_value={"result": "Campaign 'Genie test 2026' created successfully with status PAUSED."})
        self.control.prepare(identity)
        self.assertEqual(self.run_data()["state"], "uncertain")
        self.assertEqual(self.control.actions.execute.call_count, 1)
        with self.assertRaises(CampaignError): self.control.reconcile(identity)
        self.control.reconcile(identity, True)
        self.assertEqual(self.run_data()["state"], "reconciled")
        self.control.publish(identity, True)
        self.assertEqual(self.control.actions.execute.call_count, 1)

    def test_schema_or_source_mismatch_blocks_before_any_write(self):
        for mode in ["currency", "schema"]:
            with self.subTest(mode=mode):
                identity = self.control.plan()
                if mode == "currency":
                    self.control.actions.verify_source = Mock(side_effect=CampaignError("Source mismatch"))
                else:
                    self.control.actions.verify_source = Mock()
                    self.control.actions.catalog = Mock(return_value={})
                self.control.prepare(identity)
                self.assertEqual(self.run_data()["state"], "blocked")
        self.assertEqual(self.writes(), [])

    def test_expired_approval_cannot_enable_paid_run(self):
        identity = self.control.plan()
        self.control.prepare(identity)
        self.now += timedelta(minutes=11)
        self.control.publish(identity, True)
        self.assertEqual(self.run_data()["state"], "blocked")
        self.assertEqual(len(self.writes()), 5)

    def test_activation_timeout_can_be_paused_and_never_replayed(self):
        identity = self.control.plan()
        self.control.prepare(identity)
        self.fail = "enable_campaign"
        self.control.publish(identity, True)
        self.assertEqual(self.run_data()["state"], "uncertain")
        self.control.publish(identity, True)
        self.assertEqual(len(self.writes()), 8)
        self.control.pause(identity)
        self.assertEqual(self.run_data()["state"], "paused")

    def test_crash_leaves_durable_claim_not_replayed_by_second_instance(self):
        identity = self.control.plan()
        self.control._claim(identity, "draft", "preparing")
        fresh = CampaignControl(Path(self.temp.name), self.credentials, http=self.http)
        fresh.prepare(identity)
        fresh.publish(identity, True)
        self.assertEqual(self.writes(), [])
        self.assertIn("Interrupted", fresh.dashboard()["runs"][0]["message"])
        with self.assertRaises(CampaignError): fresh.plan()

    def test_result_identifier_requires_explicit_matching_key(self):
        for payload in [{"result": "Created 123456"}, {"result": {"id": "123456", "campaign_id": "789012"}}, {"result": {"id": "abc"}}]:
            with self.assertRaises(CampaignError): result_id(payload, "campaign")

    def test_real_transport_rejects_currency_or_wrong_story(self):
        for row in [{"account_currency": "BDT"}, {"effective_object_story_id": "other"}, {"effective_status": "DISAPPROVED"}, {"account_status": "DISABLED"}]:
            response = Mock(status_code=200)
            response.json.return_value = {"data": [{"account_id": ACCOUNT, "account_currency": "USD", "account_status": "ACTIVE", "effective_status": "ACTIVE", **SOURCE, **row}]}
            self.http.request.side_effect = None
            self.http.request.return_value = response
            with self.assertRaises(CampaignError): self.control.actions.verify_source()

    def test_older_draft_cannot_create_an_overlapping_second_run(self):
        first = self.control.plan()
        second = self.control.plan()
        self.control.prepare(first)
        self.control.prepare(second)
        self.assertEqual(len(self.writes()), 5)
        self.assertIn("overlaps", self.control.dashboard()["status"])

    def test_http_errors_and_redirects_never_expose_remote_messages(self):
        for status in [302, 403, 500]:
            self.http.request.side_effect = None
            self.http.request.return_value = Mock(status_code=status, text="api_key=secret-test-key")
            with self.assertRaises(CampaignError) as error: self.control.actions.catalog()
            self.assertNotIn("secret-test-key", str(error.exception))

    def test_native_review_requires_approval_and_keeps_it_during_unchanged_refresh(self):
        from PySide6.QtCore import QObject, QUrl, Slot, Signal
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtTest import QTest
        from PySide6.QtQuick import QQuickWindow
        class Bridge(QObject):
            projectIntegrationsChanged = Signal()
            @Slot(result="QVariantMap")
            def campaignControlDashboard(bridge): return self.control.dashboard()
        app = QApplication.instance() or QApplication([])
        identity = self.control.plan()
        self.control.prepare(identity)
        bridge = Bridge()
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/CampaignControl.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.setProperty("modelData", self.control.dashboard())
        window.show(); QTest.qWait(100)
        def item_named(item, name):
            if item.objectName() == name: return item
            for child in item.childItems():
                found = item_named(child, name)
                if found is not None: return found
            return None
        # Repeater delegates belong to the visual tree, not QObject.findChild's tree.
        publish = item_named(window.contentItem(), "campaignPublish")
        approval = item_named(window.contentItem(), "campaignApproval")
        self.assertFalse(publish.property("enabled"))
        approval.setProperty("checked", True)
        self.assertTrue(publish.property("enabled"))
        QTest.qWait(1600)
        self.assertTrue(approval.property("checked"))
        for width in (560, 880):
            window.setWidth(width); QTest.qWait(80)
            self.assertFalse(window.grabWindow().isNull())
        window.close()


if __name__ == "__main__": unittest.main()
