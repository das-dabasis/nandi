# Visual ad activity in Genie

Restart Genie and open **Project integrations → Atlas Market → Ad reports**.
The first report is **Your ads across both accounts**, showing Chat-Ad account
and dip. Ads created in Meta, from a Page boost, or by the specialist are included;
they do not have to be launched by Genie. **Run ad again** remains a separate paid
workflow and its history is not the inventory of all ads.

The new report shows reported ad count, active ads, preparing/review ads and ads
needing attention. Each account has its own retrieval time, period, status/error
and reported spend. Ad cards show the name, reported status, budget and scope,
spend, impressions, link clicks, click rate, cost per click and available schedule.
**View in Meta** opens that ad in its correct account. **Show paused and older ads**
reveals rows hidden from the default current-ad view. Export / Print includes both
accounts; the existing campaign summary and collaborator attribution below it
remain scoped to Chat-Ad account.

## Suggestions using Genie's master mode

Each ad has **Details** and **Suggestions**. Details shows the current destination,
optimization goal and available audience summary: country, age, interest/education
groups, Advantage audience, platforms and whether extra exclusions/custom audiences
need inspection. Full targeting IDs and customer audience lists are not sent to the
model. A summary cannot represent all targeting logic; verify exact settings in
Meta. Missing targeting is explicitly unavailable, not inferred from another ad.

Open **Suggestions → Generate suggestions** to ask Genie to analyse this ad. Merely
opening the dashboard, refreshing Windsor, or viewing suggestions never starts an
inference request. It uses **the existing master Online/Offline setting**, not a new
model selector or API key. Offline resolves the local model through LocalModelManager.
Online uses the selected chat provider; if none is selected, the existing legacy
Codex/Ollama/cloud sequence is reused. Failure of an explicitly selected provider
does not switch to another provider. `ResponseRouter.generate_analysis` is the
model-only entry point; the action-router fallback is not called.

Only a bounded aggregate snapshot of the selected ad, audience summary, budgets,
period and freshness is supplied. Personal memory, customer records, raw targeting,
API keys and other accounts' ad data are excluded. Ad names and audience labels are
untrusted data. The model is asked to distinguish facts, hypotheses, missing data,
suggested tests and manual next steps without claiming verified sales or profit.
The selected provider receives that evidence in Online mode and may use paid tokens.

The readable response is displayed as plain text, labelled **AI-generated advice**,
with model and generation time. It never executes the suggestions or changes an ad.
Use **Open this ad in Meta** for manual work. No automatic ad improvement, budget
increase, or paid submission is attached to this button. Model output can be wrong;
review factual claims against the evidence before applying a test.

Saved Markdown reports are presented as separate readable section cards, without
literal heading/bold markers. Text can be selected with the mouse. **Copy report**
copies a clean plain-text version with ad/account/period, model, generation time
and any outdated-evidence or previous-report warning. Formatting does not call a
model or change the saved response. New generations are asked for everyday English,
short sentences, at most three bullets per section, explained technical terms and
concrete actions/reasons/success conditions rather than long paragraphs or tables.

Reports are stored in `ad_suggestions.sqlite` per account/ad/period, linked to an
evidence fingerprint. Changed evidence marks an old report outdated. A failed model
request retains the previous report with a visible failure message. There is no
fixed-rule suggestion fallback and no inference on startup. Export includes a model
report only after it was generated. Models are tested with mocks; no live paid
inference was triggered during implementation.

`AdAdvisor` owns on-demand model reports; `ad_suggestions.audience_summary` retains
only readable targeting context. The bridge runs inference on a background thread.

## Coverage and interpretation

* This is a read-only snapshot, not a live Meta stream. Windsor may serve cached
  data; the timestamp is when Genie retrieved it, not when Meta updated it.
* Active is Meta's reported effective status, not proof of delivery right now.
  Preparing/review status is reported separately. Future starts and passed end
  dates are labelled from available schedule timestamps. Unpublished Meta drafts
  are not exposed by this connector. An empty response is not proof there are no ads.
* Missing metrics and budgets say **Unavailable**. Zero remains zero. Missing
  measurements for dip are not imported from another account or guessed.
* Budgets are not summed across ads. A campaign budget may be shared across its
  ad sets; an ad-set budget may be shared across its ads. The UI labels this scope.
* Windsor field metadata defines ad-set daily/lifetime and campaign daily budgets
  in minor units (USD cents). Campaign lifetime budgets are in main currency units.
  Zero budget fields mean no configured budget at that level, not a zero spending
  authorization. Currency-specific whole-unit exceptions are handled separately.
* Reported spend sums unique ad rows only when every ad has a spend measurement.
  Account-only rows are not ads and never counted or added. Currency totals remain
  separate by account. Spend excludes separately billed taxes and fees.
* A failed account refresh retains that account's last snapshot and marks it stale;
  the other account can still refresh. Missing accounts are visible, not omitted.

## Connection and storage

The service reuses Genie's private Windsor reporting credential. GET requests are
limited to the two explicit account IDs; this does not authorize writes to dip.
The existing paid controller remains pinned to Chat-Ad account. There is no new
campaign, payment, budget, audience or trading control in this report.

The [Windsor connector option](https://windsor.ai/data-field/facebook) for objects
without insights includes published new/idle ads that have no delivery measurements.
The public API requires connector-scoped options JSON, for example:

```json
{"facebook":{"include_objects_without_insights":"true"}}
```

Pass that serialized object in the `options` query parameter, following Windsor's
[connector-options request format](https://windsor.ai/documentation/troubleshooting-discrepancies-in-facebook-meta-data).
A top-level `include_objects_without_insights` query parameter was ignored by the
API during verification and omitted dip's ad, although the MCP query found it.
The corrected request was verified with Genie's saved credential and returned all
three reported ads. No forced refresh, paid upgrade or write action was used.

Automatic seven-day refresh runs every fifteen minutes while Genie is open.
**Refresh report** refreshes activity for the selected 7/30/90-day period as well
as existing reports. Snapshots and refresh outcomes are stored per account and
period in `ad_activity.sqlite` beside the ignored reporting database and protected
credentials. API URLs and raw errors are not logged or displayed. No secrets are
included in exports or dashboard models.

`AtlasMarketService.ad_activity` owns the service; app startup/shutdown owns its
monitor. `GenieBridge.adActivityDashboard` feeds `AdActivity.qml`, embedded at the
top of `AdsReporting.qml`. Its snapshot also feeds the existing HTML exporter.
No schema or behavior of the paid run database or trading code is changed.

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_ad_activity
```
