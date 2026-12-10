from contextlib import closing
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from genie_assistant.config import build_application_paths
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.development.tasks import DevelopmentTasks
from genie_assistant.development.git_backup_store import GitBackupStore
from genie_assistant.development.workspace import configure_workspace


class NandiWorkspaceTests(unittest.TestCase):
    def test_workspace_removes_old_projects_and_pauses_their_automation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            nandi, partner, old = (root / name for name in ("Nandi", "KamaSutra", "GenieProject"))
            for path in (nandi, partner, old):
                path.mkdir()
            marker = old / "keep.txt"
            marker.write_text("preserve me", encoding="utf-8")
            database = nandi / "state.db"
            store = DevelopmentStore(database, nandi)
            project = store.add_project(old)
            store.add_event("old-session", project.id, "note", "Retained history")
            tasks = DevelopmentTasks(database)
            task = tasks.create(goal="Old work", project_id=project.id)
            backups = GitBackupStore(database)
            policy = backups.authorize(old, "main", "origin", "local-test")
            for _ in range(2):
                workspace = configure_workspace(database, nandi, partner)
                self.assertEqual({p.path for p in workspace.list_projects()}, {nandi, partner})
                self.assertEqual(workspace.get_project("genie").name, "Nandi")
            with closing(workspace._connect()) as db:
                self.assertEqual(db.execute("SELECT status FROM development_tasks WHERE id=?", (task,)).fetchone()[0], "paused")
            self.assertFalse(backups.policy(policy["id"])["enabled"])
            self.assertEqual(store.recent_events("old-session")[0].summary, "Retained history")
            self.assertEqual(marker.read_text(encoding="utf-8"), "preserve me")
            with self.assertRaisesRegex(ValueError, "only"):
                workspace.add_project(old)

    def test_inherited_genie_data_directory_is_not_used(self):
        with patch.dict(os.environ, {"GENIE_ASSISTANT_DATA_DIR": "other-app"}, clear=True):
            paths = build_application_paths()
            self.assertEqual(paths.data_dir, paths.base_dir / "data")
