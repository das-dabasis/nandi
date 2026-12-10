# Atlas Market marketing in Genie

Open **Project integrations → Atlas Market → Marketing** after restarting Genie.
This native Qt panel saves a Bangladesh campaign plan with English and Bengali draft
copy, a fixed **10 USDT total authorization**, launch prerequisites, and sourced metrics.
It does not launch, fund, enable, pause, or alter advertisements. Opening Ads Manager
only opens Meta's website. Existing Facebook reply automation is separate.

## Current campaign state

Draft only. No spend has been executed by this integration. The user selected
Bangladesh with English and Bengali. Adults 18+ is a proposed audience; final duration,
creative, Page, billing account and funding are not configured. The landing URL opens
the Firebase catalog with a dedicated `utm_campaign=atlas_bd_pilot` label. UTM labels
alone do not record visitors or connect Telegram orders to advertisements. There is
no claim of guaranteed sales, ROAS, or customer-acquisition cost.

The supplied Page URL `https://www.facebook.com/chatgtp/` is saved in the local plan.
Its public lookup was blocked by Facebook; its numeric Page ID, control permissions
and relationship to the ad account are not verified. The panel's **Save Page** control
can update that address without granting advertising permissions.

The dashboard deliberately displays missing measurements as a dash, not zero.
It keeps Meta's billing currency separate from USDT; no USD/USDT parity is assumed.
Verified Atlas orders from the business report are not labelled ad conversions.

## Private reporting configuration

Configure a Meta application/system user authorized for the selected account with
`ads_read`, or use an authorized reporting connection to inspect account access.
A Codex plugin connection does not automatically provide credentials to the Genie
desktop runtime. No connector credential is copied or reused by this service.

The desktop runtime reads these values from process environment variables or its
ignored file `genie_assistant/data/atlas_market/marketing/.env`:

```dotenv
META_ADS_ACCESS_TOKEN=
META_AD_ACCOUNT_ID=
META_PAGE_ID=
META_CAMPAIGN_ID=
META_GRAPH_VERSION=
```

Use the version supported by the Meta app (format `vNN.0`), not an arbitrary example.
No access token belongs in chat, source code, QML or logs. `.env` and the local SQLite
store are excluded by the repository's existing Git rules.

**Refresh metrics** makes only one read-only GET to the pinned HTTPS Meta Graph
campaign insights endpoint, with an Authorization header, a 20-second timeout, and
redirects disabled. Campaign/account identities, requested dates and currency must
match. Pagination, incomplete metrics, negative/non-finite values and malformed
payloads are rejected. Raw API error text and extra fields are not saved or shown.
Rate-limit responses defer requests for 15 minutes. Failed or empty responses retain
the previous snapshot and clearly report the failure. Stored snapshots older than
30 minutes show a stale warning. The reporting window starts on the locally saved
campaign-plan date (Bangladesh time) and ends today.

Reach is Meta's estimate. Link click rate is link clicks divided by impressions;
cost per link click uses ad-account currency. Spend can exclude taxes and billing fees.

Monitoring runs every 15 minutes while Genie is open, with a persisted pause setting.
Closing Genie stops local reporting; it does not stop external ads. Pausing the
monitor also does not pause an ad. No duplicate campaign can be created because
the implementation contains no advertising write endpoint.

## Before the first paid launch

1. Confirm the intended Facebook Page, ad account and final ad creative.
2. Verify the account's accepted billing method/currency and current conversion of
   the authorized 10 USDT. Include payment/conversion fees and applicable taxes in
   that ceiling. Never enter 10 as a daily budget.
3. Verify Meta's minimum budget, campaign/ad-set lifetime limits, duration and any
   other active ad sets before enabling anything. If the full cost cannot be capped
   within the authorization, do not launch or silently increase the limit.
4. Obtain a concrete campaign preview and funding configuration. This module does
   not execute a launch; use the authorized Ads Manager workflow or add a separately
   tested write integration after account access and the final budget are verified.
5. Configure the resulting campaign ID for reporting. Add consent-aware website/
   Telegram attribution before reporting confirmed customers or advertising ROI.

Meta's own [Marketing API collection](https://www.postman.com/meta/facebook-marketing-api/request/u07tack/get-ad-insights-l1)
documents the insights fields. Check current app/version requirements in
[Meta's Insights documentation](https://developers.facebook.com/docs/marketing-api/insights/)
when configuring access.

## Integration and verification

`AtlasMarketService.marketing` owns a separate local SQLite plan/snapshot store.
Application startup/shutdown owns its reporting thread. `GenieBridge` exposes a
sanitized dashboard, refresh, monitoring toggle and Ads Manager link to
`AtlasMarketing.qml`. Existing business, bot, supplier and live trading paths are
unchanged. No Firebase or Cloudflare deployment is required for the local panel.

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_atlas_marketing
```
