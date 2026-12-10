# Automatic collaborator reports in Genie

Open **Project Integrations → Atlas Market → Ad reports**. The collaborator section
joins Atlas tracking campaigns to Meta ad IDs and proposes next tests. The existing
ad dashboard and printable export remain available.

## Configuration

The existing Atlas admin credential is reused through AtlasMarketService. The new
endpoint is `/api/admin/partner-performance?days=7` on the pinned Atlas Worker.
AtlasCRM's Worker and Hosting changes were released on 17 October 2026 after
operator approval. The endpoint returned a complete empty report and Genie saved
it successfully. No real tracking campaigns existed at verification time.
The Windows-protected Windsor API key from Ad reports is reused for read-only ad
metrics, with only Chat-Ad account requested. No connector credential is copied
from Codex. Missing credentials/data, mismatched accounts and duplicate ad mappings
cannot create estimated costs or sales.

The seven-day report refreshes every 15 minutes while Genie runs; manual refresh
also supports 30 and 90 days. Windsor's cache/plan controls upstream freshness.
Atlas data can refresh even when Windsor is unavailable; Meta costs then appear
unavailable. Failed Atlas refreshes retain the previous dated snapshot and disclose
failure. SQLite stores sanitized snapshots under the ignored ads_reporting folder.
Monitoring stops when Genie closes and resumes on startup; it is not a hosted
24-hour service. Selected older periods show their saved snapshots until refreshed.

## Metrics and suggestions

For each collaborator/creative: first-touch tracked visits, orders attributed to
those visits, currently non-refunded verified-and-delivered sales, converted-visit
rate, exact-ad media spend, cost per completed sale and attributed revenue by
currency. Media return is shown only with complete revenue amount coverage and
matching currency. It excludes tax, product costs and collaborator fees; it does
not establish profit or incremental revenue. Recent cohorts continue to mature for
the 30-day attribution window. Mixed organic/paid link use invalidates paid-only
interpretation. No sales are inferred from clicks.

Deterministic next-test suggestions disclose missing ad mapping or source data,
pending payment review/delivery and low evidence. Fewer than 100 accepted visits or
five completed sales triggers a conservative limited-evidence message; these are
heuristic thresholds, not statistical significance. No collaborator ranking or
automatic budget increase is made from that rule. All campaign, budget, outreach,
payment and payout decisions remain with the operator and specialist.

## Verification

`python -m unittest genie_assistant.tests.test_partner_performance` tests period and
identity validation, duplicate mapping rejection, missing-cost handling, privacy,
snapshot persistence, failure retention and revenue currency/coverage checks.
The Qt window reads this service through GenieBridge; the application owns its
monitor lifecycle. Trading and other intelligence execution paths are unchanged.

Cost-per-sale and media-return comparisons are withheld unless the Meta account
timezone matches Atlas Bangladesh dates (Asia/Dhaka or Asia/Dacca). Media spend
can still be displayed separately, with the alignment warning.
