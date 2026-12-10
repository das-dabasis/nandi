# Genie Development Architecture

## Existing System

- `app.py` composes voice, typed chat, task queue, memory, Codex, and the Qt/Tk interfaces.
- SQLite stores sessions, turns, knowledge memories, response/tool events, and queued tasks. Sessions already survive restarts.
- `ContextManager` selects recent turns and `MemorySearchEngine` ranks relevant stored knowledge. Retrieval is lexical and not project-aware.
- `ResponseRouter` can answer from memory, Codex, Ollama, cloud fallback, and explicit actions. File and script actions are narrow and currently use one fixed repository root.
- The Qt Development view has its own chat history, but every submission invokes the self-edit runner. Codex output is reduced to a final message; activity is only in process logs.
- `EvolutionEngine` snapshots Genie files and checks Git scope before reporting a self-edit successful. It does not yet operate on other projects.

## Boundaries

The development subsystem must not import or control the live trading runtime. Project directories are data selected by the user, not implicit access to trading execution. A Development session stays bound to one project. Conversation and inspection use read-only tools; edits use an explicit workspace-write path with a recoverable checkpoint. Neither hidden model reasoning nor raw prompts are presented as activity.

## Stages

1. **Project and activity foundation.** Add a local SQLite project catalog and structured development events. Preserve existing session/turn tables; attach `project_id` through session metadata. Add a project picker and visible activity timeline to the Qt Development view.
2. **Development routing.** Classify a request as conversation, inspection, or change. Ordinary conversation uses existing response routing. Inspection uses Codex in read-only mode in the selected project. Genie changes use the existing checkpointed self-edit runner. Persist the selected route and meaningful tool activity.

3. **Other-project changes.** Add a project-scoped checkpoint and Git/diff verification before enabling workspace-write Codex for registered projects. Keep the selected root explicit and report unsupported repositories honestly.
4. **Better context.** Make retrieval project-aware, keep global preferences available, and add indexed project summaries, decisions, artifacts, and Codex session references. Retrieve bounded evidence instead of injecting entire histories.
5. **Long-running work.** Persist task state and Codex activity across restarts, support resuming interrupted work, richer command/test evidence, and user-reviewed recovery from failed changes.

Prompt-title questions such as "what would be the name of this prompt" stay in ordinary conversation, where the preceding chat supplies the prompt to name.

## Target File Tree

```text
genie_assistant/
  development/
    store.py             # Project catalog, activity, work state, and bounded project recall
    coordinator.py       # Development request routing
    project_change.py    # Checkpointed edits in another Git project
  llm/
    codex_provider.py    # Codex CLI transport and optional JSONL stream
    codex_events.py      # Public activity from Codex events
  qt/
    bridge.py            # Thread-safe Development and console state
    qml/
      Main.qml           # Chat, console, and Development navigation
      DevelopmentView.qml
      DevelopmentActivity.qml
  tests/
    test_development_workspace.py
    test_qt_interface.py
  docs/
    development_architecture.md
```

## First Integration Slice

`DevelopmentCoordinator` receives a session ID, project ID, request, and recent turns. It chooses a route and emits public activity records. `DevelopmentStore` persists projects and events in the same local SQLite database using additive tables. `GenieBridge` exposes project selection and events without moving work onto the UI thread. `run_codex` retains its existing final-answer interface and adds an optional JSONL event callback for development work.

The current Genie project is registered on first use. Existing conversations without a project ID remain readable. Existing voice, normal chat, task queue, and Tk paths keep their current behavior.

## Current Status

Stages 1-3 are implemented in the Qt Development view. A selected project is attached to each new Development chat. Chats and activity events survive restarts, and old chats can be reopened. Inspection runs read-only Codex in the selected project. Changes to Genie use its existing self-edit checkpoint; changes to another registered project require the Git root and create a file checkpoint before Codex runs. The activity panel shows public commands, file changes, results, and errors, excluding model reasoning. The live console shows Genie application logs separately.


Project inspection now retrieves a few matching turns from earlier Development chats for the same project. This is bounded lexical recall, not a project index or a structured decision store. Conversation routing still uses Genie's existing memory pipeline and is not yet fully project-aware. Independent project test commands are not configured; the external project runner verifies the resulting Git diff and reports the test limitation.

Development inspections and changes now write a project-scoped work record before running and store the result afterward. A new Development chat can ask "where are we?" to see the latest recorded request and result. A run left in `running` state has no recorded result; Genie does not claim it completed. The latest record also enters subsequent Development conversation context. Automatic restart of an interrupted edit and structured recovery review remain future work.

