# Facebook reply review in Genie

## Full conversation viewer

The viewer now refreshes the selected known conversation directly from Facebook
on opening, on **Refresh messages**, and every 30 seconds while visible. A
read-only child helper uses Community AI's configured Page client and Python
environment without starting the reply pipeline or the monitoring worker. It
includes later manual Page replies returned by the Graph messages endpoint.
Requests are limited to currently reviewed or locally known conversation IDs,
with at most two concurrent reads and a 40-second child timeout. Raw Graph errors,
URLs and credentials are not shown. This does not bypass Facebook permissions.

The viewer retains its last snapshot on failure with an explicit warning. Live
copies are labelled with the refresh time; old cached copies remain labelled as
snapshots. Refreshing history does not update journey stages, approve a draft,
record a send, or mark a sale. Existing exact-approval send-time checks still
reject a reply if newer Facebook messages changed the thread.

Click **Full conversation** beside Customer details in the reply workspace (also
available in Project Integrations). The modal viewer shows the messages Community
AI already downloaded for that exact pending reply, chronologically, with customer/
Page bubbles, names, Bangladesh-time timestamps and selectable read-only text.
**Back to reply** preserves unsent edits. Opening/closing the viewer does not approve,
send, advance a journey, refresh Facebook, or change the model's twelve-message
context. Attachments/shares/stickers are indicated; media URLs are not fetched.

The worker adds a sanitized conversation snapshot only to the authenticated local
approval request. It is stored privately in the session queue and retrieved on
demand by its opaque pending-draft key, rather than included in every UI refresh.
Expired/rejected/unknown draft keys cannot retrieve history. The popup releases
its copy on close. Already-open snapshots remain readable while the approval
expires; sending still requires a current pending draft and normal validation.

The viewer is complete for messages loaded by Community AI within its safety limit,
not a promise of all lifetime Facebook history or real-time updates. It retains
up to 5000 messages / approximately 1 MB of display text; when exceeded, the latest
messages are prioritized and an explicit shown/available count warns about omissions.
The local approval body cap is 2 MB; the model-request cap stays 200 KB. Unicode
history is serialized as UTF-8. No new Facebook or cloud-model read is made to open
this view. Reopen Genie to load the updated worker and viewer.

All 40 focused conversation, reply-option, approval, journey and Community AI tests
passed. Tests include chronology, more than twelve messages, attachment privacy,
bounded-history disclosure, access isolation, editor preservation, no implicit
approval and no full-history model handoff. Layout previews use fictional messages.

## Three reply options

The pinned inbox editor supports:

1. **Edit and send:** edit the draft directly, then click **Send edited reply**.
   This is an explicit per-message approval of the displayed text, not an automatic
   send on typing. Empty or over-2000-character messages are rejected; outer
   whitespace is trimmed. The worker receives the edited approved text and rechecks
   the Page, recipient, latest message, journey and reply window before sending once.
2. **Online model:** generate a replacement draft with Genie's online route.
3. **Local model:** generate a replacement draft with the configured local model.

Both model buttons use the same frozen customer/journey context and original rule
draft, plus the current editor wording as proposed text. They do not run the journey
engine again, approve anything, send to Facebook or change the global model mode.
Local requests never fall through to cloud; explicit online requests skip the
legacy Ollama fallback and refuse an explicitly selected local/ollama provider.
Online generation sends this conversation/draft context to the configured online
provider. Model results still pass the existing stage/output checks. Failure leaves
the user's edited text in place and displays a status; it does not pass off a
rule fallback as a newly generated model answer.

The editor and Send are disabled during generation; Reject remains available.
Concurrent requests are deduplicated, and late results after rejection, expiry,
shutdown or a different approval cannot replace/send another customer's text.
The original two-minute approval deadline is not extended by editing/generation.
Successful generation updates the editor revision; ordinary status updates do not
overwrite manual edits. Copy reply copies the current editor text without approval.
Project Integrations retains its read-only preview/approve controls for the stored
draft; unsaved inbox edits are sent only through **Send edited reply**.

All 37 focused option, journey, approval, Community AI and shared-router regression
tests passed. Wide/compact UI previews use fictional data; no live model, Facebook
send, customer data change or provider-setting change was performed by the tests.

## Journey-aware model assistance

The application wires Facebook drafting to `ResponseRouter.generate_analysis`,
the same model-only route used by Genie reports. It honors local mode and explicit
provider selection; without an explicit online provider it reuses Genie's existing
Codex/local/cloud fallback order. It never invokes ActionRouter or memory search.
The rule draft is included explicitly in the prompt as well as `local_draft`, since
some providers do not serialize that optional field. This fixes rule-only fallback
when normal Genie model access exists but no separate API provider is selected.

Community AI remains the journey owner. Genie's worker calls its existing production
reply generator first, preserving scenario selection, stage progression, trust,
progress, repetition/quality logic, and the existing MemoryEngine persistence.
No Community AI stage/transition engine or schema is replaced by this integration.
This implements multiple journey branches with the selected local/online drafting
provider; it does not run a committee of AI models or introduce a new journey model.

