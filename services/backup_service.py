"""Local memory backups, independent of trading and the UI event loop."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import shutil
import sqlite3
import tempfile
import threading
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile


BANGLADESH = timezone(timedelta(hours=6))


class MemoryBackupService:
    """Publish complete ZIPs atomically, using SQLite's online backup API."""

    def __init__(self, data_dir: Path, destination: Path = Path("E:/GenieBackups"),
                 *, voice_database: Path | None = None,
                 logger: logging.Logger | None = None) -> None:
        self.data_dir = data_dir.resolve()
        self.destination = destination
        self.voice_database = voice_database
        self.logger = logger or logging.getLogger(__name__)
        self.status = "Nightly backup at midnight (Bangladesh time)."
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._manual_thread: threading.Thread | None = None
        self._state_path = self.data_dir / "backup_state.json"
        self._restore_path = self.data_dir / "pending_restore.json"
        try:
            self._last_nightly = json.loads(self._state_path.read_text(encoding="utf-8")).get("last_nightly", "")
        except (OSError, ValueError, TypeError, AttributeError):
            self._last_nightly = ""

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._schedule, name="genie-backup", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        if self._manual_thread is not None:
            self._manual_thread.join()

    def request_backup(self) -> None:
        if self._manual_thread is not None and self._manual_thread.is_alive():
            return
        self._manual_thread = threading.Thread(target=self._manual_backup, name="genie-manual-backup", daemon=True)
        self._manual_thread.start()

    def _manual_backup(self) -> None:
        try:
            self.backup()
        except Exception:
            self.logger.exception("Manual memory backup failed")

    def _schedule(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_due(datetime.now(BANGLADESH))
            except Exception:
                self.logger.exception("Nightly memory backup failed")
            self._stop.wait(30)

    def run_due(self, now: datetime) -> Path | None:
        """Retry within the first ten minutes of midnight; never run while closed."""
        now = now.astimezone(BANGLADESH)
        day = now.date().isoformat()
        if now.hour != 0 or now.minute >= 10 or self._last_nightly == day:
            return None
        result = self.backup(now=now)
        if result is not None:
            state_tmp = self._state_path.with_suffix(".tmp")
            state_tmp.write_text(json.dumps({"last_nightly": day}), encoding="utf-8")
            state_tmp.replace(self._state_path)
            self._last_nightly = day
        return result

    def backup(self, *, now: datetime | None = None) -> Path | None:
        if not self._lock.acquire(blocking=False):
            return None
        staging: Path | None = None
        try:
            self.status = "Backing up memory…"
            target = self.destination.resolve()
            if target == self.data_dir or self.data_dir in target.parents:
                raise ValueError("Backup folder must be outside Genie's data folder.")
            if not target.anchor or not Path(target.anchor).is_dir():
                raise OSError("Backup drive is unavailable.")
            target.mkdir(parents=True, exist_ok=True)
            moment = (now or datetime.now(BANGLADESH)).astimezone(BANGLADESH)
            name = "genie-memory-" + moment.strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8] + ".zip"
            final = target / name
            staging = target / (name + ".partial")
            files: list[tuple[Path, str]] = []
            for source in sorted(self.data_dir.rglob("*")):
                relative = source.relative_to(self.data_dir)
                if not source.is_file() or source.is_symlink():
                    continue
                if relative.parts[0] in {"cache", "logs"} or source in {self._state_path, self._restore_path}:
                    continue
                if source.name.endswith(("-wal", "-shm", "-journal", ".tmp", ".partial")):
                    continue
                files.append((source, "data/" + relative.as_posix()))
            if self.voice_database is not None and self.voice_database.is_file():
                voice = self.voice_database.resolve()
                if self.data_dir not in voice.parents:
                    files.append((voice, "voice_memory/voice_memory.db"))
            if not any(source.suffix.lower() in {".db", ".sqlite", ".sqlite3"} for source, _ in files):
                raise FileNotFoundError("No memory database found; backup was not created.")
            with tempfile.TemporaryDirectory(dir=target) as temporary, ZipFile(staging, "w", ZIP_DEFLATED) as archive:
                for index, (source, archive_name) in enumerate(files):
                    if source.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                        snapshot = Path(temporary) / f"snapshot-{index}.db"
                        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=30)) as original:
                            with closing(sqlite3.connect(snapshot)) as copy:
                                original.backup(copy, pages=256, sleep=0.05)
                                if copy.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                                    raise ValueError(f"Database snapshot failed verification: {source.name}")
                        archive.write(snapshot, archive_name)
                    else:
                        archive.write(source, archive_name)
                archive.writestr("manifest.json", json.dumps({
                    "version": 1, "created_at": moment.isoformat(),
                    "files": [name for _, name in files],
                    "excluded": ["cache", "logs", "SQLite sidecars"],
                }, indent=2))
            with ZipFile(staging) as archive:
                if archive.testzip() is not None:
                    raise ValueError("Backup archive failed verification.")
            staging.replace(final)
            self.status = f"Backup complete: {final.name}"
            self.logger.info("Memory backup saved to %s", final)
            return final
        except Exception as exc:
            self.status = f"Backup failed: {exc}"
            if staging is not None:
                staging.unlink(missing_ok=True)
            raise
        finally:
            self._lock.release()

    def _restore_entries(self, archive: ZipFile) -> list[str]:
        manifest = json.loads(archive.read("manifest.json"))
        if manifest.get("version") != 1 or not isinstance(manifest.get("files"), list):
            raise ValueError("Unsupported backup format.")
        names = manifest["files"]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate backup entries.")
        data_names = []
        for name in names:
            if not isinstance(name, str) or "\\" in name or ":" in name:
                raise ValueError("Invalid backup entry.")
            pieces = name.split("/")
            if any(piece in {"", ".", ".."} for piece in pieces) or pieces[0] not in {"data", "voice_memory"}:
                raise ValueError("Invalid backup path.")
            if name not in archive.namelist():
                raise ValueError("Missing backup entry.")
            if pieces[0] == "data":
                destination = self.data_dir.joinpath(*pieces[1:]).resolve()
                if self.data_dir not in destination.parents or destination in {self._state_path, self._restore_path}:
                    raise ValueError("Invalid restore destination.")
                data_names.append(name)
        if not any(Path(name).suffix.lower() in {".db", ".sqlite", ".sqlite3"} for name in data_names):
            raise ValueError("Backup contains no Genie memory database.")
        if archive.testzip() is not None:
            raise ValueError("Backup archive failed verification.")
        return data_names

    def queue_restore(self, path: Path) -> None:
        """Validate now; defer writes to next startup before services open databases."""
        with ZipFile(path) as archive:
            self._restore_entries(archive)
        temporary = self._restore_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"archive": str(path.resolve())}), encoding="utf-8")
        temporary.replace(self._restore_path)
        self.status = "Restore ready. Restart Genie to apply it."

    def apply_pending_restore(self) -> bool:
        if not self._restore_path.exists():
            return False
        request = json.loads(self._restore_path.read_text(encoding="utf-8"))
        with ZipFile(Path(request["archive"])) as archive:
            names = self._restore_entries(archive)
            with tempfile.TemporaryDirectory() as temporary:
                stage = Path(temporary)
                for name in names:
                    output = stage / name
                    output.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(name) as source, output.open("wb") as destination:
                        shutil.copyfileobj(source, destination)
                    if output.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                        with closing(sqlite3.connect(output)) as connection:
                            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                                raise ValueError("Restore database failed verification.")
                safety = self.backup()
                if safety is None:
                    raise RuntimeError("Another backup is running; restart after it finishes.")
                for name in names:
                    source = stage / name
                    target = self.data_dir / Path(name).relative_to("data")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if source.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                        with closing(sqlite3.connect(source)) as original, closing(sqlite3.connect(target, timeout=30)) as destination:
                            original.backup(destination, pages=256, sleep=0.05)
                    else:
                        pending = target.with_name(target.name + ".restore-tmp")
                        shutil.copyfile(source, pending)
                        pending.replace(target)
        self._restore_path.unlink()
        self.status = "Restore complete. Previous data was backed up first."
        return True
