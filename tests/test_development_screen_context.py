import time
import unittest

from genie_assistant.development.screen_context import DevelopmentScreenContext


class DevelopmentScreenContextTests(unittest.TestCase):
    def test_selected_task_and_controls_come_from_latest_feed(self):
        screen = DevelopmentScreenContext()
        screen.update({
            "visible": True, "status": "READY", "loading": False, "error": "",
            "selected_task": {"title": "Inspect report", "status": "idea"},
            "tasks": [{"title": "Inspect report", "status": "idea"}],
            "controls": [{"label": "Details", "visible": True, "enabled": True},
                         {"label": "Stop", "visible": False, "enabled": False}],
        })
        answer = screen.answer("Name the selected task and visible buttons")
        self.assertIn("Selected task: Inspect report (idea)", answer)
        self.assertIn("Details: visible=true, enabled=true", answer)
        self.assertNotIn("Stop:", answer)
        screen.update({"visible": True, "selected_task": None, "tasks": [], "controls": []})
        self.assertIn("Selected task: none", screen.answer("Which buttons are visible?"))
        self.assertNotIn("Details:", screen.answer("Which buttons are visible?"))

    def test_unavailable_stale_and_failed_feeds(self):
        screen = DevelopmentScreenContext(max_age_seconds=0.01)
        self.assertIn("unavailable", screen.answer("Which buttons are visible?"))
        screen.update({"visible": True, "loading": True})
        self.assertIn("loading", screen.answer("Which buttons are visible?"))
        screen.update({"visible": True, "error": "Task list failed"})
        self.assertIn("Task list failed", screen.answer("Which buttons are visible?"))
        screen.update({"visible": True, "controls": [{"label": "Approve", "visible": True,
                                                        "enabled": True}]})
        time.sleep(0.02)
        answer = screen.answer("Which buttons are visible?")
        self.assertIn("stale", answer)
        self.assertNotIn("Approve", answer)
        screen.update({"visible": False})
        self.assertIn("not currently visible", screen.answer("Which buttons are visible?"))


if __name__ == "__main__":
    unittest.main()
