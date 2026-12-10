import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from genie_assistant.development.access import full_access_enabled, set_full_access
from genie_assistant.llm.codex_provider import run_codex
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.development.coordinator import DevelopmentCoordinator
from genie_assistant.evolution import EvolutionEngine, EvolutionResult


class DevelopmentAccessTests(unittest.TestCase):
    def test_standalone_self_development_targets_real_source_and_prepares_git(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "app.py").write_text("pass\n", encoding="utf-8")
            (root / "genie_assistant").mkdir()
            (root / ".env").write_text("PRIVATE_KEY=test\n", encoding="utf-8")
            (root / "data").mkdir()
            (root / "data" / "private.py").write_text("private\n", encoding="utf-8")
            engine = EvolutionEngine(root=root)
            self.assertEqual(engine.source_dir, root)
            self.assertEqual(set(engine._source_files()), {"app.py"})
            with patch.object(engine, "_run_locked", return_value=EvolutionResult(True, "Done")):
                self.assertTrue(engine.run("Fix the header", explicit=True).success)
            self.assertTrue((root / ".git").is_dir())
    def test_read_only_prevents_change_engine_from_starting(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = DevelopmentStore(root / "state.db", root)
            coordinator = DevelopmentCoordinator(store, SimpleNamespace())
            with patch("genie_assistant.development.access.full_access_enabled", return_value=False):
                result = coordinator.handle(session_id="test", project_id="genie",
                                         request="Change the header color to blue")
            self.assertFalse(result.success)
            self.assertIn("Read-only", result.answer)

    def test_default_full_access_and_persisted_read_only(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "genie_assistant.development.access.access_settings_path",
            return_value=Path(directory) / "access.json",
        ):
            self.assertTrue(full_access_enabled())
            set_full_access(False)
            self.assertFalse(full_access_enabled())
            set_full_access(True)
            self.assertTrue(full_access_enabled())

    def test_project_transport_respects_access_mode_without_changing_plain_chat(self):
        def fake_run(command, **kwargs):
            modes.append(command[command.index("--sandbox") + 1])
            Path(command[command.index("--output-last-message") + 1]).write_text("Done", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")

        modes = []
        with patch("genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd"), patch(
            "genie_assistant.llm.codex_provider.subprocess.run", side_effect=fake_run,
        ), patch("genie_assistant.llm.codex_provider.codex_environment", return_value={}):
            for enabled in (True, False):
                with patch("genie_assistant.llm.codex_provider.full_access_enabled", return_value=enabled):
                    run_codex("Inspect", project_access=True)
                    run_codex("Edit", development=True)
                    run_codex("Chat")
        self.assertEqual(modes, ["danger-full-access", "danger-full-access", "read-only",
                                 "read-only", "read-only", "read-only"])
