"""Real local Git preparation without remote publishing or AI calls."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from genie_assistant.development.project_setup import prepare_project


class ProjectSetupTests(unittest.TestCase):
    def test_empty_folder_becomes_repository_without_commit_or_remote(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            result = prepare_project(root)
            self.assertTrue(result.initialized)
            self.assertTrue((root / ".git").is_dir())
            self.assertFalse(prepare_project(root).initialized)
            self.assertEqual(subprocess.run(["git", "remote"], cwd=root, capture_output=True, text=True).stdout, "")
            self.assertNotEqual(subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True).returncode, 0)

    def test_existing_files_are_preserved_and_not_staged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "notes.txt").write_text("user notes", encoding="utf-8")
            self.assertTrue(prepare_project(root).initialized)
            self.assertEqual((root / "notes.txt").read_text(), "user notes")
            result = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=root, capture_output=True, text=True)
            self.assertEqual(result.stdout, "")

    def test_nested_folder_is_not_given_separate_git_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            prepare_project(root)
            child = root / "child"
            child.mkdir()
            with self.assertRaisesRegex(ValueError, "inside another"):
                prepare_project(child)
            self.assertFalse((child / ".git").exists())

    def test_missing_folder_is_not_created_silently(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "missing"
            with self.assertRaises(ValueError):
                prepare_project(root)
            self.assertFalse(root.exists())

    def test_damaged_existing_git_metadata_is_not_reinitialized(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".git").write_text("invalid metadata")
            with self.assertRaises(ValueError):
                prepare_project(root)
            self.assertEqual((root / ".git").read_text(), "invalid metadata")

    def test_inspection_permission_failure_does_not_initialize(self):
        with tempfile.TemporaryDirectory() as directory:
            failure = subprocess.CompletedProcess(["git"], 128, "", "permission denied")
            with patch("genie_assistant.development.project_setup.subprocess.run", return_value=failure) as run:
                with self.assertRaises(ValueError):
                    prepare_project(Path(directory))
            self.assertEqual(run.call_count, 1)
