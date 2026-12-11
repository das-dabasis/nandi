"""Qt bridge and orb smoke tests without microphone or model calls."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QUrl, QMetaObject, qInstallMessageHandler
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlApplicationEngine, QQmlProperty
from PySide6.QtQuick import QQuickWindow
from PySide6.QtTest import QTest,QSignalSpy
from PySide6.QtWidgets import QApplication
import shiboken6

from genie_assistant.qt.bridge import GenieBridge
from genie_assistant.qt.window import CompanionWindows
from genie_assistant.development.store import DevelopmentStore
from genie_assistant.development.tasks import DevelopmentTasks
from genie_assistant.development.screen_context import DevelopmentScreenContext
from genie_assistant.memory import AssistantTaskDraft, SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services.search_service import AssistantSearchService
from genie_assistant.local_models import LocalModelManager
from genie_assistant.services.conversation_service import AssistantNoticeTurn


def _visual_item_named(window, name):
    pending = [window.contentItem()]
    while pending:
        item = pending.pop()
        if item.objectName() == name:
            return item
        pending.extend(item.childItems())
    return None


class _VoiceService:
    is_active = False

    def finish_turn(self):
        self.finish_requested = True
        return self.is_active

    def start_conversation(self, *, callbacks, **kwargs):
        self.is_active = True
        self.callbacks = callbacks
        self.options = kwargs
        self.session_id = kwargs.get("session_id") or "voice-session"
        callbacks.on_session_started(self.session_id)
        callbacks.on_status_changed("Listening")
        return self.session_id

    def end_conversation(self):
        self.is_active = False
        self.callbacks.on_status_changed("Idle")
        self.callbacks.on_session_ended(self.session_id)


class _RecordingService:
    is_active = False

    def start_recording(self, *, callbacks, **kwargs):
        self.is_active = True
        self.callbacks = callbacks
        callbacks.on_status_changed("Recording")
        return "recording-session"

    def stop_recording(self):
        self.is_active = False
        self.callbacks.on_status_changed("Idle")
        self.callbacks.on_session_ended("recording-session")

    def cancel_recording(self):
        self.stop_recording()


class _DictationService:
    def __init__(self):
        self.is_active = False
        self.callback = None

    def start(self, *, on_finished, **kwargs):
        self.is_active = True
        self.callback = on_finished
        self.options = kwargs

    def stop(self):
        self.is_active = False
        self.callback("  Fix the microphone button  ", None)

    def cancel(self):
        self.is_active = False
        self.callback(None, None)


class _SearchService:
    def __init__(self):
        self.sessions = ()
        self.tasks = ()
        self.turns_by_session = {}

    def recent_sessions(self, **kwargs):
        return self.sessions

    def recent_tasks(self, **kwargs):
        archived = kwargs.get("archived", False)
        if archived is None:
            return self.tasks
        return tuple(task for task in self.tasks if bool(getattr(task, "archived_at", None)) == archived)

    def get_session_turns(self, session_id):
        return self.turns_by_session.get(session_id, ())

    def search_knowledge(self, *args, **kwargs):
        return ()

    def search_turns(self, *args, **kwargs):
        return ()


class _PromptService:
    database_path = Path("voice_memory.db")

    def __init__(self):
        self.prompts = ()
        self.archived = set()

    def recent_prompts(self, **kwargs):
        archived = kwargs.get("archived", False)
        return tuple(prompt for prompt in self.prompts if (prompt.id in self.archived) == archived)

    def archive_prompt(self, prompt_id):
        if prompt_id in self.archived or not any(prompt.id == prompt_id for prompt in self.prompts):
            return False
        self.archived.add(prompt_id)
        return True

    def restore_prompt(self, prompt_id):
        if prompt_id not in self.archived:
            return False
        self.archived.remove(prompt_id)
        return True

    def edit_prompt(self, prompt_id, text):
        if not text.strip():
            raise ValueError("Prompt text cannot be empty.")
        if prompt_id in self.archived or not any(prompt.id == prompt_id for prompt in self.prompts):
            return False
        self.prompts = tuple(
            SimpleNamespace(**{**vars(prompt), "text": text.strip(), "title": text.strip()})
            if prompt.id == prompt_id else prompt for prompt in self.prompts
        )
        return True

    def add_prompt(self, text, *, title=None, language="en"):
        prompt = SimpleNamespace(
            id=f"genie-{len(self.prompts) + 1}", title=title or text.strip(),
            text=text.strip(), language=language, session_id="genie-local", source_type="genie",
        )
        self.prompts = (prompt, *self.prompts)
        return prompt


class _AudioSource:
    def __init__(self):
        self.spoken = []

    def set_level_callback(self, callback):
        self.callback = callback

    def set_enabled(self, enabled):
        self.enabled = enabled

    def set_activity_callback(self, callback):
        self.callback = callback

    def speak(self, text, *, language):
        self.spoken.append((text, language))


class _TaskService:
    is_processing = False

    def __init__(self):
        self.submissions = []
        self.edits = []

    def submit_task(self, **kwargs):
        self.submissions.append(kwargs)
        return SimpleNamespace(task=SimpleNamespace(title=kwargs["title"]))

    def edit_task(self, task_id, **kwargs):
        self.edits.append((task_id, kwargs))
        return SimpleNamespace(title=kwargs["title"])

    def get_task(self, task_id):
        return SimpleNamespace(metadata={"source_session_id": "chat-session"})


class _TextService:
    def __init__(self):
        self.calls = []

    def send_message(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            session_id="typed-session",
            user_turn=SimpleNamespace(speaker="user", text=kwargs["text"], source_type="text", metadata={}),
            assistant_turn=SimpleNamespace(speaker="assistant", text="Development result", source_type="evolution", metadata={}),
            response_source="development_history" if "previous history" in kwargs["text"] else "local_llm",
        )

    def end_session(self, session_id):
        self.ended_session = session_id


class QtInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.application = QApplication.instance() or QApplication([])

    def setUp(self):
        self.voice = _VoiceService()
        self.recording = _RecordingService()
        self.dictation = _DictationService()
        self.audio = _AudioSource()
        self.speaker = _AudioSource()
        self.text = _TextService()
        self.tasks = _TaskService()
        self.prompts = _PromptService()
        self.search = _SearchService()
        self.bridge = GenieBridge(
            live_service=self.voice, recording_service=self.recording,
            text_service=self.text, task_service=self.tasks,
            search_service=self.search, prompt_service=self.prompts,
            microphone_stream=self.audio, speaker=self.speaker,
            audio_devices=(), logger=logging.getLogger("genie-qt-test"),
            root=Path(__file__).resolve().parents[2],
            dictation_service=self.dictation,
        )

    def tearDown(self):
        self.bridge.shutdown()
        self.application.processEvents()

    def test_nandi_workspace_does_not_create_legacy_integrations(self):
        from genie_assistant.development.workspace import configure_workspace
        if os.getenv("NANDI_WORKSPACE_PREVIEW"):
            from PySide6.QtGui import QFont, QFontDatabase
            for font_file in Path("C:/Windows/Fonts").glob("segoe*.ttf"):
                QFontDatabase.addApplicationFont(str(font_file))
            self.application.setFont(QFont("Segoe UI", 10))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            partner = root / "KamaSutra"
            partner.mkdir()
            store = configure_workspace(root / "state.db", root, partner)
            self.bridge.shutdown()
            with patch("genie_assistant.qt.trading_bridge.TradingBridge", side_effect=AssertionError("Trading must stay unloaded")):
                self.bridge = GenieBridge(
                    live_service=self.voice, recording_service=self.recording,
                    text_service=self.text, task_service=self.tasks,
                    search_service=self.search, prompt_service=self.prompts,
                    microphone_stream=self.audio, speaker=self.speaker,
                    audio_devices=(), logger=logging.getLogger("nandi-workspace-test"),
                    root=root, development_store=store, enable_trading=False,
                )
            self.assertEqual([p["name"] for p in self.bridge.projectIntegrations], ["KamaSutra"])
            self.assertEqual({p["name"] for p in self.bridge.developmentProjects}, {"Nandi", "KamaSutra"})
            self.assertFalse(self.bridge.tradingAvailable)
            warnings = []
            previous = qInstallMessageHandler(lambda _kind, _context, message: warnings.append(message))
            try:
                engine = QQmlApplicationEngine()
                engine.rootContext().setContextProperty("bridge", self.bridge)
                engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
                self.assertTrue(engine.rootObjects(), warnings)
                window = engine.rootObjects()[0]
                window.setProperty("pane", "projects")
                window.show()
                QTest.qWait(100)
                self.assertEqual(_visual_item_named(window, "integratedProjectsList").property("count"), 1)
                self.assertFalse(_visual_item_named(window, "facebookInboxButton").isVisible())
                self.assertFalse(_visual_item_named(window, "kuberasTradingButton").isVisible())
                if os.getenv("NANDI_WORKSPACE_PREVIEW"):
                    window.grabWindow().save(os.environ["NANDI_WORKSPACE_PREVIEW"])
                window.close()
            finally:
                qInstallMessageHandler(previous)
            self.assertFalse([message for message in warnings if any(word in message for word in
                ("ReferenceError", "TypeError", "is not a type", "Unable to assign", "Binding loop"))], warnings)

    def test_memory_backup_controls_and_requests(self):
        from unittest.mock import Mock
        backup = SimpleNamespace(status="Backup complete", request_backup=Mock(), queue_restore=Mock())
        self.bridge._backup_service = backup
        self.assertEqual(self.bridge.backupStatus, "Backup complete")
        self.bridge.backupMemory()
        backup.request_backup.assert_called_once()
        selected = Path(__file__).resolve().parent / "backup.zip"
        self.bridge.restoreMemory(QUrl.fromLocalFile(str(selected)).toString())
        backup.queue_restore.assert_called_once_with(selected)
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.setProperty("pane", "settings")
        window.show()
        QTest.qWait(50)
        for name in ("backupNowButton", "openBackupFolderButton", "restoreBackupButton", "restartNandiButton"):
            button = window.findChild(QObject, name)
            self.assertIsNotNone(button)
            self.assertTrue(button.property("visible"))
            self.assertGreater(button.property("width"), 0)
        window.close()

    def test_git_backup_panel_and_manual_action(self):
        from unittest.mock import Mock
        root = Path(__file__).resolve().parents[2]
        snapshot = {"root": str(root), "branch": "dev", "remotes": ["origin"],
                    "destinations": {"origin": "local-test-remote"}, "authorized": True,
                    "status": "Nightly authorized", "policies": [], "history": []}
        service = SimpleNamespace(submit=lambda action: action(), snapshot=Mock(return_value=snapshot),
                                  sync_current=Mock(), authorize=Mock(), disable=Mock())
        self.bridge._git_backup_service = service
        self.bridge._git_backup_root = root
        self.bridge._git_backup_snapshot = snapshot
        self.bridge._development_projects = [{"id": "genie", "name": "Genie", "path": str(root)}]
        self.bridge.commitAndPushNow()
        self.application.processEvents()
        service.sync_current.assert_called_once_with(root)
        self.assertFalse(self.bridge.gitBackupBusy)
        self.bridge.authorizeGitBackup("origin")
        self.application.processEvents()
        service.authorize.assert_called_once_with(root, "origin", expected_branch="dev", expected_url="local-test-remote")
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.setProperty("pane", "git_backup")
        window.show()
        QTest.qWait(50)
        for name in ("gitBackupProjectPicker", "gitBackupRemotePicker", "enableGitBackupButton", "commitAndPushNowButton"):
            control = window.findChild(QObject, name)
            self.assertIsNotNone(control)
            self.assertTrue(control.property("visible"))
            self.assertTrue(control.property("enabled"))
        window.close()

    def test_development_screen_tracks_selected_task_and_run_control(self):
        screen = DevelopmentScreenContext()
        self.bridge._development_screen = screen
        with tempfile.TemporaryDirectory() as directory:
            tasks = DevelopmentTasks(Path(directory) / "assistant.db")
            tasks.create(goal="First task", project_id="genie")
            tasks.create(goal="Second task", project_id="genie")
            self.bridge._development_tasks = tasks
            self.bridge.refreshDevelopmentTasks()
            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty("bridge", self.bridge)
            qml = Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml"
            engine.load(QUrl.fromLocalFile(str(qml)))
            self.assertEqual(len(engine.rootObjects()), 1)
            window = engine.rootObjects()[0]
            window.show()
            try:
                window.setProperty("developmentView", True)
                view = window.findChild(QObject, "developmentView")
                details = window.findChild(QObject, "developmentTaskDetailsDialog")
                queue = window.findChild(QObject, "developmentQueueDialog")
                request = window.findChild(QObject, "developmentRequestInput")
                self.assertIsNotNone(view)
                self.assertIsNotNone(details)
                self.assertIsNotNone(queue)
                self.assertIsNotNone(request)
                view.setProperty("selectedTask", self.bridge.developmentTasks[0])
                QMetaObject.invokeMethod(details, "open")
                QTest.qWait(300)
                answer = screen.answer("Which task is selected and is the Run button enabled?")
                self.assertIn("Selected task: First task (idea)", answer)
                self.assertIn("Run button (Send): visible=true, enabled=false", answer)
                QMetaObject.invokeMethod(details, "close")
                QTest.qWait(300)
                answer = screen.answer("Name the selected task and visible buttons")
                self.assertIn("Selected task: First task (idea)", answer)
                self.assertIn("Run button (Send): visible=true, enabled=false", answer)
                QMetaObject.invokeMethod(details, "open")
                view.setProperty("selectedTask", self.bridge.developmentTasks[1])
                request.setProperty("text", "Inspect this")
                QTest.qWait(300)
                answer = screen.answer("What is on screen?")
                self.assertIn("Selected task: Second task (idea)", answer)
                self.assertIn("Run button (Send): visible=true, enabled=true", answer)
                QMetaObject.invokeMethod(details, "close")
                QMetaObject.invokeMethod(queue, "open")
                QTest.qWait(300)
                answer = screen.answer("What is on screen?")
                self.assertIn("Visible task list: ", answer)
                self.assertIn("First task (idea)", answer)
                self.assertIn("Second task (idea)", answer)
                self.assertIn("Details: visible=true, enabled=true", answer)
                window.setProperty("developmentView", False)
                QTest.qWait(300)
                self.assertIn("not currently visible", screen.answer("What is on screen?"))
            finally:
                window.close()

    def test_development_queue_changes_notify_open_chat(self):
        with tempfile.TemporaryDirectory() as directory:
            store = DevelopmentTasks(Path(directory) / 'assistant.db')
            self.bridge._development_tasks = store
            self.bridge._text_session_id = 'open-chat'
            self.bridge.refreshDevelopmentTasks()
            task_id = store.create(goal='Inspect report', project_id='genie')
            self.bridge.refreshDevelopmentTasks()
            self.assertIn('Inspect report: idea', self.bridge._messages[-1]['text'])
            store.transition(task_id, 'approve')
            self.bridge.refreshDevelopmentTasks()
            self.assertIn('Inspect report: approved', self.bridge._messages[-1]['text'])

    def test_microphone_off_blocks_voice_and_dictation_but_allows_typed_chat(self):
        transcripts = []
        self.bridge.developmentTranscriptReady.connect(transcripts.append)
        self.assertFalse(self.bridge.toggleMicrophone())
        self.assertFalse(self.audio.enabled)
        self.assertFalse(self.bridge.toggleVoice())
        self.assertFalse(self.bridge.toggleRecording())
        self.assertFalse(self.bridge.toggleDevelopmentRecording())
        self.assertTrue(self.bridge.sendMessage("Typed while mic off"))
        self.assertEqual(self.text.calls[-1]["text"], "Typed while mic off")
        self.assertEqual(transcripts, [])
        for _ in range(50):
            if not self.bridge._text_busy:
                break
            QTest.qWait(20)
        self.assertFalse(self.bridge._text_busy)
        self.assertTrue(self.bridge.toggleMicrophone())
        self.assertTrue(self.audio.enabled)
        self.assertTrue(self.bridge.toggleVoice())

    def test_send_voice_turn_keeps_conversation_active(self):
        self.assertFalse(self.bridge.sendVoiceTurn())
        self.assertTrue(self.bridge.toggleVoice())
        self.assertTrue(self.bridge.voiceListening)
        self.assertTrue(self.bridge.sendVoiceTurn())
        self.assertTrue(self.voice.finish_requested)
        self.assertTrue(self.voice.is_active)
        self.assertFalse(self.bridge.sendVoiceTurn())

    def test_microphone_off_cancels_active_voice_modes(self):
        self.assertTrue(self.bridge.toggleRecording())
        self.assertFalse(self.bridge.toggleMicrophone())
        self.assertFalse(self.recording.is_active)
        self.assertTrue(self.bridge.toggleMicrophone())
        self.assertTrue(self.bridge.toggleDevelopmentRecording())
        transcripts = []
        self.bridge.developmentTranscriptReady.connect(transcripts.append)
        self.assertFalse(self.bridge.toggleMicrophone())
        self.application.processEvents()
        self.assertFalse(self.dictation.is_active)
        self.assertEqual(transcripts, [])

    def test_dictation_timeout_shows_specific_status(self):
        self.bridge._handle_event("dictation_done", (None, "TIMEOUT: Speech recognition timed out."))
        self.assertEqual(self.bridge.statusText, "Speech recognition timed out")
        self.assertIn("TIMEOUT:", self.bridge.errorText)

    def test_community_ai_panel_displays_worker_status(self):
        from unittest.mock import Mock
        service = Mock()
        service.snapshot.return_value = {"status": "Monitoring Facebook", "running": True,
            "enabled": True, "sent": 2, "failed": 0,
            "activity": [{"time": "12:00", "summary": "Replies sent: 2"}]}
        self.bridge._community_ai = service
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]
        window.setProperty("pane", "community_ai")
        self.bridge.communityAiChanged.emit()
        self.application.processEvents()
        status = _visual_item_named(window, "communityAiStatus")
        self.assertIsNotNone(status)
        self.assertEqual(status.property("text"), "Monitoring Facebook")
        self.bridge.setCommunityAiAutoStart(False)
        service.set_enabled.assert_called_once_with(False)
        window.close()

    def test_browser_link_label_is_saved_and_updated(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "browser_links.json"
            self.bridge._browser_links_path = path
            self.bridge._browser_links = []
            url = "https://example.org/"
            self.assertTrue(self.bridge.saveBrowserLink(url, "Reference library"))
            self.assertTrue(self.bridge.saveBrowserLink(url, ""))
            self.assertEqual(self.bridge.browserLinks, [{"url": url, "label": "Reference library"}])
            self.assertTrue(self.bridge.saveBrowserLink(url, "Library"))
            self.assertIn('"label": "Library"', path.read_text(encoding="utf-8"))
            found = {"url": "https://example.net/", "label": "Index", "summary": "Listed on Reference."}
            self.bridge._handle_event("browser_links_collected", [found, found])
            self.assertEqual(self.bridge.browserLinks[0], found)
            self.assertEqual(len(self.bridge.browserLinks), 2)
            self.bridge._handle_event("browser_summary_saved", (found["url"], "Other title", "A public index."))
            self.assertEqual(self.bridge.browserLinks[0]["label"], "Index")
            self.assertEqual(self.bridge.browserLinks[0]["summary"], "A public index.")
            replies = []
            self.bridge.browserReply.connect(replies.append)
            with patch.object(self.bridge._browser_workspace, "reply") as browser:
                self.bridge.sendBrowserRequest("Saved research: https://example.net/")
                self.assertIn("A public index.", replies[-1])
                browser.assert_not_called()

    def test_project_integrations_view_shows_running_and_catalog_projects(self):
        from unittest.mock import Mock
        if os.getenv("GENIE_PROJECTS_PREVIEW"):
            from PySide6.QtGui import QFont, QFontDatabase
            for font_file in Path("C:/Windows/Fonts").glob("segoe*.ttf"):
                QFontDatabase.addApplicationFont(str(font_file))
            self.application.setFont(QFont("Segoe UI", 10))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            project = root / "community"
            project.mkdir()
            other = root / "another-project"
            other.mkdir()
            store = DevelopmentStore(root / "genie.db", root)
            self.bridge._development_store = store
            self.bridge._integrations.store = store
            service = Mock(project=project)
            service.snapshot.return_value = {"status": "Monitoring Facebook", "running": True,
                "enabled": True, "sent": 2, "failed": 0, "total_sent": 12, "total_failed": 1,
                "last_check": "Today, 14:00", "last_reply": "Today, 13:59",
                "activity": [{"time": "14:00", "summary": "Replies sent: 2; failures: 0"}]}
            self.bridge._integrations.register("community_ai", "Open Source Community AI", "Facebook Page monitoring and automatic replies", service)
            self.assertEqual(self.bridge.addIntegrationProject(other.as_uri()), "")
            integrations = self.bridge.projectIntegrations
            self.assertEqual(len(integrations), 3)
            self.assertTrue({"kuberas_lotus", "community_ai"}.issubset(
                {item["id"] for item in integrations}))
            self.assertEqual([item["name"] for item in integrations
                              if item["id"] not in {"kuberas_lotus", "community_ai"}],
                             ["another-project"])
            self.assertTrue(all(not item["can_remove"] for item in integrations
                                if item["id"] in {"kuberas_lotus", "community_ai"}))
            warnings = []
            previous = qInstallMessageHandler(lambda _kind, _context, message: warnings.append(message))
            try:
                engine = QQmlApplicationEngine()
                engine.rootContext().setContextProperty("bridge", self.bridge)
                engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
                self.assertTrue(engine.rootObjects(), warnings)
                window = engine.rootObjects()[0]
                window.setProperty("pane", "projects")
                window.show()
                QTest.qWait(100)
                self.assertEqual(_visual_item_named(window, "integrationProjectStatus").property("text"), "Monitoring Facebook")
                self.assertEqual(_visual_item_named(window, "integratedProjectsList").property("count"), 3)
                with patch("genie_assistant.qt.bridge.threading.Thread.start", lambda thread: thread.run()):
                    self.bridge.stopProjectIntegration("community_ai")
                service.stop.assert_called_once()
                if os.getenv("GENIE_PROJECTS_PREVIEW"):
                    window.grabWindow().save(os.environ["GENIE_PROJECTS_PREVIEW"])
                window.setProperty("compact", True)
                QTest.qWait(80)
                window.setProperty("pane", "projects")
                QTest.qWait(50)
                panel = _visual_item_named(window, "projectIntegrationsPanel")
                self.assertGreater(panel.width(), 300)
                self.assertGreater(_visual_item_named(window, "integratedProjectsList").height(), 80)
                bloodline = root / "bloodline"
                bloodline.mkdir()
                self.assertEqual(self.bridge.addIntegrationProject(str(bloodline)), "")
                self.application.processEvents()
                saved = store.add_project(bloodline)
                self.assertEqual(panel.property("selectedId"), saved.id)
                self.assertEqual(_visual_item_named(window, "integratedProjectsList").property("count"), 4)
                self.assertIn(saved.id, [item["id"] for item in self.bridge.developmentProjects])

                # Exercise the QML form itself, not just the Python slot.
                typed_project = root / "typed project"
                typed_project.mkdir()
                folder_input = _visual_item_named(window, "integrationProjectFolder")
                folder_input.setProperty("text", typed_project.as_uri())
                self.assertTrue(QMetaObject.invokeMethod(panel, "addProject"))
                self.application.processEvents()
                typed_id = store.add_project(typed_project).id
                self.assertEqual(panel.property("selectedId"), typed_id)
                self.assertEqual(folder_input.property("text"), "")
                self.assertEqual(_visual_item_named(window, "integratedProjectsList").property("count"), 5)
                self.assertEqual(panel.property("formError"), "")
                folder_input.setProperty("text", str(root / "missing"))
                self.assertTrue(QMetaObject.invokeMethod(panel, "addProject"))
                self.assertTrue(panel.property("formError"))
                self.assertEqual(folder_input.property("text"), str(root / "missing"))

                # Development shares the catalog and must refresh the visible list.
                development_project = root / "from-development"
                development_project.mkdir()
                self.assertTrue(self.bridge.addDevelopmentProject(str(development_project)))
                self.application.processEvents()
                self.assertEqual(_visual_item_named(window, "integratedProjectsList").property("count"), 6)

                # A separate process can register a folder while the panel is closed.
                window.setProperty("pane", "")
                external_project = root / "from-another-process"
                external_project.mkdir()
                DevelopmentStore(root / "genie.db", root).add_project(external_project)
                window.setProperty("pane", "projects")
                self.application.processEvents()
                self.assertEqual(_visual_item_named(window, "integratedProjectsList").property("count"), 7)
                self.assertIn(str(external_project), [item["path"] for item in self.bridge.developmentProjects])
                projects_list = _visual_item_named(window, "integratedProjectsList")
                scrollbar = _visual_item_named(window, "integratedProjectsScrollBar")
                self.assertTrue(scrollbar.isVisible())
                self.assertGreater(projects_list.property("contentHeight"), projects_list.height())
                self.assertTrue(QMetaObject.invokeMethod(projects_list, "positionViewAtEnd"))
                QTest.qWait(80)
                self.assertGreater(projects_list.property("contentY"), 0)
                remove_button = _visual_item_named(window, "removeIntegrationProject_" + typed_id)
                self.assertIsNotNone(remove_button)
                self.assertTrue(remove_button.isVisible())
                self.assertTrue(QMetaObject.invokeMethod(remove_button, "clicked"))
                self.application.processEvents()
                self.assertEqual(projects_list.property("count"), 6)
                self.assertIsNone(store.get_project(typed_id))
                self.assertTrue(typed_project.is_dir())
                self.assertNotEqual(panel.property("selectedId"), typed_id)
                self.assertEqual(panel.property("formError"), "")
                self.assertNotIn(typed_id, [item.id for item in
                    DevelopmentStore(root / "genie.db", root).list_projects()])
                if os.getenv("GENIE_PROJECTS_PREVIEW"):
                    QMetaObject.invokeMethod(projects_list, "positionViewAtEnd")
                    QTest.qWait(80)
                    window.grabWindow().save(os.environ["GENIE_PROJECTS_PREVIEW"])
                window.close()
            finally:
                qInstallMessageHandler(previous)
            errors = [message for message in warnings if any(word in message for word in ("ReferenceError", "TypeError", "is not a type", "Unable to assign", "Binding loop"))]
            self.assertFalse(errors, errors)

    def test_local_model_download_updates_progress_and_ready_state(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = LocalModelManager(Path(directory) / "settings.json", root=Path(directory) / "models")
            self.bridge._local_models = manager
            manager.provider.pull = lambda model, progress, cancel: progress("downloading 40%")
            manager.provider.inspect = lambda: {"installed": True, "status": "Ready", "models": [{"name": "gemma3:1b"}],
                                                "storage_verified": True, "error": ""}
            with patch("genie_assistant.qt.bridge.threading.Thread.start", lambda thread: thread.run()):
                self.assertEqual(self.bridge.downloadLocalModel("gemma3:1b"), "")
            self.application.processEvents()
            state = self.bridge.localModelState
            self.assertFalse(state["downloading"])
            self.assertEqual(state["percent"], -1)
            self.assertIn("gemma3:1b is ready", state["progress"])
            self.assertEqual(state["models"][0]["name"], "gemma3:1b")
            self.bridge._handle_event("local_progress", "downloading 40%")
            self.assertEqual(self.bridge.localModelState["percent"], 40)

    def test_download_model_controls_load_in_main_window(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_file = Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml"
        engine.load(QUrl.fromLocalFile(str(qml_file)))
        self.assertEqual(len(engine.rootObjects()), 1)
        root = engine.rootObjects()[0]
        self.assertTrue(QQmlProperty.write(root, "pane", "local_models"))
        self.assertIsNotNone(root.findChild(QObject, "localModelPicker"))
        self.assertIsNotNone(root.findChild(QObject, "downloadLocalModelButton"))
        root.close()

    def test_title_bar_mode_toggle_shows_and_switches_online_offline(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = LocalModelManager(Path(directory) / "settings.json", root=Path(directory) / "models")
            self.bridge._local_models = manager
            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty("bridge", self.bridge)
            qml_file = Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml"
            engine.load(QUrl.fromLocalFile(str(qml_file)))
            self.assertEqual(len(engine.rootObjects()), 1)
            window = engine.rootObjects()[0]
            window.show()
            QTest.qWait(50)
            try:
                toggle = window.findChild(QObject, "genieModeToggle")
                wordmark = window.findChild(QObject, "genieWordmark")
                self.assertIsNotNone(toggle)
                self.assertIsNotNone(wordmark)
                self.assertEqual(toggle.property("text"), "ONLINE")

                def assert_near_logo():
                    wordmark_right = wordmark.mapToScene(QPointF(wordmark.width(), 0)).x()
                    toggle_left = toggle.mapToScene(QPointF(0, 0)).x()
                    self.assertGreater(toggle_left, wordmark_right)
                    self.assertLess(toggle_left - wordmark_right, 40)

                assert_near_logo()

                def click_toggle():
                    center = toggle.mapToScene(QPointF(toggle.width() / 2, toggle.height() / 2))
                    QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=center.toPoint())
                    QTest.qWait(30)

                click_toggle()
                self.assertEqual(manager.mode, "local")
                self.assertEqual(toggle.property("text"), "OFFLINE")
                click_toggle()
                self.assertEqual(manager.mode, "online")
                self.assertEqual(toggle.property("text"), "ONLINE")

                self.assertTrue(QQmlProperty.write(window, "compact", True))
                QTest.qWait(50)
                assert_near_logo()
                window.setWidth(380)
                QTest.qWait(30)
                assert_near_logo()
                click_toggle()
                self.assertEqual(manager.mode, "local")
                self.assertEqual(toggle.property("text"), "OFFLINE")
            finally:
                window.close()

    def test_microphone_toggle_sits_beside_chat_input_in_both_layouts(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_file = Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml"
        engine.load(QUrl.fromLocalFile(str(qml_file)))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.show()
        QTest.qWait(50)
        try:
            microphone = window.findChild(QObject, "microphoneToggle")
            chat_input = window.findChild(QObject, "mainChatInput")
            self.assertIsNotNone(microphone)
            self.assertIsNotNone(chat_input)

            for compact in (False, True):
                if compact:
                    self.assertTrue(QQmlProperty.write(window, "compact", True))
                    QTest.qWait(50)
                    window.setWidth(380)
                    QTest.qWait(30)
                mic_left = microphone.mapToScene(QPointF(0, 0)).x()
                mic_top = microphone.mapToScene(QPointF(0, 0)).y()
                input_right = chat_input.mapToScene(QPointF(chat_input.width(), 0)).x()
                self.assertGreaterEqual(mic_left, input_right)
                self.assertGreater(mic_top, window.height() / 2)
                self.assertLessEqual(mic_left + microphone.width(), window.width())

                center = microphone.mapToScene(QPointF(microphone.width() / 2, microphone.height() / 2))
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=center.toPoint())
                self.assertEqual(self.bridge.microphoneEnabled, compact)
                self.assertEqual(microphone.property("active"), compact)
        finally:
            window.close()

    def test_download_without_installed_model_reports_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            manager = LocalModelManager(Path(directory) / "settings.json", root=Path(directory) / "models")
            self.bridge._local_models = manager
            manager.provider.pull = lambda model, progress, cancel: None
            manager.provider.inspect = lambda: {"installed": True, "status": "Ready", "models": [],
                                                "storage_verified": True, "error": ""}
            with patch("genie_assistant.qt.bridge.threading.Thread.start", lambda thread: thread.run()):
                self.bridge.downloadLocalModel("gemma3:1b")
            self.application.processEvents()
            self.assertFalse(self.bridge.localModelState["downloading"])
            self.assertIn("Download failed", self.bridge.localModelState["progress"])

    def test_voice_states_and_real_input_level(self):
        self.assertTrue(self.bridge.toggleVoice())
        self.application.processEvents()
        self.assertEqual(self.bridge.state, "LISTENING")
        self.audio.callback(0.48)
        self.application.processEvents()
        self.assertAlmostEqual(self.bridge.level, 0.48)
        self.voice.callbacks.on_status_changed("Processing")
        self.application.processEvents()
        self.assertEqual(self.bridge.state, "THINKING")
        self.voice.callbacks.on_status_changed("Speaking")
        self.speaker.callback(0.7)
        self.application.processEvents()
        self.assertEqual(self.bridge.state, "SPEAKING")
        self.assertAlmostEqual(self.bridge.level, 0.7)
        self.bridge.toggleVoice()
        self.application.processEvents()
        self.assertEqual(self.bridge.state, "IDLE")

    def test_read_message_aloud_uses_existing_speaker(self):
        self.assertFalse(self.bridge.readMessageAloud("  "))
        self.assertTrue(self.bridge.readMessageAloud("Read this message"))
        for _ in range(20):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy:
                break
        self.assertEqual(self.speaker.spoken, [("Read this message", "en")])
        self.assertFalse(self.bridge.readAloudBusy)
        self.assertTrue(self.bridge.toggleVoice())
        self.assertFalse(self.bridge.readMessageAloud("Do not overlap recording"))

    def test_read_latest_reply_uses_current_chat_and_existing_speech_guards(self):
        self.assertFalse(self.bridge.readLatestReplyAloud(False))
        self.bridge._messages = [
            {"speaker": "assistant", "text": "Earlier reply"},
            {"speaker": "assistant", "text": "  বাংলা উত্তর  "},
            {"speaker": "user", "text": "Pending question"},
        ]
        self.bridge._development_messages = [
            {"speaker": "assistant", "text": "Development reply"},
        ]
        self.assertTrue(self.bridge.readLatestReplyAloud(False))
        self.assertFalse(self.bridge.readLatestReplyAloud(True))
        for _ in range(20):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy:
                break
        self.assertTrue(self.bridge.readLatestReplyAloud(True))
        for _ in range(20):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy:
                break
        self.assertEqual(self.speaker.spoken, [("বাংলা উত্তর", "bn"), ("Development reply", "en")])
        self.assertTrue(self.bridge.toggleVoice())
        self.assertFalse(self.bridge.readLatestReplyAloud(False))

    def test_circle_briefly_shows_each_new_final_signal(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml = Path(__file__).resolve().parents[1] / "qt" / "qml" / "Circle.qml"
        engine.load(QUrl.fromLocalFile(str(qml)))
        self.assertEqual(len(engine.rootObjects()), 1)
        circle = engine.rootObjects()[0]
        circle.show()
        pulse = _visual_item_named(circle, "genieCircleSignalPulse")
        value = _visual_item_named(circle, "genieCircleSignalValue")
        threshold = _visual_item_named(circle, "genieCircleSignalThreshold")
        self.assertIsNotNone(pulse)
        self.assertFalse(pulse.isVisible())
        stamp = int(time.time() * 1000)
        self.bridge.trading._state = {
            "runtime": {"running": True, "live_signal": 700, "live_signal_at_ms": stamp,
                        "latest_decision": {"score": 700, "threshold": 1100}},
            "preferences": {"signal_threshold": 900},
        }
        self.bridge.trading.changed.emit()
        QTest.qWait(40)
        self.assertTrue(pulse.isVisible())
        self.assertEqual(value.property("text"), "+700")
        self.assertEqual(threshold.property("text"), "THRESHOLD 1100")
        QTest.qWait(1250)
        self.assertFalse(pulse.isVisible())
        self.bridge.trading.changed.emit()
        QTest.qWait(40)
        self.assertFalse(pulse.isVisible())
        self.bridge.trading._state["runtime"]["live_signal_at_ms"] = stamp + 1
        self.bridge.trading.changed.emit()
        QTest.qWait(40)
        self.assertTrue(pulse.isVisible())
        circle.close()

    def test_replay_shortcut_works_in_full_and_circle_windows(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
        self.assertEqual(len(engine.rootObjects()), 2)
        full, circle = engine.rootObjects()
        self.bridge._messages = [{"speaker": "assistant", "text": "Chat reply"}]
        self.bridge._development_messages = [{"speaker": "assistant", "text": "Development reply"}]
        self.bridge.messagesChanged.emit()
        self.bridge.developmentChanged.emit()
        full.show()
        full.requestActivate()
        QTest.qWait(50)
        QTest.keyClick(full, Qt.Key.Key_D,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        for _ in range(20):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy and self.speaker.spoken:
                break
        self.assertEqual(self.speaker.spoken, [("Chat reply", "en")])
        self.assertTrue(QQmlProperty.write(full, "developmentView", True))
        QTest.keyClick(full, Qt.Key.Key_D,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        for _ in range(20):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy and len(self.speaker.spoken) == 2:
                break
        self.assertEqual(self.speaker.spoken[-1], ("Development reply", "en"))
        full.hide()
        circle.show()
        circle.requestActivate()
        QTest.qWait(50)
        QTest.keyClick(circle, Qt.Key.Key_D,
                       Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        for _ in range(20):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy and len(self.speaker.spoken) == 3:
                break
        self.assertEqual(self.speaker.spoken[-1], ("Chat reply", "en"))
        circle.close()
        full.close()

    def test_development_voice_request_waits_for_review(self):
        transcripts = []
        self.bridge.developmentTranscriptReady.connect(transcripts.append)
        self.assertTrue(self.bridge.toggleDevelopmentRecording())
        self.assertTrue(self.bridge.developmentRecording)
        self.assertFalse(self.bridge.toggleVoice())
        self.assertTrue(self.bridge.toggleDevelopmentRecording())
        self.assertTrue(self.bridge.developmentTranscribing)
        self.assertFalse(self.bridge.toggleDevelopmentRecording())
        for _ in range(40):
            QTest.qWait(25)
            if transcripts:
                break
        self.assertFalse(self.bridge.developmentRecording)
        self.assertFalse(self.bridge.developmentTranscribing)
        self.assertEqual(transcripts, ["Fix the microphone button"])
        self.assertEqual(self.text.calls, [])
        self.assertTrue(self.bridge.sendDevelopmentRequest(transcripts[0]))
        for _ in range(40):
            QTest.qWait(25)
            if self.text.calls:
                break
        self.assertEqual(self.text.calls[-1]["text"], "Fix the microphone button")
        self.assertTrue(self.text.calls[-1]["development_mode"])
        self.assertEqual(self.text.calls[-1]["user_source_type"], "development")

    def test_development_voice_error_does_not_submit(self):
        self.assertTrue(self.bridge.toggleDevelopmentRecording())
        self.dictation.is_active = False
        self.dictation.callback(None, "No audio was captured")
        self.application.processEvents()
        self.assertEqual(self.text.calls, [])
        self.assertFalse(self.bridge.developmentTranscribing)
        self.assertIn("No audio", self.bridge.errorText)

    def test_shutdown_discards_pending_voice_request(self):
        self.assertTrue(self.bridge.toggleDevelopmentRecording())
        self.bridge.shutdown()
        self.dictation.callback("Do not send", None)
        self.application.processEvents()
        self.assertEqual(self.text.calls, [])

    def test_transcription_retry_notice_is_rendered_without_a_stored_turn(self):
        self.assertTrue(self.bridge.toggleVoice())
        self.voice.callbacks.on_assistant_turn(
            AssistantNoticeTurn(text="Please say it again.", language="en"), "unknown",
        )
        self.application.processEvents()
        self.assertEqual(self.bridge.messages[-1]["speaker"], "assistant")
        self.assertEqual(self.bridge.messages[-1]["text"], "Please say it again.")
        self.assertTrue(self.bridge.voiceActive)

    def test_codex_provider_is_visible_on_assistant_reply(self):
        turn = SimpleNamespace(
            speaker="assistant", text="Ready.", source_type="local_llm",
            metadata={"response_source": "local_llm", "model_used": "codex-cli"},
        )
        self.assertEqual(self.bridge._turn_data(turn)["provider"], "Codex CLI")

    def test_copy_chat_includes_every_turn_in_order(self):
        clipboard = self.application.clipboard()
        previous = clipboard.text()
        try:
            clipboard.setText("unchanged")
            self.assertFalse(self.bridge.copyChat())
            self.assertEqual(clipboard.text(), "unchanged")
            self.bridge._messages = [
                {"speaker": "user", "text": "First line\nSecond line"},
                {"speaker": "assistant", "text": "Response one"},
                {"speaker": "user", "text": "Follow up"},
                {"speaker": "assistant", "text": "Response two"},
            ]
            self.assertTrue(self.bridge.copyChat())
            self.assertEqual(
                clipboard.text(),
                "You: First line\nSecond line\n\nNandi: Response one\n\n"
                "You: Follow up\n\nNandi: Response two",
            )
        finally:
            clipboard.setText(previous)

    def test_live_console_receives_worker_logs(self):
        worker = threading.Thread(target=lambda: self.bridge._logger.warning("Background task started"))
        worker.start()
        worker.join()
        for _ in range(20):
            self.application.processEvents()
            if self.bridge.consoleLines:
                break
            QTest.qWait(10)
        self.assertEqual(self.bridge.consoleLines[-1]["message"], "Background task started")
        self.assertEqual(self.bridge.consoleLines[-1]["level"], "WARNING")
        self.bridge.clearConsole()
        self.assertEqual(self.bridge.consoleLines, [])

    def test_typed_chat_uses_existing_service_and_session(self):
        self.assertTrue(self.bridge.sendMessage("  Hello Genie  "))
        self.assertEqual(self.bridge.state, "THINKING")
        for _ in range(20):
            QTest.qWait(25)
            if self.bridge.state == "IDLE":
                break
        self.assertEqual(self.bridge.state, "IDLE")
        self.assertEqual(self.text.calls[0]["text"], "Hello Genie")
        self.assertEqual(self.text.calls[0]["language_preference"], "English")
        self.assertTrue(self.bridge.sendMessage("Follow up"))
        for _ in range(20):
            QTest.qWait(25)
            if self.bridge.state == "IDLE":
                break
        self.assertEqual(self.text.calls[1]["session_id"], "typed-session")
        self.bridge.newChat()
        self.assertEqual(self.text.ended_session, "typed-session")

    def test_development_chat_uses_explicit_mode_and_separate_messages(self):
        self.assertTrue(self.bridge.sendDevelopmentRequest("Align the header"))
        self.assertTrue(self.bridge.developmentBusy)
        for _ in range(20):
            QTest.qWait(25)
            if not self.bridge.developmentBusy:
                break
        self.assertFalse(self.bridge.developmentBusy)
        self.assertTrue(self.text.calls[0]["development_mode"])
        self.assertEqual(self.text.calls[0]["session_metadata"]["conversation_mode"], "development")
        self.assertEqual(self.bridge.developmentMessages[-1]["text"], "Development result")
        self.assertEqual(self.bridge.messages, [])
        clipboard = self.application.clipboard()
        previous = clipboard.text()
        try:
            self.assertTrue(self.bridge.copyDevelopmentChat())
            self.assertIn("You: Align the header", clipboard.text())
        finally:
            clipboard.setText(previous)
        self.bridge.newDevelopmentChat()
        self.assertEqual(self.bridge.developmentMessages, [])
        self.assertEqual(self.text.ended_session, "typed-session")

    def test_development_screenshot_is_saved_for_the_draft(self):
        with tempfile.TemporaryDirectory() as directory:
            self.bridge._root = Path(directory)
            image = QImage(8, 8, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.red)
            screen = SimpleNamespace(grabWindow=lambda _window: image)
            with patch("genie_assistant.qt.bridge.QGuiApplication") as application:
                application.focusWindow.return_value = None
                application.primaryScreen.return_value = screen
                path = self.bridge.captureDevelopmentScreenshot()
            self.assertTrue(path.endswith(".png"))
            self.assertTrue(Path(path).is_file())
            self.assertEqual(QImage(path).pixelColor(0, 0), image.pixelColor(0, 0))

    def test_stop_development_run_preserves_chat_and_allows_next_request(self):
        started = threading.Event()
        original_send = self.text.send_message

        def blocked_send(**kwargs):
            started.set()
            self.assertTrue(kwargs["cancel_event"].wait(2))
            return SimpleNamespace(
                session_id="stopped-session",
                user_turn=SimpleNamespace(speaker="user", text=kwargs["text"], source_type="development", metadata={}),
                assistant_turn=SimpleNamespace(speaker="assistant", text="Development run stopped.",
                                           source_type="development_cancelled", metadata={}),
                response_source="development_cancelled",
            )

        self.text.send_message = blocked_send
        self.assertTrue(self.bridge.sendDevelopmentRequest("Build this"))
        self.assertTrue(started.wait(2))
        self.bridge.stopDevelopmentRun()
        for _ in range(40):
            QTest.qWait(25)
            if not self.bridge.developmentBusy:
                break
        self.assertFalse(self.bridge.developmentBusy)
        self.assertEqual([message["text"] for message in self.bridge.developmentMessages],
                         ["Build this", "Development run stopped."])
        self.assertEqual(self.bridge.minimizedDevelopmentStatus["label"], "STOPPED")
        self.assertEqual(self.bridge._development_session_id, "stopped-session")
        self.text.send_message = original_send
        self.assertTrue(self.bridge.sendDevelopmentRequest("More context"))
        for _ in range(40):
            QTest.qWait(25)
            if not self.bridge.developmentBusy:
                break
        self.assertEqual(self.text.calls[-1]["session_id"], "stopped-session")

    def test_development_selection_is_visible_persisted_and_activity_starts_immediately(self):
        if os.getenv("NANDI_FLOW_PREVIEW"):
            from PySide6.QtGui import QFont, QFontDatabase
            for font_file in Path("C:/Windows/Fonts").glob("segoe*.ttf"):
                QFontDatabase.addApplicationFont(str(font_file))
            self.application.setFont(QFont("Segoe UI", 10))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            partner = root / "KamaSutra"
            partner.mkdir()
            store = DevelopmentStore(root / "state.db", root)
            project = store.add_project(partner)
            self.bridge._development_store = store
            self.bridge.refreshDevelopmentProjects()
            self.bridge.selectDevelopmentProject(project.id)
            self.assertEqual(self.bridge._restore_development_project(), project.id)
            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty("bridge", self.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
            self.assertTrue(engine.rootObjects())
            window = engine.rootObjects()[0]
            window.setProperty("developmentView", True)
            window.show()
            QTest.qWait(80)
            choice = _visual_item_named(window, "developmentProjectChoice")
            self.assertTrue(choice.isVisible())
            self.assertGreater(choice.width(), 100)
            self.assertIn("KamaSutra", choice.property("text"))
            release = threading.Event()
            original = self.text.send_message

            def blocked(**kwargs):
                release.wait(3)
                return original(**kwargs)

            self.text.send_message = blocked
            try:
                self.assertTrue(self.bridge.sendDevelopmentRequest("Is there any ADENT.MD file?"))
                self.application.processEvents()
                self.assertTrue(self.bridge.developmentBusy)
                self.assertGreater(len(self.bridge.developmentEvents), 0)
                count = _visual_item_named(window, "developmentActivityEventCount")
                self.assertNotEqual(count.property("text"), "0 EVENTS")
                self.assertIn("KamaSutra", self.bridge.developmentEvents[-1]["summary"])
                if os.getenv("NANDI_FLOW_PREVIEW"):
                    window.grabWindow().save(os.environ["NANDI_FLOW_PREVIEW"])
            finally:
                release.set()
                for _ in range(40):
                    QTest.qWait(25)
                    if not self.bridge.developmentBusy:
                        break
                window.close()

    def test_development_access_menu_persists_choice_and_locks_during_run(self):
        if os.getenv("NANDI_ACCESS_PREVIEW"):
            from PySide6.QtGui import QFont, QFontDatabase
            for font_file in Path("C:/Windows/Fonts").glob("segoe*.ttf"):
                QFontDatabase.addApplicationFont(str(font_file))
            self.application.setFont(QFont("Segoe UI", 10))
        with tempfile.TemporaryDirectory() as directory, patch(
            "genie_assistant.development.access.access_settings_path",
            return_value=Path(directory) / "access.json",
        ):
            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty("bridge", self.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
            self.assertTrue(engine.rootObjects())
            window = engine.rootObjects()[0]
            window.setProperty("developmentView", True)
            window.show()
            QTest.qWait(50)
            button = _visual_item_named(window, "developmentAccessModeButton")
            self.assertTrue(button.isVisible())
            self.assertIn("Full access", button.property("text"))
            option = window.findChild(QObject, "developmentReadOnlyOption")
            self.assertTrue(QMetaObject.invokeMethod(option, "triggered"))
            self.assertFalse(self.bridge.developmentFullAccess)
            self.application.processEvents()
            self.assertIn("Read-only", button.property("text"))
            self.bridge._development_busy = True
            self.bridge.developmentChanged.emit()
            self.assertFalse(self.bridge.setDevelopmentFullAccess(True))
            self.assertFalse(button.isEnabled())
            self.bridge._development_busy = False
            self.assertTrue(self.bridge.setDevelopmentFullAccess(True))
            self.application.processEvents()
            if os.getenv("NANDI_ACCESS_PREVIEW"):
                window.grabWindow().save(os.environ["NANDI_ACCESS_PREVIEW"])
            window.setProperty("compact", True)
            QTest.qWait(80)
            self.assertTrue(button.isVisible())
            self.assertGreaterEqual(button.x(), 0)
            self.assertLessEqual(button.x() + button.width(), button.parentItem().width())
            window.close()

    def test_development_progress_and_queued_followup_use_chat_in_order(self):
        release = threading.Event()
        started = threading.Event()
        original = self.text.send_message

        def send(**kwargs):
            if kwargs["text"] == "Fix the selected project":
                kwargs["on_development_event"](SimpleNamespace(
                    kind="assistant_message", summary="I found the problem; checking the fix.",
                    details={}, created_at=datetime.now(timezone.utc)))
                started.set()
                release.wait(5)
            return original(**kwargs)

        self.text.send_message = send
        try:
            self.assertTrue(self.bridge.sendDevelopmentRequest("Fix the selected project"))
            self.assertTrue(started.wait(2))
            self.application.processEvents()
            self.assertIn("I found the problem", self.bridge.developmentMessages[-1]["text"])
            self.assertTrue(self.bridge.developmentBusy)
            self.assertTrue(self.bridge.sendDevelopmentRequest("Explain the result"))
            self.assertEqual(self.bridge._development_followups, ["Explain the result"])
            release.set()
            for _ in range(80):
                QTest.qWait(25)
                if len(self.text.calls) == 2 and not self.bridge.developmentBusy:
                    break
            self.assertEqual([call["text"] for call in self.text.calls],
                             ["Fix the selected project", "Explain the result"])
            self.assertEqual(self.text.calls[1]["session_id"], "typed-session")
            self.assertEqual([message["speaker"] for message in self.bridge.developmentMessages],
                             ["user", "assistant", "user", "assistant"])
            self.assertFalse(any(message["source"] == "development_progress"
                                 for message in self.bridge.developmentMessages))
        finally:
            release.set()

    def test_development_history_request_signals_navigation(self):
        opened = []
        self.bridge.developmentHistoryRequested.connect(lambda: opened.append(True))
        self.assertTrue(self.bridge.sendDevelopmentRequest("Can you go previous history?"))
        for _ in range(20):
            QTest.qWait(25)
            if opened:
                break
        self.assertEqual(opened, [True])

    def test_development_history_is_separate_from_chat_history(self):
        started_at = datetime.now(timezone.utc)
        self.search.sessions = (
            SimpleNamespace(id="dev-1", title="Align the header", started_at=started_at,
                            metadata={"conversation_mode": "development"}),
            SimpleNamespace(id="chat-1", title="Hello", started_at=started_at,
                            metadata={"conversation_mode": "text"}),
        )
        self.search.turns_by_session["dev-1"] = (
            SimpleNamespace(speaker="user", text="Align the header", source_type="development", metadata={}),
            SimpleNamespace(speaker="assistant", text="Done", source_type="evolution", metadata={}),
        )
        self.bridge.refreshSessions()
        self.assertEqual([item["id"] for item in self.bridge.sessions], ["chat-1"])
        self.assertEqual([item["id"] for item in self.bridge.developmentSessions], ["dev-1"])
        self.bridge.selectDevelopmentSession("dev-1")
        self.assertEqual([item["text"] for item in self.bridge.developmentMessages], ["Align the header", "Done"])
        self.assertEqual(self.bridge.messages, [])

    def test_history_replay_reveals_saved_turns_in_order_and_stop_restores_chat(self):
        self.search.sessions = (SimpleNamespace(
            id="voice-old", title="Past voice chat", started_at=datetime.now(timezone.utc),
            metadata={"conversation_mode": "voice"}),)
        self.search.turns_by_session["voice-old"] = (
            SimpleNamespace(speaker="user", text="First", language="en", source_type="voice", metadata={}),
            SimpleNamespace(speaker="assistant", text="Second", language="en", source_type="voice", metadata={}),
            SimpleNamespace(speaker="user", text="Third", language="en", source_type="voice", metadata={}),
        )
        self.bridge.refreshSessions()
        self.assertFalse(self.bridge.replaySession("missing", False))
        self.assertTrue(self.bridge.replaySession("voice-old", False))
        self.assertTrue(self.bridge.replayActive)
        self.assertEqual([turn["text"] for turn in self.bridge.messages], ["First"])
        self.assertFalse(self.bridge.sendMessage("Interrupt"))
        self.bridge._replay_timer.stop()
        self.bridge._advance_replay()
        self.assertEqual([turn["text"] for turn in self.bridge.messages], ["First", "Second"])
        self.bridge.stopReplay()
        self.assertFalse(self.bridge.replayActive)
        self.assertEqual([turn["text"] for turn in self.bridge.messages], ["First", "Second", "Third"])
        self.assertEqual(self.speaker.spoken, [])

    def test_open_history_chat_and_continue_voice_in_same_session(self):
        self.search.sessions = (SimpleNamespace(
            id="saved-chat", title="Earlier chat", started_at=datetime.now(timezone.utc),
            metadata={"conversation_mode": "text"}),)
        old_turns = (
            SimpleNamespace(speaker="user", text="Earlier question", language="en",
                            source_type="text", metadata={}),
            SimpleNamespace(speaker="assistant", text="Earlier answer", language="en",
                            source_type="local_llm", metadata={}),
        )
        self.search.turns_by_session["saved-chat"] = old_turns
        self.bridge.refreshSessions()
        self.bridge.selectSession("saved-chat")
        self.assertTrue(self.bridge.canContinueVoice)
        self.assertEqual([turn["text"] for turn in self.bridge.messages],
                         ["Earlier question", "Earlier answer"])

        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml")))
        self.assertTrue(engine.rootObjects())
        root = engine.rootObjects()[0]
        root.showMaximized()
        QTest.qWait(50)
        window = shiboken6.wrapInstance(shiboken6.getCppPointer(root)[0], QQuickWindow)
        button = _visual_item_named(window, "voiceConversationButton")
        self.assertIsNotNone(button)
        self.assertTrue(any(child.property("text") == "Continue voice" for child in button.childItems()))
        center = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(center.x()), round(center.y())))
        self.assertTrue(self.bridge.voiceActive)
        self.assertEqual(self.voice.options["session_id"], "saved-chat")
        self.assertEqual(len(self.bridge.messages), 2)
        self.voice.callbacks.on_user_turn(SimpleNamespace(
            speaker="user", text="Spoken follow-up", source_type="stt", metadata={}))
        self.voice.callbacks.on_assistant_turn(SimpleNamespace(
            speaker="assistant", text="Voice reply", source_type="local_llm", metadata={}), "local_llm")
        self.application.processEvents()
        self.assertEqual([turn["text"] for turn in self.bridge.messages],
                         ["Earlier question", "Earlier answer", "Spoken follow-up", "Voice reply"])
        self.bridge.toggleVoice()
        self.application.processEvents()
        self.assertEqual(self.bridge._text_session_id, "saved-chat")
        self.bridge.newChat()
        self.assertFalse(self.bridge.canContinueVoice)
        self.assertTrue(self.bridge.toggleVoice())
        self.assertIsNone(self.voice.options["session_id"])
        root.close()

    def test_rename_opened_history_chat_updates_history_and_keeps_selection(self):
        self.search.sessions = (SimpleNamespace(
            id="saved-chat", title="Earlier chat", started_at=datetime.now(timezone.utc),
            metadata={"conversation_mode": "text"}),)
        self.search.turns_by_session["saved-chat"] = (
            SimpleNamespace(speaker="user", text="About Faizabad", source_type="text", metadata={}),
        )
        saved = []

        def update_title(session_id, title, *, preserve_title):
            saved.append((session_id, title, preserve_title))
            self.search.sessions[0].title = title

        self.bridge._memory_service = SimpleNamespace(update_session_title=update_title)
        self.bridge.refreshSessions()
        self.bridge.selectSession("saved-chat")
        self.assertFalse(self.bridge.renameSelectedSession("   "))
        self.assertEqual(self.bridge.sessions[0]["title"], "Earlier chat")

        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
        self.assertTrue(engine.rootObjects())
        root = engine.rootObjects()[0]
        root.showMaximized()
        try:
            QTest.qWait(50)
            window = shiboken6.wrapInstance(shiboken6.getCppPointer(root)[0], QQuickWindow)
            button = _visual_item_named(window, "renameChatButton")
            dialog = root.findChild(QObject, "renameChatDialog")
            editor = root.findChild(QObject, "chatTitleEditor")
            self.assertIsNotNone(button)
            self.assertIsNotNone(dialog)
            self.assertIsNotNone(editor)
            self.assertEqual(button.property("background").property("color").alpha(), 0)
            self.assertEqual(QQmlProperty.read(button.property("background"), "border.width"), 0)
            self.assertEqual(button.property("contentItem").property("color").name(), "#a5b8b3")
            center = button.mapToScene(QPointF(button.width() / 2, button.height() / 2))
            QTest.mouseMove(window, center.toPoint())
            self.application.processEvents()
            self.assertEqual(button.property("background").property("color").name(), "#203033")
            self.assertEqual(QQmlProperty.read(button.property("background"), "border.width"), 1)
            self.assertEqual(QQmlProperty.read(button.property("background"), "border.color").name(), "#4b9b8b")
            self.assertEqual(button.property("contentItem").property("color").name(), "#e5f1ec")
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=center.toPoint())
            self.assertTrue(dialog.property("visible"))
            self.assertEqual(editor.property("text"), "Earlier chat")
            self.assertTrue(QQmlProperty.write(editor, "text", "  Faizabad conversation  "))
            self.assertTrue(QMetaObject.invokeMethod(dialog, "accept"))
            self.application.processEvents()
            self.assertEqual(saved, [("saved-chat", "Faizabad conversation", True)])
            self.assertEqual(self.bridge.selectedSessionTitle, "Faizabad conversation")
            self.assertEqual(self.bridge.sessions[0]["title"], "Faizabad conversation")
            self.assertEqual(self.bridge.sessions[0]["id"], "saved-chat")
            self.assertEqual(self.bridge.messages[0]["text"], "About Faizabad")
        finally:
            root.close()

    def test_history_audio_replay_uses_stored_turn_language_and_finishes(self):
        self.search.sessions = (SimpleNamespace(
            id="voice-old", title="Past voice chat", started_at=datetime.now(timezone.utc),
            metadata={"conversation_mode": "voice"}),)
        self.search.turns_by_session["voice-old"] = (
            SimpleNamespace(speaker="user", text="Hello", language="en", source_type="voice", metadata={}),
            SimpleNamespace(speaker="assistant", text="Reply", language="bn", source_type="voice", metadata={}),
        )
        self.bridge.refreshSessions()
        self.assertTrue(self.bridge.replaySession("voice-old", True))
        self.assertFalse(self.bridge.readMessageAloud("Overlap"))
        for _ in range(70):
            QTest.qWait(20)
            if not self.bridge.replayActive:
                break
        self.assertFalse(self.bridge.replayActive)
        self.assertEqual(self.speaker.spoken, [("Hello", "en"), ("Reply", "bn")])
        self.assertEqual([turn["text"] for turn in self.bridge.messages], ["Hello", "Reply"])

    def test_stopping_audio_replay_does_not_speak_later_turns(self):
        self.search.sessions = (SimpleNamespace(
            id="voice-old", title="Past voice chat", started_at=datetime.now(timezone.utc),
            metadata={"conversation_mode": "voice"}),)
        self.search.turns_by_session["voice-old"] = (
            SimpleNamespace(speaker="user", text="First", language="en", source_type="voice", metadata={}),
            SimpleNamespace(speaker="assistant", text="Later", language="en", source_type="voice", metadata={}),
        )
        release = threading.Event()

        def slow_speak(text, *, language):
            release.wait(2)
            self.speaker.spoken.append((text, language))

        self.speaker.speak = slow_speak
        self.bridge.refreshSessions()
        self.assertTrue(self.bridge.replaySession("voice-old", True))
        self.bridge.stopReplay()
        self.assertFalse(self.bridge.replaySession("voice-old", True))
        release.set()
        for _ in range(30):
            QTest.qWait(20)
            if not self.bridge.readAloudBusy:
                break
        self.assertFalse(self.bridge.replayActive)
        self.assertEqual(self.speaker.spoken, [("First", "en")])

    def test_stale_replay_completion_does_not_clear_current_audio_state(self):
        self.bridge._replay_active = True
        self.bridge._replay_token = 9
        self.bridge._read_aloud_busy = True

        self.bridge._handle_event("replay_spoken", (8, None))

        self.assertTrue(self.bridge.replayActive)
        self.assertTrue(self.bridge.readAloudBusy)

    def test_history_replay_button_opens_ordered_chat(self):
        self.search.sessions = (SimpleNamespace(
            id="voice-old", title="Past voice chat", started_at=datetime.now(timezone.utc),
            metadata={"conversation_mode": "voice"}),)
        self.search.turns_by_session["voice-old"] = (
            SimpleNamespace(speaker="user", text="First", language="en", source_type="voice", metadata={}),
            SimpleNamespace(speaker="assistant", text="Second", language="en", source_type="voice", metadata={}),
        )
        self.bridge.refreshSessions()
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml")))
        self.assertTrue(engine.rootObjects())
        root = engine.rootObjects()[0]
        root.showMaximized()
        window = shiboken6.wrapInstance(shiboken6.getCppPointer(root)[0], QQuickWindow)
        self.assertTrue(QQmlProperty.write(root, "pane", "history"))
        QTest.qWait(50)
        self.assertIsNotNone(_visual_item_named(window, "replayAudioCheck"))
        button = _visual_item_named(window, "replayHistoryButton")
        self.assertIsNotNone(button)
        center = button.mapToScene(QPointF(16, 16))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(center.x()), round(center.y())))
        self.assertTrue(self.bridge.replayActive)
        self.assertEqual(root.property("pane"), "")
        self.assertEqual([turn["text"] for turn in self.bridge.messages], ["First"])
        stop = _visual_item_named(window, "stopHistoryReplayButton")
        self.assertIsNotNone(stop)
        center = stop.mapToScene(QPointF(14, 14))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(center.x()), round(center.y())))
        self.assertFalse(self.bridge.replayActive)
        root.close()

    def test_project_selection_and_session_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            genie = root / "genie"
            other = root / "other"
            genie.mkdir()
            other.mkdir()
            self.bridge._development_store = DevelopmentStore(root / "assistant.db", genie)
            self.bridge.refreshDevelopmentProjects()
            self.assertTrue(self.bridge.addDevelopmentProject(str(other)))
            project_id = self.bridge.selectedDevelopmentProject
            self.assertNotEqual(project_id, "genie")
            started_at = datetime.now(timezone.utc)
            self.search.sessions = (
                SimpleNamespace(id="other-dev", title="Other project", started_at=started_at,
                                metadata={"conversation_mode": "development", "project_id": project_id}),
            )
            self.bridge.refreshSessions()
            self.bridge.selectDevelopmentProject("genie")
            self.bridge.selectDevelopmentSession("other-dev")
            self.assertEqual(self.bridge.selectedDevelopmentProject, project_id)

    def test_task_and_saved_prompt_use_existing_queue(self):
        self.assertTrue(self.bridge.queueTask("Review", "Inspect the result"))
        self.assertEqual(self.tasks.submissions[0]["task_type"], "structured_prompt")
        prompt = SimpleNamespace(
            id="prompt-1", title="Saved idea", text="Analyze notes", language="en",
            session_id="voice-session", source_type="voice",
        )
        self.prompts.prompts = (prompt,)
        self.bridge.queuePrompt("prompt-1")
        queued = self.tasks.submissions[1]
        self.assertEqual(queued["task_type"], "voice_memory_prompt")
        self.assertEqual(queued["metadata"]["voice_memory_prompt_id"], "prompt-1")

    def test_saved_prompts_archive_and_restore_in_bridge(self):
        self.prompts.prompts = (SimpleNamespace(
            id="prompt-1", title="Saved idea", text="Analyze notes", language="en",
            session_id="voice-session", source_type="prompt",
        ),)
        self.bridge.refreshPrompts()
        self.assertEqual([item["id"] for item in self.bridge.prompts], ["prompt-1"])
        self.assertTrue(self.bridge.archivePrompt("prompt-1"))
        self.assertEqual(self.bridge.prompts, [])
        self.assertEqual([item["id"] for item in self.bridge.archivedPrompts], ["prompt-1"])
        self.assertTrue(self.bridge.restorePrompt("prompt-1"))
        self.assertEqual(self.bridge.archivedPrompts, [])
        self.assertEqual([item["id"] for item in self.bridge.prompts], ["prompt-1"])

        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
        self.assertTrue(engine.rootObjects())
        window = engine.rootObjects()[0]
        self.assertIsNotNone(window.findChild(QObject, "activePromptsButton"))
        self.assertIsNotNone(window.findChild(QObject, "archivedPromptsButton"))
        self.assertIsNotNone(window.findChild(QObject, "addPromptButton"))
        window.close()

    def test_saved_prompt_edit_updates_display_and_next_queued_task(self):
        self.prompts.prompts = (SimpleNamespace(
            id="prompt-1", title="Original", text="Original", language="en",
            session_id="voice-session", source_type="prompt",
        ),)
        self.assertFalse(self.bridge.editPrompt("prompt-1", "  "))
        self.assertTrue(self.bridge.editPrompt("prompt-1", "Revised instructions"))
        self.assertEqual(self.bridge.prompts[0]["text"], "Revised instructions")
        self.bridge.queuePrompt("prompt-1")
        self.assertEqual(self.tasks.submissions[-1]["instructions_text"], "Revised instructions")
        self.assertEqual(self.tasks.submissions[-1]["title"], "Revised instructions")
        self.assertTrue(self.bridge.archivePrompt("prompt-1"))
        self.assertFalse(self.bridge.editPrompt("prompt-1", "Another edit"))

    def test_add_prompt_refreshes_bridge_library(self):
        self.assertFalse(self.bridge.addPrompt("  ", "", "en"))
        self.assertTrue(self.bridge.addPrompt("Inspect the latest run", "Run review", "en"))
        self.assertEqual(self.bridge.prompts[0]["title"], "Run review")
        self.assertEqual(self.bridge.prompts[0]["text"], "Inspect the latest run")

    def test_saved_prompt_edit_dialog_opens_with_selected_text(self):
        self.prompts.prompts = (SimpleNamespace(
            id="prompt-1", title="Original", text="Original instructions", language="en",
            session_id="voice-session", source_type="prompt",
        ),)
        self.bridge.refreshPrompts()
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.show()
        try:
            self.assertTrue(QQmlProperty.write(window, "pane", "prompts"))
            QTest.qWait(50)
            edit_button = _visual_item_named(window, "editPromptButton")
            editor = window.findChild(QObject, "savedPromptEditor")
            dialog = window.findChild(QObject, "editPromptDialog")
            self.assertIsNotNone(edit_button)
            self.assertIsNotNone(editor)
            center = edit_button.mapToScene(QPointF(edit_button.width() / 2, edit_button.height() / 2))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=center.toPoint())
            self.assertTrue(dialog.property("visible"))
            self.assertEqual(editor.property("text"), "Original instructions")
        finally:
            window.close()

    def test_saved_task_and_clipboard_export(self):
        self.assertTrue(self.bridge.saveTask("Review", "Inspect the result"))
        self.assertFalse(self.tasks.submissions[0]["start_immediately"])
        self.bridge._tasks = [{
            "id": "saved-task", "title": "Review", "instructions": "Inspect the result",
            "status": "draft", "summary": "Inspect the result",
        }]
        clipboard = self.application.clipboard()
        previous = clipboard.text()
        try:
            self.assertTrue(self.bridge.copyTask("saved-task"))
            self.assertEqual(clipboard.text(), "Review\n\nInspect the result")
            self.assertFalse(self.bridge.copyTask("missing"))
            self.bridge._tasks[0].update(status="completed", summary="Inspection complete")
            self.assertTrue(self.bridge.copyTask("saved-task"))
            self.assertIn("Result: Inspection complete", clipboard.text())
        finally:
            clipboard.setText(previous)

    def test_edit_saved_task_updates_fields_and_rejects_non_drafts(self):
        self.bridge._tasks = [{
            "id": "saved-task", "title": "Review", "status": "draft",
            "instructions": "Next action:\nReview\n\nConversation context:\nOriginal",
        }]
        self.assertEqual(
            self.bridge._task_edit_fields(self.bridge._tasks[0]["instructions"]),
            ("Review", "Original"),
        )
        self.assertTrue(self.bridge.editTask("saved-task", "Updated", "Verify", "New context"))
        task_id, changes = self.tasks.edits[0]
        self.assertEqual(task_id, "saved-task")
        self.assertEqual(changes["instructions_text"],
                         "Next action:\nVerify\n\nConversation context:\nNew context")
        self.assertFalse(self.bridge.editTask("saved-task", "Updated", " ", "Context"))
        self.bridge._tasks = [{"id": "saved-task", "status": "pending"}]
        self.assertFalse(self.bridge.editTask("saved-task", "Updated", "Verify", "Context"))
        self.assertEqual(len(self.tasks.edits), 1)

    def test_chat_message_saves_contextual_draft_task(self):
        self.bridge._text_session_id = "chat-session"
        self.bridge._messages = [
            {"speaker": "user", "text": "The session report looks wrong."},
            {"speaker": "assistant", "text": "The dates appear shifted."},
            {"speaker": "user", "text": "Check the timezone conversion."},
        ]
        self.assertTrue(self.bridge.saveChatMessageAsTask(2))
        submission = self.tasks.submissions[-1]
        self.assertEqual(submission["task_type"], "conversation_followup")
        self.assertFalse(submission["start_immediately"])
        self.assertEqual(submission["metadata"]["source_session_id"], "chat-session")
        self.assertIn("Nandi: The dates appear shifted.", submission["instructions_text"])
        self.assertIn("Selected observation:\nCheck the timezone conversion.", submission["instructions_text"])
        self.assertFalse(self.bridge.saveChatMessageAsTask(3))
        self.bridge._text_busy = True
        self.assertFalse(self.bridge.saveChatMessageAsTask(0))

    def test_saved_chat_task_requires_development_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            self.bridge._development_tasks = DevelopmentTasks(Path(directory) / 'genie.db')
            self.bridge._tasks = [{
                "id": "chat-task", "title": "Fix dates", "status": "draft",
                "nextAction": "Correct UTC conversion", "context": "Report dates shifted",
                "instructions": "Correct UTC conversion",
            }]
            self.assertTrue(self.bridge.planTaskForDevelopment("chat-task"))
            planned = self.bridge.developmentTasks[0]
            self.assertEqual(planned['status'], 'idea')
            self.assertEqual(planned['source_session_id'], 'chat-session')
            self.assertFalse(self.bridge.runDevelopmentTask(planned['id']))
            self.assertEqual(self.text.calls, [])
            self.assertTrue(self.bridge.changeDevelopmentTask(planned['id'], 'approve'))
            self.assertTrue(self.bridge.developmentTasks[0]['eligible'])
            self.assertTrue(self.bridge.changeDevelopmentTask(planned['id'], 'archive'))
            self.assertEqual(self.bridge.developmentTasks, [])
            self.assertEqual(self.bridge.allDevelopmentTasks[0]['status'], 'approved')
            self.assertTrue(self.bridge.planTaskForDevelopment('chat-task'))
            self.assertEqual(len(self.bridge.allDevelopmentTasks), 1)
            self.assertTrue(self.bridge.changeDevelopmentTask(planned['id'], 'restore'))
            self.assertTrue(self.bridge.developmentTasks[0]['eligible'])

    def test_development_scheduler_selects_approved_priority_and_waits_when_busy(self):
        with tempfile.TemporaryDirectory() as directory:
            self.bridge._development_tasks = DevelopmentTasks(Path(directory) / 'genie.db')
            low = self.bridge._development_tasks.create(goal='Low', project_id='genie')
            high = self.bridge._development_tasks.create(goal='High', project_id='genie')
            self.bridge._development_tasks.update(low, priority=1)
            self.bridge._development_tasks.update(high, priority=5)
            self.bridge._development_tasks.transition(low, 'approve')
            self.bridge._development_tasks.transition(high, 'approve')
            with patch.object(self.bridge, 'runDevelopmentTask', return_value=True) as run:
                self.bridge._text_busy = True
                self.bridge._run_next_development_task()
                run.assert_not_called()
                self.bridge._text_busy = False
                self.bridge._run_next_development_task()
                run.assert_called_once_with(high)

    def test_development_task_run_button_starts_eligible_task(self):
        with tempfile.TemporaryDirectory() as directory:
            tasks = DevelopmentTasks(Path(directory) / 'genie.db')
            task_id = tasks.create(goal='Fix report dates', project_id='genie')
            self.bridge._development_tasks = tasks
            self.bridge._task_timer.stop()
            self.bridge.refreshDevelopmentTasks()

            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty('bridge', self.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'qt/qml/Main.qml')))
            self.assertTrue(engine.rootObjects())
            window = engine.rootObjects()[0]
            window.show()
            try:
                window.setProperty('developmentView', True)
                queue = window.findChild(QObject, 'developmentQueueDialog')
                queue.open()
                QTest.qWait(50)
                self.assertFalse(_visual_item_named(window, 'runDevelopmentTaskButton').property('visible'))

                tasks.transition(task_id, 'approve')
                self.bridge.refreshDevelopmentTasks()
                QTest.qWait(50)
                run_button = _visual_item_named(window, 'runDevelopmentTaskButton')
                self.assertIsNotNone(run_button)
                self.assertTrue(run_button.property('enabled'))
                self.bridge._development_busy = True
                self.bridge.developmentChanged.emit()
                self.application.processEvents()
                self.assertFalse(run_button.property('enabled'))
                self.bridge._development_busy = False
                self.bridge.developmentChanged.emit()
                self.application.processEvents()
                self.assertTrue(run_button.property('enabled'))
                self.assertEqual(self.text.calls, [])

                center = run_button.mapToScene(QPointF(run_button.width() / 2, run_button.height() / 2))
                QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=center.toPoint())
                for _ in range(40):
                    QTest.qWait(25)
                    if self.text.calls:
                        break
                self.assertTrue(self.text.calls)
                self.assertIn('Fix report dates', self.text.calls[0]['text'])
                self.assertFalse(queue.property('visible'))
            finally:
                window.close()

    def test_development_queue_switches_between_active_and_archived_tasks(self):
        with tempfile.TemporaryDirectory() as directory:
            self.bridge._development_tasks = DevelopmentTasks(Path(directory) / 'genie.db')
            active = self.bridge._development_tasks.create(goal='Active task', project_id='genie')
            archived = self.bridge._development_tasks.create(goal='Archived task', project_id='genie')
            self.assertTrue(self.bridge.changeDevelopmentTask(archived, 'archive'))
            self.assertEqual([task['id'] for task in self.bridge.developmentTasks], [active])
            self.assertEqual([task['id'] for task in self.bridge.archivedDevelopmentTasks], [archived])

            self.assertTrue(self.bridge.renameDevelopmentTask(active, 'Renamed active task'))
            self.assertEqual(self.bridge.developmentTasks[0]['title'], 'Renamed active task')
            self.assertFalse(self.bridge.renameDevelopmentTask(active, '  '))

            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty('bridge', self.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / 'qt/qml/Main.qml')))
            self.assertTrue(engine.rootObjects())
            window = engine.rootObjects()[0]
            queue = window.findChild(QObject, 'developmentQueueDialog')
            task_list = window.findChild(QObject, 'developmentTaskList')
            rename_dialog = window.findChild(QObject, 'renameDevelopmentTaskDialog')
            active_button = window.findChild(QObject, 'activeDevelopmentTasksButton')
            archived_button = window.findChild(QObject, 'archivedDevelopmentTasksButton')
            self.assertIsNotNone(active_button)
            self.assertIsNotNone(archived_button)
            self.assertIsNotNone(rename_dialog)
            queue.open()
            self.application.processEvents()
            self.assertEqual(task_list.property('count'), 1)
            self.assertIsNotNone(_visual_item_named(window, 'renameDevelopmentTaskButton'))
            self.assertEqual(queue.property('title'), 'Development queue')

            view = window.findChild(QObject, 'developmentView')
            view.setProperty('showArchivedTasks', True)
            self.application.processEvents()
            self.assertEqual(queue.property('title'), 'Archived tasks')
            self.assertEqual(task_list.property('count'), 1)
            self.assertEqual([task['id'] for task in self.bridge.archivedDevelopmentTasks], [archived])
            self.assertTrue(self.bridge.changeDevelopmentTask(archived, 'restore'))
            self.application.processEvents()
            self.assertEqual(task_list.property('count'), 0)
            view.setProperty('showArchivedTasks', False)
            self.application.processEvents()
            self.assertEqual(task_list.property('count'), 2)
            window.close()

    def test_regular_task_list_switches_between_active_and_archived_tasks(self):
        with tempfile.TemporaryDirectory() as directory:
            repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(Path(directory) / "genie.db"))
            draft = AssistantTaskDraft(title="Task", instructions_text="Do work", preferred_language="en")
            repository.create_task("active", draft, status="draft")
            repository.create_task("archived", draft, status="draft")
            repository.archive_task("archived")
            self.bridge._search = AssistantSearchService(repository)
            self.bridge._tasks_service = SimpleNamespace(
                archive_task=repository.archive_task, restore_task=repository.restore_task,
            )
            self.bridge.refreshTasks()
            self.assertEqual([task["id"] for task in self.bridge.tasks], ["active"])
            self.assertEqual([task["id"] for task in self.bridge.archivedTasks], ["archived"])

            engine = QQmlApplicationEngine()
            engine.rootContext().setContextProperty("bridge", self.bridge)
            engine.load(QUrl.fromLocalFile(str(Path(__file__).resolve().parents[1] / "qt/qml/Main.qml")))
            self.assertTrue(engine.rootObjects())
            window = engine.rootObjects()[0]
            self.assertIsNotNone(window.findChild(QObject, "activeTasksButton"))
            self.assertIsNotNone(window.findChild(QObject, "archivedTasksButton"))
            window.setProperty("pane", "tasks")
            window.setProperty("showArchivedTasks", True)
            self.application.processEvents()
            self.assertTrue(self.bridge.restoreTask("archived"))
            self.assertEqual(self.bridge.archivedTasks, [])
            self.assertEqual({task["id"] for task in self.bridge.tasks}, {"active", "archived"})
            self.assertTrue(self.bridge.archiveTask("active"))
            self.assertEqual([task["id"] for task in self.bridge.archivedTasks], ["active"])
            window.close()

    def test_conversation_draft_requires_review_and_saves_edited_fields(self):
        self.bridge._text_session_id = "chat-session"
        self.bridge._messages = [
            {"speaker": "user", "text": "The report dates look wrong."},
            {"speaker": "assistant", "text": "They may have shifted timezones."},
            {"speaker": "user", "text": "Check the timezone conversion."},
        ]
        draft = self.bridge.conversationTaskDraft(-1)
        self.assertEqual(draft["nextAction"], "Check the timezone conversion.")
        self.assertIn("Nandi: They may have shifted timezones.", draft["context"])
        self.assertEqual(self.tasks.submissions, [])
        self.assertFalse(self.bridge.saveConversationTask("Title", "  ", draft["context"],
                                                          draft["sourceSessionId"], -1))
        self.assertTrue(self.bridge.saveConversationTask("Review report", "Verify UTC conversion",
                                                         "Edited context", draft["sourceSessionId"], -1))
        submission = self.tasks.submissions[-1]
        self.assertEqual(submission["title"], "Review report")
        self.assertEqual(submission["instructions_text"],
                         "Next action:\nVerify UTC conversion\n\nConversation context:\nEdited context")
        self.assertEqual(submission["task_type"], "conversation_followup")
        self.assertEqual(submission["metadata"]["source_session_id"], "chat-session")
        self.assertFalse(submission["start_immediately"])
        self.assertEqual(self.bridge.conversationTaskDraft(8), {})
        self.bridge._text_busy = True
        self.assertEqual(self.bridge.conversationTaskDraft(-1), {})

    def test_chat_plus_saves_entire_chat_even_when_earlier_turn_is_selected(self):
        self.bridge._text_session_id = "long-chat"
        self.bridge._messages = [
            {"speaker": "user", "text": f"Earlier turn {index}"}
            for index in range(13)
        ] + [
            {"speaker": "assistant", "text": "Final answer"},
        ]

        self.assertTrue(self.bridge.saveChatMessageAsTask(1))
        submission = self.tasks.submissions[-1]
        self.assertEqual(submission["metadata"]["source_message_index"], 1)
        self.assertFalse(submission["start_immediately"])
        instructions = submission["instructions_text"]
        self.assertIn("Selected observation:\nEarlier turn 1", instructions)
        self.assertIn("Full chat:\nYou: Earlier turn 0", instructions)
        self.assertIn("You: Earlier turn 12\nNandi: Final answer", instructions)

    def test_chat_plus_uses_displayed_voice_or_recording_session(self):
        self.bridge._text_session_id = "previous-typed-session"
        for start, stop, source_session_id in (
            (self.bridge.toggleVoice, self.bridge.toggleVoice, "voice-session"),
            (self.bridge.toggleRecording, self.bridge.toggleRecording, "recording-session"),
        ):
            self.assertTrue(start())
            self.application.processEvents()
            self.assertTrue(stop())
            self.application.processEvents()
            self.bridge._messages = [
                {"speaker": "user", "text": "Remember this conversation"},
                {"speaker": "assistant", "text": "Here is the answer"},
            ]
            self.assertTrue(self.bridge.saveChatMessageAsTask(1))
            submission = self.tasks.submissions[-1]
            self.assertEqual(submission["metadata"]["source_session_id"], source_session_id)
            self.assertFalse(submission["start_immediately"])
            self.assertIn("Full chat:\nYou: Remember this conversation\nNandi: Here is the answer",
                          submission["instructions_text"])

    def test_failed_chat_restores_draft_and_removes_pending_turn(self):
        restored = []
        self.bridge.chatDraftRestored.connect(restored.append)
        self.bridge._messages = [{"speaker": "user", "text": "Earlier"}]
        self.bridge._pending_chat_text = "Retry this"
        self.bridge._text_busy = True
        self.bridge._messages.append({"speaker": "user", "text": "Retry this"})
        self.bridge._handle_event("chat_error", "Chat failed: offline")
        self.assertEqual(restored, ["Retry this"])
        self.assertEqual(len(self.bridge.messages), 1)
        self.assertFalse(self.bridge._text_busy)

    def test_development_sound_menu_is_icon_and_dark_popup(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        window = engine.rootObjects()[0]
        window.show()
        try:
            self.assertTrue(QQmlProperty.write(window, "developmentView", True))
            QTest.qWait(50)
            sound_button = window.findChild(QObject, "developmentSoundManagementButton")
            sound_menu = window.findChild(QObject, "developmentSoundDialog")
            microphone = window.findChild(QObject, "developmentMicrophoneButton")
            self.assertIsNotNone(sound_button)
            self.assertIsNotNone(sound_menu)
            self.assertEqual(sound_button.property("glyph"), "\U0001f50a")
            self.assertEqual(sound_button.property("hint"), "Sound management")
            self.assertLess(sound_button.property("x"), microphone.property("x"))
            self.assertFalse(sound_menu.property("visible"))

            center = sound_button.mapToScene(QPointF(19, 19))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=QPoint(round(center.x()), round(center.y())))
            QTest.qWait(50)
            self.assertTrue(sound_menu.property("visible"))
            self.assertFalse(sound_menu.property("modal"))
            self.assertTrue(sound_button.property("active"))
            self.assertEqual(sound_menu.property("background").property("color").name(), "#1b2929")
            development_view = window.findChild(QObject, "developmentView")
            self.assertLess(sound_menu.property("y") + sound_menu.property("height")
                            + development_view.property("y"), center.y())
            self.assertGreaterEqual(sound_menu.property("x"), 0)
            self.assertLessEqual(sound_menu.property("x") + sound_menu.property("width"), window.width())
            self.assertGreaterEqual(sound_menu.property("y"), 0)
            self.assertLessEqual(sound_menu.property("y") + sound_menu.property("height"),
                                 development_view.property("height"))
            for name, label in (
                ("openDevelopmentRecordingFolderButton", "Open recording folder"),
                ("playDevelopmentRawButton", "Play raw"),
                ("playDevelopmentPreparedButton", "Play prepared"),
            ):
                action = window.findChild(QObject, name)
                self.assertEqual(action.property("text"), label)
                self.assertEqual(action.property("background").property("color").name(), "#253632")
            QTest.keyClick(window, Qt.Key.Key_Escape)
            QTest.qWait(50)
            self.assertFalse(sound_menu.property("visible"))
            self.assertFalse(sound_button.property("active"))
            center = sound_button.mapToScene(QPointF(19, 19))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=QPoint(round(center.x()), round(center.y())))
            action = window.findChild(QObject, "playDevelopmentRawButton")
            action_center = action.mapToScene(QPointF(30, 18))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=QPoint(round(action_center.x()), round(action_center.y())))
            QTest.qWait(50)
            self.assertFalse(sound_menu.property("visible"))
            self.assertTrue(QQmlProperty.write(window, "compact", True))
            QTest.qWait(50)
            center = sound_button.mapToScene(QPointF(19, 19))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=QPoint(round(center.x()), round(center.y())))
            QTest.qWait(50)
            self.assertTrue(sound_menu.property("visible"))
            self.assertGreaterEqual(sound_menu.property("y"), 0)
            self.assertLessEqual(sound_menu.property("y") + sound_menu.property("height"),
                                 development_view.property("height"))
            self.assertGreaterEqual(sound_menu.property("x"), 0)
            self.assertLessEqual(sound_menu.property("x") + sound_menu.property("width"),
                                 development_view.property("width"))
            QTest.keyClick(window, Qt.Key.Key_Escape)
        finally:
            window.close()

    def test_qml_orb_states_and_compact_layout(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_file = Path(__file__).resolve().parents[1] / "qt" / "qml" / "Main.qml"
        engine.load(QUrl.fromLocalFile(str(qml_file)))
        self.assertTrue(engine.rootObjects())
        root = engine.rootObjects()[0]
        root.showMaximized()
        self.application.processEvents()
        window = shiboken6.wrapInstance(shiboken6.getCppPointer(root)[0], QQuickWindow)
        qml_errors = []
        previous_handler = qInstallMessageHandler(
            lambda _kind, _context, message: qml_errors.append(message)
        )
        try:
            self.bridge._messages = [{"speaker": "user", "text": "Copy me"}]
            self.bridge.messagesChanged.emit()
            QTest.qWait(50)
        finally:
            qInstallMessageHandler(previous_handler)
        self.assertFalse([message for message in qml_errors if "ReferenceError" in message], qml_errors)
        save_chat_task = _visual_item_named(window, "chatSaveTaskButton")
        self.assertIsNotNone(save_chat_task)
        main_input = root.findChild(QObject, "mainChatInput")
        main_scroll = root.findChild(QObject, "mainChatInputScroll")
        self.assertIsNotNone(main_input)
        self.assertIsNotNone(main_scroll)
        self.assertTrue(QQmlProperty.write(main_input, "text", "Long prompt\n" * 60))
        self.assertTrue(QQmlProperty.write(main_input, "cursorPosition", len(main_input.property("text"))))
        QTest.qWait(40)
        self.assertGreater(main_scroll.property("contentItem").property("contentY"), 0)
        self.assertTrue(QQmlProperty.write(main_input, "text", ""))
        read_button = _visual_item_named(window, "chatReadMessageButton")
        self.assertIsNotNone(read_button)
        read_center = read_button.mapToScene(QPointF(14, 14))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(read_center.x()), round(read_center.y())))
        QTest.qWait(30)
        self.assertEqual(self.speaker.spoken[-1], ("Copy me", "en"))
        self.bridge._text_session_id = "typed-session"
        task_center = save_chat_task.mapToScene(QPointF(14, 14))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(task_center.x()), round(task_center.y())))
        self.assertEqual(self.tasks.submissions, [])
        self.assertEqual(root.property("pane"), "tasks")
        self.assertTrue(root.property("conversationDraftOpen"))
        draft_action = root.findChild(QObject, "conversationTaskAction")
        draft_title = root.findChild(QObject, "conversationTaskTitle")
        draft_context = root.findChild(QObject, "conversationTaskContext")
        self.assertEqual(draft_action.property("text"), "Copy me")
        self.assertIn("You: Copy me", draft_context.property("text"))
        self.assertTrue(QQmlProperty.write(draft_title, "text", "Edited title"))
        self.assertTrue(QQmlProperty.write(draft_action, "text", "Edited next action"))
        self.assertTrue(QQmlProperty.write(draft_context, "text", "Edited context"))
        save_draft = root.findChild(QObject, "saveConversationTaskButton")
        QTest.qWait(30)
        self.assertTrue(save_draft.property("visible"))
        self.assertTrue(save_draft.property("enabled"))
        save_center = save_draft.mapToScene(QPointF(save_draft.property("width") / 2, 18))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(save_center.x()), round(save_center.y())))
        self.assertEqual(self.tasks.submissions[-1]["title"], "Edited title")
        self.assertIn("Edited next action", self.tasks.submissions[-1]["instructions_text"])
        self.assertIn("Edited context", self.tasks.submissions[-1]["instructions_text"])
        self.assertFalse(root.property("conversationDraftOpen"))
        self.search.tasks = (SimpleNamespace(
            id="saved-1", title="Edited title", status="draft",
            instructions_text=self.tasks.submissions[-1]["instructions_text"],
            result_summary=None, error_message=None, created_at=datetime.now(timezone.utc),
        ),)
        self.bridge.refreshTasks()
        QTest.qWait(30)
        self.assertEqual(_visual_item_named(window, "taskStatusLabel").property("text"), "TO DO")
        edit_button = _visual_item_named(window, "editTaskButton")
        self.assertIsNotNone(edit_button)
        edit_center = edit_button.mapToScene(QPointF(14, 14))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(edit_center.x()), round(edit_center.y())))
        self.assertEqual(root.property("editingTaskId"), "saved-1")
        self.assertEqual(draft_action.property("text"), "Edited next action")
        self.assertEqual(draft_context.property("text"), "Edited context")
        self.assertTrue(QQmlProperty.write(draft_action, "text", "Revised action"))
        save_center = save_draft.mapToScene(QPointF(save_draft.property("width") / 2, 18))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(save_center.x()), round(save_center.y())))
        self.assertEqual(self.tasks.edits[-1][0], "saved-1")
        self.assertIn("Revised action", self.tasks.edits[-1][1]["instructions_text"])
        self.assertFalse(root.property("conversationDraftOpen"))
        add_button = _visual_item_named(window, "tasksAddButton")
        add_center = add_button.mapToScene(QPointF(19, 19))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(add_center.x()), round(add_center.y())))
        self.assertTrue(root.property("conversationDraftOpen"))
        self.assertEqual(len(self.tasks.submissions), 1)
        discard = root.findChild(QObject, "discardConversationTaskButton")
        discard_center = discard.mapToScene(QPointF(discard.property("width") / 2, 18))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(discard_center.x()), round(discard_center.y())))
        self.assertFalse(root.property("conversationDraftOpen"))
        self.assertEqual(len(self.tasks.submissions), 1)
        self.assertTrue(QQmlProperty.write(root, "pane", ""))
        copy_button = root.findChild(QObject, "copyChatButton")
        self.assertIsNotNone(copy_button)
        self.assertTrue(copy_button.property("enabled"))
        orb = root.findChild(QObject, "genieOrb")
        core = root.findChild(QObject, "genieOrbCore")
        self.assertIsNotNone(orb)
        self.assertIsNotNone(core)
        clipboard = self.application.clipboard()
        previous_clipboard = clipboard.text()
        try:
            copy_center = copy_button.mapToScene(QPointF(19, 19))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=QPoint(round(copy_center.x()), round(copy_center.y())))
            self.assertEqual(clipboard.text(), "You: Copy me")
        finally:
            clipboard.setText(previous_clipboard)
        pixels = {}
        for state in ("IDLE", "LISTENING", "THINKING", "SPEAKING", "ERROR"):
            self.bridge._set_state(state, state.title())
            self.bridge._set_level(0.62 if state in {"LISTENING", "SPEAKING"} else 0)
            QTest.qWait(100)
            self.assertGreater(core.property("width"), 150)
            image = window.grabWindow()
            self.assertFalse(image.isNull())
            center = core.mapToScene(QPointF(core.property("width") / 2, core.property("height") / 2))
            pixels[state] = image.pixelColor(round(center.x()), round(center.y())).getRgb()[:3]
            self.assertGreater(sum(pixels[state]), 70)
        self.assertNotEqual(pixels["IDLE"], pixels["ERROR"])
        self.assertTrue(self.bridge.toggleVoice())
        QTest.qWait(50)
        self.assertFalse(orb.property("canStart"))
        orb_center = orb.mapToScene(QPointF(orb.property("width") / 2, orb.property("height") / 2))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=QPoint(round(orb_center.x()), round(orb_center.y())))
        self.assertTrue(self.bridge.voiceActive)
        self.bridge.toggleVoice()
        QTest.qWait(50)
        self.assertTrue(QQmlProperty.write(root, "compact", True))
        QTest.qWait(120)
        if root.width() < 380 or root.height() < 510:
            window.setWidth(390)
            window.setHeight(540)
            QTest.qWait(50)
        self.assertEqual((root.width(), root.height()), (390, 540))
        center = core.mapToScene(QPointF(core.property("width") / 2, core.property("height") / 2))
        self.assertGreater(center.x(), 0)
        self.assertLess(center.x(), root.width())
        self.assertTrue(QQmlProperty.write(root, "pane", "history"))
        QTest.qWait(100)
        drawer = root.findChild(QObject, "genieDrawer")
        self.assertTrue(drawer.property("visible"))
        self.assertGreater(drawer.property("opacity"), 0)
        self.assertTrue(QQmlProperty.write(root, "pane", "navigation"))
        QTest.qWait(50)
        self.assertTrue(drawer.property("visible"))
        qml_messages = []
        previous_handler = qInstallMessageHandler(
            lambda _kind, _context, message: qml_messages.append(message)
        )
        try:
            self.bridge._logger.warning("Console panel test")
            self.assertTrue(QQmlProperty.write(root, "pane", "console"))
            QTest.qWait(80)
        finally:
            qInstallMessageHandler(previous_handler)
        console = root.findChild(QObject, "genieConsoleList")
        self.assertIsNotNone(console)
        self.assertTrue(console.property("visible"))
        self.assertGreater(console.property("count"), 0)
        self.assertGreater(drawer.property("width"), 350)
        self.assertGreaterEqual(drawer.property("x"), 0)
        self.assertFalse([message for message in qml_messages if "ReferenceError" in message])
        self.assertTrue(QQmlProperty.write(root, "pane", ""))
        self.assertTrue(QQmlProperty.write(root, "developmentView", True))
        QTest.qWait(50)
        development_list = root.findChild(QObject, "developmentMessageList")
        development_copy = root.findChild(QObject, "copyDevelopmentChatButton")
        activity_panel = root.findChild(QObject, "developmentActivityPanel")
        request_input = root.findChild(QObject, "developmentRequestInput")
        request_scroll = root.findChild(QObject, "developmentRequestScroll")
        screenshot_button = root.findChild(QObject, "developmentScreenshotButton")
        run_button = root.findChild(QObject, "runDevelopmentButton")
        stop_button = root.findChild(QObject, "stopDevelopmentRunButton")
        microphone = root.findChild(QObject, "developmentMicrophoneButton")
        self.assertTrue(development_list.property("visible"))
        self.assertIsNotNone(development_copy)
        self.assertIsNotNone(request_scroll)
        self.assertIsNotNone(screenshot_button)
        self.assertTrue(QQmlProperty.write(request_input, "text", "Long request\n" * 60))
        self.assertTrue(QQmlProperty.write(request_input, "cursorPosition", len(request_input.property("text"))))
        QTest.qWait(40)
        self.assertGreater(request_scroll.property("contentItem").property("contentY"), 0)
        self.assertTrue(QQmlProperty.write(request_input, "text", ""))
        self.assertIsNotNone(stop_button)
        self.assertFalse(stop_button.property("visible"))
        self.bridge._development_busy = True
        self.bridge._development_cancel = threading.Event()
        self.bridge.developmentChanged.emit()
        QTest.qWait(30)
        self.assertTrue(stop_button.property("visible"))
        stop_center = stop_button.mapToScene(QPointF(stop_button.property("width") / 2, 19))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(stop_center.x()), round(stop_center.y())))
        self.assertTrue(self.bridge._development_cancel.is_set())
        self.bridge._development_busy = False
        self.bridge._development_cancel = None
        self.bridge.developmentChanged.emit()
        self.bridge._development_messages = [{"speaker": "user", "text": "Copy this Development chat"}]
        self.bridge.developmentChanged.emit()
        QTest.qWait(30)
        development_read_button = _visual_item_named(window, "developmentReadMessageButton")
        self.assertIsNotNone(development_read_button)
        development_read_center = development_read_button.mapToScene(QPointF(14, 14))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(development_read_center.x()), round(development_read_center.y())))
        QTest.qWait(30)
        self.assertEqual(self.speaker.spoken[-1], ("Copy this Development chat", "en"))
        self.assertTrue(development_copy.property("enabled"))
        clipboard = self.application.clipboard()
        previous_clipboard = clipboard.text()
        try:
            copy_center = development_copy.mapToScene(QPointF(19, 19))
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=QPoint(round(copy_center.x()), round(copy_center.y())))
            self.assertEqual(clipboard.text(), "You: Copy this Development chat")
        finally:
            clipboard.setText(previous_clipboard)
        self.assertIsNotNone(activity_panel)
        self.assertIsNotNone(microphone)
        self.assertTrue(microphone.property("enabled"))
        self.assertEqual(microphone.property("text"), "Mic")
        self.assertLess(microphone.property("x"), run_button.property("x"))
        sound_button = root.findChild(QObject, "developmentSoundManagementButton")
        sound_dialog = root.findChild(QObject, "developmentSoundDialog")
        self.assertIsNotNone(sound_button)
        self.assertIsNotNone(sound_dialog)
        self.assertLess(sound_button.property("x"), microphone.property("x"))
        self.assertLess(screenshot_button.property("x"), sound_button.property("x"))
        self.assertLessEqual(sound_button.property("height"), microphone.property("height"))
        self.assertEqual(sound_button.property("glyph"), "\U0001f50a")
        self.assertEqual(sound_button.property("hint"), "Sound management")
        self.assertFalse(sound_dialog.property("visible"))
        sound_center = sound_button.mapToScene(QPointF(
            sound_button.property("width") / 2, sound_button.property("height") / 2,
        ))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(sound_center.x()), round(sound_center.y())))
        QTest.qWait(50)
        self.assertTrue(sound_dialog.property("visible"))
        self.assertFalse(sound_dialog.property("modal"))
        self.assertTrue(sound_button.property("active"))
        development_view = root.findChild(QObject, "developmentView")
        self.assertLess(sound_dialog.property("y") + sound_dialog.property("height")
                        + development_view.property("y"), sound_center.y())
        self.assertGreaterEqual(sound_dialog.property("x"), 0)
        self.assertLessEqual(sound_dialog.property("x") + sound_dialog.property("width"), root.width())
        self.assertEqual(sound_dialog.property("background").property("color").name(), "#1b2929")
        self.assertEqual(root.findChild(QObject, "openDevelopmentRecordingFolderButton").property("text"),
                         "Open recording folder")
        self.assertEqual(root.findChild(QObject, "playDevelopmentRawButton").property("text"), "Play raw")
        self.assertEqual(root.findChild(QObject, "playDevelopmentPreparedButton").property("text"),
                         "Play prepared")
        closed=QSignalSpy(sound_dialog.closed)
        QTest.keyClick(window, Qt.Key.Key_Escape)
        if closed.count()==0:
            self.assertTrue(closed.wait(1500),'Sound popup must finish closing before microphone input')
        self.assertFalse(sound_dialog.property("visible"))
        self.assertFalse(sound_button.property("active"))
        microphone_center = microphone.mapToScene(QPointF(microphone.property("width") / 2, 19))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(microphone_center.x()), round(microphone_center.y())))
        self.assertTrue(self.bridge.developmentRecording)
        self.assertEqual(microphone.property("text"), "Stop")
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(microphone_center.x()), round(microphone_center.y())))
        for _ in range(40):
            QTest.qWait(25)
            if request_input.property("text"):
                break
        self.assertEqual(request_input.property("text"), "Fix the microphone button")
        self.assertEqual(self.text.calls, [])
        self.assertTrue(run_button.property("enabled"))
        self.assertGreater(activity_panel.property("width"), 200)
        self.assertFalse(window.grabWindow().isNull())
        self.assertTrue(QQmlProperty.write(root, "compact", False))
        QTest.qWait(120)
        self.assertGreater(activity_panel.property("width"), 200)
        self.assertFalse(window.grabWindow().isNull())
        self.assertTrue(QQmlProperty.write(request_input, "text", "Align the header"))
        QTest.qWait(40)
        self.assertTrue(run_button.property("enabled"))
        run_center = run_button.mapToScene(QPointF(run_button.property("width") / 2, run_button.property("height") / 2))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, pos=QPoint(round(run_center.x()), round(run_center.y())))
        for _ in range(20):
            QTest.qWait(25)
            if self.text.calls:
                break
        self.assertTrue(self.text.calls[-1]["development_mode"])
        for _ in range(20):
            QTest.qWait(25)
            if not self.bridge.developmentBusy:
                break
        call_count = len(self.text.calls)
        self.assertTrue(QQmlProperty.write(request_input, "text", "Line one"))
        focus_center = request_input.mapToScene(QPointF(25, 15))
        QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                         pos=QPoint(round(focus_center.x()), round(focus_center.y())))
        QTest.keyClick(window, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
        self.assertIn("\n", request_input.property("text"))
        QTest.keyClick(window, Qt.Key.Key_Return)
        for _ in range(20):
            QTest.qWait(25)
            if len(self.text.calls) > call_count:
                break
        self.assertEqual(len(self.text.calls), call_count + 1)
        self.assertEqual(request_input.property("text"), "")
        for _ in range(20):
            QTest.qWait(25)
            if not self.bridge.developmentBusy:
                break
        self.assertTrue(QQmlProperty.write(request_input, "text", "Can you go previous history?"))
        QTest.keyClick(window, Qt.Key.Key_Return)
        for _ in range(20):
            QTest.qWait(25)
            if root.property("pane") == "development_history":
                break
        self.assertEqual(root.property("pane"), "development_history")
        root.close()

    def test_circle_minimizes_to_taskbar_and_restores_voice_session(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
        self.assertEqual(len(engine.rootObjects()), 2)
        full, circle = engine.rootObjects()
        windows = CompanionWindows(full, circle, self.application)
        try:
            self.assertTrue(self.bridge.toggleVoice())
            session = self.bridge._active_session_id
            minimize = circle.findChild(QObject, "minimizeCircleButton")
            self.assertIsNotNone(minimize)
            QTest.mouseMove(circle, QPoint(28, 28))
            QTest.qWait(240)
            self.assertTrue(minimize.property("visible"))
            QTest.mouseClick(circle, Qt.MouseButton.LeftButton, pos=QPoint(28, 28))
            self.application.processEvents()
            self.assertFalse(circle.isVisible())
            self.assertEqual(full.visibility(), QQuickWindow.Visibility.Minimized)
            self.assertTrue(self.bridge.voiceActive)

            full.showNormal()
            self.application.processEvents()
            self.assertTrue(circle.isVisible())
            self.assertFalse(full.isVisible())
            self.assertEqual(self.bridge._active_session_id, session)
            self.assertTrue(self.bridge.voiceActive)
        finally:
            circle.close()
            full.close()

    def test_companion_starts_visible_and_keeps_voice_session_through_window_cycles(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
        self.assertEqual(len(engine.rootObjects()), 2)
        full, circle = engine.rootObjects()
        windows = CompanionWindows(full, circle, self.application)
        self.application.processEvents()
        self.assertTrue(circle.isVisible())
        self.assertFalse(full.isVisible())
        self.assertFalse(circle.mask().isEmpty())
        self.assertGreater(circle.grabWindow().pixelColor(104, 104).alpha(), 0)
        self.assertEqual(circle.grabWindow().pixelColor(0, 0).alpha(), 0)
        orb = circle.findChild(QObject, "genieOrb")
        idle_offset = orb.property("phaseOffset")
        QTest.qWait(100)
        self.assertGreater(orb.property("phaseOffset"), idle_offset)
        expand = circle.findChild(QObject, "expandCircleButton")
        self.assertFalse(expand.property("visible"))
        QTest.mouseMove(circle, QPoint(180, 26))
        QTest.qWait(240)
        self.assertTrue(expand.property("visible"))
        self.assertGreater(expand.property("opacity"), 0.9)
        QTest.mouseClick(circle, Qt.MouseButton.LeftButton, pos=QPoint(180, 26))
        self.application.processEvents()
        self.assertTrue(full.isVisible())
        self.assertFalse(circle.isVisible())

        full.showMinimized()
        self.application.processEvents()
        self.assertTrue(circle.isVisible())
        self.assertFalse(full.isVisible())

        self.assertTrue(self.bridge.toggleVoice())
        self.application.processEvents()
        session = self.bridge._active_session_id
        self.assertEqual(self.bridge.state, "LISTENING")
        self.assertEqual(orb.property("phase"), "LISTENING")
        circle.setPosition(75, 85)
        for _ in range(3):
            windows.show_full()
            self.application.processEvents()
            self.assertTrue(full.isVisible())
            self.assertFalse(circle.isVisible())
            full.circleRequested.emit()
            self.application.processEvents()
            self.assertTrue(circle.isVisible())
            self.assertFalse(full.isVisible())
            self.assertEqual((circle.x(), circle.y()), (75, 85))
            self.assertTrue(self.bridge.voiceActive)
            self.assertEqual(self.bridge._active_session_id, session)
        self.voice.callbacks.on_status_changed("Speaking")
        self.application.processEvents()
        self.assertEqual(orb.property("phase"), "SPEAKING")
        self.voice.callbacks.on_status_changed("Processing")
        self.application.processEvents()
        self.assertEqual(orb.property("phase"), "THINKING")
        self.assertFalse(circle.grabWindow().isNull())
        self.bridge.toggleVoice()
        self.application.processEvents()
        self.assertFalse(self.bridge.voiceActive)
        circle.close()
        full.close()

    def test_circle_development_activity_follows_run_lifecycle(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        circle = engine.rootObjects()[0]
        circle.show()
        self.application.processEvents()
        overlay = _visual_item_named(circle, "developmentActivityOverlay")
        rotation = circle.findChild(QObject, "developmentActivityRotation")
        self.assertIsNotNone(overlay)
        self.assertIsNotNone(rotation)
        self.assertFalse(overlay.isVisible())
        self.assertFalse(rotation.property("running"))

        release = threading.Event()
        original_send = self.text.send_message

        def held_send(**kwargs):
            release.wait(3)
            return original_send(**kwargs)

        self.text.send_message = held_send
        try:
            circle.setPosition(75, 85)
            self.assertTrue(self.bridge.sendDevelopmentRequest("Change a file"))
            self.application.processEvents()
            self.assertTrue(self.bridge.developmentBusy)
            self.assertTrue(overlay.isVisible())
            self.assertTrue(rotation.property("running"))
            self.assertLess(overlay.opacity(), 1)
            QTest.qWait(100)
            self.assertEqual((circle.x(), circle.y()), (75, 85))

            release.set()
            for _ in range(40):
                QTest.qWait(25)
                if not self.bridge.developmentBusy:
                    break
            self.assertFalse(self.bridge.developmentBusy)
            self.assertFalse(overlay.isVisible())
            self.assertFalse(rotation.property("running"))

            def failed_send(**kwargs):
                raise RuntimeError("Development failed")

            self.text.send_message = failed_send
            self.assertTrue(self.bridge.sendDevelopmentRequest("Try again"))
            self.assertTrue(overlay.isVisible())
            for _ in range(40):
                QTest.qWait(25)
                if not self.bridge.developmentBusy:
                    break
            self.assertFalse(self.bridge.developmentBusy)
            self.assertFalse(overlay.isVisible())
            self.assertFalse(rotation.property("running"))
            self.assertEqual(self.bridge.minimizedDevelopmentStatus["label"], "ERROR")
        finally:
            release.set()
            circle.close()

    def test_minimized_circle_shows_live_development_status_and_restores_running_task(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
        self.assertEqual(len(engine.rootObjects()), 2)
        full, circle = engine.rootObjects()
        windows = CompanionWindows(full, circle, self.application)
        overlay = _visual_item_named(circle, "minimizedDevelopmentConsoleStatus")
        label = circle.findChild(QObject, "minimizedDevelopmentConsoleLabel")
        detail = circle.findChild(QObject, "minimizedDevelopmentConsoleDetail")
        self.assertIsNotNone(overlay)
        self.assertFalse(overlay.isVisible())

        release = threading.Event()
        original_send = self.text.send_message

        def held_send(**kwargs):
            release.wait(3)
            return original_send(**kwargs)

        self.text.send_message = held_send
        try:
            windows.show_full()
            self.assertTrue(self.bridge.sendDevelopmentRequest("Change a file"))
            self.application.processEvents()
            self.assertFalse(circle.isVisible())
            self.assertTrue(self.bridge.developmentBusy)

            event = SimpleNamespace(
                kind="command", summary="rg --files", details={"command": "rg --files\n" + "x" * 100},
                created_at=datetime.now(timezone.utc),
            )
            self.bridge._handle_event("development_activity", event)
            self.assertEqual(self.bridge.minimizedDevelopmentStatus["label"], "RUNNING COMMAND")
            self.assertLessEqual(len(self.bridge.minimizedDevelopmentStatus["detail"]), 70)
            self.bridge._handle_event("log_record", {
                "time": "12:00:00", "level": "INFO", "message": "Unrelated worker activity",
            })
            self.assertEqual(self.bridge.minimizedDevelopmentStatus["label"], "RUNNING COMMAND")
            full.circleRequested.emit()
            self.application.processEvents()
            self.assertTrue(overlay.isVisible())
            self.assertEqual(label.property("text"), "RUNNING COMMAND")
            self.assertIn("rg --files", detail.property("text"))
            self.assertTrue(self.bridge.developmentBusy)

            circle.setPosition(75, 85)
            QTest.mouseClick(circle, Qt.MouseButton.LeftButton, pos=QPoint(104, 150))
            self.application.processEvents()
            self.assertTrue(full.isVisible())
            self.assertFalse(circle.isVisible())
            self.assertTrue(self.bridge.developmentBusy)
            self.assertEqual((circle.x(), circle.y()), (75, 85))

            windows.show_circle()
            self.application.processEvents()
            self.assertEqual(label.property("text"), "RUNNING COMMAND")
            self.bridge._handle_event("development_activity", SimpleNamespace(
                kind="files_changed", summary="Files changed",
                details={"paths": ["qt/qml/Circle.qml"]},
                created_at=datetime.now(timezone.utc),
            ))
            self.assertEqual(label.property("text"), "FILES CHANGED")
            self.assertIn("Circle.qml", detail.property("text"))
            release.set()
            for _ in range(40):
                QTest.qWait(25)
                if not self.bridge.developmentBusy:
                    break
            self.assertFalse(self.bridge.developmentBusy)
            self.assertEqual(label.property("text"), "COMPLETED")
            windows.show_full()
            self.application.processEvents()
            self.assertFalse(overlay.isVisible())
            self.assertEqual(self.bridge.minimizedDevelopmentStatus["label"], "")
        finally:
            release.set()
            circle.close()
            full.close()

    def test_minimized_log_is_clipped_rolling_and_clears_after_terminal_state(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.bridge)
        qml_dir = Path(__file__).resolve().parents[1] / "qt" / "qml"
        engine.load(QUrl.fromLocalFile(str(qml_dir / "Circle.qml")))
        self.assertEqual(len(engine.rootObjects()), 1)
        circle = engine.rootObjects()[0]
        circle.show()
        self.application.processEvents()
        log = _visual_item_named(circle, "minimizedDevelopmentConsoleStatus")
        recent = _visual_item_named(circle, "minimizedDevelopmentRecentLines")
        label = circle.findChild(QObject, "minimizedDevelopmentConsoleLabel")
        self.assertIsNotNone(log)
        self.assertIsNotNone(recent)
        self.assertFalse(log.isVisible())
        self.assertTrue(log.property("clip"))
        self.assertEqual(log.property("radius"), log.property("width") / 2)
        self.assertEqual(log.property("color").alpha(), 0)

        try:
            self.bridge._development_busy = True
            self.bridge.developmentChanged.emit()
            for label_text, detail in (("DEVELOPING", "Starting Development run"),
                                       ("RUNNING COMMAND", "Reading files"),
                                       ("FILES CHANGED", "Circle.qml"),
                                       ("DEVELOPING", "Testing")):
                self.bridge._set_minimized_development_status(label_text, detail)
                self.application.processEvents()
            QTest.qWait(450)
            self.assertTrue(log.isVisible())
            self.assertEqual(recent.property("count"), 2)
            self.assertEqual(label.property("text"), "DEVELOPING")
            self.assertLess(label.property("opacity"), 0.55)
            self.assertGreater(label.property("opacity"), 0.35)

            self.bridge._development_busy = False
            self.bridge.developmentChanged.emit()
            self.bridge._set_minimized_development_status("COMPLETED", "Development run finished", "done")
            QTest.qWait(3100)
            self.assertFalse(log.isVisible())
            self.assertEqual(recent.property("count"), 0)
            self.assertEqual(self.bridge.minimizedDevelopmentStatus["label"], "")

            self.bridge._set_minimized_development_status("ERROR", "Command failed", "error")
            QTest.qWait(450)
            self.assertTrue(log.isVisible())
            self.assertEqual(label.property("text"), "ERROR")
            QTest.qWait(3100)
            self.assertFalse(log.isVisible())
        finally:
            self.bridge._development_busy = False
            circle.close()


if __name__ == "__main__":
    unittest.main()
