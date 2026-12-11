# Nandi (নন্দী)

For mailbox checks, set `NANDI_MAIL_HOST`, `NANDI_MAIL_ACCOUNT`, and
`NANDI_MAIL_APP_PASSWORD` in Nandi’s private `.env` and restart. Use an
account that supports IMAP app passwords. In regular text or voice chat, say
**Check my mail**, **Show unread mail**, or **Read my latest email**. These
commands leave unread status intact and use no model tokens. The results
appear in your normal chat history.

**Fulfill the desire. Cultivate the wisdom.**

Nandi is a personal AI assistant focused on understanding human intentions and
helping fulfill them with practical intelligence, verified action, and relevant,
proportionate wisdom. Its mythological inspiration informs its philosophy, while
its service is intended for people of every belief.

Facebook replies launched through Nandi's Community AI integration require a
per-message approval. In **Facebook inbox**, edit the draft and click **Send edited
reply**, or use **Online model** / **Local model** to generate a draft for review.
Copy reply uses the current editor text. Review the exact recipient and draft
in the main **Facebook inbox** view or Project integrations → Open Source Community AI. Reject/timeout/stop cannot
authorize a send. See [Facebook reply approval](docs/facebook_reply_approval.md).

Facebook drafts now reuse Community AI's persisted customer journey, scenario and
stage. The selected local/online model refines the rule draft within that context;
invalid output or missing journey context retains the original rule-based draft.
The inbox displays the stage and next action. Nandi does not replace or write the
existing journey engine, and all sends still require individual approval.

**Full conversation** opens the loaded customer/Page thread in a separate read-only
viewer with timestamps, keeping unsent edits intact. It uses the existing Community
AI snapshot; viewing history neither contacts Facebook nor sends it to an AI model.

## Advertising performance reports

Ad reports now also includes collaborator/creative attribution, verified sales,
per-ad media costs and suggested next tests. The prepared Atlas endpoint must be
released, and private runtime credentials configured, before automatic joining is
available. See [collaborator reporting](docs/collaborator_performance.md).

Open **Project Integrations → Atlas Market → Ad reports** after restarting Nandi.
The read-only dashboard is scoped to SMM Client's Chat-Ad account and shows dated
snapshots, spend, impressions, reach, link clicks and campaign comparisons, with
printable exports. Your advertising specialist keeps control of campaigns. Enter
your Windsor API key privately in the dashboard to enable runtime refresh; the
Codex connection does not automatically sign Nandi in. See [reporting setup](docs/ads_reporting.md).

## Atlas Market hosted bot

Business reports now open as a visual dashboard, with activity cards, currency
charts, operating backlog and product rankings. **Share / Print** exports an
offline shareholder report with a browser print/save-as-PDF control. Totals are
grounded in the same report snapshot and preserve its coverage/time limitations.

Atlas also supports business reports and saved operating rules: automatic 30-day
report/backlog refreshes every 15 minutes and 24-hour bot availability while Nandi
is running. Manual **Bot off** pauses the 24-hour rule. Ask **Show Atlas business
report** or open its report controls in Project Integrations. The protected Atlas
report endpoint must be deployed separately; payment and delivery decisions stay
manual. Snapshots/rules/action outcomes persist in Nandi's business SQLite store.

Project Integrations now includes **Atlas Market** with **Check status**, **Bot on**
and **Bot off**. It manages the Cloudflare-hosted bot through a separate admin
credential; closing Nandi leaves its state unchanged. Reopen Nandi to load it.
See [Atlas control setup](docs/atlas_market_control.md) for the required Worker endpoint.

## Starting development in a new project

Register and select an existing project folder, including an empty folder. When
you approve a development request, Nandi initializes local Git if necessary,
creates a checkpoint and continues into implementation in the same run. Existing
files are preserved; setup does not stage, commit or publish them. A folder inside
another repository must use that repository's root. Creating a new folder through
the project picker is not yet supported. Reopen Nandi to load this change.

## GitHub code backup

Open **Settings → GitHub code backup**, select a project and remote, and choose
**Enable nightly for this branch** once. Nandi commits eligible code and verifies
the push at midnight Bangladesh time while running. **Commit and push now** uses
the same saved authorization. Active development, conflicts and staged work defer
the job. Branch creation/switching and releases remain separate actions.
See [Git backups](docs/git_backups.md) for exclusions, authorization and recovery.

## Memory backup and restore

While Nandi is open, it automatically backs up memory and application data to
`E:\GenieBackups` at midnight Bangladesh time. Settings includes **Back up now**,
**Open backup folder**, **Restore backup…**, and **Restart Nandi**. Restore applies
on restart and first backs up the current data. Restart once to load this feature.
See [memory backups](docs/memory_backups.md) for contents, scheduling and recovery.

## Starting Nandi on Windows

Double-click `run_app.bat` in this folder, or run `python run_app.py` here.
Both launch Nandi from this folder. Install dependencies from `requirements.txt`
into `.venv` before the first launch. Initial dependency setup needs internet
access. The batch launcher prefers standard Python 3.13; the default
`py -3` can select a free-threaded build that the pinned PySide6 does not support.
Startup errors remain visible in the batch window.
If an existing environment uses free-threaded Python, stop Nandi, preserve that
`.venv` under another name, and rerun the batch launcher to create a compatible
environment. Nandi settings and databases remain in `data`, outside `.venv`.


## Replay conversation history

Open a saved conversation from **History** to continue it by typing or with
**Continue voice** below the chat. Voice turns and replies are saved in that
same conversation. **Send voice** submits a spoken turn immediately; otherwise
Nandi submits it after the configured 4.5-second pause. **New chat** starts a
separate conversation.

Use **Rename** above an opened historical chat to save a descriptive title.
The new title appears in History and remains after restarting Nandi. Chats
that are not renamed keep their automatically generated titles.

