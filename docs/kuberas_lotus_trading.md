# Kuberas Lotus trading integration in Genie

Updated 9 October 2026. The native Qt Quick workspace reuses the existing trading backend and preserves the Tkinter application.

## Open

Restart Genie, then **Project Integrations → Kuberas Lotus → Connect → Open trading workspace**. The title-bar trading icon opens the same workspace. Opening a page does not start trading.

**Runtime controls** is a persistent shortcut beside Connect/Refresh; it opens the Runtime tab. Forms show a draggable vertical scrollbar and accept mouse-wheel scrolling. Short windows use a compact summary, and the embedded Genie workspace omits its duplicate menu heading so more of the form remains visible.

**Live bot log** opens a small independent 640×340 window, like the original Tkinter running console. Start Bot opens it automatically so startup output and failures are visible immediately. It follows new output once per second while visible and connected. Uncheck **Follow live** to pause updates and inspect older lines; **Refresh** and **Copy** remain available. Closing this small log window stops its polling and does not stop the bot. It reads the existing owned execution log locally, without starting another Python process, bot or network request. Initial history and retained text are bounded; restarts/truncation reset the cursor and incomplete UTF-8 characters are completed on the next read.

If stdout is empty but a current failed heartbeat exists, the console displays the recorded startup cause instead of remaining on “Waiting for bot output.” A stopped/failed heartbeat is not relabeled as an unavailable running heartbeat. A lingering launcher does not count as a running bot when both bot PIDs are confirmed dead. Retry can close that failed supervisor through its validated scheduler task; it never terminates an active or uncertain bot owner.

The independent task supervisor drains stdout on a dedicated reader thread into the durable log before sending bounded previews to the visible terminal. Windows text-selection/QuickEdit may pause the terminal display, but cannot back-pressure the trading process. Child exit state and launch-lock release are recorded independently of console display. Full output remains in the saved log even when older console previews are skipped.

Standalone workspace, from the project folder in Cmder:

```cmd
python scripts\open_genie_trading.py
```

## Connection and resources

- Disconnected integrations start no trading data subprocesses, workers or trading refresh timer.
- Connect permits stored-data inspection with a refresh every fifteen seconds; it does not enable entries.
- **Connect data when Genie opens** opts into the data connection only.
- Disconnect pauses entries and remains visibly **Stopping** while an owned position, action or independent database job still needs resources. Use **Stop task** to interrupt a database build deliberately.
- Closing Genie detaches its interface and refresh timer; it does not send a bot stop request. Bot startup uses the existing independent Windows Task Scheduler broker, whose execution time limit is unlimited. Reopening restores active process and database-job ownership. Dead process locks do not keep the integration connected; uncertain ownership requires review.
- A separately launched Tkinter runtime has its own lifecycle. Genie does not stop it.
- Missing heartbeats mean unavailable status, not proof of active protection. Locked status files use recovery publication and cannot abort the worker.

## Native workflow coverage

| Page | Available workflow |
|---|---|
| Overview | Actual shared database, closed price/chart, stored decision, saved threshold, runtime and manual/exchange positions |
| Layers | Nine families, feature/timeframe selections, required flags, nine global timeframes and scoring mode |
| Decisions | Stored-research evaluation, causal availability, feature signals, family totals, reasons and runtime activity |
| Settings | Every mutable LivePreferences field: legacy indicator/event selection, freshness, Bollinger entry/safety, reversion, SafeEntry, trailing and profit protection |
| Settings: sizing | Bot/manual direction, allocation percentage and leverage, in the existing trade-settings file |
| Candles | Recorded OHLC/volume and candle chart for all supported timeframes; excludes forming candles and supports text timestamps |
| Events | Latest recorded history with score, direction, confidence, availability time and payload |
| Database | Create, Binance/local history, existing-data preparation, Missing Data, shared-source download, schema checklist, independent runs, logs and stop controls |
| Account | Key presence, private key/secret entry, Binance ID, license/trial activation, machine ID and public IP |
| Runtime | Start Bot / Stop Bot, paper tracking, pause/resume, trailing, manual entry/registration, existing exchange protection, close, recovery, profile apply, bot log and manual profit-lock toggle |

The separate hypothesis/campaign application is not embedded. **Copy from backtest** imports its kept preference profile as a draft; **Keep backtest profile** uses the existing transfer helper for the backtest GUI.

## Settings and signals

Stored features contribute their fixed −100 / 0 / +100 directional values without extra multipliers. Missing or stale required evidence remains unknown and holds the decision at Wait.