`journey_context.py` reads the existing per-conversation journey through MemoryEngine
only when the file exists and its latest message matches the customer message being
reviewed. It does not create missing journeys or save model output into that state.
The bounded allowlisted projection includes the current stage, scenario/step, rule
strategy, next action/purpose, current goal, open questions, interests and unresolved
needs. It excludes arbitrary metadata and payment references. Recent rule drafts
are labeled as drafts, not confirmed sent-message history; actual conversation
messages are sorted chronologically and the latest twelve are supplied.

The selected model receives this context and the original rule draft. It is asked
to improve warmth/clarity while preserving purpose, questions, stage and factual
boundaries. It must return only a JSON `stage`/`reply` object. A changed stage,
extra fields, malformed/empty/oversized output or newly introduced numeric amounts,
currency markers or HTTP links falls back to the unchanged Community AI draft.
Missing/stale/incompatible journey context, paused/trust-blocked decisions and model
unavailability also keep the existing rule draft; none grants permission to send.
Local mode does not switch to a cloud provider as a fallback.

The model cannot write stages, histories, payment status or other actions through
the bridge. Text validation is deliberately conservative, not proof that every
paraphrase is semantically equivalent. Human review remains required. The inbox
shows the stage/scenario, next action and whether the draft came from the model or
existing rules. An approved draft also rechecks its stage/scenario/action against
persisted state immediately before the existing sender is called; a change blocks
the send and requires a new preview.

The existing suggestion service advances/persists its journey and records rule
drafts before send approval. That pre-existing behavior is preserved; rejection,
copying, timeout and failed sending do not roll it back. A recorded draft is not
proof of message delivery. A later change to commit stages only after successful
sending would require an explicit migration of Community AI's workflow.

Verification uses fictional temporary journeys with the real Community AI generator
and memory APIs, a mocked model, authenticated loopback approval and mocked sender.
Checks cover restart/persisted progress, no file mutation from reading/refining,
stage-bound local/online prompts, fallback behavior, approval and changed-journey
send rejection. No real customer memory, Facebook messages or model APIs are used
by these tests. Reopen Genie to load the updated worker; existing Facebook permission
issues are separate from the journey integration.

Journey integration verification on 2026-10-23: all 30 focused journey, worker,
approval and affected Qt tests passed. The two original Community AI reply-suggestion
tests also passed in that project's own Python environment. Journey fixtures used
temporary files; actual customer journeys and live Facebook APIs were not changed.

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_facebook_journey genie_assistant.tests.test_community_ai_integration genie_assistant.tests.test_facebook_approval
```

The native inbox is a fixed-height reply workspace: compact monitoring/status
header, recipient and Copy reply at the top, reply text filling the center, and
Online/Local generation and Send/Reject pinned at the bottom. There is no scrolling page to reach a draft
or its controls. Only an oversized reply scrolls inside its own text area. Wide
windows show independently scrolling customer/journey/activity context beside the
reply; **Customer details** opens that context separately in smaller windows.
Missing drafts show an honest empty state with disabled reply actions. Long
recipient names are elided; full identity and incoming text are in customer context.
No placeholder customer/draft is inserted into the real inbox. The design previews
under `artifacts/facebook-inbox-*.png` use clearly fictional data.

Pinned-layout verification includes 1000×650, 580×550 and 343×380 surfaces with
long fictional replies/customer messages. Copy, Approve, Reject and a usable text
viewport remain in the window without page scrolling. The screenshot fixtures
`facebook-inbox-pinned*.png` are layout examples, not real customer messages.
After the fixed-layout redesign all 31 focused journey, approval, Community AI and
affected-panel tests passed. No live model, Facebook read or Facebook send was
performed during the layout checks.

Visual refresh verification: all 18 focused approval/Community AI/panel tests passed.
Wide, narrow and empty layouts rendered using a fictional Qt bridge; exact draft
display and both approval/rejection signal bindings were checked without Facebook.

Genie's Community AI integration now requires an explicit decision on every draft.
Open **Facebook inbox** in the main Genie navigation, or **Project integrations → Open Source Community AI**. The review card shows
the configured Page, customer name and recipient ID, latest incoming message and
the editable outgoing draft in the inbox. **Send edited reply** approves only that
displayed text for that recipient; the alternate Project Integrations preview
remains read-only with **Approve and send**. **Reject** discards the approval request. No bulk approval or
standing send permission exists. Pending previews expire after two minutes.

**Copy reply** above each reply snippet copies the current editor text (or the
stored draft in Project Integrations) to
the system clipboard. It does not approve, reject, send or mark a message delivered.
Paste it into Facebook and send manually if preferred, then reject the pending
draft in Genie. Clipboard copying works in both the inbox and Project Integrations.
Expired previews cannot be copied through the button; copied text already on the
clipboard remains available after expiry. No Page/customer labels are added to it.

Navigation fix: in compact or smaller windows use **⋯ All tools → Facebook inbox**
(the second menu entry). The menu scrolls so lower tools remain accessible. Both
window sizes also show a dark-teal/mint Facebook inbox icon matching Genie in the toolbar, with an accessible
name and hover tooltip. The Tools entry and inbox header use the same local SVG
icon, so they do not depend on an emoji font or a remote image. The inbox uses the
full available panel width. Restart Genie after updating QML to load this fix.
The earlier entry was only in compact navigation, below the clipped menu area.
The dedicated navigation regression and both existing affected Qt panel tests
passed; toolbar and compact menu screenshots are saved under `artifacts/` using
a fictional, stopped service. No live worker was started during verification.

The approval queue is session-only and stored in memory. Stop, app shutdown or a
restart invalidates pending requests. Approving does not mean delivery succeeded:
the existing Facebook permission, reply-window and network checks still apply.
The worker re-fetches the conversation immediately before sending; a different
latest message, changed Page/recipient/draft, expired 24-hour reply window, stopped
worker or stale approval blocks the send. The approval is consumed before the
attempt, including failed or uncertain network outcomes; it cannot trigger a retry.
After rejection/expiry, the existing pipeline may mark an incoming message failed
or skip it, or offer a fresh preview in a later poll. A fresh preview still requires
a new explicit decision. It never turns a previous decision into future permission.

Implementation adapts the existing Community AI pipeline only when launched through
Genie. The worker uses the authenticated loopback model bridge for a separate approval
request, then wraps the existing sender with an exact-approval/revalidation guard.
No supplier, Atlas Worker, website or trading changes are involved. Standalone
Community AI scripts outside Genie are not protected by this Genie integration;
do not run those automatic sending scripts when preview approval is required.

Existing generated-draft history remains private in Community AI's local history
file. A generated record is not a send receipt. Pending queue entries are not
written to logs or stored permanently. The preview uses plain text, so customer
messages and drafts cannot render markup as executable content.

Reopen Genie to load the changed worker and controls. The integration was not
started against the live Page during testing and no Facebook message was sent.
Current Facebook API permissions may still need repair independently of this gate.

Verification on 2026-10-23: all 8 focused approval tests and all 11 Community AI /
targeted Qt integration tests passed, with mocked outbound sending. The attempted
combined full Qt run encountered a companion-window test failure and ended before
a complete summary; a clean full-suite result is not claimed. Tests were narrowed
to the affected panels and passed. No live worker was started and no message sent.

Validation uses mocked send methods, a fictional child worker, authenticated local
HTTP requests and Qt controls. It covers approval/rejection/timeout, shutdown,
single-use attempts, changed identity/content/conversation, expired reply windows
and uncertain sends. Run:

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_facebook_approval genie_assistant.tests.test_community_ai_integration genie_assistant.tests.test_qt_interface
```
# Customer journey diagram

