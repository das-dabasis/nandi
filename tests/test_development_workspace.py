"""Project catalog, activity, routing, and Codex event tests."""

from __future__ import annotations

import io
import json
import logging
from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import threading
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

from genie_assistant.development.coordinator import (
    DevelopmentCoordinator, classify_development_request,
)
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.development.project_change import ProjectChangeEngine
from genie_assistant.evolution import EvolutionResult
from genie_assistant.llm.codex_events import public_codex_event
from genie_assistant.llm.codex_provider import CodexCLIError, run_codex
from genie_assistant.llm.codex_provider import CodexCLIProvider
from genie_assistant.llm.base_provider import LLMRequest
from genie_assistant.memory import SQLiteAssistantStore, SQLiteAssistantStoreConfig


class DevelopmentWorkspaceTests(unittest.TestCase):
    def test_project_catalog_and_activity_survive_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            project = root / "other"
            genie.mkdir()
            project.mkdir()
            database = root / "assistant.db"
            SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            store = DevelopmentStore(database, genie)
            added = store.add_project(project, "Other project")
            self.assertEqual(store.add_project(project).id, added.id)
            event = store.add_event("session-1", added.id, "command", "Inspect files", {"command": "rg --files"})
            reopened = DevelopmentStore(database, genie)
            self.assertEqual([item.id for item in reopened.list_projects()], ["genie", added.id])
            self.assertEqual(reopened.get_project(added.id).path, project)
            self.assertEqual(reopened.recent_events("session-1")[0], event)
            with self.assertRaises(ValueError):
                store.add_project(root / "missing")

    def test_development_work_survives_restart_and_is_project_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            other = root / "other"
            genie.mkdir()
            other.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            project = store.add_project(other)
            work = store.start_work("session-1", project.id, "Fix memory retrieval", "change")
            reopened = DevelopmentStore(root / "assistant.db", genie)
            self.assertEqual(reopened.latest_work(project.id), work)
            self.assertIsNone(reopened.latest_work("genie"))
            reopened.finish_work(work.id, success=False, summary="Network unavailable")
            latest = store.latest_work(project.id)
            self.assertEqual(latest.status, "failed")
            self.assertEqual(latest.result_summary, "Network unavailable")

    def test_stopped_inspection_is_recorded_as_cancelled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            genie.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            cancel_event = threading.Event()

            def stop_codex(prompt, **kwargs):
                cancel_event.set()
                raise CodexCLIError("cancelled", "Development run stopped.")

            with patch("genie_assistant.development.coordinator.run_codex", side_effect=stop_codex):
                outcome = DevelopmentCoordinator(store, SimpleNamespace()).handle(
                    session_id="session-1", project_id="genie", request="Inspect the code",
                    cancel_event=cancel_event,
                )
            self.assertFalse(outcome.success)
            self.assertEqual(outcome.answer, "Development run stopped.")
            self.assertEqual(store.latest_work("genie").status, "cancelled")

    def test_request_routing_keeps_questions_read_only(self):
        self.assertEqual(classify_development_request("Hello Genie"), "conversation")
        self.assertEqual(classify_development_request("what would be the name of this prompt."), "conversation")
        self.assertEqual(classify_development_request("What should be the name of that prompt?"), "conversation")
        self.assertEqual(classify_development_request("where are we?"), "status")
        self.assertEqual(classify_development_request("Next step"), "next_step")
        self.assertEqual(classify_development_request("What is the development progress?"), "status")
        self.assertEqual(classify_development_request("Continue development"), "inspection")
        self.assertEqual(classify_development_request("Can you go previous history?"), "history")
        self.assertEqual(classify_development_request("did you change your self?"), "conversation")
        self.assertEqual(classify_development_request("Have you changed your code?"), "conversation")
        self.assertEqual(classify_development_request("Did you change your code and fix the bug?"), "conversation")
        self.assertEqual(classify_development_request("Did you change your code? Please fix the bug"), "change")
        self.assertEqual(classify_development_request("Look at the architecture and tell me what is wrong"), "inspection")
        self.assertEqual(classify_development_request("How would you fix the memory system?"), "inspection")
        self.assertEqual(classify_development_request("The voice interaction is slow. Figure out why and improve it"), "change")
        self.assertEqual(classify_development_request("Fix this bug"), "change")
        self.assertEqual(classify_development_request("Move Bloodline to a sibling project"), "change")
        self.assertEqual(classify_development_request("Can you fixed it?"), "change")
        self.assertEqual(classify_development_request(
            "I want every chat to have a sound button so it reads the text"), "change")
        self.assertEqual(classify_development_request(
            "I need a small button near Stop for the recordings"), "change")
        self.assertEqual(classify_development_request(
            "I want to understand the sound button"), "conversation")
        self.assertEqual(classify_development_request(
            "It is read only, make it able to edit file"), "change")
        proposal = [
            SimpleNamespace(speaker="user", text="I am thinking about a voice button that records text."),
            SimpleNamespace(speaker="assistant", text="A voice button could transcribe into the composer."),
        ]
        self.assertEqual(classify_development_request("start working with that.", proposal), "change")
        self.assertEqual(classify_development_request("start working with that.", ()), "conversation")
        blocked = [
            SimpleNamespace(speaker="user", text="Move Bloodline to a sibling project"),
            SimpleNamespace(speaker="assistant", text="The move is blocked by missing write access."),
        ]
        self.assertEqual(classify_development_request("run", blocked), "next_step")
        self.assertEqual(classify_development_request("run", ()), "conversation")
        ready = [
            SimpleNamespace(speaker="user", text="Fix memory retrieval"),
            SimpleNamespace(speaker="assistant", text="I can implement the fix."),
        ]
        self.assertEqual(classify_development_request("run", ready), "change")
        self.assertEqual(
            classify_development_request("Continue the work from that feature", [
                SimpleNamespace(speaker="user", text="Implement project selection"),
            ]), "change",
        )

    def test_development_conversation_prompt_knows_current_view(self):
        request = LLMRequest(
            user_text="This is the Development window", preferred_language="en",
            session_context="Current interface: Nandi Development chat. Selected project: Genie.",
            memory_hits=(), conversation_mode="development",
        )
        with patch("genie_assistant.llm.codex_provider.run_codex", return_value="You are in Development chat.") as mocked:
            response = CodexCLIProvider(logger=logging.getLogger("genie-test")).generate(request)
        self.assertEqual(response.text, "You are in Development chat.")
        prompt = mocked.call_args.args[0]
        self.assertIn("already in Nandi's Development chat", prompt)
        self.assertIn("separate writable Development runner", prompt)
        self.assertNotIn("open it with the </> title-bar button", prompt)
        self.assertIn("does not mean the Development workspace is read-only", prompt)

    def test_work_followup_reaches_writable_self_change_runner(self):
        class RecordingEngine:
            def __init__(self):
                self.calls = []

            def run(self, request, **kwargs):
                self.calls.append((request, kwargs))
                return EvolutionResult(False, "Mocked writable development run")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            genie.mkdir()
            engine = RecordingEngine()
            store = DevelopmentStore(root / "assistant.db", genie)
            coordinator = DevelopmentCoordinator(store, engine)
            prior = [
                SimpleNamespace(speaker="user", text="I am thinking about a voice button that records text."),
                SimpleNamespace(speaker="assistant", text="A voice button could transcribe into the composer."),
            ]
            result = coordinator.handle(
                session_id="dev-session", project_id="genie",
                request="start working with that.", prior_turns=prior,
            )
            self.assertEqual(result.route, "change")
            self.assertEqual(len(engine.calls), 1)
            self.assertTrue(engine.calls[0][1]["explicit"])
            self.assertIn("Implement the feature discussed", engine.calls[0][0])
            self.assertEqual(engine.calls[0][1]["prior_turns"], tuple(prior))
            latest = store.latest_work("genie")
            self.assertEqual(latest.status, "failed")
            self.assertEqual(latest.request, "start working with that.")

    def test_status_uses_recorded_work_without_starting_another_run(self):
        class UnexpectedEvolutionEngine:
            def run(self, *args, **kwargs):
                raise AssertionError("Status started a code change")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            genie.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            store.start_work("old-session", "genie", "Implement memory indexing", "change")
            coordinator = DevelopmentCoordinator(store, UnexpectedEvolutionEngine())
            result = coordinator.handle(
                session_id="new-session", project_id="genie", request="where are we?",
            )
            self.assertEqual(result.route, "status")
            self.assertIn("started; no result was recorded", result.answer)
            self.assertIn("Implement memory indexing", result.answer)
            context = coordinator.conversation_context("genie", "new-session", "hello", ())
            self.assertIn("Latest recorded development work", context)
            self.assertIn("Implement memory indexing", context)

    def test_next_step_reports_recorded_blocker_without_rerunning(self):
        class UnexpectedEvolutionEngine:
            def run(self, *args, **kwargs):
                raise AssertionError("A blocked follow-up started a code change")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            genie.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            work = store.start_work("old-session", "genie", "Move Bloodline", "change")
            store.finish_work(work.id, success=False,
                              summary="Move blocked: sibling destination needs write access.")
            coordinator = DevelopmentCoordinator(store, UnexpectedEvolutionEngine())
            prior = [SimpleNamespace(speaker="assistant", text="Move blocked by write access.")]
            for request in ("Next step", "run"):
                result = coordinator.handle(session_id="new-session", project_id="genie",
                                            request=request, prior_turns=prior)
                self.assertEqual(result.route, "next_step")
                self.assertIn("sibling destination needs write access", result.answer)
                self.assertIn("Resolve its blocker before rerunning", result.answer)
            self.assertEqual(store.latest_work("genie").id, work.id)

    def test_failed_run_records_exception_for_later_status(self):
        class FailingEngine:
            def run(self, *args, **kwargs):
                raise RuntimeError("Codex unavailable")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            genie.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            coordinator = DevelopmentCoordinator(store, FailingEngine())
            with self.assertRaisesRegex(RuntimeError, "Codex unavailable"):
                coordinator.handle(
                    session_id="session-1", project_id="genie", request="Fix memory indexing",
                )
            latest = store.latest_work("genie")
            self.assertEqual(latest.status, "failed")
            self.assertIn("Codex unavailable", latest.result_summary)

    def test_self_change_status_question_does_not_start_development(self):
        class UnexpectedEvolutionEngine:
            def run(self, *args, **kwargs):
                raise AssertionError("A status question started a code change")

        coordinator = DevelopmentCoordinator(SimpleNamespace(), UnexpectedEvolutionEngine())
        self.assertIsNone(coordinator.handle(
            session_id="session-1", project_id="genie",
            request="did you change your self?",
            prior_turns=[SimpleNamespace(speaker="user", text="hi")],
        ))

    def test_recall_is_bounded_to_selected_project(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            genie.mkdir()
            database = root / "assistant.db"
            SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=database))
            store = DevelopmentStore(database, genie)
            with closing(sqlite3.connect(database)) as connection:
                with connection:
                    for project_id, session_id in (("genie", "same"), ("other", "different")):
                        connection.execute(
                            "INSERT INTO conversation_sessions VALUES (?, ?, NULL, ?, ?)",
                            (session_id, "2026-10-06T00:00:00+00:00", "Memory work",
                             json.dumps({"conversation_mode": "development", "project_id": project_id})),
                        )
                        connection.execute(
                            "INSERT INTO conversation_turns VALUES (?, ?, 'user', ?, 'en', 1, 'development', ?, '{}')",
                            (session_id + "-turn", session_id, f"{project_id} memory indexing decision",
                             "2026-10-06T00:00:00+00:00"),
                        )
            recalled = store.relevant_turns("genie", "Review memory indexing", exclude_session_id="new")
            self.assertEqual(recalled, ("user: genie memory indexing decision",))
            self.assertEqual(store.relevant_turns("genie", "Review memory indexing", exclude_session_id="same"), ())
            self.assertEqual([title for title, _ in store.recent_conversations("genie", exclude_session_id="new")],
                             ["Memory work"])

    def test_inspection_uses_selected_project_and_persists_activity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            project_path = root / "other"
            genie.mkdir()
            project_path.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            project = store.add_project(project_path)
            store.start_work("earlier", project.id, "Improve search", "change")
            coordinator = DevelopmentCoordinator(store, SimpleNamespace())
            observed = []

            def fake_codex(prompt, **kwargs):
                self.assertEqual(kwargs["cwd"], project_path)
                self.assertIn("read-only", prompt)
                self.assertIn("Latest recorded work: change running: Improve search", prompt)
                kwargs["on_event"]({"kind": "command", "summary": "rg --files", "details": {"command": "rg --files"}})
                return "I inspected the project files."

            with patch("genie_assistant.development.coordinator.run_codex", side_effect=fake_codex):
                result = coordinator.handle(
                    session_id="session-1", project_id=project.id,
                    request="Analyze this project", on_activity=observed.append,
                )
            self.assertTrue(result.success)
            self.assertEqual(result.route, "inspection")
            self.assertEqual([event.kind for event in store.recent_events("session-1")],
                             ["request", "plan", "command", "result"])
            self.assertEqual(observed, list(store.recent_events("session-1")))

    def test_codex_json_events_hide_reasoning_and_report_actions(self):
        retry = public_codex_event({"type": "error", "message": "Reconnecting... 1/5"})
        self.assertEqual(retry["kind"], "activity")
        completed = public_codex_event({"type": "turn.completed", "usage": {"input_tokens": 12, "output_tokens": 3}})
        self.assertIn("12 input / 3 output tokens", completed["summary"])
        message = public_codex_event({"type": "item.completed", "item": {
            "type": "agent_message", "text": "I found the entry point and am checking its tests.",
        }})
        self.assertEqual(message["kind"], "assistant_message")
        self.assertIn("entry point", message["summary"])
        error = public_codex_event({"type": "error", "message": "Startup failed"})
        self.assertEqual(error["summary"], "Startup failed")
        self.assertIsNone(public_codex_event({
            "type": "item.completed", "item": {"type": "reasoning", "text": "hidden reasoning"},
        }))
        command = public_codex_event({
            "type": "item.completed",
            "item": {"type": "command_execution", "command": "pytest -q",
                     "exit_code": 0, "aggregated_output": "3 passed"},
        })
        self.assertEqual(command["kind"], "command_result")
        self.assertEqual(command["details"]["output"], "3 passed")
        changed = public_codex_event({
            "type": "item.completed", "item": {"type": "file_change", "changes": [
                {"path": "app.py", "kind": "update"},
            ]},
        })
        self.assertEqual(changed["details"]["paths"], ["app.py"])

    def test_codex_stream_uses_json_and_selected_read_only_root(self):
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            events = []
            commands = []

            class FakeProcess:
                stdin = io.StringIO()
                stdout = io.StringIO("\n".join([
                    json.dumps({"type": "thread.started", "thread_id": "thread-1"}),
                    json.dumps({"type": "item.completed", "item": {"type": "reasoning", "text": "private"}}),
                    json.dumps({"type": "turn.completed", "usage": {"input_tokens": 12}}),
                ]) + "\n")

                def wait(self, timeout=None):
                    return 0

            def fake_popen(command, **kwargs):
                commands.append(command)
                Path(command[command.index("--output-last-message") + 1]).write_text("Inspection done", encoding="utf-8")
                return FakeProcess()

            with patch("genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd"), patch(
                "genie_assistant.llm.codex_provider.subprocess.Popen", side_effect=fake_popen,
            ):
                answer = run_codex("Inspect this", cwd=project, on_event=events.append)
            self.assertEqual(answer, "Inspection done")
            self.assertIn("--json", commands[0])
            self.assertIn("--skip-git-repo-check", commands[0])
            self.assertEqual(commands[0][commands[0].index("--sandbox") + 1], "read-only")
            self.assertEqual([event["kind"] for event in events], ["codex_session", "codex_complete"])

    def test_codex_stream_reports_early_process_exit(self):
        class ClosedInput:
            def write(self, _prompt):
                raise BrokenPipeError()

            def close(self):
                pass

        class FailedProcess:
            stdin = ClosedInput()
            stdout = io.StringIO('{"type":"error","error":{"message":"startup failed"}}\n')

            def wait(self, timeout=None):
                return 1

        events = []
        with tempfile.TemporaryDirectory() as directory, patch(
            "genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd",
        ), patch("genie_assistant.llm.codex_provider.subprocess.Popen", return_value=FailedProcess()):
            with self.assertRaises(CodexCLIError) as raised:
                run_codex("Inspect this", cwd=Path(directory), on_event=events.append)
        self.assertEqual(raised.exception.kind, "process")
        self.assertEqual(events[0]["summary"], "startup failed")

    def test_codex_stream_stops_running_process(self):
        import threading

        cancelled = threading.Event()
        stopped = []

        class WaitingProcess:
            stdin = io.StringIO()
            stdout = io.StringIO("")

            def wait(self, timeout=None):
                if timeout is not None:
                    cancelled.set()
                    raise subprocess.TimeoutExpired("codex", timeout)
                return 1

        with tempfile.TemporaryDirectory() as directory, patch(
            "genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd",
        ), patch("genie_assistant.llm.codex_provider.subprocess.Popen", return_value=WaitingProcess()), patch(
            "genie_assistant.llm.codex_provider.stop_process_tree", side_effect=lambda process: stopped.append(process),
        ):
            with self.assertRaises(CodexCLIError) as raised:
                run_codex("Build", cwd=Path(directory), cancel_event=cancelled)
        self.assertEqual(raised.exception.kind, "cancelled")
        self.assertEqual(len(stopped), 1)

    def test_other_project_edit_prepares_empty_folder_and_continues(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            project_path = root / "other"
            genie.mkdir()
            project_path.mkdir()
            store = DevelopmentStore(root / "assistant.db", genie)
            project = store.add_project(project_path)
            def fake_codex(prompt, **kwargs):
                self.assertEqual(kwargs["cwd"], project_path)
                self.assertTrue((project_path / ".git").is_dir())
                (project_path / "app.py").write_text("print('new project')\n", encoding="utf-8")
                return "Created app.py"
            events = []
            with patch("genie_assistant.development.project_change.run_codex", side_effect=fake_codex):
                result = ProjectChangeEngine(root / "checkpoints").run(project, "Create the application", on_event=events.append)
            self.assertTrue(result.success, result.message)
            self.assertEqual(result.changed_files, ("app.py",))
            self.assertTrue(result.checkpoint.is_file())
            self.assertEqual(events[0]["kind"], "project_prepared")

    def test_other_project_nested_folder_stops_before_ai(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            child = root / "child"
            child.mkdir()
            store = DevelopmentStore(root / "assistant.db", root)
            project = store.add_project(child)
            with patch("genie_assistant.development.project_change.run_codex") as codex:
                result = ProjectChangeEngine(root / "checkpoints").run(project, "Build it")
            self.assertFalse(result.success)
            self.assertIn("inside another", result.message)
            codex.assert_not_called()

    def test_cancelled_run_does_not_prepare_or_start_development(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            store = DevelopmentStore(root / "assistant.db", root)
            child = root / "new_project"
            child.mkdir()
            project = store.add_project(child)
            cancelled = threading.Event()
            cancelled.set()
            with patch("genie_assistant.development.project_change.run_codex") as codex:
                result = ProjectChangeEngine(root / "checkpoints").run(project, "Create it", cancel_event=cancelled)
            self.assertFalse(result.success)
            self.assertFalse((child / ".git").exists())
            codex.assert_not_called()

    def test_create_and_develop_requests_and_approved_followups_start_changes(self):
        for request in ("Create a price tracker", "Develop this now", "Can you devloped it now?"):
            self.assertEqual(classify_development_request(request), "change")
        context = [SimpleNamespace(speaker="user", text="Build a price tracker"),
                   SimpleNamespace(speaker="assistant", text="I can implement the price tracker.")]
        self.assertEqual(classify_development_request("do that", context), "change")
        self.assertEqual(classify_development_request("do that"), "conversation")

    def test_other_project_edit_checkpoints_existing_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            project_path = root / "other"
            genie.mkdir()
            project_path.mkdir()
            source = project_path / "app.py"
            source.write_text("original\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=project_path, check=True)
            subprocess.run(["git", "add", "app.py"], cwd=project_path, check=True)
            source.write_text("user change\n", encoding="utf-8")
            store = DevelopmentStore(root / "assistant.db", genie)
            project = store.add_project(project_path)

            def fake_codex(prompt, **kwargs):
                self.assertEqual(kwargs["cwd"], project_path)
                self.assertTrue(kwargs["development"])
                source.write_text("user change\ncodex change\n", encoding="utf-8")
                kwargs["on_event"]({"kind": "command", "summary": "pytest -q", "details": {}})
                return "Updated app.py and ran tests."

            events = []
            with patch("genie_assistant.development.project_change.run_codex", side_effect=fake_codex):
                result = ProjectChangeEngine(root / "checkpoints").run(
                    project, "Fix the header", on_event=events.append,
                )
            self.assertTrue(result.success, result.message)
            self.assertEqual(result.changed_files, ("app.py",))
            self.assertTrue(result.checkpoint.is_file())
            with zipfile.ZipFile(result.checkpoint) as archive:
                self.assertEqual(archive.read("app.py").decode("utf-8").splitlines(), ["user change"])
            self.assertIn("Independent project tests are not configured", result.message)
            self.assertEqual([event["kind"] for event in events], ["checkpoint", "command", "files_changed"])


if __name__ == "__main__":
    unittest.main()
