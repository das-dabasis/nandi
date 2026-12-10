"""First-run and restart checks for Genie's local password gate."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QDialog, QLineEdit

from genie_assistant.password import PasswordStore
from genie_assistant.qt.password_dialog import PasswordDialog


class PasswordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = PasswordStore(Path(self.temp.name) / "password.txt")

    def test_first_run_wrong_attempt_restart_and_missing_file(self) -> None:
        setup = PasswordDialog(self.store)
        self.assertEqual(setup.windowTitle(), "Set Password")
        self.assertIsNotNone(setup.orb.rootObject())
        self.assertFalse(setup.orb.rootObject().property("canStart"))
        self.assertEqual(setup.password_input.echoMode(), QLineEdit.EchoMode.Password)
        setup.password_input.setText("first secret")
        setup.submit()
        self.assertEqual(setup.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(self.store.path.read_text(encoding="utf-8"), "first secret")

        login = PasswordDialog(PasswordStore(self.store.path))
        self.assertEqual(login.windowTitle(), "Unlock Nandi")
        login.password_input.setText("wrong")
        login.submit()
        self.assertEqual(login.result(), QDialog.DialogCode.Rejected)
        self.assertEqual(login.message.text(), "Incorrect password")
        login.password_input.setText("first secret")
        login.submit()
        self.assertEqual(login.result(), QDialog.DialogCode.Accepted)

        self.store.path.unlink()
        self.assertEqual(PasswordDialog(self.store).windowTitle(), "Set Password")

    def test_change_password_and_empty_password(self) -> None:
        with self.assertRaises(ValueError):
            self.store.save("")
        self.store.save("old")
        self.store.save("new")
        restarted = PasswordStore(self.store.path)
        self.assertFalse(restarted.matches("old"))
        self.assertTrue(restarted.matches("new"))

    def test_qt_settings_updates_same_file(self) -> None:
        from types import SimpleNamespace
        from genie_assistant.qt.bridge import GenieBridge

        bridge = SimpleNamespace(_password_store=self.store)
        self.assertEqual(GenieBridge.changePassword(bridge, ""), "Enter a password without line breaks.")
        self.assertEqual(GenieBridge.changePassword(bridge, "changed"), "")
        self.assertTrue(PasswordStore(self.store.path).matches("changed"))

    def test_unreadable_password_does_not_unlock(self) -> None:
        self.store.save("secret")
        dialog = PasswordDialog(self.store)
        dialog.password_input.setText("secret")
        with patch.object(PasswordStore, "matches", side_effect=OSError("read failed")):
            dialog.submit()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        self.assertEqual(dialog.message.text(), "read failed")

    def test_cancelled_gate_stops_before_services_start(self) -> None:
        from genie_assistant import app
        with patch.object(app, "ensure_runtime_directories", return_value=type("Paths", (), {"data_dir": Path(self.temp.name)})()), \
             patch("genie_assistant.qt.password_dialog.unlock_nandi", return_value=False), \
             patch.object(app, "configure_logging") as configure_logging:
            self.assertEqual(app.main(), 0)
        configure_logging.assert_not_called()


if __name__ == "__main__":
    unittest.main()