## Automatic progression and optional manual correction

Community AI owns automatic stage progression. Bengali capability recognition
also uses those rules; stage progression is based on detected intent rather
than message count. In Customer journey, choose a stage from the selector (or
click a mapped diagram node), then select **Assign stage**. This is an explicit
operator correction, not approval to send.

The old approval is invalidated. The Community AI worker validates the saved
message identity, records the previous/selected stage and timestamp in journey
metadata, saves the stage, and prepares a fresh rule/model draft. Scenario steps
from the old branch are cleared. For regeneration of that same message, the
selected stage is retained. Subsequent customer messages resume normal rules
from that saved stage: there is no permanent manual lock and no reset to the
old stage. Assignment does not change payment, delivery or conversion status.

Expired, already-decided, invalid, unchanged and currently-regenerating draft
assignments are rejected. A stale saved message also fails closed in the worker.
Assignments require an active review draft; no archived conversation is silently
rewritten. Restart Genie and its Community AI worker after loading this update.

**Copy journey** copies the customer identity, recorded stage, scenario, next
action, latest incoming message, and a text representation of the diagram's
branches. **Copy conversation** in Full conversation copies the entire loaded
viewer snapshot in chronological order, including speaker names, Bangladesh
timestamps, attachment markers and any viewer-limit notice. These buttons show
Copied feedback, use the local clipboard, and never approve, send or call a
model. They copy text, not a screenshot; media is not downloaded.

The journey view opens centered on the current stage at readable size. Use
**Overview** to fit all branches, **Current** to return to the highlighted node,
or the zoom controls and map scrollbars to explore. The controls stay inside the
map and the reply editor retains unsent text when returning.

Open **Customer journey** beside **Customer details** and **Full conversation**
in the Facebook inbox. The read-only map highlights the selected draft's
Community AI stage. Zoom and scroll to explore the original branches; returning
to the editor preserves unsent edits. It does not generate, approve, or send.

The local `qt/qml/journey/original.drawio` is the user-supplied diagram.
`Diagram.js` projects its labeled graph nodes and connections, with corrected
display spelling and explicit engine-stage mappings. These mappings indicate
areas of the reference map, not an exact replay of stage transitions. Auxiliary
engine stages with no diagram node display an unmapped notice. No familiarity
score or completed steps are invented, and payment-related labels are not
evidence of payment or business guarantees.
