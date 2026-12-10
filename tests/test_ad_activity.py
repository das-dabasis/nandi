from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

from genie_assistant.integrations.atlas_market.ad_activity import ACCOUNTS, AdActivity, budget_model, state_model, timestamp, validate
from genie_assistant.integrations.atlas_market.ads_reporting import ACCOUNT, AdsReporting
from genie_assistant.integrations.atlas_market.ad_suggestions import audience_summary
from genie_assistant.llm import LLMResponse

DIP = "1919820702182511"


def ad(account=ACCOUNT, identity="123456789", **changes):
    row = dict(account_id=account, account_currency="USD", account_status="ACTIVE", ad_id=identity,
        ad_name="WhatsApp coding ad", campaign="Coding campaign", campaign_id="123456700", adset_id="123456701",
        effective_status="ACTIVE", adset_effective_status="ACTIVE", campaign_effective_status="ACTIVE",
        adset_daily_budget=500, adset_lifetime_budget=0, campaign_daily_budget=None, campaign_lifetime_budget=0,
        adset_start_time="2026-10-18T03:00:00+0000", adset_end_time=None,
        spend="0.47", impressions=611, actions_link_click=9)
    row.update(changes)
    return row


def payload(*rows): return {"status": "done", "data": list(rows), "total_rows": len(rows)}


class AdActivityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.now = datetime(2026, 10, 18, 9, 40, tzinfo=timezone.utc)
        self.http = Mock()
        self.credentials = Mock()
        self.credentials.get.return_value = "private-test-key"
        self.control = AdActivity(self.directory, self.credentials, http=self.http, clock=lambda: self.now)
        self.date_patch = patch("genie_assistant.integrations.atlas_market.ad_activity.today", return_value="2026-10-18")
        self.date_patch.start()
        self.addCleanup(self.date_patch.stop)

    def tearDown(self):
        self.control.close()
        self.temp.cleanup()

    def ingest(self, account=ACCOUNT, rows=None):
        self.control.ingest(payload(*(rows or [ad(account)])), account, "2026-10-12", "2026-10-18")

    def test_three_ads_two_accounts_and_account_only_rows_do_not_count_as_ads(self):
        self.ingest(rows=[ad(), ad(identity="123456790", adset_daily_budget=None, campaign_daily_budget=100, spend="0.03", impressions=33, actions_link_click=1)])
        self.ingest(DIP, [ad(DIP, ad_id=None), ad(DIP, adset_daily_budget=None, spend=None, impressions=None, actions_link_click=None)])
        model = self.control.dashboard()
        self.assertTrue(model["complete"])
        self.assertEqual(model["totalAds"], 3)
        self.assertEqual(model["counts"]["active"], 3)
        self.assertEqual(model["accounts"][0]["spend"], "USD 0.50")
        self.assertEqual(model["accounts"][1]["spend"], "Unavailable")
        self.assertEqual(model["accounts"][1]["ads"][0]["budget"], "Unavailable")

    def test_mixed_budget_units_scope_and_zero_unset_fields(self):
        cases = [
            ({"adset_daily_budget": 500}, "USD 5.00 / day", "Shared ad-set budget"),
            ({"campaign_daily_budget": 100}, "USD 1.00 / day", "Shared campaign budget"),
            ({"campaign_lifetime_budget": 9}, "USD 9.00 total", "Shared campaign budget"),
            ({"adset_daily_budget": 0, "adset_lifetime_budget": 900}, "USD 9.00 total", "Shared ad-set budget"),
            ({"adset_daily_budget": None}, "Unavailable", "Budget not provided by Windsor"),
        ]
        for changes, amount, scope in cases:
            row = validate(payload(ad(**changes)), ACCOUNT)["ads"][0]
            self.assertEqual(budget_model(row, "USD"), (amount, scope))
        row = validate(payload(ad(account_currency="JPY")), ACCOUNT)["ads"][0]
        self.assertEqual(budget_model(row, "JPY")[0], "JPY 500.00 / day")

    def test_missing_metrics_are_not_zero_and_actual_zero_is_preserved(self):
        self.ingest(rows=[ad(spend=None, impressions=0, actions_link_click=0)])
        value = self.control.dashboard()["accounts"][0]["ads"][0]
        self.assertEqual(value["spend"], "Unavailable")
        self.assertEqual(value["impressions"], "0")
        self.assertEqual(value["ctr"], "Unavailable")
        self.ingest(rows=[ad(spend=0, impressions=10, actions_link_click=2)])
        value = self.control.dashboard()["accounts"][0]["ads"][0]
        self.assertEqual(value["spend"], "USD 0.00")
        self.assertEqual(value["cpc"], "USD 0.00")
        self.assertEqual(value["ctr"], "20.00%")

    def test_bad_account_duplicate_currency_partial_rows_and_invalid_counts_rejected(self):
        bad = [payload(ad(DIP)), payload(ad(), ad()), payload(ad(), ad(identity="999999999", account_currency="BDT")),
               payload(ad(impressions=1.2)), payload(ad(spend=-1)), payload(ad(spend="NaN")), payload(ad(adset_start_time="not a date"))]
        incomplete = payload(ad()); incomplete["total_rows"] = 2; bad.append(incomplete)
        for data in bad:
            with self.subTest(data=data), self.assertRaises(ValueError): validate(data, ACCOUNT)

    def test_periods_persist_independently_and_empty_rows_are_honest(self):
        self.ingest()
        fresh = AdActivity(self.directory, self.credentials, clock=lambda: self.now)
        self.assertTrue(fresh.dashboard()["accounts"][0]["ready"])
        self.assertFalse(fresh.dashboard(30)["accounts"][0]["ready"])
        self.control.ingest(payload(), ACCOUNT, "2026-10-12", "2026-10-18")
        account = self.control.dashboard()["accounts"][0]
        self.assertEqual(account["ads"], [])
        self.assertEqual(account["spend"], "Unavailable")
        fresh.close()

    def test_status_and_schedule_are_separate_from_local_run_history(self):
        cases = [("ACTIVE", "Active", "active"), ("PENDING_REVIEW", "In review", "review"),
                 ("IN_PROCESS", "Preparing", "preparing"), ("PAUSED", "Paused", "paused"),
                 ("DISAPPROVED", "Needs attention", "attention"), (None, "Status unavailable", "unknown")]
        for state, label, kind in cases:
            item = validate(payload(ad(effective_status=state)), ACCOUNT)["ads"][0]
            self.assertEqual(state_model(item, self.now), (label, kind))
        item = validate(payload(ad(adset_start_time="2026-10-19T00:00:00Z")), ACCOUNT)["ads"][0]
        self.assertEqual(state_model(item, self.now)[0], "Scheduled")
        item["start"] = None; item["end"] = "2026-10-17T00:00:00+00:00"
        self.assertEqual(state_model(item, self.now)[0], "End date passed")
        self.assertEqual(timestamp(1792281600), "2026-10-18T00:00:00+00:00")
        with self.assertRaises(ValueError): timestamp("2026-10-18T00:00:00")

    def test_only_two_read_requests_with_account_scoping_and_no_redirects(self):
        def request(method, url, **kwargs):
            account = kwargs["params"]["select_accounts"]
            return Mock(status_code=200, json=lambda: payload(ad(account)))
        self.http.request.side_effect = request
        self.control.refresh()
        self.assertTrue(self.control.dashboard()["complete"])
        self.assertEqual(self.http.request.call_count, 2)
        for call in self.http.request.call_args_list:
            self.assertEqual(call.args, ("GET", "https://connectors.windsor.ai/facebook"))
            self.assertIn(call.kwargs["params"]["select_accounts"], ACCOUNTS)
            self.assertEqual(json.loads(call.kwargs["params"]["options"]), {"facebook": {"include_objects_without_insights": "true"}})
            self.assertFalse(call.kwargs["allow_redirects"])
        self.assertNotIn("private-test-key", str(self.control.dashboard()))

    def test_one_failed_account_retains_old_snapshot_and_other_account_still_refreshes(self):
        self.ingest(DIP)
        self.now += timedelta(minutes=40)
        def request(method, url, **kwargs):
            account = kwargs["params"]["select_accounts"]
            if account == DIP: raise RuntimeError("api_key=private-test-key")
            return Mock(status_code=200, json=lambda: payload(ad(account)))
        self.http.request.side_effect = request
        self.control.refresh()
        model = self.control.dashboard()
        self.assertFalse(model["complete"])
        self.assertFalse(model["accounts"][0]["stale"])
        self.assertTrue(model["accounts"][1]["stale"])
        self.assertTrue(model["accounts"][1]["ready"])
        self.assertNotIn("private-test-key", str(model))

    def test_export_includes_both_accounts_and_escapes_names(self):
        self.ingest(rows=[ad(ad_name="<script>unsafe</script>")]); self.ingest(DIP)
        provider = Mock()
        provider.generate.return_value = LLMResponse("Evidence\nManual next step: verify sales. <script>unsafe</script>", "test", "test-local-model", .5, {})
        self.control.advisor.generate_model = provider.generate
        self.control.generate_suggestions(ACCOUNT, "123456789")
        reports = AdsReporting(self.directory)
        text = reports.export(activity=self.control.dashboard()).read_text(encoding="utf-8")
        self.assertIn("dip", text)
        self.assertIn("Shared ad-set budget", text)
        self.assertIn("&lt;script&gt;unsafe&lt;/script&gt;", text)
        self.assertNotIn("<script>", text)
        self.assertNotIn("private-test-key", text)
        self.assertIn("Manual next step", text)
        self.assertIn("AI-generated advice", text)
        reports.close()

    def test_audience_allowlist_preserves_context_without_customer_identifiers(self):
        spec = {"geo_locations": {"countries": ["BD"]}, "age_min": 18, "age_max": 65,
                "flexible_spec": [{"interests": [{"id": "private-interest-id", "name": "Programming"}], "education_statuses": [2]}],
                "custom_audiences": [{"id": "private-customer-audience"}],
                "targeting_automation": {"advantage_audience": 1}, "publisher_platforms": ["facebook"]}
        summary = audience_summary(json.dumps(spec))
        self.assertTrue(summary["available"])
        self.assertIn("Bangladesh", str(summary))
        self.assertIn("in college", str(summary))
        self.assertIn("Programming", str(summary))
        self.assertNotIn("private-customer-audience", str(summary))
        self.assertNotIn("private-interest-id", str(summary))
        self.assertFalse(audience_summary("not-json")["available"])

    def test_model_suggestions_run_only_on_request_and_use_no_personal_memory(self):
        self.ingest(rows=[ad(spend=None, impressions=None, actions_link_click=None)])
        self.now += timedelta(hours=1)
        provider = Mock()
        provider.generate.return_value = LLMResponse("Current situation: data is missing.\nManual next steps: check Meta.", "test", "local-model", .5, {})
        self.control.advisor.generate_model = provider.generate
        self.control.dashboard(); self.control.dashboard()
        provider.generate.assert_not_called()
        self.control.generate_suggestions(ACCOUNT, "123456789")
        review = self.control.dashboard()["accounts"][0]["ads"][0]["suggestions"]
        self.http.request.assert_not_called()
        self.assertEqual(review["model"], "local-model")
        self.assertIn("data is missing", review["body"])
        request = provider.generate.call_args.args[0]
        context = json.loads(request.session_context)
        self.assertTrue(context["stale"])
        self.assertEqual(request.memory_hits, ())
        self.assertEqual(request.conversation_mode, "ad_analysis")
        self.assertNotIn("private-test-key", request.session_context)
        self.assertNotIn("123456789", request.session_context)
        self.assertFalse(review["outdated"])
        self.ingest(rows=[ad(spend=1)])
        self.assertTrue(self.control.dashboard()["accounts"][0]["ads"][0]["suggestions"]["outdated"])

    def test_unavailable_model_has_no_fixed_suggestion_or_remote_error_fallback(self):
        self.ingest()
        provider = Mock()
        provider.generate.side_effect = RuntimeError("private-test-key")
        self.control.advisor.generate_model = provider.generate
        self.control.generate_suggestions(ACCOUNT, "123456789")
        review = self.control.dashboard()["accounts"][0]["ads"][0]["suggestions"]
        self.assertEqual(review["body"], "")
        self.assertIn("Check the master online/offline mode", review["error"])
        self.assertNotIn("private-test-key", str(review))
        self.assertFalse(review["busy"])

    def test_model_report_persists_and_failure_does_not_destroy_it(self):
        self.ingest()
        provider = Mock()
        provider.generate.return_value = LLMResponse("Saved model analysis", "test", "chosen-model", .5, {})
        self.control.advisor.generate_model = provider.generate
        self.control.generate_suggestions(ACCOUNT, "123456789")
        provider.generate.return_value = None
        self.control.generate_suggestions(ACCOUNT, "123456789")
        fresh = AdActivity(self.directory, self.credentials, clock=lambda: self.now)
        review = fresh.dashboard()["accounts"][0]["ads"][0]["suggestions"]
        self.assertEqual(review["body"], "Saved model analysis")
        self.assertTrue(review["error"])
        fresh.close()

    def test_analysis_follows_existing_master_mode_without_action_routing(self):
        from types import SimpleNamespace
        from genie_assistant.conversation.response_router import ResponseRouter
        from genie_assistant.llm import LLMRequest
        answer = LLMResponse("Model review", "test", "model", .5, {})
        local = Mock(); local.generate.return_value = answer
        online = Mock(); online.active_config = object(); online.generate.return_value = answer
        legacy = Mock(); legacy.generate.return_value = answer
        manager = Mock(); manager.mode = "local"; manager.llm_provider.return_value = local
        actions = Mock()
        router = ResponseRouter(generator=Mock(), local_provider=legacy, cloud_provider=Mock(),
            action_router=actions, selected_provider=online, local_model_manager=manager)
        request = LLMRequest("Review ad", "English", "{}", (), conversation_mode="ad_analysis")
        self.assertIs(router.generate_analysis(request), answer)
        local.generate.assert_called_once_with(request)
        online.generate.assert_not_called()
        manager.mode = "online"
        self.assertIs(router.generate_analysis(request), answer)
        online.generate.assert_called_once_with(request)
        legacy.generate.assert_not_called()
        online.generate.return_value = None
        self.assertIsNone(router.generate_analysis(request))
        legacy.generate.assert_not_called()
        online.active_config = None
        self.assertIs(router.generate_analysis(request), answer)
        legacy.generate.assert_called_once_with(request)
        actions.run.assert_not_called()

    def test_native_report_loads_both_accounts_without_paid_controls(self):
        from PySide6.QtCore import QObject, QUrl
        from PySide6.QtWidgets import QApplication
        from PySide6.QtQml import QQmlApplicationEngine
        from PySide6.QtQuick import QQuickWindow
        from PySide6.QtTest import QTest
        self.ingest(); self.ingest(DIP)
        app = QApplication.instance() or QApplication([])
        engine = QQmlApplicationEngine()
        path = Path(__file__).resolve().parents[1] / "qt/qml/AdActivity.qml"
        engine.load(QUrl.fromLocalFile(str(path)))
        self.assertEqual(len(engine.rootObjects()), 1)
        item = engine.rootObjects()[0]
        window = QQuickWindow(); item.setParentItem(window.contentItem())
        item.setProperty("report", self.control.dashboard())
        window.setHeight(760); window.show()
        for width in (560, 1050):
            item.setWidth(width - 40); window.setWidth(width); QTest.qWait(100)
            self.assertFalse(window.grabWindow().isNull())
        def find_visual(parent, name):
            if parent.objectName() == name: return parent
            for child in parent.childItems():
                value = find_visual(child, name)
                if value is not None: return value
            return None
        suggestion_button = find_visual(item, "adSuggestionsButton")
        self.assertIsNotNone(suggestion_button)
        suggestion_button.clicked.emit()
        QTest.qWait(60)
        self.assertEqual(suggestion_button.property("text"), "Hide suggestions")
        self.assertEqual(item.property("report")["totalAds"], 2)
        window.close()


if __name__ == "__main__": unittest.main()