Open **History**, choose **Read aloud** if you want speech, and press the play
button beside a saved conversation. Nandi reveals the original saved turns in
order. Press the stop button above the chat to end replay and show the complete
conversation. Read aloud uses the current text-to-speech voice; historical
microphone and speaker audio is not stored by Nandi, so original recordings
cannot be played back. Stop prevents later turns, while an utterance already
being spoken finishes. Replay does not create a new conversation or rerun AI
responses.

## Microphone switch

Use the microphone button in the title bar (or the Tk toolbar) to turn voice
input off. Off closes the microphone stream, discards buffered audio and any
pending voice transcription, and blocks voice conversation, note recording,
and Development dictation. Typed chat stays available. Turn it on to allow a
new voice session. The switch controls Nandi's microphone only; Voice Memory
opens as a separate application with its own microphone controls.

## Kuberas Lotus Trading

Open **Project Integrations → Kuberas Lotus → Connect → Open trading workspace**.
The native Qt workspace includes all live preference fields, nine research layers,
candles, events, database operations, account forms and manual session controls.
Opening the page does not start trading. **Runtime → Start Bot** starts the saved
bot loop in its original configured observation/execution mode, with one click and
no typed confirmation. It does not force exchange trading. Live price, signal,
decision and account-pause updates come from the existing bot callbacks.
**Stop Bot** waits for protection to finish and
reports when development can resume. Closing Nandi does not stop the independently
launched bot. **Live bot log** opens a small streaming console and also opens
automatically on Start Bot. Closing the log window leaves the bot running.
Disconnected projects do not spawn trading polling or workers. The existing
Tkinter app is preserved. See [trading workspace](docs/kuberas_lotus_trading.md)
for controls, ownership, tests and runtime verification limits.

## Community AI / Facebook Replies

Open **Project Integrations** using the project icon in the title bar, Settings,
or More tools in compact mode. This shared view lists running background services
and added project folders. Kuberas Lotus is listed even when its trading adapter
is disconnected. Community AI shows its last successful Facebook check,
last reply sent, session and retained totals, activity, and Start/Stop controls.
**Add project** registers another folder for development; a background integration
must be connected before Nandi can run that project's service continuously.
Added folders appear immediately in Project Integrations and Development. Existing
folders such as the sibling Bloodline project remain separate from Nandi's code.
Project Integrations reloads the saved catalog each time it opens, including folders
registered by Development or another Nandi process. Browse adds the selected folder
automatically; for a typed folder path, click **Add project** or press Enter.
Restart Nandi after application code changes to load the updated interface.

Nandi can run the existing Open Source Community AI reply system after unlock,
using its five-second Facebook polling and conversation memory with Nandi's
current Local or Online model. Open **Settings > Project Integrations**
to view activity, start/stop monitoring, or select **Develop project**.
The first version uses the page already configured in the sibling project.
See [integration details](docs/community_ai_integration.md) for setup, storage,
model fallback, worker locking, and validation.

## Local Models

Open Local Models in the full window. **Install Ollama** stages the Windows installer
in `E:\LocalModel\Downloads`, requests `E:\LocalModel\Ollama` for application
files, and verifies that `ollama.exe` actually appears there. Installer support
for `/DIR` and any small Windows components on C: depend on the installer version;
Nandi reports failure if the requested E: application path is not honored.
**Refresh** detects an existing Ollama installation, **Test Connection** checks
the server, and **Open Model Folder** opens `E:\LocalModel\Models`.

Local AI's Compute Mode is saved as Auto, CPU, or GPU. Auto checks the display
adapters and whether `nvidia-smi` reports a usable NVIDIA GPU. On computers
without one, including the Radeon R7 M260 / Intel HD machine, Nandi starts its
Ollama server with `OLLAMA_LLM_LIBRARY=cpu_avx2`. CPU explicitly uses the same
library; GPU leaves Ollama's hardware selection enabled. If Auto's GPU model
test fails, Nandi retries once on CPU and shows both errors if that also fails.
The panel shows whether the server belongs to Nandi or was already running.
Only a Nandi-owned server has a verified model directory. Ollama's API model
list is checked before testing, and a successful generated answer is required
before the model can be activated. Server output and Ollama API errors appear
in the test result if inference fails.

Nandi sets the current Windows user's `OLLAMA_MODELS` permanently to
`E:\LocalModel\Models` when it starts its own Ollama server or installs Ollama.
It also sets E: temporary and cache paths for the installer where supported.
Model downloads require the E: drive, writable subfolders, at least 8 GB free,
and a Nandi-started server with verified storage. An already-running server
cannot expose its effective model directory through the Ollama API, so Nandi
blocks downloads until it can start and verify its own server. Existing models
on a different path are not moved automatically. **Delete Model** requires the
same verified server. The alternate `GENIE_GUI=tk` interface provides the model
download action in Settings.
Nandi's local Whisper speech models use `E:\LocalModel\Whisper`; their loaders
check the E: drive and free space before downloading weights. Existing speech
models in the old Nandi cache are not moved or deleted.
The alternate `GENIE_GUI=tk` interface provides the same download action in Settings.

Choose a suggested Ollama model or type another model name, download it, and watch
the progress in the same panel. Nandi confirms readiness after Ollama lists the
model as installed. Select it from the installed list and
run a test prompt. When no model is active, the first successful test activates
it for LOCAL chat, including when you switch from ONLINE after testing. To switch
an existing active model, test the replacement and choose **Set Active**. The
ONLINE/LOCAL selector in the title bar switches normal conversation routing
immediately. LOCAL starts the configured Ollama server for chat when needed and
uses the selected model. If none is selected, it discovers installed models,
prefers `gemma3:1b` when present, and saves that choice after the first successful
reply. Startup and inference failures are shown in chat; LOCAL never sends a
failed turn to an online provider. Downloads and deletion still require verified
E: storage. Voice transcription and text chat share the same LOCAL reasoning route.
For voice use without internet, install `requirements-local-whisper.txt` in
Nandi's venv and load a local Whisper model while online; the Google speech
fallback still requires internet. Typed LOCAL chat needs no speech model.
Google speech recognition allows 10 seconds per network request by default.
Set `GENIE_STT_NETWORK_TIMEOUT_SECONDS` before launching Nandi to adjust this
between 0.5 and 30 seconds if your connection is slower or faster.
Model and mode settings are saved in
`genie_assistant/data/local_models.json` (or `GENIE_ASSISTANT_DATA_DIR`). Existing
online providers and Development routing retain their current behavior.