"Next step" reads the latest recorded Development outcome without starting a new run. A bare "run" follows a recent change request only when the latest assistant reply does not report an access blocker. With a reported blocker, Genie surfaces the recorded result and requires the destination and write scope to be resolved before retrying.

The Development composer shows Stop while a request is running. Stop signals the active worker and terminates its Codex process, including child processes. The current chat and project selection remain available, and the stopped request is recorded as cancelled so the user can add context and send another request. Stop does not interrupt spoken responses or Voice Memory.

## Resource-aware Development tasks

Saved chat tasks can be promoted from the task list into the Development queue. Promotion records the source task, conversation and session, goal, project, completion criteria, priority, expected value, urgency, effort, estimated tokens, dependencies, and ordering in additive SQLite tables in `development/tasks.py`. Promotion creates an `idea`; it never starts Development. The original chat-task worker remains separate. Users explicitly approve, defer, pause, resume, cancel, or reorder Development tasks in the Development queue. Only one approved task with satisfied dependencies and sufficient entered token budget can run at a time. A zero token budget means the available amount is unknown.

Priority and manual position determine execution order; dependency and token fit gate eligibility. The queue displays the reason and planning fields. Running constructs a prompt from the approved goal, criteria, source conversation, and the prior session's investigated files, changes, tests, blockers, outcome, and next step. Each session records activity, changed files, test events, blockers, result, and next step. An interrupted process is marked paused on restart, with no automatic retry. A user-paused run stays paused even if its worker returns a success during cancellation. The runner cancels a queued session after 780 seconds to leave room under the provider's approximate 900-second external limit; it does not present 900 seconds as a user guarantee. A successful run with reported test evidence completes automatically. A run without test evidence waits in `needs_review`; failure or interruption pauses the task. Work pauses while the computer sleeps and dispatch resumes when Genie is active again.

The Development queue can archive any task that is not running. The **Active tasks** and **Archived tasks** buttons switch between separate lists; the archived list offers Restore. Archiving preserves status, verification results, dependencies, and session history without marking an unfinished task complete. An archived approved task cannot run until restored. Promotion of a saved chat task still finds its archived Development record, preventing a duplicate.

Each unarchived Development task has a Rename action, including running and completed tasks. Its display title starts as the goal for existing and new records, then persists independently in the Development task row when changed. The active queue and archive read that same title by task ID. Renaming does not alter the approved goal or session prompts; archived tasks can be restored before renaming.

Approved tasks now run sequentially while Genie is open. The dispatcher chooses the highest priority eligible task, using the manual Up/Down position to break ties; the queue shows each eligible task's execution rank. After a successful run reports tests and no blockers, its result and test evidence are saved and the next approved task starts without another review. A failed, interrupted, or unverified run stops dispatch until its state is resolved. Approved tasks remain in SQLite across restarts and are reconsidered when Genie opens or becomes idle. A run interrupted by process exit stays paused for explicit recovery, so it cannot be mistaken for completed work. This scheduler only uses the Development subsystem and does not run the separate Voice Memory task queue.

Approved task prompts identify the selected Development project. A request for a separate application must use that application's selected project root; if the current root or write scope cannot accommodate it, the run reports the placement blocker instead of adding the application under Genie.
When a run reports a blocker despite a successful process exit, the task stays in review and retains that blocker in the queue so the required follow-up is visible.

Each approved task also has a Run button in the active Development queue. It is enabled when that task is eligible and Development is idle, and starts that task through the existing task runner. The button is hidden for ideas, running tasks, and archived tasks.
# New-project preparation

Approved non-Genie development runs call `development/project_setup.py` before
acquiring the repository operation lock and checkpointing. An existing selected
folder without a repository is initialized with local Git and verified, then the
same request proceeds to the development agent. Setup preserves all existing
files, makes no commits and configures no remote. An empty initial repository
does not require Git identity because setup does not create an initial commit.

Folders nested inside another repository are rejected with its actual root.
Ownership/permission errors and damaged Git metadata are reported, not treated
as missing Git. Cancellation before preparation leaves the folder untouched.
Initialization is idempotent; subsequent file changes still use the shared
repository lock. A `project_prepared` activity records successful initialization.
Creating/registering a nonexistent folder remains a separate capability.

The request classifier recognizes create/develop requests (including common
development misspellings) and `do that`/`do this` after a recent explicit change
request. Bare ambiguous follow-ups stay conversational. Existing task tracking,
checkpoint verification and no-change failure reporting remain in place.

Tests use temporary folders and real local Git with a stubbed development agent:
empty-project preparation continues into an actual file change, existing files
are retained, nested roots are rejected and inspection failures do not initialize.
