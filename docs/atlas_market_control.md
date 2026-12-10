# Atlas Market hosted bot control

## Visual business overview and shareholder export

Open **Project Integrations → Atlas Market → Visual business report** for a
separate responsive dashboard window. It shows four activity/attention cards,
per-currency order-value/verified-receipt bars, current backlog bars and top-product
order counts. The headline summarizes the next operating priority. Data time is
shown in Bangladesh time; snapshots older than 30 minutes and incomplete scans
are explicitly flagged. These are period flows and all-date queues, not a cohort
conversion funnel, and no growth/return/profit percentages are invented.

**Share / Print** writes a standalone shareholder snapshot into
`data/atlas_market/shareholder_reports/` and opens it in the system browser.
The HTML file works offline, includes all styling/charts, has no external
resources or API credentials and contains only validated aggregate data. Share
that file or use its **Print / Save as PDF** control in your browser. Exported
snapshots are fixed in time; they do not automatically fetch new data. They are
not published or sent to shareholders automatically. The in-app browser may
block local-file previews; the file can be opened by the operator directly.

The native dashboard and HTML exporter share `report_visual.py`'s presentation
model, keeping totals and currency/coverage warnings aligned. Existing text-chat
reports remain available for voice/accessibility. Local visual/print export needs
no new Cloudflare or Firebase deployment. Reopen Genie to load the visual window.

## Business reports and operating rules (2026-10-16)

The new report endpoint was subsequently deployed to the existing atlas Worker
with operator approval. Genie's real service successfully fetched and persisted
the live report; unauthenticated access was rejected. The existing bot stayed
enabled. Reopen Genie to load the new UI/monitor. The earlier 404 check described
below is a historical pre-deployment observation.

The Atlas panel adds **Refresh business report**, **Read business report**, an
automatic-report rule and a 24-hour bot rule. The operator selected automatic
reports/backlog checks and 24-hour availability. Defaults are saved once in
`data/atlas_market/atlas_business.sqlite`; subsequent user changes survive restart.
While unlocked Genie is running, it refreshes 30-day reports and checks the bot
every 15 minutes. Unknown bot state never triggers enable. Manual **Bot off**
pauses the 24-hour rule before disabling. Closing Genie leaves the hosted state
alone; the local monitor does not run while the computer/app is closed.

The report requires Atlas's new admin business-report endpoint. It includes order
value, manually verified receipts by currency, delivery flow, top ordered products,
review/delivery backlogs and 24-hour overdue counts. Failed refresh keeps the last
snapshot with an unavailable status and its original data timestamp. Reports flag
incomplete coverage and do not invent profit, costs, fees or customer conversion.
They cover the Telegram shop, not Firebase contact records. Aggregate snapshots
and local audit outcomes persist in SQLite and are covered by Genie data backup.

Ask **“Show Atlas business report”**, **“Atlas sales report”** or **“Operate Atlas
business”** in normal chat. Explicit refresh/generate/show requests retrieve new
data; the operate request runs the saved reporting/bot-availability policy. General
chat cannot expand the action allowlist or approve payments. Development mode
retains its project-edit workflow. Payment approval, delivery confirmation, price
changes, purchases, refunds and customer messages remain manual in this version.
Backlog alerts are local panel/report findings, not automatically sent messages.

No deployment occurs from Genie. On 2026-10-16 the live bot-control connection
responded successfully, but the new report route was still 404. AtlasCRM must
release the prepared endpoint with operator approval before real reports work.

Open **Project Integrations → Atlas Market → Check status**, then use **Bot on**
or **Bot off**. This Qt integration manages a remote Cloudflare bot gate; it does
not launch local polling, modify a webhook or disable/delete the Worker. Closing
Genie has no effect on the hosted switch. Status is unknown until an authenticated
request succeeds. Buttons remain disabled when unknown or an operation is busy.

The AtlasCRM private `.env` supplies `ATLAS_WORKER_URL` and `ATLAS_ADMIN_TOKEN`.
Only the exact HTTPS Atlas Worker origin is allowed; redirects are refused. The
admin token must match its separate Cloudflare Secret and must be at least 32
characters. Genie reads only these two settings, not supplier/bot credentials.
Environment overrides take precedence. Nothing is copied into the chat, source,
GUI snapshot or log. Network failures use fixed safe messages.

The prepared Worker contract is:

- GET `/api/admin/bot-state` with `Authorization: Bearer <admin token>`.
- POST the same endpoint with JSON `{"enabled": true}` or `{"enabled": false}`.
- Confirmed JSON response: `{"service":"atlas-market","enabled":true}`.

The endpoint requires separate deployment in AtlasCRM. The existing Hello World
Worker does not implement this contract and must show unavailable/unknown rather
than a successful toggle. Local Node polling is independent; stop it deliberately
before enabling Cloudflare webhook delivery. Tests mock this protocol; no live
toggle or Telegram message is performed.
