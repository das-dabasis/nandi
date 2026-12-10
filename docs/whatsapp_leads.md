# WhatsApp enquiries and follow-up

Restart Genie, then open **Project integrations → Atlas Market → Ad reports →
WhatsApp enquiries**. The same window opens when a new captured enquiry arrives.
Windows plays a notification beep if sound is enabled. The first stored backlog
is shown without a sound storm; new batches notify once. **Mark reviewed** is a
local acknowledgement, not customer qualification or payment confirmation.

## Manual path available now

Atlas's `npm run leads:local` starts a private loopback bridge using the existing
Firebase login/operator and existing private admin token. It does not need a Meta
token and cannot send WhatsApp messages. The bridge passed real Firebase read
checks and Genie's authenticated empty-feed read; no fake customer was created.
Only one Atlas service may occupy port 3000. The full WhatsApp local service and
the leads-only service are alternative startup modes.

In **Add an enquiry manually**, enter name, phone, product interest, follow-up note
and optional YYYY-MM-DD follow-up date. The date means 10 AM Bangladesh time.
**Save enquiry in Atlas** deliberately sends those details to the private local
bridge, which matches a normalized phone and saves the CRM timeline. A supplied
follow-up becomes a pending Atlas work item. Suppressed contacts cannot be given
follow-ups. Existing customer history/status is preserved, and no sale is invented.

Use the existing Atlas customer profile to qualify interest, follow up, and record
actual purchases/subscriptions. People saying they want to buy are leads until you
confirm the business outcome. Opening WhatsApp or hearing a beep does not prove
a reply was sent, a payment received or a sale completed.

## Automatic path needs Meta setup

The signed WhatsApp webhook creates/matches the customer and transactionally
stores a message and one alert per inbound message. Retries do not duplicate them.
The feed passes a display name, masked phone suffix, timestamps and an evidence-
based source; message text/full phone/customer click IDs remain private in Atlas.
Genie does not scrape WhatsApp Web or read the phone app via Windsor ad reporting.

Automatic messages require a working API connection for the intended Business-app
number, a reachable HTTPS backend callback, app messages subscription, and Meta's
production eligibility/verification. The existing saved credential currently fails
authentication. Meta's AtlasCRM app is unpublished and its production setup page
reports that only test webhooks are delivered until publication. Number onboarding,
callback registration and a real test enquiry are not yet complete. Preserve the
current Business app until a supported connection/coexistence route is confirmed.

The private leads-only bridge is not a public webhook. No new public deployment,
number migration, app publication, credential replacement, automatic reply or real
customer import happened in this implementation. Historic phone-app chats are not
automatically backfilled. See AtlasCRM's `docs/WHATSAPP_LEAD_ALERTS.md` for setup.

Meta's test sender successfully delivered the authorized Hello World template to
the operator's phone. This is an outbound test only. Meta rejected the approved
Meshstocks linking attempt because the real number already belongs to Cycle8.
Read-only inspection confirmed that existing Business-app asset and its real number.
Keep it in Cycle8. The documented Coexistence API route requires onboarding through
a Solution Partner or Tech Provider; the existing app's irreversible Tech Provider
declaration was not submitted. Provider selection or Meta verification/review is
the next setup decision. Incoming automatic capture is still not live.

## Privacy and durability

Genie polls the fixed loopback address every fifteen seconds while open. The
existing Atlas admin token authorizes both the private feed and deliberate manual
capture; it is never returned in the UI or logs. Redirects are disabled. Browser
Origin/Sec-Fetch-Site, non-loopback hosts and remote sources are rejected by Atlas.
An error leaves existing enquiries visible and clearly says capture is unavailable.

`lead_alerts.sqlite` under the ignored `atlas_market/ads_reporting` data directory
stores masked alerts, cursor, sound preference, acknowledgements and request hashes.
Raw manual phone/message fields are not stored in that SQLite capture table.
The same input reuses its request ID after an uncertain response, so retries are
safe and do not silently make duplicate CRM records. Inputs stay in the form until
you clear/close it; they are not saved in chat, sent to an LLM or committed to Git.

```powershell
.\genie_assistant\.venv\Scripts\python.exe -m unittest genie_assistant.tests.test_lead_alerts
```
