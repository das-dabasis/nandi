from datetime import datetime
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from genie_assistant.services.backup_service import BANGLADESH, MemoryBackupService


class MemoryBackupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = self.root / "data"
        self.data.mkdir()
        self.database = self.data / "genie_assistant.db"
        self.connection = sqlite3.connect(self.database)
        self.addCleanup(self.connection.close)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("CREATE TABLE memories (text TEXT)")
        self.connection.execute("INSERT INTO memories VALUES ('remember me')")
        self.connection.commit()
        self.service = MemoryBackupService(self.data, self.root / "backups")

    def test_snapshot_includes_committed_wal_and_data_excludes_cache(self):
        (self.data / "settings.json").write_text('{"language":"Bengali"}')
        (self.data / "cache").mkdir()
        (self.data / "cache" / "model.bin").write_bytes(b"cache")
        backup = self.service.backup()
        with ZipFile(backup) as archive:
            self.assertIn("data/settings.json", archive.namelist())
            self.assertFalse(any("cache/" in name or name.endswith("-wal") for name in archive.namelist()))
            snapshot = self.root / "snapshot.db"
            snapshot.write_bytes(archive.read("data/genie_assistant.db"))
        with closing(sqlite3.connect(snapshot)) as connection:
            self.assertEqual(connection.execute("SELECT text FROM memories").fetchone()[0], "remember me")

    def test_nightly_once_per_day_persists_across_restart(self):
        midnight = datetime(2026, 10, 14, 0, 1, tzinfo=BANGLADESH)
        self.assertIsNotNone(self.service.run_due(midnight))
        self.assertIsNone(self.service.run_due(midnight))
        reopened = MemoryBackupService(self.data, self.root / "backups")
        self.assertIsNone(reopened.run_due(midnight))
        self.assertIsNone(reopened.run_due(midnight.replace(hour=12)))
        self.assertIsNotNone(reopened.run_due(midnight.replace(day=15)))

    def test_manual_does_not_skip_nightly(self):
        self.service.backup()
        self.assertIsNotNone(self.service.run_due(datetime(2026, 10, 14, 0, 1, tzinfo=BANGLADESH)))

    def test_failures_leave_no_completed_or_partial_archive_and_allow_retry(self):
        with patch.object(ZipFile, "write", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.service.backup()
        self.assertEqual(list(self.service.destination.iterdir()), [])
        self.assertIn("failed", self.service.status)
        self.assertIsNotNone(self.service.backup())

    def test_destination_inside_source_rejected(self):
        service = MemoryBackupService(self.data, self.data / "backups")
        with self.assertRaises(ValueError):
            service.backup()

    def test_external_voice_memory_database_is_snapshotted(self):
        voice = self.root / "voice.db"
        with closing(sqlite3.connect(voice)) as connection:
            connection.execute("CREATE TABLE notes (text TEXT)")
        self.service.voice_database = voice
        with ZipFile(self.service.backup()) as archive:
            self.assertIn("voice_memory/voice_memory.db", archive.namelist())

    def test_busy_does_not_start_second_backup(self):
        with self.service._lock:
            self.assertIsNone(self.service.backup())

    def test_restore_is_deferred_then_restores_memory_and_keeps_safety_backup(self):
        backup = self.service.backup()
        self.connection.execute("INSERT INTO memories VALUES ('new memory')")
        self.connection.commit()
        self.service.queue_restore(backup)
        self.assertEqual(self.connection.execute("SELECT count(*) FROM memories").fetchone()[0], 2)
        self.connection.close()
        self.assertTrue(self.service.apply_pending_restore())
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("SELECT count(*) FROM memories").fetchone()[0], 1)
        self.assertEqual(len(list(self.service.destination.glob("*.zip"))), 2)
        self.assertFalse(self.service.apply_pending_restore())

    def test_restore_rejects_path_traversal_before_queueing(self):
        archive_path = self.root / "bad.zip"
        with ZipFile(archive_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps({"version": 1, "files": ["data/../outside.db"]}))
            archive.writestr("data/../outside.db", b"bad")
        with self.assertRaises(ValueError):
            self.service.queue_restore(archive_path)
        self.assertFalse(self.service._restore_path.exists())

    def test_restore_requires_successful_safety_backup(self):
        backup = self.service.backup()
        self.service.queue_restore(backup)
        with patch.object(self.service, "backup", side_effect=OSError("drive unavailable")):
            with self.assertRaises(OSError):
                self.service.apply_pending_restore()
        self.assertTrue(self.service._restore_path.exists())


if __name__ == "__main__":
    unittest.main()
