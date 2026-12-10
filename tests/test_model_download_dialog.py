"""Tk download dialog delegates model work without blocking the UI."""

from __future__ import annotations

import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from genie_assistant.gui.model_download_dialog import ModelDownloadDialog
from genie_assistant.local_models import LocalModelManager


class ModelDownloadDialogTests(unittest.TestCase):
    def test_download_progress_and_ready_message(self) -> None:
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display unavailable")
        self.addCleanup(root.destroy)
        root.withdraw()
        with tempfile.TemporaryDirectory() as directory:
            manager = LocalModelManager(Path(directory) / "settings.json", root=Path(directory) / "models")
            manager.provider.inspect = Mock(return_value={"models": [{"name": "gemma3:1b"}], "status": "Ready", "error": ""})
            manager.provider.pull = Mock(side_effect=lambda model, progress, cancel: progress("downloading 40%"))
            with patch("genie_assistant.gui.model_download_dialog.threading.Thread.start", lambda thread: thread.run()):
                dialog = ModelDownloadDialog(root, manager)
                dialog._poll()
                dialog._download()
                dialog._poll()
            self.assertIn("gemma3:1b is ready", dialog.status.get())
            self.assertEqual(float(dialog.progress["value"]), 40)
            self.assertIn("gemma3:1b", dialog.installed.get())
            manager.provider.pull.assert_called_once()
            dialog._close()
