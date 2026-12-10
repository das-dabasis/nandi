# Advertising reports in Genie

The **Collaborator performance & next tests** section joins Atlas attribution with
uniquely mapped Meta ads. See [collaborator setup](collaborator_performance.md) for
the prepared endpoint, release requirements and measurement limitations.

Open **Project Integrations → Atlas Market → Ad reports** after restarting Genie.
The specialist manages SMM Client campaigns; this dashboard only reads reporting.
The service is pinned to Chat-Ad account `1808230676979752`. It never creates,
enables, pauses, edits or funds advertising. Trading paths are not involved.
The **Run ad again** button opens the separate [reviewed repeat workflow](campaign_control.md),
which can prepare paused copies and submit one after explicit spending approval.
Reporting refresh itself still makes only read requests.
The new [ad activity report](ad_activity.md) at the top separately displays all
available ad rows from Chat-Ad account and dip, including externally created ads.
Campaign summaries and collaborator attribution below remain Chat-Ad-only.

The dashboard offers 7, 30 and 90-day snapshots including today in Bangladesh time,
spend, impressions, account-level reach, link clicks, link click rate, cost per link
click and campaign comparisons. Reach is never summed across campaigns. Missing
metrics appear as dashes, while actual zero values remain zero. Empty campaign
responses do not prove an account has no campaigns: unpublished drafts and rows
outside the reporting period may be absent. Revenue, customers and ROAS are not
inferred from clicks or Atlas orders.

## Automatic refresh

The chat's Windsor connection does not automatically authorize the Genie process.
Enter your Windsor API key in the dashboard's password field, then **Save key** and
**Refresh report**. Never paste a key into chat. On Windows it is protected with the
existing per-user DPAPI CredentialStore, under the ignored application data folder.
`WINDSOR_API_KEY` is also supported for process-level configuration. The key is not
returned in dashboard models, exports, status text or logs. Windsor API keys may
cover other connected sources, but this service requests only the pinned account.

The runtime uses the official [Windsor Connectors API](https://windsor.ai/api-documentation/),
which requires a key in the HTTPS query string. Redirects are disabled and request
exceptions are sanitized so URLs containing credentials are not displayed. Avoid
enabling HTTP debug logging. Two read-only GETs fetch the account summary and
campaign comparisons for identical explicit dates. Malformed, mismatched, duplicate
or visibly incomplete responses are rejected together; older snapshots are retained.

Genie checks the seven-day report every 15 minutes while open. Other periods refresh
when selected and requested. This schedule does not override Windsor's upstream
cache or subscription limits; no paid upgrade or forced refresh is requested.
Snapshots over 30 minutes old or ending before today show a stale warning. Retain
the retrieval timestamp and date range when using **Export / Print**. The standalone
HTML export can be printed or saved as PDF using a browser.

## Integration and verification

`AtlasMarketService.ads_reporting` owns SQLite snapshots and protected credentials.
Application startup and shutdown own its monitor. GenieBridge exposes dashboard,
refresh, private key save and export slots; AdsReporting.qml renders the result.
The existing marketing draft panel is preserved.

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_ads_reporting
```

The initial imported snapshot is from the verified Windsor tool query, retrieved
on 17 October 2026 for 11–17 October. It has no delivery measurements and no campaign
rows. It is a saved snapshot, not a continuously updating connection until a runtime
credential is configured. No API or connector credentials are copied from Codex.
