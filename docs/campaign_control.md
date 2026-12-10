# Repeat the Chat GTP WhatsApp test

Restart Genie, then open **Project integrations → Atlas Market → Ad reports →
Run ad again**. This is a separate paid-action window; Ad reports and its automatic
refresh remain read-only. Trading code, the hosted shop, and collaborator payouts
are not connected to these controls.

The window presents budget, review and approval as separate steps. Once a plan is
saved, its review becomes the main view. **Plan another run** reopens budget settings;
**Show previous runs** lets you select older attempts. Technical IDs and receipts
are collapsed under **How it works & activity**. **Prepare my ad** creates the paused
copy, **Review in Meta** opens its authoritative preview, and **Publish ad** remains
disabled until spending approval is checked. Interrupted-run recovery remains visible
when needed. Ad reports keeps an existing connection's key/settings collapsed.

The saved template is pinned to SMM Client's USD Chat-Ad account and the existing
Chat GTP post, creative, and original ad set. The audience and WhatsApp destination
are copied by Meta from that ad set, not reconstructed from missing report fields.
Changes made to the source ad set outside Genie also affect future copies; inspect
each paused copy in Meta before approving. The audience approximates Bangladesh
university/coding adults and is not a verified list of students or Codex searches.

## Workflow

1. Set **total** media budget (default USD 1, maximum USD 9) and 1–3 days.
   The minimum is USD 1 per day. Meta may impose a higher minimum.
2. **Save my plan** saves locally only. It shows exact start/end dates, a
   lifetime media cap and an estimated 15% VAT amount. Actual taxes/fees are Meta's;
   the media cap does not cap separately billed taxes. Plans expire in ten minutes
   and schedule the start fifteen minutes after planning.
3. **Prepare my ad** verifies the source account/currency/post/creative and
   allowed source status, discovers current Windsor schemas, then creates a paused
   engagement campaign. It copies the source ad set without ads, updates its dates,
   replaces the copied budget with a lifetime cap, and reuses the exact creative
   in a new paused ad. No enable action occurs during preparation.
4. **Review in Meta** to inspect the actual paused copy. Check its audience,
   WhatsApp number, placements, dates, budget and post preview. A link is provided
   because this window does not render Meta's authoritative creative preview.
5. Tick the spending/terms approval and **Publish ad**. Genie verifies the
   source again, checks expiry, then enables the ad, ad set, and campaign in that
   order. The campaign is enabled last. Submission does not prove approval or
   delivery. Use Ad reports to measure results; Windsor may serve cached data.
6. **Pause ad** pauses only that managed campaign. After its end date, or a
   confirmed pause, a new plan can be made. No automatic renewal or background
   paid monitor exists. LLM chat/tool calls cannot authorize these actions.

Each repeat is a new bounded campaign. In-place extension of the original boost is
deliberately unavailable: its current budget fields were absent in Windsor, so an
end-date change could create unreviewed extra spend. Manage that original in Meta.
The current WhatsApp destination also bypasses Atlas's website referral links;
do not interpret WhatsApp clicks as verified attributed sales.
The new media cap is additional spend: other campaigns, including the original
boost, can continue independently. Genie prevents overlapping unresolved managed
runs, but does not infer or stop spending from unrelated campaigns.

## Credentials and recovery

Uses the existing private Windsor credential from Ad reports. The API requires
team write actions to be enabled separately in Windsor; Genie never enables that
permission or upgrades a plan. The transport uses the official
[Connectors action API](https://windsor.ai/api-documentation/#write-actions),
discovers schemas with GET before POST, validates them with `jsonschema`, disables
redirects, and sanitizes request errors. The key is never stored in action history.

Runs and sanitized action receipts live in `campaign_runs.sqlite` alongside the
ignored `ads_reporting/credentials.json` and reporting snapshots under Genie's data
folder (including a custom `GENIE_ASSISTANT_DATA_DIR`). Existing tables are untouched.
An SQLite state claim and a pending receipt are committed before network writes.
Repeated clicks or restarting cannot replay a partially submitted run. If a
response omits an explicit new entity ID, or a request times out, preparation stops
and the known parent campaign stays paused. A timeout on the final activation
means it **may be live**: inspect Meta immediately and use **Pause ad**.

If Meta rejects copied dates (including an immutable start time), a budget minimum,
or permissions, Genie stops rather than silently choosing other settings. If a
write's result is unknown, check all matching `Genie WhatsApp test` campaigns in
Meta, pause every related copy, then use the explicit manual-reconciliation checkbox
and button. That records your attestation and permanently abandons the run; it
does not resume, retry, or verify the remote state itself. Close other Genie
instances before reconciling a process interrupted during preparation/activation.

No additional paid campaign was created to test this implementation. Verification
uses mocked writes, native QML tests, and read-only source/schema checks. Real write
permissions, Meta minimums, schedule acceptance and provider response formats still
have to succeed on a user-approved run. Human-readable success without an explicit
created entity ID is insufficient for further automatic writes.

## Integration

`AtlasMarketService.campaign_control` reuses the reporting credential store.
`CampaignActions` owns the fixed-origin transport, source checks and schema
validation; `CampaignControl` owns durable plans, receipts and the workflow.
`GenieBridge` starts network work in background threads and publishes state changes
to `CampaignControl.qml`, opened from `AdsReporting.qml`. No app-startup paid task
or monitor is registered. Approval is scoped to one immutable saved run.

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_campaign_control
```
