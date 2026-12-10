"""Conversation access to the durable Development task queue."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from genie_assistant.development.task_conversation import DevelopmentTaskConversation
from genie_assistant.development.tasks import DevelopmentTasks


class DevelopmentTaskConversationTests(unittest.TestCase):
    def test_reads_current_queue_details_progress_and_result(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / "assistant.db")
            conversation = DevelopmentTaskConversation(store)
            self.assertIsNone(conversation.respond("Implement the Development task workflow improvement"))
            self.assertIn("empty", conversation.respond("show development task queue"))
            task_id = store.create(goal="Fix report", project_id="genie", criteria="Tests pass")
            self.assertIn("idea", conversation.respond("show development task queue"))
            store.transition(task_id, "approve")
            session = store.start(task_id, "Run report fix")
            store.note(session, "files_changed", "report.py")
            self.assertIn("report.py", conversation.respond(f"development task {task_id}"))
            store.finish(task_id, session, result="Tests: passed\nChanges: report fixed", success=True)
            detail = conversation.respond(f"development task {task_id}")
            self.assertIn("needs_review", detail)
            self.assertIn("report fixed", detail)
            self.assertIn("Tests: passed", detail)

    def test_actions_use_store_validation_and_preserve_approval(self):
        with TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / "assistant.db")
            conversation = DevelopmentTaskConversation(store)
            created = conversation.respond("create development task: Repair export")
            self.assertIn("approval is required", created)
            task_id = store.list()[0]["id"]
            self.assertEqual(store.get(task_id)["status"], "idea")
            self.assertIn("recorded", conversation.respond(f"approve development task {task_id[:8]}"))
            self.assertEqual(store.get(task_id)["status"], "approved")
            self.assertIn("could not be completed", conversation.respond(f"verify development task {task_id}"))
            self.assertEqual(store.get(task_id)["status"], "approved")
            conversation.respond(f"rename development task {task_id} to Export repair")
            self.assertEqual(store.get(task_id)["title"], "Export repair")
            conversation.respond(f"defer development task {task_id}")
            self.assertEqual(store.get(task_id)["status"], "deferred")

    def test_unavailable_access_is_explicit(self):
        self.assertIn("unavailable", DevelopmentTaskConversation(None).respond("development task queue"))


if __name__ == "__main__":
    unittest.main()
