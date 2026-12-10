from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from genie_assistant.integrations.atlas_market.ad_report_view import report_sections, copy_report


class AdReportViewTests(unittest.TestCase):
    def test_saved_markdown_is_readable_without_a_model_request(self):
        result = report_sections("## Current situation\n\nSpend is **shared**, not per ad.\n\n## Suggested tests\n\n- **Measure enquiries:** Record useful contacts.\n- Try one image.\n\n## Manual next steps\n\nOpen Meta.")
        self.assertEqual([s["title"] for s in result], ["What is happening", "Ideas to test next", "What you can do now"])
        self.assertEqual(result[1]["text"], "• Measure enquiries: Record useful contacts.\n\n• Try one image.")
        self.assertNotIn("**", str(result))

    def test_plain_model_output_and_inline_headings_are_not_lost(self):
        self.assertEqual(report_sections("Plain existing analysis."), [{"title": "At a glance", "text": "Plain existing analysis."}])
        result = report_sections("Current situation: Data is missing.\nManual next steps: Check Meta.")
        self.assertEqual(result[1], {"title": "What you can do now", "text": "Check Meta."})
        self.assertEqual(report_sections(""), [])
        self.assertIn("<script>", report_sections("<script>not executed</script>")[0]["text"])

    def test_copy_includes_model_period_and_warning_without_markdown_noise(self):
        review = {"body": "## Current situation\n**Nine clicks** are not sales.", "model": "chosen-model",
                  "at": "2026-10-18T09:00:00+00:00", "outdated": True, "error": "Failed refresh", "note": "No ad changes made."}
        text = copy_report(review, ad_name="Example ad", account="dip", period="12–18 October")
        for expected in ("Example ad", "Account: dip", "12–18 October", "chosen-model", "OUTDATED EVIDENCE", "previously saved", "No ad changes"):
            self.assertIn(expected, text)
        self.assertNotIn("##", text)
        self.assertNotIn("**", text)

    def test_copy_bridge_copies_only_selected_report_and_handles_missing_report(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QGuiApplication
        from genie_assistant.qt.bridge import GenieBridge
        app = QApplication.instance() or QApplication([])
        original = QGuiApplication.clipboard().text()
        try:
            review = {"body": "## Summary\nReadable report", "model": "model", "at": "Today", "outdated": False, "error": "", "note": "Review manually."}
            control = Mock()
            control.dashboard.return_value = {"accounts": [{"id": "account", "name": "Example account", "period": "This week", "ads": [{"id": "ad", "name": "Example ad", "suggestions": review}]}]}
            bridge = SimpleNamespace(_atlas_market=SimpleNamespace(ad_activity=control))
            self.assertEqual(GenieBridge.copyAdSuggestions(bridge, "account", "ad", 7), "Report copied.")
            copied = QGuiApplication.clipboard().text()
            self.assertIn("Readable report", copied)
            self.assertEqual(GenieBridge.copyAdSuggestions(bridge, "other", "ad", 7), "Generate a report first.")
            self.assertEqual(QGuiApplication.clipboard().text(), copied)
        finally:
            QGuiApplication.clipboard().setText(original)


if __name__ == "__main__": unittest.main()
