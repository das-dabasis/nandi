# Memory backups

Genie automatically backs up to `E:\GenieBackups` at midnight Bangladesh time
(UTC+6), while the unlocked app is running, including its minimized orb mode.
The scheduler checks every 30 seconds, retries during the first ten minutes
after midnight, and records one successful nightly backup per date. If Genie
is closed or the computer is asleep throughout that window, that night's backup
is skipped. This is an in-app scheduler, not a Windows or Codex scheduled task.

Settings provides **Back up now**, **Open backup folder**, **Restore backup…**,
and **Restart Genie** in Qt. The alternate Tk interface has equivalent menu
actions and **Backup status**. Restart Genie once after installing this feature.

## Contents and storage

Archives include the configured Genie data directory: memory databases,
settings, password/provider files, recordings, and development/evolution
checkpoints. Cache, logs, SQLite sidecars, and scheduler state are excluded.
The separately configured Voice Memory database is included when present.
Application source code, Python environments, model weights outside the data
directory, trading databases and other projects are not backed up.

SQLite databases use verified online snapshots, including committed WAL data.
Each database is consistent individually; multiple databases and settings are
not a single transaction across the entire application. The worker runs outside
the UI thread. A ZIP is published only after CRC verification and an atomic
rename; failed archives are removed. Backups are retained without automatic
deletion. An unavailable or full E drive reports failure; it does not fall back
to another drive. Archives may contain personal conversations and credentials;
keep the backup folder private. Archives are not encrypted by this feature.

## Restore

Choose a Genie ZIP with **Restore backup…**, then **Restart Genie**. Validation
occurs before queueing and again on startup. After unlock, before memory services
start, Genie verifies the restored databases and first saves the current data
as another backup. Restore is blocked if that safety backup cannot be created.
Existing files included in the archive are overwritten; files absent from the
archive are retained. Close other Genie instances before restoring. Do not
change or remove a queued ZIP before restart.

The external Voice Memory database is archived under `voice_memory/`, but is not
automatically overwritten because its separate app may be using it. To recover
it, close Voice Memory and copy the archived database to its configured path.
Genie's own `data/voice_memory_archive.db` is restored normally.

If startup restore fails, its status appears in Settings and the pending request
is retained for retry. For a failure during file replacement, the previous data
remains available in the safety ZIP. Select that ZIP to recover. Restart starts
a fresh Genie process after its app services shut down and requires unlock again.

## Integration and validation

`app.py` owns `MemoryBackupService` and its scheduler lifecycle. Qt and Tk only
request actions and present status. Restore runs before repository construction.
The service neither imports nor controls trading execution. Tests exercise live
WAL snapshots, schedule persistence, manual backups, failed writes, external
memory, overlap protection, restore safety and path validation.
