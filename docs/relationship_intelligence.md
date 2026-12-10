# Atlas relationship intelligence in Genie

Open **Atlas CRM → Visual business report → Relationships & follow-ups**. The desk opens to a business overview,
not a transcript queue. It refreshes local analysis every minute while visible,
or on Refresh. **People / follow-ups** opens prioritized queues, search and a
bounded review capacity. Each person opens a workspace with their latest message,
last recorded Page response, interests, open questions, conversation, journey and
an editable/copyable follow-up draft. Loading a saved rule draft does not mean it
was sent or that it remains suitable. This desk has no sending action.

The person workspace keeps the next-step strip and inbox handoff visible above
the scroll area. Context and composer use two columns on wide screens and stack
on narrow screens. Edits survive closing and reopening the same person within
the session. Loading a saved draft does not overwrite nonempty text silently.
Cached-only inbox records show a history notice and hide model/send action rows;
returning to an active review restores the regular pinned reply controls.

For a Messenger person, **Open in Facebook inbox** closes the Atlas overlays and
opens that exact saved conversation in Genie's Facebook inbox. A matching active
approval uses the normal reply controls. A cached contact without an active review
is explicitly read-only: an unrelated pending draft cannot be sent to them.
The Full conversation viewer can read newer messages directly from Facebook;
this does not turn the dashboard's saved aggregate counts into a live CRM report.
**Reply queue** returns to the regular review queue and restores unsent editor
text. The dashboard overview remains in Atlas, not inside the Facebook reply area.

## Ownership and data flow

AtlasCRM's `server/follow-up-intelligence.mjs` owns deterministic prioritization.
Genie reads bounded private Community AI journey files and cached WhatsApp enquiry
events, then sends only identity/stage/timestamp/answer-status/suppression facts to
Atlas's local Node stdin adapter. Names, message text and phone numbers are not
passed to the analysis subprocess. There is no network upload, model invocation,
Firebase/Worker deployment, new Firestore collection, or write to source journeys.

Messenger conversations reuse the shared history and journey viewers. Journey
overrides remain available only through an active inbox review, not through this
read-only cached contact browser. The existing sending gate remains unchanged.
WhatsApp enquiries deduplicate by CRM customer ID, independently of whether an
alert was acknowledged. Acknowledgement is not an answer. Cross-channel identities
are not merged and a contact record is not a sale. No phone is guessed or exposed
from the masked WhatsApp feed. Use Open Atlas CRM to review that channel's record.

## Interpretation

- Awaiting answer: saved incoming message is later than the saved Page response,
  inside the recorded 24-hour window. Time left is an estimate, not live permission.
- Older conversations: outside that window. Review a permitted re-engagement route.
- Needs review: missing/ambiguous timestamps, missing answer evidence, or a WhatsApp
  event without a full conversation. Equal timestamps are ambiguous, not answered.
- Already answered: saved Page response is later; avoid duplicates.
- Suppressed: saved Community AI trust/continuation or do-not-contact flag prevents
  a recommendation. Suppression does not become a lower-priority outreach task.

Within the reply queue, recorded pricing questions and product explanation stages
receive transparent priority, with elapsed hours used to surface approaching expiry.
This is a deterministic triage rule, not an AI conversion probability. Capacity
limits the visible reply session (1–50), not the total overview. No purchase,
conversion, payment, delivery, ad-attribution, willingness or revenue is inferred.

At most 1,000 contact records are analyzed per refresh; journey files are bounded
to 2 MB each, history viewers use existing message/byte limits, and skipped/limited
records are reported. Reports are session-local; failures retain the last snapshot
with a stale warning. The private cached WhatsApp feed can remain available while
the full API is disconnected. Missing connections appear explicitly in coverage.

## Validation

`python -m unittest genie_assistant.tests.test_follow_up_desk` checks actual Atlas
analysis, no mutation of source files, distinction between drafts and sends,
channel identity boundaries, cached WhatsApp semantics and Qt navigation/copy.
Atlas's tests cover boundaries, ranking, capacity, suppression and unknown evidence.
No test sends a real message or qualifies a real customer.