## AI Providers / Models

Open the full Nandi window, choose Settings, then **AI Providers / Models**.
Select **Add provider**, choose OpenAI, Anthropic, compatible, local, or Ollama,
enter a name and model, then enter a Base URL where needed. OpenAI and Anthropic
use their official URL by default. Compatible and local require a Base URL such
as `http://127.0.0.1:11434/v1`. Ollama uses its existing native endpoint by
default. Enter an API key for cloud services; local keys are optional. Choose
**chat** or **responses** for compatible endpoints that support that API. Save,
select the provider, test the connection, then choose **Set Active**. The active
provider and model appear at the top. Select **Use legacy automatic** to restore
the previous Codex, Ollama, cloud response order. Edit a provider by selecting
it, changing fields, and saving. Clearing the key field keeps the stored key;
entering a new key replaces it. Disable it with **Enabled**, or choose Remove.

Non-secret configuration and the active selection are saved in
`genie_assistant/data/providers.json` (or `GENIE_ASSISTANT_DATA_DIR`). Credentials
are kept separately in the ignored `provider_credentials.json`: encrypted with
Windows DPAPI for the current Windows user; on non-Windows systems the fallback
is a user-readable-only local file. Existing `OPENAI_API_KEY`,
`GENIE_CLOUD_API_BASE`, and `GENIE_CLOUD_MODEL` create an **Existing cloud** entry
on first launch without copying the key to disk. That entry uses the environment
key until a key is entered in the GUI. No provider is automatically selected on
migration, preserving the previous response order. Codex CLI's profile, model,
and launch mechanism remain separate from this Nandi provider selection.

`RuntimeEnvironment.build(provider)` passes the selected provider name, model,
and URL to Nandi-launched scripts and Voice Memory without passing secrets.
Call `build(provider, include_credentials=True)` only for a child tool that
requires the provider key; it adds `GENIE_API_KEY` and the matching provider
variable to that child environment. It never edits global Windows variables.

## Codex And Evolution

The default Windows interface uses PySide6 and Qt Quick. Click the orb or
`Start voice` once to begin a continuous hands-free conversation. The orb
stays active between turns; use `End voice` when you are finished.
Nandi sends a spoken turn after 4.5 seconds of silence. Speaking again resets
the wait. If it keeps listening, click `Send voice` to submit what you have said
without ending the conversation. The Tk toolbar has the same control. `End voice`
still cancels an unfinished turn and closes the conversation. Set
`GENIE_VOICE_END_SILENCE_SECONDS` to a positive number before launching Nandi
to adjust the automatic wait; invalid values use the 4.5-second default.
After the password gate, Nandi opens as a small circular desktop companion.
Hover over it to reveal the expand control and open the full interface. The
circle can be dragged, stays above other windows, and fades slightly when idle.
Minimizing the full interface returns to the circle without ending an active
voice conversation. Right-click the circle to expand, end voice, or quit Nandi.
The password screen also shows the orb, but voice remains locked until the
password is accepted.
In Development, click Mic beside Send to record a request, then click Stop to
transcribe it. Review or edit the text in the message box, then press Send to
submit it through the Development/Codex route. Microphone and
language choices in Settings also apply to these requests.
The speaker icon beside Mic opens a sound menu for the recording folder and
playback of the raw or prepared Development recording. The menu stays inside the
Nandi window and remains in front of Development content.
For an independent microphone check, run
`python tools/microphone_test.py --list`, then
`python tools/microphone_test.py --device 9 --seconds 30` with the chosen input
index. The standalone tool uses sounddevice, NumPy, and soundfile only. It saves
native-rate float WAV files in `voice_debug/`, prints live callback and signal
levels, and inspects every second of the saved WAV. Use `--analyze PATH` to
recheck a recording; it never passes audio to Nandi's speech recognition.
On Windows, Nandi's default input uses the WASAPI default microphone when one
is available. The stream opens at the device's native sample rate and converts
captured blocks to 16 kHz for the existing voice services. The log reports the
selected device, host API, native rate, callback signal level, clipping count,
overflows, and captured signal level each second. If a recording falls nearly
silent after speech and recognition fails, Nandi reports
`MICROPHONE_STREAM_LOST`; select another microphone in Settings and compare the
live capture levels. A quiet room or a deliberate pause can also produce low
levels, so callback silence alone is logged as a warning.
If a Development recording longer than six seconds cannot be understood, Nandi
retries shorter sections and places any recovered text in the message box for
review. If none can be understood, check the selected microphone and try a
shorter request.
When Google speech recognition cannot understand a recording, Nandi retries
with quiet recording edges removed, then tries adjusted volume for quiet audio
before reporting a transcription error.
`Record note` captures one longer turn. Type in `Ask Nandi` for text chat.
The main chat accepts multiline messages; press Enter to send or Shift+Enter
for a new line. Use the + action beside a chat message or beside the Tasks
heading to open an editable task draft from the current conversation. Review
the suggested title, next action, and conversation context before saving. The
saved task appears as To do; run it later from Tasks to see its result there.
This also works for finished voice conversations and recorded notes.
Manual recording keeps capturing until Stop, then closes the microphone and
drains its buffered chunks before transcription. Audio is spooled to a temporary
PCM WAV file while recording; the file is removed after processing. Recording
logs include device, rate, channels, elapsed time, received and captured frames,
dropped frames/chunks, overflows, and stream errors. If loss is detected, Nandi
reports an error and does not transcribe the incomplete recording.
The title-bar tools open history, memory search, tasks, saved prompts, and
settings. Settings holds language, microphone, Voice Memory, and Change Password.
Beside the GENIE logo, the title-bar status button shows Online in green or
Offline in gray. Click it to switch between the online provider and the local
offline model. In compact mode, History and Copy chat are available under More
tools.
On first launch, Nandi asks you to set a password. It saves the plain text in
`genie_assistant/data/password.txt` (or under `GENIE_ASSISTANT_DATA_DIR`). Each
later launch asks for that password before Nandi opens. An incorrect password
can be retried; closing the dialog exits. Settings > Change Password replaces
the file contents. If the file is deleted, the next launch asks for a new
password. This is a basic local gate: anyone who can read the file can see the
password.

