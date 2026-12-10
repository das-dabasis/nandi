"""Bloodline storage and privacy behavior."""

from pathlib import Path
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

_BLOODLINE_ROOT = Path(__file__).resolve().parents[2].parent / "bloodline"
if _BLOODLINE_ROOT.is_dir():
    with patch.object(sys, "path", [str(_BLOODLINE_ROOT.parent), *sys.path]):
        from bloodline import BloodlineStore


@unittest.skipUnless(_BLOODLINE_ROOT.is_dir(), "Separate Bloodline project is unavailable")
class BloodlineStoreTests(unittest.TestCase):
    def test_entries_are_private_until_explicitly_published(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bloodline.db"
            store = BloodlineStore(path)
            entry = store.add("Rahman", "Amina Rahman", "Sylhet", "Family account")
            self.assertFalse(entry.is_public)
            self.assertEqual(store.list_entries(public_only=True), ())

            reopened = BloodlineStore(path)
            self.assertEqual(reopened.get(entry.id).ancestral_home, "Sylhet")
            self.assertFalse(reopened.get(entry.id).is_public)
            reopened.set_public(entry.id, True)
            self.assertEqual([item.id for item in reopened.list_entries(public_only=True)], [entry.id])
            reopened.set_public(entry.id, False)
            self.assertEqual(reopened.list_entries(public_only=True), ())

    def test_edit_preserves_visibility_and_delete_removes_entry(self):
        with tempfile.TemporaryDirectory() as directory:
            store = BloodlineStore(Path(directory) / "bloodline.db")
            entry = store.add("Khan")
            store.set_public(entry.id, True)
            updated = store.update(entry.id, "Khan family", "Nadia", "Dhaka")
            self.assertTrue(updated.is_public)
            self.assertEqual(updated.family_name, "Khan family")
            self.assertEqual(updated.ancestor, "Nadia")
            store.delete(entry.id)
            self.assertIsNone(store.get(entry.id))
            self.assertEqual(store.list_entries(), ())

    def test_family_name_is_required_and_unknown_updates_fail(self):
        with tempfile.TemporaryDirectory() as directory:
            store = BloodlineStore(Path(directory) / "bloodline.db")
            with self.assertRaises(ValueError):
                store.add("  ")
            with self.assertRaises(ValueError):
                store.update("missing", "  ")
            with self.assertRaises(KeyError):
                store.update("missing", "Valid")
            with self.assertRaises(KeyError):
                store.set_public("missing", True)


@unittest.skipUnless(_BLOODLINE_ROOT.is_dir(), "Separate Bloodline project is unavailable")
class BloodlineWindowTests(unittest.TestCase):
    def test_publish_requires_confirmation_and_public_filter_excludes_private_entries(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            from bloodline.window import BloodlineWindow
        except ImportError:
            self.skipTest("PySide6 is unavailable")
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            store = BloodlineStore(Path(directory) / "bloodline.db")
            window = BloodlineWindow(store)
            window.family_name.setText("Rahman")
            window.ancestor.setText("Amina")
            window.ancestral_home.setText("Sylhet")
            window.save_entry()
            entry = store.list_entries()[0]
            self.assertFalse(entry.is_public)
            window.table.selectRow(0)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
                window.toggle_public()
            self.assertFalse(store.get(entry.id).is_public)
            with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
                window.toggle_public()
            self.assertTrue(store.get(entry.id).is_public)
            window.filter.setCurrentIndex(1)
            self.assertEqual(window.table.rowCount(), 1)
            window.table.selectRow(0)
            window.toggle_public()
            self.assertEqual(window.table.rowCount(), 0)
            window.close()
        app.processEvents()
