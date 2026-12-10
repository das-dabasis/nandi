# Community AI in Genie

The default Qt Genie interface runs the existing Open Source Community AI
Messenger polling pipeline in a child process, with that project's Python
environment and working directory. Genie remains separate from live trading.

## Use

The shared **Project Integrations** view opens from the title-bar project icon,
Settings, or More tools. It uses the existing DevelopmentStore project catalog
and `IntegrationRegistry` runtime adapters. Add a folder using Browse or its
path; catalog-only projects are labeled **Development only** and cannot start
a background worker. Future service adapters register their name, purpose and
service with the registry, exposing `project`, `snapshot`, `start`, `stop`, and
`set_enabled` just like Community AI. Project registration itself never executes
code. The existing Community AI panel remains available through More tools.

Community AI now distinguishes a running process waiting for its first check,
reply generation, successful polling, and failures. Last successful complete
poll, last successful-send time, and total counts persist in ignored
`data/community_ai/metrics.json`. Quiet polling updates the view without flooding
activity history. Counters begin when metrics tracking is installed and do not
retroactively count older deliveries. Times display using the machine's local
timezone. The new interface requires restarting an already-open Genie.

Unlock Genie, then open **Settings > Project Integrations** (or
**More tools > Community AI** in compact mode). The known sibling project
`Open_Source_Community_Ai_11` starts automatically after unlock when present.
Its existing `.env` supplies the Facebook Page credentials. No new Facebook
credentials are copied into Genie. Set `GENIE_COMMUNITY_AI_PROJECT` before
launch to use a different project folder. That project needs this integration's
optional `build_pipeline(reply_generator=...)` argument and worker-lock module.

The panel shows worker status, this session's successful-send/failure counts,
and the latest 200 durable activity entries. **Start** and **Stop** control the
worker. The startup checkbox persists across launches. Stopping lets the current
poll finish, with a 45-second shutdown allowance before termination. A forced
termination during a network send can leave its outcome uncertain; inspect
Community AI's processing state before restarting.

**Develop project** selects the registered project in Genie's existing
Development view. New development requests use its checkpointed project runner.
Virtual environments and Python caches are excluded from those checkpoints;
source files remain included. Stop the reply worker before making runtime code
changes, then start it again to load those changes. This MVP is exposed in the
default Qt interface; the alternate Tk interface has no Community AI controls
or automatic monitoring.

## Integration points

1. `CommunityAiService` starts a hidden child worker, retains activity summaries,
   and closes the worker when Genie exits.
2. `worker.py` imports Community AI's existing `build_pipeline` and wraps its
   existing `IntelligentReplyGenerator`. Polling uses `run_once` every five
   seconds after each completed poll; model and network time add to latency.
3. The original generator still applies scenarios, journey memory and reply
   decisions. An empty original result stays empty. Model generation receives
   only this customer's last 12 messages, page name and existing reply draft.
4. An authenticated, loopback-only bridge calls Genie's current selected model.
   LOCAL uses the local-model manager exclusively. ONLINE uses the configured
   active provider, or the existing cloud provider when no provider is selected.
   The development/Codex route is never used for customer messages.
5. If the model is unavailable or returns an empty/oversized result, the existing
   draft is used. If Genie itself is unreachable, generation fails rather than
   continuing autonomous sending. Model refinement is prompted to preserve
   existing facts and decisions; this is not a guarantee against hallucinations.
6. Existing Facebook sender, reply-window checks, processed-message state and
   journey storage remain in Community AI. Shared worker locking prevents this
   Genie worker and the updated `auto_reply.py` from running simultaneously in
   the same project. Stop any already-running older worker before first launch;
   an old process has not loaded the new lock. Other tools invoking pipelines
   directly must acquire the same worker lock themselves.

## Storage and limitations

- Genie: ignored `data/community_ai/config.json` and `activity.json`; activity
  contains summaries rather than customer message contents or credentials.
- Community AI: existing journey and processed-message files, plus ignored
  `genie_reply_history.jsonl` containing the actual model/fallback output,
  conversation/message references and a **generated** status. Generation is
  recorded before sending; successful delivery is established by the existing
  processed-message store and worker send counts. The original journey still
  records the rule draft, which may differ from the refined output.
- Personal Genie memory and action tools are excluded from Facebook generation.
- One configured Facebook Page is supported initially. Multi-page configuration
  and unified delivered-message history remain future work.
- Monitoring requires Genie to be open and unlocked. A restarted application
  reloads its configuration; an already-open Genie must restart to load this code.

## Validation

Run Genie's `test_community_ai_integration`, `test_development_workspace`, and
`test_qt_interface` unittest modules in its environment. In Community AI, run
`reply_facebook.tests.test_genie_integration` and the existing auto-reply tests.
The worker's `--check` option verifies imports, required Facebook configuration
and worker locking without polling Facebook or sending messages. Readiness
does not establish token validity or model quality; those require runtime checks.