The keyboard icon opens a translucent in-app terminal with recent log entries
and new activity from background workers. In compact mode, open it through More
tools.
Assistant replies show the model that generated them, including `Codex CLI`;
`pyttsx3` in the log identifies the speech output voice, not the reasoning model.
The compact button shrinks the window to 390 x 540; its `More tools` button
keeps the other views available. `New chat` starts a fresh typed session.
The copy icon in the title bar copies every turn in the open chat to the clipboard.
Each message in the main and Development chats has a speaker button that reads
that message aloud through Nandi's configured text-to-speech voice.
Press `Ctrl+Shift+D` while Nandi is focused to hear the latest assistant reply
in the current chat. The shortcut also works when the circular companion is focused.
The `</>` title-bar button opens Development. In compact mode, use More tools,
then Development. It has a separate chat history and a `Run change` button.
Requests submitted there go directly to the guarded Codex development runner;
results appear in that chat, and successful code changes require restarting Nandi.

The orb breathes in idle, ripples while listening, rotates while thinking,
and moves with speech activity while speaking. In the movable circle, a
translucent activity arc rotates during Development runs and stops when a run
finishes or fails. While minimized, a clipped, low-contrast log inside the
circle shows the current Development action and up to two fading earlier
actions from the existing activity stream. Completion and error status linger
briefly before fading away; detailed output remains in the full Development
view. Clicking the circle restores the full window without stopping the run.
Hover over the circle and use its minus button, or right-click and choose
**Minimize to taskbar**, to hide the circle. Restore Nandi from the taskbar to
bring the circle back without ending the voice session.
Listening motion uses actual
microphone RMS. Speaking motion follows `pyttsx3` word events, which are an
activity estimate rather than output-device amplitude. Errors appear in the
window without closing it. Set `GENIE_GUI=tk` before launch to use the
previous Tkinter interface.
When speech transcription repeatedly fails, Nandi speaks the retry prompt once
and keeps listening without repeating the spoken notice on every failed turn.
Voice turns allow a brief pause between phrases and up to 60 seconds of speech.
Short follow-up replies are captured as separate turns; brief noise triggers are discarded after silence so Nandi keeps listening.
Ending voice mode discards an unfinished capture instead of sending it to speech
recognition.

Nandi keeps its conversation history in `genie_assistant/data/genie_assistant.db`.
Earlier user turns and recent sessions are available to the conversational
provider across restarts. Say or type "Nandi, remember that my preferred name
is Alex" to save a durable personal fact. Ordinary chat does not edit code.
Explicit requests such as "Nandi, evolve yourself by improving your memory
retrieval" use the guarded Codex development engine and require a restart when
code changes succeed.
Typed requests such as "Make your GUI open maximized" also use the development
engine. A follow-up "Please change the code" refers to the most recent concrete
Nandi development request in that chat. A general question like "Can you evolve?"
remains a conversation and does not modify files. "Can you change yourself?"
also stays conversational until you name a specific improvement.
In Development chat, questions such as "Did you change yourself?" also stay
conversational and do not start a code change.
The Development view accepts explicit change requests without relying on normal
chat's wording detection. It includes recent development turns with follow-up
requests and keeps those sessions out of normal chat history.

Nandi can also search the older Voice Memory archive without changing it. It
uses `voice_memory_app/data/voice_memory.db`, or the database under
`VOICE_MEMORY_APP_DATA_DIR`, or an explicit `GENIE_VOICE_MEMORY_DB_PATH`.
When the current project has no Voice Memory database, it uses the saved
`genie_assistant/data/voice_memory_archive.db` copy if present.
Saved prompt records are excluded from conversational recall. If the archive
file is absent, Nandi continues with its own history.

Start Nandi from the repository root with `genie_assistant\run_app.bat` or
`genie_assistant\.venv\Scripts\python.exe -m genie_assistant`.
Codex CLI is the preferred conversational provider; Ollama and the existing
cloud provider remain fallbacks. Conversation uses `codex exec` in read-only
mode with the repository root as its working directory, and reads only the
final assistant message. The existing memory search, microphone, STT, TTS,
Voice Memory, and GUI paths remain in use. `GENIE_CODEX_EXECUTABLE` can point
to a Codex executable when it is not on PATH (Windows normally uses `codex.cmd`).
Nandi passes the current environment to Codex, including any provider key
referenced by your Codex profile. If `CODEX_HOME` is unset and
`%USERPROFILE%\.codex-cli` exists, Nandi uses that profile automatically.
Set `NANDI_CODEX_HOME=data/codex-vibi` in `.env` to give Nandi its own
Codex profile. That profile uses Vibi's Responses API and GPT-6 Sol, with the
credential supplied as `VNAI_KEY`. Nandi creates the profile configuration
without replacing custom settings. Nandi-owned profiles using the retired Vibi
address are updated to `https://api.vibi.top/v1`; this service requires a key
issued there. Update `VNAI_KEY` in Nandi's private `.env` and restart Nandi if
the saved key is rejected. This setting affects Nandi's Codex process,
not Codex Desktop. Nandi never stores the key in its configuration. A Codex usage limit is reported
as an external provider condition; the Ollama and cloud fallbacks are still
tried before Nandi reports that Codex is unavailable.

An imperative request such as "Nandi, improve your memory retrieval" starts
a development run. Public progress messages appear in Development chat while
the run is active. Use **Queue follow-up** to send the next request after the
current run completes; it keeps the same project and conversation. **Stop**
also clears queued follow-ups.