Preferences remain drafts until saved. Invalid numeric text blocks saving; optimistic file-revision checks reject a draft whose file changed elsewhere. Refresh preserves edits; **Reload saved** explicitly discards them. Sizing has a separate file revision, and saving preserves unrelated settings such as theme and sound.

Saving does not modify an open position. New sessions capture saved settings. **Apply saved profile** is a separate confirmed manual action which can change protection on an active position. Runtime, saved and draft settings can therefore differ.

The Database page names the exact destination. Local Grab reads one-minute candles and uses the existing Binance gap fallback. Missing Data uses the incremental Binance updater, or its explicit features-only mode, regardless of the selected local Grab source. Order-flow capture minutes/pages do not restrict candle-history length. Shared downloads never overwrite an existing file.

## Runtime boundaries

Paper tracking forces observation mode and disables exchange execution. It uses the existing managed virtual-position lifecycle. Manual registration places no exchange order; paper close records the existing manager's close boundary.

**Start Bot** is the one-click equivalent of the original Tkinter action: it runs the existing TradingBot loop using saved preferences, direction, allocation and leverage, preserving the original configured observation/execution mode. It does not force exchange execution. Mode resolution uses the same primary/secondary observation environment flags and defaults to observation. The resolved flag is passed explicitly through the independent broker so the scheduler cannot change it by losing the caller's environment. No typed confirmation or extra start dialog is required.

The original bot's price, signal, decision, event and alert callbacks now update Genie's runtime snapshot. Overview distinguishes bot price from stored candle close and shows the current signal. Runtime shows mode and the existing account/safety pause reason: a bot can be running while trading is paused. Its original account checks, SafeEntry, order, paper and trailing engines remain authoritative. Existing balance/signature failures are surfaced, not bypassed. **Pause entries / Enable entries** affect the already-running session within its current mode; enabling observation entries cannot turn it into real exchange execution.

### Alert and terminal fixes

Scheduled workers and their terminal broker now use UTF-8 with a safe encoding fallback; warning symbols cannot turn account checks into character-encoding failures. The signed REST timestamp retry removes its previous signature before recalculating HMAC.

Balance and access pauses are tracked independently. A successful IP check clears only access; funds remain paused until a genuine positive account balance exceeds the configured minimum. An old recovery monitor cannot clear a newer pause. A valid below-minimum balance is reported immediately rather than retried five times as a network failure. While funds are paused, a quiet recovery callback checks genuine USDT balance at most once every thirty seconds.

Each unchanged alert condition emits at most three beeps rather than a hundred; subsequent safety recovery checks continue without sound. **Runtime → Sound alerts (this session)** lets the operator mute current audio without changing account checks or enabling orders. The saved sound setting is honored on startup. **Stop Bot** can send its stop request even while the UI is awaiting an unrelated status read.

These fixes do not supply funds, alter credentials, lower the minimum balance or assume a failed permission/signature response means access is restored. Restart Genie and start a fresh bot process to load the runtime changes.

To preserve the older Tkinter recovery record, a configured observation session owns a separate `data/genie-trading/observation-position-recovery.json`. An unresolved original Tkinter snapshot does not prevent this observation-only loop from starting and is not deleted or overwritten. An unresolved recovery belonging to the Genie observation session still requires review/resume before another virtual management owner starts. Configured execution keeps the existing recovery guard. Recovery review/archive identifies which owner it targets.

**Stop Bot** immediately requests that new entries stop, then waits for existing positions, SafeEntry, pending manual work and the current cycle to finish. Wait for **Bot stopped; runtime is ready for development** before modifying runtime code. Make changes, save preferences if needed, then click Start Bot again.

