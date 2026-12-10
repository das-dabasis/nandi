from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.atlas_market.ads_reporting import ACCOUNT, AdsReporting
from genie_assistant.integrations.atlas_market.partner_performance import PartnerPerformance


def attribution():
    return {"schemaVersion":1,"service":"atlas-partner-performance","complete":True,"generatedAt":datetime.now(timezone.utc).isoformat(),
            "days":7,"from":"2026-10-11","to":"2026-10-17","rows":[{
                "partnerId":"P1","campaignId":"C1","partnerName":"Fictional collaborator","label":"Test creative","creative":"A","hypothesis":"Clearer headline",
                "metaAccountId":ACCOUNT,"metaAdId":"123","visits":120,"telegramStarts":40,"orders":12,"verifiedSales":6,
                "cohortOrders":12,"cohortSales":6,"convertedVisits":5,"legacyOrders":0,"pendingReview":1,"pendingDelivery":1}]}


def ads():
    return {"status":"done","data":[{"account_id":ACCOUNT,"ad_id":"123","account_currency":"BDT","account_timezone":"Asia/Dhaka","spend":"120","impressions":1500,"actions_link_click":130}]}


class PartnerPerformanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.service=Mock();self.service._configuration.return_value=('https://atlas.meshstocks.workers.dev','private-admin-secret')
        self.ads=AdsReporting(self.root)
        self.control=PartnerPerformance(self.service,self.ads,self.root)

    def tearDown(self):
        self.control.close();self.ads.close();self.temp.cleanup()

    def test_mapping_joins_costs_and_snapshot_retrieval(self):
        self.control.save(attribution(),ads(),7)
        model=self.control.dashboard()
        row=model['rows'][0]
        self.assertEqual(row['spend'],'BDT 120.00')
        self.assertEqual(row['costPerSale'],'BDT 20.00')
        self.assertEqual(row['conversion'],'4.2%')
        self.assertIn('payment evidence',row['suggestion'])
        self.assertFalse(self.control.dashboard(30)['ready'])
        self.assertEqual(PartnerPerformance(self.service,self.ads,self.root).dashboard()['rows'],model['rows'])

    def test_missing_costs_and_unmapped_ad_never_become_zero(self):
        self.control.save(attribution(),None,7)
        self.assertEqual(self.control.dashboard()['rows'][0]['spend'],'Unavailable')
        value=attribution();value['rows'][0].update(metaAccountId=None,metaAdId=None)
        self.control.save(value,ads(),7)
        row=self.control.dashboard()['rows'][0]
        self.assertEqual(row['costPerSale'],'—')
        self.assertIn('unique Meta ad',row['suggestion'])

    def test_duplicate_mappings_wrong_accounts_and_bad_counts_rejected(self):
        value=attribution();value['rows'].append({**value['rows'][0],'campaignId':'C2'})
        with self.assertRaises(ValueError):self.control.save(value,ads(),7)
        value=ads();value['data'][0]['account_id']='other'
        with self.assertRaises(ValueError):self.control.save(attribution(),value,7)
        value=attribution();value['rows'][0]['convertedVisits']=121
        with self.assertRaises(ValueError):self.control.save(value,ads(),7)
        value=attribution();value['complete']=False
        with self.assertRaises(ValueError):self.control.save(value,ads(),7)

    def test_unknown_private_fields_are_not_stored(self):
        value=attribution();value['rows'][0]['buyer']='private-buyer';value['secret']='private-key'
        self.control.save(value,ads(),7)
        self.assertNotIn('private-buyer',str(self.control.dashboard()))
        self.assertNotIn('private-key',str(self.control.dashboard()))

    def test_failure_retains_last_report_and_sanitizes_secrets(self):
        self.control.save(attribution(),ads(),7)
        self.service._http.request.side_effect=RuntimeError('private-admin-secret')
        self.control.refresh()
        model=self.control.dashboard()
        self.assertTrue(model['ready']);self.assertNotIn('private-admin-secret',str(model))

    def test_attribution_can_refresh_without_meta_key(self):
        self.service._http.request.return_value=Mock(status_code=200)
        self.service._http.request.return_value.json.return_value=attribution()
        self.control.refresh()
        self.assertTrue(self.control.dashboard()['ready'])
        self.assertEqual(self.service._http.request.call_args.args[0],'GET')

    def test_revenue_requires_complete_same_currency_coverage(self):
        value=attribution();value['rows'][0].update(revenue=[{'currency':'BDT','value':360}],revenueKnownSales=6)
        self.control.save(value,ads(),7)
        self.assertEqual(self.control.dashboard()['rows'][0]['mediaReturn'],'3.00x')
        value['rows'][0]['revenue'][0]['currency']='USDT'
        self.control.save(value,ads(),7)
        self.assertEqual(self.control.dashboard()['rows'][0]['mediaReturn'],'Unavailable')
        value['rows'][0]['revenue'][0]['currency']='BDT';value['rows'][0]['revenueKnownSales']=5
        self.control.save(value,ads(),7)
        self.assertEqual(self.control.dashboard()['rows'][0]['mediaReturn'],'Unavailable')

    def test_different_timezone_suppresses_misleading_cost_comparisons(self):
        value=ads();value['data'][0]['account_timezone']='America/New_York'
        self.control.save(attribution(),value,7)
        row=self.control.dashboard()['rows'][0]
        self.assertEqual(row['costPerSale'],'—')
        self.assertIn('timezone',row['suggestion'])

    def test_export_contains_escaped_collaborator_outcomes_and_suggestions(self):
        from genie_assistant.tests.test_ads_reporting import summary,campaign
        self.ads.ingest(summary(),campaign(),'2026-10-11','2026-10-17')
        value=attribution();value['rows'][0]['partnerName']='<script>unsafe</script>'
        self.control.save(value,ads(),7)
        exported=self.ads.export(collaborators=self.control.dashboard()).read_text(encoding='utf-8')
        self.assertIn('Collaborator attribution',exported)
        self.assertIn('BDT 20.00',exported)
        self.assertNotIn('<script>',exported)