Development defaults to **Full access**. The access menu beside the other
message controls switches between Full access and Read-only, and saves your choice for
future runs. Full access lets the runner read files, edit code, and run commands
without interactive approval prompts. Read-only blocks code change requests.
The access mode cannot change during an active run.

Development keeps the selected project visible in the header and remembers it
after restart. Every Development conversation uses that project's working
directory and streams public Codex activity, including connection retries,
commands, file changes, and token totals. File questions verify the current
workspace instead of repeating old access failures; `agent.md` or `ADENT.MD`
is also checked against the conventional `AGENTS.md` instruction filename.

Ordinary questions do not start a code change. The run records Git status and
a snapshot of Nandi source in `genie_assistant/data/evolution_checkpoints/`,
then asks Codex to inspect and edit only `genie_assistant/**`. It checks the
resulting paths and outside-scope Git diff, runs Nandi unit tests and import
checks, and reports failures without claiming success. The snapshot ZIP and
its `checkpoint.json` manifest provide a manual rollback path, including
the hashes and Git state that existed before the run. Do not restore it over
later work without reviewing the manifest. A successful code change takes
effect after closing and restarting Nandi; no in-process module replacement
is attempted. Missing CLI, authentication, quota, timeouts, and malformed
output are handled as external Codex failures. Codex's development prompt and
post-run scope check govern edits; review a flagged out-of-scope diff before
using the result.

The Qt Development view supports separate, persistent project conversations.
Select or add a local project, send a normal question for conversation, ask to
inspect its code in read-only mode, or request a change. Activity appears in
the Development activity panel; the title-bar console shows application logs.
After discussing a feature, a follow-up such as "start working with that"
starts the checkpointed change runner with the preceding conversation as
context. Read-only inspection does not mean Development changes are disabled.
The Development header has its own Copy all chat button. Conversational replies
in this view receive the selected project and relevant Development history, so
Nandi knows that the user is already there. Changes to
another project require its Git repository root and create a checkpoint first.
Asking Nandi to show previous history opens the Development history drawer and
lists recent chats for the selected project. Enter sends a Development message;
Shift+Enter inserts a new line.
Nandi retrieves a few relevant turns from earlier chats in that project for
inspection requests. Development inspections and changes keep a project-scoped
work record across restarts; ask "where are we?" in Development to see the latest
request and its recorded result. An unfinished run is shown as having no recorded
result, so review its activity before requesting further changes. Project-wide
indexing, structured decision memory, automatic recovery of interrupted work,
and independent project test setup remain future work. Close and restart Nandi
to load source changes.

`genie_assistant` is a standalone, layered personal assistant for voice conversation, persistent memory, local-first reasoning, cloud fallback, and modular action execution.

It is separate from the trading application. It does not import, patch, or attach itself to the live trading runtime.

## What It Is

This is not a simple recorder and not a plain chatbot.

It is designed to think in layers:

1. remember first
2. reason locally second
3. reason in the cloud third
4. act with tools fourth

The assistant becomes more useful over time because its memory grows. The action layer is not the whole assistant. It is one component of the assistant.

Version 1 provides:

- one-click standalone desktop launch
- half-duplex conversation mode
- manual start/stop long-form recording mode for open-ended voice notes
- settings launcher for the standalone Voice Memory app
- typed chat box inside the desktop GUI
- queued structured task forms/prompts with sequential execution
- automatic turn detection with silence-based end-of-turn handling
- Bengali and English speech-to-text
- memory-first response routing
- local LLM fallback through an Ollama-compatible provider
- cloud LLM fallback through an OpenAI-compatible provider
- OpenClaw-style modular action layer
- text-to-speech replies
- SQLite storage for sessions, turns, memory, routing events, tool events, and queued tasks
- GUI inspection for sessions, memory, and task execution state
- CLI inspection for stored state and routing

## Product Principles

- memory-first before any model call
- local-first before cloud when practical
- cloud only when memory and local reasoning are insufficient
- tools only when action is actually needed
- full routing transparency for every assistant turn
- memory growth increases assistant intelligence over time

## Architecture Decisions

- GUI: PySide6 / Qt Quick orb interface with a Tkinter fallback.
- Turn detection: energy-based VAD plus silence timeout for half-duplex conversation.
- STT priority: `faster-whisper`, then `openai-whisper`, then `SpeechRecognition` fallback.
- TTS: `pyttsx3` local speech output with pluggable provider boundary.
- Memory: SQLite with explicit tables for sessions, turns, knowledge memory, routing events, and tool events.
- Task queue: one background worker claims pending tasks from SQLite, executes them sequentially through the existing text-chat orchestration flow, and writes status/result state back to the same database.
- Routing: memory first, then local LLM, then cloud LLM, then action layer.
- Actions: modular interfaces so OpenClaw, local scripts, file tools, and future agents can be plugged in later.

On Windows, Nandi creates a fresh SAPI speech engine for each reply. This prevents
later voice turns from being marked complete without audible playback when the
`pyttsx3` event loop is reused. Voice selection and speech activity events remain
available for each reply.

## Brain vs Hands

The assistant brain is made of:

- stored memory
- routing logic
- local reasoning
- cloud reasoning when needed

The assistant hands are made of:

- the action layer
- file tools
- local script actions
- OpenClaw-style adapters

The hands do not replace the brain. Tools are a downstream execution layer and are only used after the assistant decides that an action is required.

## Response Routing

Every user turn is processed in this order:

1. memory
2. local LLM
3. cloud LLM
4. tool action
5. optional external retrieval later

This ordering is intentional:

- memory is cheapest, fastest, and most private
- local reasoning is preferred before cloud
- cloud reasoning is a stronger fallback, not the default
- tools are only invoked when the assistant needs to do something, not just answer something

The response source shown in the UI is not cosmetic. It is the routing result for that turn.

The UI shows the current response source using these labels:

- `memory`
- `local_llm`
- `cloud_llm`
- `tool_action`
- `hybrid`

## File Tree