Manual entry delegates to the existing GUI action method without constructing a Tkinter window. Close reuses the position query and conditional-order canceller. One-way close is reduce-only; hedge close identifies the existing leg and omits the incompatible reduceOnly parameter, following [Binance's order API](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/New-Order). Managing an existing exchange position adapts the existing Force Order protection-registration method without submitting a new entry.

Stop waits for positions, SafeEntry, manual work and the current cycle. A failed exchange position lookup cannot be interpreted as flat. Status, locks, commands and the pointer to the independent bot log are in `data/genie-trading/`; **Read bot log** displays the durable execution log.

An unresolved saved managed position blocks a new session before exchange initialization. Runtime now shows its symbol, direction and saved state in **Saved position recovery**, and the terminal prints the known blocker before exit. A saved “waiting for manual close” state does not prove that an exchange position remains open. The operator must review whether it is still open or already closed; startup never silently deletes this recovery record.

**Start Bot is disabled while the workspace reports unresolved recovery or a recovery error.** The bridge and service also reject a new start, including a click queued before recovery was discovered. Explicit recovery resume remains available with entries paused.

Recovery confirmations are centered on the window overlay so a tall scrolled runtime form cannot put the dialog outside the visible area. Recovery action errors remain inside the recovery panel across automatic status refreshes; a successful recovery check or resolution clears that error.

Bot launcher ownership checks process identity and creation time, like runtime locks. A Windows PID reused by another application does not block recovery; an uncertain or genuinely active bot still does. This check never terminates the unrelated application.

Use **Check saved position** for a bounded, read-only Binance position query. If still open, use **Resume saved position**, then the visible **Manual close** control. In observation mode it closes only the managed virtual position; in execution mode it requests an exchange close. Both require explicit confirmation. While stopped, the close button explains that tracking must be resumed first.

If the exchange reports flat and the prior managed position was already closed, **Confirm already closed** presents a normal Confirm/Cancel review. It rechecks the exchange, rejects changed recovery revisions or active trading owners, and preserves the complete original snapshot under the account's `recovery-archive` folder before setting the closed marker. It creates no exchange order, exit price or P&L. Open or unknown account positions keep the record unresolved. The query follows [Binance's position-information API](https://developers.binance.com/docs/derivatives/usds-margined-futures/trade/rest-api/Position-Information-V3).

Genie and the bot are intended to remain running while the computer is on. There is no automatic timed stop or automatic restart after a reboot. Keep the independently launched task terminal open; closing that terminal or shutting down Windows ends its process. Unexpected OS termination, power loss and account/network failures still require recovery and account review. Continuous uptime has not been certified by a real 24-hour session.

## Integration points

- `integrations/kuberas_lotus/service.py`: fixed operation/command allowlist, connection, worker ownership and shutdown.
- `ownership.py`: local process/job checks without runtime startup.
- `settings_schema.py`: editor metadata; tested against every mutable LivePreferences field.
- `qt/trading_bridge.py`: manual UI actions, retained drafts and delivery on the Qt thread.
- QML pages: one shared native workspace for Genie and the standalone window, consistent dark controls and scrollable forms.
- `scripts/genie_trading_worker.py`: profile capture and existing runtime lifecycle.
- `genie_trading_runtime.py`: manual actions through existing trading logic.
- `genie_trading_data.py`: existing database job, schema and preference-transfer adapters.
- `genie_trading_account.py`: existing credential storage and subscription manager.

No trading capability is registered with Genie AI conversation routing. The generic script action rejects direct worker invocation. This integration does not authorize arbitrary AI code to control trading.

Credential values are not returned in status snapshots, chat or UI logs. Their local storage retains the existing application's security properties; this integration is not a new encrypted vault.

## Verification

**99 focused checks passed:** 38 backend/ownership/action tests, nine runtime-alert/encoding tests, seven recovery-review tests, eight existing database/schema tests, sixteen native Qt checks, two existing Genie UI regressions, five integration-registry tests and fourteen existing IP startup-configuration tests. New checks verify scoped pauses, bounded beeps, real funds recovery, signature retry, UTF-8 transport, session audio control and Stop Bot during a busy status read. Original-flow checks cover observation startup, callbacks and preservation of Tkinter recovery. Runtime scrolling was verified at 900×650.

Coverage includes disconnected resource use, stale locks, process/job recovery, profile revisions, invalid inputs, timestamp handling, credential non-disclosure, paper isolation, paused exchange startup, close parameters and delegation to existing services.

The real project database was inspected read-only: nine families and nine timeframes were exposed; the adapter returned 200 closed five-minute candles and 30 stored historical events. Verification changed no database contents, saved live preferences or credentials.

Tests used mocked exchange clients; no paper session or actual order was started. A separate read-only Binance position query confirmed that BTCUSDT was flat at the time of the startup diagnosis; the saved recovery record was not changed. Account execution and application shutdown with an active position still need a deliberate runtime trial. Existing managed-paper accounting is not certified as a backtest-equivalent performance curve; no profitable result is claimed.

Rendered page previews in `artifacts/genie-trading/final/` use deterministic test data. The additional `real-overview`, `real-layers` and `real-settings` images use a read-only captured state from the project database and saved preferences. None is a trading-performance report.