```text
genie_assistant/
|-- __init__.py
|-- __main__.py
|-- app.py
|-- config.py
|-- logging_config.py
|-- README.md
|-- requirements.txt
|-- requirements-local-whisper.txt
|-- run_app.bat
|-- run_app.py
|-- actions/
|   |-- __init__.py
|   |-- action_router.py
|   |-- base_action.py
|   |-- file_action.py
|   |-- local_script_action.py
|   `-- openclaw_adapter.py
|-- audio/
|   |-- __init__.py
|   |-- microphone_stream.py
|   |-- turn_detector.py
|   `-- vad.py
|-- cli/
|   |-- __init__.py
|   `-- debug_cli.py
|-- conversation/
|   |-- __init__.py
|   |-- context_manager.py
|   |-- orchestrator.py
|   |-- response_generator.py
|   `-- response_router.py
|-- gui/
|   |-- __init__.py
|   |-- controls.py
|   |-- main_window.py
|   |-- prompt_library_panel.py
|   |-- session_panel.py
|   |-- source_badge.py
|   |-- task_panel.py
|   `-- transcript_panel.py
|-- llm/
|   |-- __init__.py
|   |-- base_provider.py
|   |-- cloud_provider.py
|   `-- local_provider.py
|-- memory/
|   |-- __init__.py
|   |-- memory_search.py
|   |-- repository.py
|   |-- schema.py
|   `-- sqlite_store.py
|-- services/
|   |-- __init__.py
|   |-- conversation_service.py
|   |-- manual_recording_service.py
|   |-- memory_service.py
|   |-- prompt_library_service.py
|   |-- search_service.py
|   |-- task_queue_service.py
|   `-- text_chat_service.py
|-- stt/
|   |-- __init__.py
|   `-- speech_to_text.py
|-- tests/
|   |-- __init__.py
|   |-- test_conversation_flow.py
|   |-- test_memory.py
|   |-- test_prompt_library_service.py
|   |-- test_routing.py
|   |-- test_task_queue_service.py
|   `-- test_search.py
`-- tts/
    |-- __init__.py
    |-- base_tts.py
    |-- provider.py
    `-- speaker.py
```

Root launchers:

- `run_genie_assistant.bat`
- `run_genie_assistant.py`

## SQLite Schema

Tables:

- `conversation_sessions`
- `conversation_turns`
- `knowledge_memory`
- `response_events`
- `tool_events`
- `assistant_tasks`

The default database path is:

`genie_assistant/data/genie_assistant.db`

Queued task records use statuses such as:

- `pending`
- `running`
- `completed`
- `failed`
- `cancelled`

## Why Memory Growth Matters

The assistant is meant to improve because it accumulates:

- conversation sessions
- conversation turns
- assistant-generated knowledge memory
- response routing history
- tool execution history

As those records grow, the memory layer can answer more questions directly and reduce unnecessary model calls. That is the core intelligence loop for this assistant.

## Action Layer

Version 1 includes a pluggable tool layer with:

- `FileAction`
- `LocalScriptAction`
- `OpenClawAdapter`

Notes:

- `LocalScriptAction` is disabled unless `GENIE_ALLOW_SCRIPT_ACTIONS=1`
- `OpenClawAdapter` is inactive unless `GENIE_OPENCLAW_ENDPOINT` is configured
- the app is not hardcoded around OpenClaw; it is one adapter among several
- the tool layer is not the assistant itself; it is only one execution layer inside the assistant

## Local and Cloud LLM Configuration

Local LLM environment variables:

- `GENIE_LOCAL_LLM_ENDPOINT`
- `GENIE_LOCAL_LLM_MODEL`
- `GENIE_LOCAL_LLM_TIMEOUT`

The legacy Tk interface's local LLM badge shows one of:

- `Online`
- `Offline`
- `Model Missing`

Cloud LLM environment variables:

- `OPENAI_API_KEY`
- `GENIE_CLOUD_API_BASE`
- `GENIE_CLOUD_MODEL`
- `GENIE_CLOUD_TIMEOUT`

If no local or cloud provider is reachable, the assistant still works with memory and tool routing.

Speech-to-text environment variables:

- `GENIE_STT_MODEL`
- `GENIE_STT_DEVICE`
- `GENIE_STT_COMPUTE_TYPE`
- `GENIE_STT_NETWORK_TIMEOUT_SECONDS` (Google fallback request timeout, 0.5-10 seconds; default `3`)

Version 1 now defaults to the `small` faster-whisper model because Bengali accuracy mattered more than the startup cost. If you want a lighter first run, set `GENIE_STT_MODEL=tiny` before launching.

For Bengali speech, accuracy is usually better if you select `Bengali` in the UI instead of `Auto`. Current builds also retry difficult South Asian transcriptions with a Bengali-biased decoding pass when the first pass looks transliterated or mislabeled.

Current builds also reject obviously corrupted mixed-script transcripts instead of storing them into memory. If Whisper hears Bengali badly enough that the result looks like script noise, the assistant will ask you to repeat the turn rather than poisoning memory with junk text.

Current builds also calibrate the microphone noise floor at the start of each listen cycle so hot or virtual microphones are less likely to trigger full-length false turns. When `speech_recognition` is installed, a rejected local transcript can also fall back to the Google SpeechRecognition backend before the assistant gives up on the turn.

Local Whisper remains the preferred speech backend when installed. The Google fallback uses a short request timeout and stops all recognition retries after a timeout or cancellation, including focused-audio retries. A missing or slow internet connection therefore does not leave voice processing waiting on the library default.

The UI defaults the conversation language selector to `English`. You can change it in Settings, or set `GENIE_DEFAULT_LANGUAGE` to `Auto`, `English`, or `Bengali` before launching the app.

## How To Run

One click on Windows from the Nandi folder:

```bat
run_app.bat
```

Or via Python launcher:

```bat
python run_app.py
```

The launcher uses the selected Python environment. To prepare a virtual
environment, run `py -3.13 -m venv .venv` and
`.venv\Scripts\python.exe -m pip install -r requirements.txt` first.

## Turn Detection Notes

- Click the orb or `Start voice` once.
- The assistant stays in `Listening` until it detects speech automatically.
- After speech is detected, the status should move to `Processing`, then `Speaking`, then back to `Listening`.
- Current builds log these events explicitly:
  - `Listening for speech...`
  - `Speech detected.`
  - `Turn captured.`

If it stays in `Listening` and never reaches `Processing`, check the log file at:

`genie_assistant/data/logs/genie_assistant.log`

That means the microphone opened, but the turn detector did not capture a speech segment yet.

## Long Recording Mode

- Click `Record note` when you want one long, uninterrupted voice note instead of turn-by-turn conversation.
- Speak freely for as long as needed.
- Click `Stop recording` when you are done.
- The assistant transcribes the whole recording as one user turn, generates one reply, speaks it back, and stores the session.
- Recorded sessions are tagged in session metadata as `conversation_mode=recording`.

## Microphone Selection

- Settings includes a `Microphone` selector.
- The assistant no longer depends on an invisible Windows default input device.
- Choose the microphone you are actually speaking into before clicking `Start voice`.

If the log shows `peak_rms=0.0000`, the selected device is delivering silence-only audio. That usually means:

- the wrong microphone is selected
- the selected device is a virtual input that is not active
- Windows microphone permission is blocked
- the microphone is muted outside the app

## Optional Local Whisper Install

For better local speech recognition:

```bat
genie_assistant\.venv\Scripts\python.exe -m pip install -r genie_assistant\requirements-local-whisper.txt
```

If the app logs `Using speech-to-text backend: google-fallback`, it means local Whisper is not installed yet. The assistant will still run, but Bengali and mixed Bengali/English recognition will be less reliable.

## Ollama Setup

The assistant can reason locally through an Ollama-compatible endpoint. Version 1 defaults to:

- endpoint: `http://127.0.0.1:11434/api/generate`
- model: `gemma3:1b`

Quick setup:

1. Install Ollama for Windows from the official docs: https://docs.ollama.com/windows
2. Run the helper from the repo root:

```bat
setup_genie_ollama.bat
```

Or:

```bat
python setup_genie_ollama.py
```

That helper checks the `ollama` CLI and runs:

```bat
ollama pull gemma3:1b
```

If you already use a different local model, set:

```bat
set GENIE_LOCAL_LLM_MODEL=your-model-name
```

before launching the assistant.

## Conversation Flow

1. Click the orb or `Start voice` for voice, or type into `Ask Nandi` and press Enter for text.
2. Speak naturally in Bengali or English, or type your message directly.
3. In voice mode, the assistant listens until it detects the end of your turn.
4. STT converts speech to text for voice turns.
   If the transcript looks corrupted, the assistant asks you to repeat instead of storing it.
5. Memory is searched first.
6. If memory is weak, the local LLM is tried.
7. If local is weak or unavailable, the cloud LLM is tried.
8. If the request is a tool task, the action layer is tried.
9. The final answer is spoken back.
10. The full interaction is stored.

That means the assistant does not jump straight to tools. It first tries to remember, then reason, then escalate only if necessary.

If you want one long transcript first and one reply after that, use `Record note` / `Stop recording` instead of the live conversation mode.

## Task Queue Flow

1. Open Tasks and type into the task form.
2. Optionally fill `Task Title`.
3. Click `Save task` to keep it unassigned (`draft`), or `Queue task` to start it automatically.
4. Click Run on a saved task, or `Run all` to queue all saved tasks in creation order.
5. The background worker claims one pending task at a time and marks it `running` while Nandi is open.
6. The task is executed through the existing typed assistant orchestration path.
7. On success, the task becomes `completed` and links to the created conversation session and turns.
8. On failure, the task becomes `failed` with the error recorded.
9. Saved and pending tasks can be cancelled from the Tasks panel. Copy exports the task text and, when available, its result summary to the clipboard.

This is intentionally an extension of the current conversation system, not a separate worker stack. Completed tasks appear in the normal session history and transcript views.

## How To Verify Stored Memory and Routing

In the GUI:

- the conversation area shows user and assistant turns
- the composer sends typed messages without starting the microphone loop
- Settings opens the standalone Voice Memory desktop app
- History shows recent sessions and loads their turns
- Tasks shows pending, running, completed, failed, and cancelled work
- Memory searches stored knowledge and previous turns
- the CLI commands below expose database paths, routing sources, and tool events

You can use those views to confirm whether a reply came from:

- memory
- local LLM
- cloud LLM
- tool action
- hybrid routing

From the CLI:

Print the database path:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli db-path
```

Show recent sessions:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli recent-sessions --limit 20
```

Show one session:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli show-session <session_id>
```

Search stored turns:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli search-turns "liquidity"
```

Search knowledge memory:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli search-memory "absorption"
```

Inspect routing events:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli response-events --limit 20
```

Inspect tool events:

```bat
genie_assistant\.venv\Scripts\python.exe -m genie_assistant.cli.debug_cli tool-events --limit 20
```

## Tests

Run the standalone assistant tests with:

```bat
python -m unittest genie_assistant.tests.test_memory genie_assistant.tests.test_search genie_assistant.tests.test_routing genie_assistant.tests.test_conversation_flow genie_assistant.tests.test_text_chat_service genie_assistant.tests.test_manual_recording_service genie_assistant.tests.test_live_conversation_service genie_assistant.tests.test_prompt_library_service genie_assistant.tests.test_task_queue_service
```

## Development Chat

Nandi's main conversation reads the durable Development task queue from the same
SQLite database as the Development view. Ask for `development task queue` or
`development task <id>` to see current status, criteria, progress, session
history, blockers, and results. The open Qt chat receives brief notifications
when the queue changes. Nandi states when task access is unavailable.

Explicit chat actions use Development's task validation: `create development
task: <goal>`, `approve development task <id>`, `defer`, `resume`, `cancel`,
`archive`, `restore`, `rename development task <id> to <title>`, `move
development task <id> up|down`, and `verify development task <id> <results>`.
New tasks remain ideas until approved. To pause an active run, use Development's
Stop control so its worker is cancelled before the task state changes.

In Development chat, the camera button captures the current display as a PNG under
`genie_assistant/data/screenshots/` and adds its path to the request draft. Review the draft
and send it when ready. Both chat composers scroll within their fixed input area for long text.

## Voice Capture Diagnostics

Development voice requests record until the user stops them. Recognition first receives the complete
16 kHz mono float32 capture, including pauses; Google's fallback can retry without long quiet edges,
then retry the focused speech with gain when a brief peak masked quiet speech,
and a failed long request may be retried in sections
only when every speech section can be transcribed. Live conversation uses a 4.5-second
silence cutoff and supports turns up to 60 seconds. Both modes run capture and transcription on worker
threads. Manual recording closes and verifies its WAV file before transcription.

The assistant log records device, format, capture duration and size, stream loss counters, and
transcription outcome without logging the development request's spoken text. Development microphone requests
also log one-second batches as `Microphone capture` with elapsed time, chunks and frames read,
RMS, peak, stream activity, callback count, callback frames, dropped frames, and callback status.
If callbacks stop or the stream becomes inactive, capture fails instead of extending the WAV
with silence. If callback frames continue but RMS falls near zero, compare raw WAV and log
levels; this points to the input device or its Windows audio route. Select another microphone
input in Settings and record again while speaking throughout. Nandi does not infer missing
speech from a long quiet section, since a deliberate pause looks the same in captured samples.
Nandi saves untrimmed float32 WAV capture to `data/voice_debug/raw/` before STT and the latest WAV sent to Google fallback
to `data/voice_debug/prepared/`. Local Whisper backends save a PCM WAV representation of the
float samples passed to the model. The Development view can open the folder or play the latest
raw and prepared recording. Nandi retains the latest 20 recording pairs; pass `debug_retention`
to `DictationService` to change this limit. Files remain available after transcription failures.
Failure codes are
`NO_AUDIO_CAPTURED`, `NO_SPEECH_DETECTED`, `SPEECH_NOT_RECOGNIZED`, `MICROPHONE_ERROR`,
`TRANSCRIPTION_ERROR`, `TIMEOUT`, and `EMPTY_TRANSCRIPTION`. A failed development request returns
Nandi to the ready state for another recording. Actual microphone and STT quality still depends
on the selected device and installed recognition backend.

Memory searches bound and deduplicate terms from long pasted logs so SQLite
can retrieve relevant context without exceeding its expression-depth limit.

## Current Limitations

- turn detection uses a practical energy-based VAD, not a full streaming speech pipeline
- Bengali TTS quality depends on installed system voices
- local/cloud providers are pluggable, but not required for the core app to run
- optional external web retrieval is not implemented in version 1
- action routing is heuristic in version 1 and intended to become more agentic later
- long-term memory promotion is still simple in version 1 and can be made more selective later
- queued tasks currently execute one orchestrated assistant turn per task; multi-step autonomous replanning inside a single task can be added later without replacing the queue model
- cancelling a task is supported while it is still pending; interrupting an already-running task is not implemented in version 1
## Task archive

In Nandi Tasks, use **Archive** on a non-running task to remove it from the
active list. Open **Archived tasks** to review or restore it. Restoring keeps
the task's prior status and does not start it; a restored pending task resumes
normal queue processing.

## Saved prompts

Nandi's saved-prompt library reads prompts from Voice Memory. **Edit** changes
the prompt text used when Nandi queues it; **Archive** hides it from the saved
list, and **Restore** brings it back. Nandi stores edits and archive state in a
separate SQLite database beside the Voice Memory database, so the original
Voice Memory records remain unchanged. Existing queued tasks keep their own
instructions; edits affect subsequent queue submissions.

## Development screen context

In the Qt Development window, Nandi receives a read-only snapshot of the visible
task queue, selected task, status, labels, and control visibility/enabled states.
Chat and voice questions about the screen use this snapshot. The snapshot has no
control actions, and screen questions do not start Development work. The screen
state is cleared when the Development view is hidden. The selected task remains
selected after its details dialog closes. Each snapshot includes loading and error
state; Nandi reports an unavailable or stale feed instead of guessing controls.

## Atlas Market marketing

Project integrations → Atlas Market → **Marketing** opens the campaign dashboard:
10 USDT total pilot plan, English/Bengali ad drafts, setup checklist, and read-only
Meta metrics with optional monitoring while Nandi is open. No paid ad is launched
by this panel. See [marketing setup and budget rules](docs/atlas_marketing.md).

In **Ad reports → Run ad again**, the separate [campaign controls](docs/campaign_control.md)
can repeat the existing Chat GTP WhatsApp test using a paused copy, a lifetime
media cap, an end date and an explicit spending approval. The default is USD 1
for one day; estimated VAT is shown separately. Timeouts are never retried
automatically. Existing campaigns are not extended or edited by this workflow.

**Ad reports** now opens with a [visual ad activity report](docs/ad_activity.md)
for Chat-Ad account and dip: individual ads, reported status, budget scope, spend,
impressions, clicks and schedule. It includes ads launched outside Nandi, refreshes
read-only while Nandi is open, and marks missing measurements and stale data.
Open an ad's **Details** for its available audience settings, or **Suggestions →
Generate suggestions** for an on-demand analysis using Nandi's existing master
Online/Offline mode. Reports show the model and generation time; no ad changes are
made and no model request runs until you click Generate.

**Ad reports → WhatsApp enquiries** adds [lead capture and notifications](docs/whatsapp_leads.md):
manual product-interest/follow-up capture into Atlas and a prepared signed-webhook
alert feed with dedup, masked contact details and optional beep. The private local
CRM bridge is verified; automatic phone-app message capture still needs Meta API
onboarding, working credentials and a public webhook. No automated replies run.
# Relationship intelligence

Open **Atlas CRM → Visual business report → Relationships & follow-ups** for the Atlas relationship overview and
person workspaces. See [relationship intelligence](docs/relationship_intelligence.md)
for source coverage, prioritization, channel gaps and the no-send boundary.
