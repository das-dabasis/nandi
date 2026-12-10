"""Thread-safe adapter between Genie services and Qt Quick."""

from __future__ import annotations

import logging
import re
import json
import os
from collections import deque
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
import subprocess
import sys
import threading
from uuid import uuid4
from typing import Any

from PySide6.QtCore import QObject, Property, QTimer, Qt, Signal, Slot, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

from ..development.store import DevelopmentEvent, DevelopmentStore
from ..config import build_application_paths, get_setting
from ..development.tasks import DevelopmentTasks, development_task_prompt
from ..development.screen_context import DevelopmentScreenContext
from ..integrations.registry import IntegrationRegistry
from ..password import PasswordStore
from ..providers import ProviderManager, RuntimeEnvironment
from ..local_models import LocalModelManager
from ..services.conversation_service import ConversationCallbacks
from ..services.prompt_library_service import build_prompt_execution_index
from ..text_quality import contains_bengali_script


class _QtLogHandler(logging.Handler):
    def __init__(self, publish: Any) -> None:
        super().__init__()
        self._publish = publish

    def emit(self, record: logging.LogRecord) -> None:
        self._publish({
            "time": datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
            "level": record.levelname,
            "message": record.getMessage(),
        })


class GenieBridge(QObject):
    leadAlertReceived = Signal()
    facebookInboxRequested = Signal()
    facebookHistoryRefreshed = Signal(str, 'QVariantMap')
    stateChanged = Signal()
    levelChanged = Signal()
    statusChanged = Signal()
    messagesChanged = Signal()
    chatDraftRestored = Signal(str)
    developmentChanged = Signal()
    developmentSessionsChanged = Signal()
    developmentProjectsChanged = Signal()
    developmentEventsChanged = Signal()
    developmentTasksChanged = Signal()
    developmentHistoryRequested = Signal()
    developmentTranscriptReady = Signal(str)
    browserReply = Signal(str)
    browserLinksChanged = Signal()
    browserTranscript = Signal(str)
    browserCircleChanged = Signal()
    browserWindowRequested = Signal()
    readAloudChanged = Signal()
    replayChanged = Signal()
    sessionsChanged = Signal()
    tasksChanged = Signal()
    promptsChanged = Signal()
    memoryChanged = Signal()
    settingsChanged = Signal()
    gitBackupChanged = Signal()
    providersChanged = Signal()
    localModelsChanged = Signal()
    communityAiChanged = Signal()
    projectIntegrationsChanged = Signal()
    integrationProjectAdded = Signal(str)
    activityChanged = Signal()
    consoleChanged = Signal()
    minimizedDevelopmentStatusChanged = Signal()
    errorChanged = Signal()
    _event = Signal(str, object)

    def __init__(
        self, *, live_service: Any, recording_service: Any, text_service: Any,
        task_service: Any, search_service: Any, prompt_service: Any,
        microphone_stream: Any, speaker: Any, audio_devices: tuple[Any, ...],
        logger: logging.Logger, root: Path,
        memory_service: Any = None,
        development_store: DevelopmentStore | None = None,
        development_tasks: DevelopmentTasks | None = None,
        development_screen: DevelopmentScreenContext | None = None,
        dictation_service: Any = None,
        password_store: PasswordStore | None = None,
        provider_manager: ProviderManager | None = None,
        runtime_environment: RuntimeEnvironment | None = None,
        local_model_manager: LocalModelManager | None = None,
        community_ai_service: Any = None,
        backup_service: Any = None,
        git_backup_service: Any = None,
        atlas_market_service: Any = None,
        decision_review_service: Any = None,
        enable_trading: bool = True,
    ) -> None:
        super().__init__()
        self._live = live_service
        self._recording = recording_service
        self._dictation = dictation_service
        from ..tor_browser.workspace import BrowserWorkspace
        self._browser_workspace = BrowserWorkspace()
        self._browser_links_path = build_application_paths().data_dir / "browser_links.json"
        try:
            self._browser_links = json.loads(self._browser_links_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._browser_links = []
        if not isinstance(self._browser_links, list):
            self._browser_links = []
        self._browser_links = [
            item for item in self._browser_links if isinstance(item, dict)
            and isinstance(item.get("url"), str) and isinstance(item.get("label"), str)
        ]
        self._browser_circle_active = False
        self._text = text_service
        self._tasks_service = task_service
        self._search = search_service
        self._memory_service = memory_service
        self._backup_service = backup_service
        self._git_backup_service = git_backup_service
        self._git_backup_snapshot: dict[str, object] = {}
        self._git_backup_root: Path | None = None
        self._git_backup_busy = False
        if git_backup_service is not None:
            git_backup_service.on_change = lambda: self._event.emit("git_backup_changed", None)
        self._backup_status_timer = QTimer(self)
        self._backup_status_timer.setInterval(1000)
        self._backup_status_timer.timeout.connect(self.settingsChanged.emit)
        if backup_service is not None:
            self._backup_status_timer.start()
        self._prompts_service = prompt_service
        self._microphone_stream = microphone_stream
        self._microphone_enabled = True
        self._speaker = speaker
        self._logger = logger
        self._root = root
        from .trading_bridge import TradingBridge
        self._trading = TradingBridge(root, review_service=decision_review_service, speaker=speaker) if enable_trading else None
        self._password_store = password_store or PasswordStore(root / "data" / "password.txt")
        self._provider_manager = provider_manager
        self._local_models = local_model_manager
        self._community_ai = community_ai_service
        self._atlas_market = atlas_market_service
        if atlas_market_service is not None:
            atlas_market_service.on_change = lambda: self._event.emit("community_ai", None)
            atlas_market_service.on_lead_alert = lambda: self._event.emit("lead_alert", None)
        if self._community_ai is not None:
            self._community_ai.on_change = lambda: self._event.emit("community_ai", None)
        self._local_snapshot: dict[str, object] = {"installed": False, "status": "Offline", "models": [], "storage_verified": False, "error": ""}
        self._local_progress = ""
        self._local_percent = -1
        self._local_test: dict[str, object] = {}
        self._local_cancel: threading.Event | None = None
        self._runtime_environment = runtime_environment
        self._provider_status: dict[str, str] = {}
        self._development_store = development_store
        self._development_tasks = development_tasks or (DevelopmentTasks(development_store.database_path)
                                                         if development_store else None)
        self._development_screen = development_screen
        self._development_task_snapshot: dict[str, tuple[object, ...]] | None = None
        self._active_development_task: tuple[str, str] | None = None
        self._development_task_timer: threading.Timer | None = None
        self._development_available_tokens = 0
        self._integrations = IntegrationRegistry(development_store)
        if atlas_market_service is not None:
            self._integrations.register("atlas_market", "Atlas Market", "Cloudflare-hosted Telegram catalog bot", atlas_market_service)
        if self._trading is not None:
            self._integrations.register('kuberas_lotus','Kuberas Lotus','Trading platform and native interface',self._trading.service)
            self._trading.changed.connect(self.projectIntegrationsChanged)
        if community_ai_service is not None:
            self._integrations.register("community_ai", "Open Source Community AI",
                "Facebook monitoring and replies approved individually by you", community_ai_service)
        self._state = "IDLE"
        self._level = 0.0
        self._status = "Ready"
        self._error = ""
        self._messages: list[dict[str, str]] = []
        self._development_messages: list[dict[str, str]] = []
        self._development_sessions: list[dict[str, str]] = []
        self._development_projects: list[dict[str, str]] = []
        self._development_events: list[dict[str, str]] = []
        self._selected_project_id = self._restore_development_project()
        self._development_session_id: str | None = None
        self._development_busy = False
        self._development_followups: list[str] = []
        self._development_cancel: threading.Event | None = None
        self._read_aloud_busy = False
        self._replay_active = False
        self._replay_turns: list[dict[str, str]] = []
        self._replay_index = 0
        self._replay_session_id: str | None = None
        self._replay_with_audio = False
        self._replay_token = 0
        self._replay_timer = QTimer(self)
        self._replay_timer.setSingleShot(True)
        self._replay_timer.timeout.connect(self._advance_replay)
        self._development_transcribing = False
        self._shutting_down = False
        self._sessions: list[dict[str, str]] = []
        self._tasks: list[dict[str, str]] = []
        self._archived_tasks: list[dict[str, str]] = []
        self._prompts: list[dict[str, str]] = []
        self._archived_prompts: list[dict[str, str]] = []
        self._memory: list[dict[str, str]] = []
        self._activity: list[str] = []
        self._console_lines: list[dict[str, str]] = self._recent_log_lines()
        self._minimized_development_status: dict[str, str] = {"label": "", "detail": "", "tone": ""}
        self._language = get_setting("GENIE_DEFAULT_LANGUAGE", "English").strip().title()
        if self._language not in {"Auto", "English", "Bengali"}:
            self._language = "English"
        self._microphones = [{"id": device.index, "label": device.name} for device in audio_devices]
        selected = next((device.index for device in audio_devices if device.is_default), None)
        self._microphone_index = selected if selected is not None else (audio_devices[0].index if audio_devices else -1)
        self._active_session_id: str | None = None
        self._text_session_id: str | None = None
        self._selected_session_id: str | None = None
        self._text_busy = False
        self._pending_chat_text: str | None = None
        self._voice_memory_process: subprocess.Popen[Any] | None = None
        self._event.connect(self._handle_event, Qt.ConnectionType.QueuedConnection)
        self._log_handler = _QtLogHandler(lambda entry: self._event.emit("log_record", entry))
        self._logger.addHandler(self._log_handler)
        self._microphone_stream.set_level_callback(lambda level: self._event.emit("input_level", level))
        self._speaker.set_activity_callback(lambda level: self._event.emit("speech_level", level))
        self._task_timer = QTimer(self)
        self._task_timer.setInterval(1500)
        self._task_timer.timeout.connect(self.refreshTasks)
        self._task_timer.timeout.connect(self.refreshDevelopmentTasks)
        self._task_timer.timeout.connect(self._run_next_development_task)
        self._task_timer.start()
        self.refreshDevelopmentProjects()
        self.refreshDevelopmentTasks()
        self.refreshSessions()
        self.refreshTasks()
        self.refreshPrompts()
        QTimer.singleShot(0, self._run_next_development_task)
        if self._community_ai is not None and self._community_ai.enabled:
            QTimer.singleShot(0, self.startCommunityAi)
        if self._trading is not None and self._trading.service.enabled:
            QTimer.singleShot(0,self._trading.connectProject)

    @Property("QVariantMap", notify=communityAiChanged)
    def communityAi(self) -> dict[str, Any]:
        if self._community_ai is None:
            return {"status": "Unavailable", "running": False, "enabled": False, "activity": [], "sent": 0, "failed": 0}
        return self._community_ai.snapshot()

    @Property(QObject,constant=True)
    def trading(self):
        """Desktop-only controls; not registered with AI actions or services."""
        return self._trading

    @Property(bool, constant=True)
    def tradingAvailable(self) -> bool:
        return self._trading is not None

    @Property(bool, constant=True)
    def communityAiAvailable(self) -> bool:
        return self._community_ai is not None

    @Property("QVariantList", notify=projectIntegrationsChanged)
    def projectIntegrations(self) -> list[dict[str, Any]]:
        return self._integrations.snapshots()

    @Slot(str, result=str)
    def addIntegrationProject(self, path: str) -> str:
        try:
            if path.startswith("file:"):
                path = QUrl(path).toLocalFile()
            project = self._integrations.add_project(path)
        except (ValueError, OSError) as exc:
            return str(exc)
        self.refreshDevelopmentProjects()
        self.integrationProjectAdded.emit(project.id)
        return ""

    @Slot(str)
    def startProjectIntegration(self, key: str) -> None:
        if key=='kuberas_lotus':
            if self._trading is not None:
                self._trading.connectProject()
            return
        service = self._integrations.service(key)
        if service is not None and not self._shutting_down:
            threading.Thread(target=service.start, daemon=True).start()

    @Slot(str)
    def refreshProjectIntegration(self, key: str) -> None:
        service = self._integrations.service(key)
        if service is not None and hasattr(service, "refresh") and not self._shutting_down:
            threading.Thread(target=service.refresh, daemon=True).start()

    @Slot()
    def refreshAtlasBusinessReport(self) -> None:
        if self._atlas_market and self._atlas_market.business:
            threading.Thread(target=self._atlas_market.business.refresh, daemon=True).start()

    @Slot(result=str)
    def atlasBusinessReport(self) -> str:
        if self._atlas_market and self._atlas_market.business:
            control = self._atlas_market.business
            return control.report_text()
        return "Atlas business reporting is not configured."

    @Slot(result="QVariantMap")
    def atlasMarketingDashboard(self) -> dict:
        control = getattr(self._atlas_market, "marketing", None)
        return control.dashboard() if control else {"status": "Marketing is not configured.", "metrics": [], "checks": [], "copy": [], "progress": []}

    @Slot(int, result="QVariantMap")
    def adsReportingDashboard(self, days: int) -> dict:
        control = getattr(self._atlas_market, "ads_reporting", None)
        return control.dashboard(days) if control else {"status": "Reporting unavailable", "metrics": [], "campaigns": []}

    @Slot(int, result="QVariantMap")
    def adActivityDashboard(self, days: int) -> dict:
        control = getattr(self._atlas_market, "ad_activity", None)
        return control.dashboard(days) if control else {"accounts": [], "counts": {}, "totalAds": 0, "ready": False}

    @Slot(result="QVariantMap")
    def leadAlertsDashboard(self) -> dict:
        control = getattr(self._atlas_market, "lead_alerts", None)
        return control.dashboard() if control else {"items": [], "unread": 0, "sound": False, "connected": False, "status": "Lead alerts unavailable."}

    @Slot()
    def refreshLeadAlerts(self) -> None:
        control = getattr(self._atlas_market, "lead_alerts", None)
        if control and not self._shutting_down:
            threading.Thread(target=control.refresh, daemon=True).start()

    @Slot(str)
    def acknowledgeLeadAlert(self, identity: str) -> None:
        control = getattr(self._atlas_market, "lead_alerts", None)
        if control: control.acknowledge(identity)

    @Slot(str, str, str, str, str)
    def captureWhatsAppLead(self, name: str, phone: str, note: str, interest: str = "", follow_up: str = "") -> None:
        control = getattr(self._atlas_market, "lead_alerts", None)
        if control and not self._shutting_down:
            threading.Thread(target=control.capture, args=(name, phone, note, interest, follow_up), daemon=True).start()

    @Slot(bool)
    def setLeadAlertSound(self, enabled: bool) -> None:
        control = getattr(self._atlas_market, "lead_alerts", None)
        if control: control.set_sound(enabled)

    @Slot()
    def openAtlasLeads(self) -> None:
        QDesktopServices.openUrl(QUrl("https://atlascrm-c5722.web.app/"))

    @Slot(str, str, int)
    def generateAdSuggestions(self, account: str, identity: str, days: int) -> None:
        control = getattr(self._atlas_market, "ad_activity", None)
        if control and not self._shutting_down:
            threading.Thread(target=control.generate_suggestions, args=(account, identity, days),
                             name="ad-model-analysis", daemon=True).start()

    @Slot(str, str, int, result=str)
    def copyAdSuggestions(self, account: str, identity: str, days: int) -> str:
        control = getattr(self._atlas_market, "ad_activity", None)
        if not control:
            return "Report unavailable."
        from ..integrations.atlas_market.ad_report_view import copy_report
        for group in control.dashboard(days)["accounts"]:
            if group["id"] == account:
                for ad in group["ads"]:
                    if ad["id"] == identity:
                        text = copy_report(ad["suggestions"], ad_name=ad["name"], account=group["name"], period=group["period"])
                        if text:
                            QGuiApplication.clipboard().setText(text)
                            return "Report copied."
        return "Generate a report first."

    @Slot(str, str)
    def openActivityAd(self, account: str, identity: str) -> None:
        from ..integrations.atlas_market.ad_activity import ACCOUNTS
        import re
        if account in ACCOUNTS and re.fullmatch(r"[0-9]{5,30}", identity):
            QDesktopServices.openUrl(QUrl("https://adsmanager.facebook.com/adsmanager/manage/ads?act=" + account + "&selected_ad_ids=" + identity))

    @Slot(int)
    def refreshAdsReporting(self, days: int) -> None:
        activity = getattr(self._atlas_market, "ad_activity", None)
        if activity and not self._shutting_down:
            threading.Thread(target=activity.refresh, args=(days,), daemon=True).start()
        control = getattr(self._atlas_market, "ads_reporting", None)
        if control and not self._shutting_down:
            threading.Thread(target=control.refresh, args=(days,), daemon=True).start()
        partners = getattr(self._atlas_market, "partner_performance", None)
        if partners and not self._shutting_down:
            threading.Thread(target=partners.refresh, args=(days,), daemon=True).start()

    @Slot(int, result="QVariantMap")
    def partnerPerformanceDashboard(self, days: int) -> dict:
        control = getattr(self._atlas_market, "partner_performance", None)
        return control.dashboard(days) if control else {"status": "Collaborator reporting unavailable", "rows": []}

    @Slot(result="QVariantMap")
    def campaignControlDashboard(self) -> dict:
        control = getattr(self._atlas_market, "campaign_control", None)
        return control.dashboard() if control else {"runs": [], "receipts": [], "busy": False}

    @Slot(int, int, result=str)
    def planCampaignRun(self, cents: int, days: int) -> str:
        control = getattr(self._atlas_market, "campaign_control", None)
        if not control:
            return "Campaign controls unavailable."
        try:
            control.plan(cents, days)
            return "Local plan saved. No ad created yet."
        except ValueError as exc:
            return str(exc)
        except Exception:
            return "Could not save the local campaign plan."

    @Slot(str, str, bool)
    def campaignRunAction(self, identity: str, action: str, approved: bool) -> None:
        # Deliberately exposed only through the dedicated review UI, not assistant tools.
        control = getattr(self._atlas_market, "campaign_control", None)
        if not control or self._shutting_down or action not in {"prepare", "publish", "pause", "reconcile"}:
            return
        def run() -> None:
            try:
                if action == "publish": control.publish(identity, approved)
                elif action == "reconcile": control.reconcile(identity, approved)
                elif action == "pause": control.pause(identity)
                else: control.prepare(identity)
            except Exception as exc:
                from ..integrations.atlas_market.campaign_actions import CampaignError
                control.status = str(exc) if isinstance(exc, CampaignError) else "Action unavailable. Inspect Meta before continuing."
            finally:
                self._event.emit("community_ai", None)
        threading.Thread(target=run, daemon=True).start()

    @Slot(str)
    def openCampaignRun(self, identity: str) -> None:
        from ..integrations.atlas_market.ads_reporting import ACCOUNT
        control = getattr(self._atlas_market, "campaign_control", None)
        if not control:
            return
        saved = next((r for r in control.dashboard()["runs"] if r["id"] == identity), None)
        campaign = saved.get("campaign_id", "") if saved else ""
        url = "https://adsmanager.facebook.com/adsmanager/manage/campaigns?act=" + ACCOUNT
        if campaign.isdigit(): url += "&selected_campaign_ids=" + campaign
        QDesktopServices.openUrl(QUrl(url))

    @Slot(str, result=str)
    def saveAdsReportingKey(self, key: str) -> str:
        control = getattr(self._atlas_market, "ads_reporting", None)
        if not control:
            return "Reporting unavailable."
        try:
            control.save_key(key)
            return "Credential saved privately. Refresh to check access."
        except Exception:
            return "Could not save credential. Check the key and local storage."

    @Slot(int, result=str)
    def exportAdsReporting(self, days: int) -> str:
        control = getattr(self._atlas_market, "ads_reporting", None)
        if not control:
            return "Reporting unavailable."
        try:
            partners = getattr(self._atlas_market, "partner_performance", None)
            activity = getattr(self._atlas_market, "ad_activity", None)
            path = control.export(days, collaborators=partners.dashboard(days) if partners else None,
                                  activity=activity.dashboard(days) if activity else None)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            return "Report exported. Use Print / Save as PDF in the opened report."
        except Exception:
            return "No report available to export for this period."

    @Slot()
    def refreshAtlasMarketing(self) -> None:
        control = getattr(self._atlas_market, "marketing", None)
        if control:
            threading.Thread(target=control.refresh, daemon=True).start()

    @Slot(bool)
    def setAtlasMarketingMonitor(self, enabled: bool) -> None:
        control = getattr(self._atlas_market, "marketing", None)
        if control:
            control.set_monitor(enabled)

    @Slot()
    def openAtlasAdsManager(self) -> None:
        QDesktopServices.openUrl(QUrl("https://adsmanager.facebook.com/"))

    @Slot(str, result=str)
    def saveAtlasMarketingPage(self, url: str) -> str:
        control = getattr(self._atlas_market, "marketing", None)
        if not control:
            return "Atlas marketing is not configured."
        try:
            control.store.set_page_url(url.strip())
        except ValueError:
            return "Use an HTTPS facebook.com Page address without query parameters."
        self.projectIntegrationsChanged.emit()
        return "Page saved. Ad account access still needs to be configured."

    @Slot(result="QVariantMap")
    def atlasBusinessDashboard(self) -> dict:
        from ..integrations.atlas_market.report_visual import dashboard_model
        control = self._atlas_market.business if self._atlas_market else None
        model = dashboard_model(control.store.latest() if control else None)
        model["refreshStatus"] = control.status if control else "Business reporting is not configured."
        return model

    @Slot(result=str)
    def exportAtlasBusinessDashboard(self) -> str:
        from ..integrations.atlas_market.report_visual import export_dashboard
        if self._atlas_market and self._atlas_market.business:
            try:
                store = self._atlas_market.business.store
                path = export_dashboard(store.latest(), store.path.parent / "shareholder_reports")
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
                return str(path)
            except Exception:
                self._fail("Could not export the report. Refresh Atlas business data and try again.")
        return ""

    @Slot(str, bool)
    def setAtlasBusinessRule(self, rule: str, enabled: bool) -> None:
        if self._atlas_market and self._atlas_market.business and rule in {"enabled", "bot24h"}:
            self._atlas_market.business.store.configure(**{rule: enabled})
            self.projectIntegrationsChanged.emit()

    @Slot(str)
    def stopProjectIntegration(self, key: str) -> None:
        if key=='kuberas_lotus':
            if self._trading is not None:
                self._trading.disconnectProject()
            return
        service = self._integrations.service(key)
        if service is not None:
            threading.Thread(target=service.stop, daemon=True).start()

    @Slot(str, bool)
    def setProjectIntegrationAutoStart(self, key: str, enabled: bool) -> None:
        service = self._integrations.service(key)
        if service is not None:
            service.set_enabled(enabled)

    @Slot(str)
    def developProjectIntegration(self, key: str) -> None:
        path = self._integrations.project_path(key)
        if path is not None:
            self.addDevelopmentProject(str(path))

    @Slot()
    def startCommunityAi(self) -> None:
        if self._community_ai is not None and not self._shutting_down:
            threading.Thread(target=self._community_ai.start, daemon=True).start()

    @Property("QVariantList", notify=communityAiChanged)
    def facebookReplyApprovals(self) -> list:
        approvals = getattr(getattr(self._community_ai, "bridge", None), "approvals", None)
        pending = approvals.pending() if approvals is not None else []
        return pending if isinstance(pending, list) else []

    @Slot(str, bool)
    def decideFacebookReply(self, key: str, approved: bool) -> None:
        approvals = getattr(getattr(self._community_ai, "bridge", None), "approvals", None)
        if approvals is not None:
            approvals.decide(key, approved)

    @Slot(str, result=bool)
    def copyFacebookReply(self, key: str) -> bool:
        draft = next((item for item in self.facebookReplyApprovals if item.get("id") == key), None)
        if not draft or not isinstance(draft.get("reply"), str):
            return False
        QGuiApplication.clipboard().setText(draft["reply"])
        return True

    @Slot(str, str, result=bool)
    def assignFacebookJourneyStage(self, key: str, stage: str) -> bool:
        approvals = getattr(getattr(self._community_ai, "bridge", None), "approvals", None)
        return approvals.assign_stage(key, stage) if approvals is not None else False

    @Slot(str, result="QVariantMap")
    def facebookFullConversation(self, key: str) -> dict:
        approvals = getattr(getattr(self._community_ai, "bridge", None), "approvals", None)
        return approvals.conversation(key) if approvals is not None else {"ready": False, "messages": [], "status": "Community AI is not connected."}

    @Slot(str,result=bool)
    def refreshFacebookConversation(self, conversation_id: str) -> bool:
        """Refresh only conversations already known to this private workspace."""
        pending=next((r for r in self.facebookReplyApprovals if r.get('conversation_id')==conversation_id),None)
        saved=getattr(self,'_follow_up_histories',{}).get(conversation_id)
        if not pending and not saved:
            return False
        busy=getattr(self,'_facebook_history_busy',set())
        if conversation_id in busy or len(busy)>=2:
            return False
        self._facebook_history_busy=busy;busy.add(conversation_id)
        identity=pending or saved
        def refresh():
            try:
                history=self._community_ai.fetch_conversation_history(conversation_id)
                history={**history,'recipient':identity.get('recipient','Customer'),'page':identity.get('page','Facebook Page')}
                if saved:
                    self._follow_up_histories[conversation_id]=history
            except Exception:
                history={'ready':False,'status':'Could not refresh Facebook messages. The previous snapshot is kept; check the connection and Page permissions.'}
            finally:
                busy.discard(conversation_id)
            self.facebookHistoryRefreshed.emit(conversation_id,history)
        threading.Thread(target=refresh,daemon=True).start()
        return True

    @Slot(str, str, result=bool)
    def copyEditedFacebookReply(self, key: str, text: str) -> bool:
        if not any(item.get("id") == key for item in self.facebookReplyApprovals) or not text.strip() or len(text) > 2000:
            return False
        QGuiApplication.clipboard().setText(text)
        return True

    @Slot(str, result=bool)
    def copyFacebookViewText(self, text: str) -> bool:
        """Copy an explicitly selected viewer snapshot; never approve or send."""
        if not text.strip() or len(text.encode("utf-8")) > 2_000_000:
            return False
        QGuiApplication.clipboard().setText(text)
        return True

    @Slot(result="QVariantMap")
    def atlasRelationshipDashboard(self) -> dict:
        return self.facebookFollowUpDashboard()

    @Slot(int)
    def refreshAtlasRelationships(self, capacity: int = 10) -> None:
        self.refreshFacebookFollowUps(capacity)

    @Slot(result="QVariantMap")
    def facebookFollowUpDashboard(self) -> dict:
        return getattr(self, '_follow_up_report', {'ready':False,'rows':[],'counts':{},'stages':[],
            'status':'Refresh to analyze locally saved Facebook conversations with Atlas CRM.'})

    @Slot(int)
    def refreshFacebookFollowUps(self, capacity: int = 10) -> None:
        if getattr(self,'_follow_up_busy',False):
            return
        self._follow_up_busy=True
        self._follow_up_report={**self.facebookFollowUpDashboard(),'busy':True}
        self.projectIntegrationsChanged.emit()
        def refresh():
            try:
                from ..integrations.atlas_market.follow_up import build_dashboard
                alerts=getattr(self._atlas_market,'lead_alerts',None)
                whatsapp=alerts.research_snapshot() if alerts and hasattr(alerts,'research_snapshot') else {}
                report,histories=build_dashboard(self._community_ai.project,
                    Path(__file__).resolve().parents[3]/'AtlasCRM',capacity=capacity,whatsapp=whatsapp)
                self._follow_up_report=report
                self._follow_up_histories=histories
            except Exception:
                self._follow_up_report={**self.facebookFollowUpDashboard(),'busy':False,'stale':True,
                    'status':'Could not refresh local Atlas analysis. Saved results may be stale. Check the AtlasCRM project, Node.js and Community AI folder.'}
            finally:
                self._follow_up_busy=False
                self.projectIntegrationsChanged.emit()
        threading.Thread(target=refresh,daemon=True).start()

    @Slot(str,result="QVariantMap")
    def facebookFollowUpConversation(self, contact_id: str) -> dict:
        from copy import deepcopy
        return deepcopy(getattr(self,'_follow_up_histories',{}).get(contact_id,
            {'ready':False,'messages':[],'status':'No saved conversation is available.'}))

    @Property('QVariantMap', notify=facebookInboxRequested)
    def facebookInboxSelection(self) -> dict:
        from copy import deepcopy
        return deepcopy(getattr(self,'_facebook_inbox_selection',{}))

    @Slot(str,result=bool)
    def openFacebookContactInbox(self, contact_id: str) -> bool:
        row=next((r for r in self.facebookFollowUpDashboard().get('rows',[])
                  if r.get('id')==contact_id and r.get('channel')=='Messenger'),None)
        if not row:
            return False
        self._facebook_inbox_selection={**row,'contactId':contact_id,'conversation_id':contact_id,
            'id':'','reply':'Latest customer message\n'+str(row.get('incoming') or 'Not available')
            +'\n\nLast recorded Page response\n'+str(row.get('lastPageReply') or 'Not available'),
            'recipient_id':'Saved contact','generation_status':'Saved conversation. A fresh reviewed draft is required to send.'}
        self.facebookInboxRequested.emit()
        return True

    @Slot()
    def clearFacebookInboxSelection(self) -> None:
        self._facebook_inbox_selection={}
        self.facebookInboxRequested.emit()

    @Slot(str, str, result=bool)
    def sendEditedFacebookReply(self, key: str, text: str) -> bool:
        approvals = getattr(getattr(self._community_ai, "bridge", None), "approvals", None)
        return approvals.decide(key, True, reply=text) if approvals is not None else False

    @Slot(str, str, str)
    def regenerateFacebookReply(self, key: str, mode: str, text: str) -> None:
        model_bridge = getattr(self._community_ai, "bridge", None)
        if model_bridge is not None and mode in {"online", "local"}:
            threading.Thread(target=model_bridge.regenerate, args=(key, mode, text), daemon=True).start()

    @Slot()
    def stopCommunityAi(self) -> None:
        if self._community_ai is not None:
            threading.Thread(target=self._community_ai.stop, daemon=True).start()

    @Slot(bool)
    def setCommunityAiAutoStart(self, enabled: bool) -> None:
        if self._community_ai is not None:
            self._community_ai.set_enabled(enabled)

    @Slot()
    def developCommunityAi(self) -> None:
        if self._community_ai is not None:
            self.addDevelopmentProject(str(self._community_ai.project))

    @Property(str, notify=stateChanged)
    def state(self) -> str:
        return self._state

    @Property(float, notify=levelChanged)
    def level(self) -> float:
        return self._level

    @Property(str, notify=statusChanged)
    def statusText(self) -> str:
        return self._status

    @Property(str, notify=errorChanged)
    def errorText(self) -> str:
        return self._error

    @Property(list, notify=messagesChanged)
    def messages(self) -> list[dict[str, str]]:
        return self._messages

    @Property(list, notify=developmentChanged)
    def developmentMessages(self) -> list[dict[str, str]]:
        return self._development_messages

    @Property(list, notify=developmentSessionsChanged)
    def developmentSessions(self) -> list[dict[str, str]]:
        return self._development_sessions

    @Property(list, notify=developmentProjectsChanged)
    def developmentProjects(self) -> list[dict[str, str]]:
        return self._development_projects

    @Property(str, notify=developmentProjectsChanged)
    def selectedDevelopmentProject(self) -> str:
        return self._selected_project_id

    @Property(list, notify=developmentEventsChanged)
    def developmentEvents(self) -> list[dict[str, str]]:
        return self._development_events

    @Property(list, notify=developmentTasksChanged)
    def developmentTasks(self) -> list[dict]:
        return self._development_tasks.list(available_tokens=self._development_available_tokens) if self._development_tasks else []

    @Slot('QVariantMap')
    def updateDevelopmentScreen(self, snapshot: dict) -> None:
        if self._development_screen is not None:
            self._development_screen.update(snapshot)

    @Property(list, notify=developmentTasksChanged)
    def allDevelopmentTasks(self) -> list[dict]:
        return self._development_tasks.list(available_tokens=self._development_available_tokens,
                                            include_archived=True) if self._development_tasks else []

    @Property(list, notify=developmentTasksChanged)
    def archivedDevelopmentTasks(self) -> list[dict]:
        return [task for task in self.allDevelopmentTasks if task['archived_at']]

    @Slot(int)
    def setDevelopmentAvailableTokens(self, tokens: int) -> None:
        self._development_available_tokens = max(0, tokens)
        self.refreshDevelopmentTasks()

    @Slot()
    def refreshDevelopmentTasks(self) -> None:
        if self._development_tasks is not None:
            try:
                tasks = self._development_tasks.list(include_archived=True)
                snapshot = {}
                for task in tasks:
                    sessions = self._development_tasks.sessions(task['id'])
                    latest = sessions[0] if sessions else {}
                    snapshot[task['id']] = (
                        task['title'], task['status'], task['archived_at'], task['updated_at'],
                        task['next_step'], task['verified_results'], latest.get('status'),
                        latest.get('investigated'), latest.get('changes'), latest.get('tests'),
                        latest.get('blockers'), latest.get('result'),
                    )
                previous = self._development_task_snapshot
                if previous is not None and snapshot != previous and self._text_session_id:
                    changed = [task for task in tasks if snapshot[task['id']] != previous.get(task['id'])]
                    if changed:
                        summary = '; '.join(f"{task['title']}: {task['status']} ({task['id'][:8]})"
                                            for task in changed[:5])
                        self._messages = [*self._messages, {
                            'speaker': 'assistant', 'text': f'Development tasks updated: {summary}',
                            'source': 'development_tasks',
                        }]
                        self.messagesChanged.emit()
                self._development_task_snapshot = snapshot
            except Exception as exc:
                self._logger.warning('Development task refresh unavailable: %s', exc)
        self.developmentTasksChanged.emit()

    @Slot(str, result=bool)
    def planTaskForDevelopment(self, task_id: str) -> bool:
        if self._development_tasks is None:
            return False
        task = next((item for item in self._tasks if item['id'] == task_id), None)
        if task is None or task['status'] != 'draft':
            return False
        try:
            record = self._tasks_service.get_task(task_id)
            existing = next((item for item in self.allDevelopmentTasks if item['source_task_id'] == task_id), None)
            if existing:
                self._notice('This task is archived. Use Show archived to restore it.' if existing['archived_at']
                             else 'This task is already in the Development queue.')
                return True
            self._development_tasks.create(
                goal=task['nextAction'] if task['context'] else task['title'],
                project_id=self._selected_project_id,
                source_task_id=task_id,
                source_session_id=str(record.metadata.get('source_session_id', '')),
                source_conversation=task['context'] or task['instructions'],
            )
            self.refreshDevelopmentTasks()
            self._notice('Development idea saved. Approve it before running.')
            return True
        except Exception as exc:
            self._fail(f'Could not plan Development task: {exc}')
            return False

    @Slot(str, str, result=bool)
    def changeDevelopmentTask(self, task_id: str, action: str) -> bool:
        if self._development_tasks is None:
            return False
        try:
            if action == 'pause' and self._active_development_task and self._active_development_task[0] == task_id:
                self.stopDevelopmentRun()
            self._development_tasks.transition(task_id, action)
            self.refreshDevelopmentTasks()
            if action in {'approve', 'resume', 'restore'}:
                QTimer.singleShot(0, self._run_next_development_task)
            return True
        except ValueError as exc:
            self._fail(str(exc))
            return False

    @Slot(str, str, result=bool)
    def renameDevelopmentTask(self, task_id: str, title: str) -> bool:
        if self._development_tasks is None:
            return False
        try:
            self._development_tasks.rename(task_id, title)
            self.refreshDevelopmentTasks()
            return True
        except ValueError as exc:
            self._fail(str(exc))
            return False

    @Slot(str, str, result=bool)
    def verifyDevelopmentTask(self, task_id: str, results: str) -> bool:
        try:
            self._development_tasks.transition(task_id, 'verify', verified_results=results)
            self.refreshDevelopmentTasks()
            QTimer.singleShot(0, self._run_next_development_task)
            return True
        except ValueError as exc:
            self._fail(str(exc))
            return False

    @Slot(str, int)
    def moveDevelopmentTask(self, task_id: str, direction: int) -> None:
        if self._development_tasks:
            self._development_tasks.move(task_id, direction)
            self.refreshDevelopmentTasks()

    @Slot(str, str, int, int, int, int, int, int, str, result=bool)
    def configureDevelopmentTask(self, task_id: str, criteria: str, priority: int, necessity: int,
                                 value: int, urgency: int, effort: int, tokens: int,
                                 dependencies: str) -> bool:
        try:
            self._development_tasks.update(
                task_id, criteria=criteria, priority=priority, necessity=necessity, expected_value=value,
                urgency=urgency, effort=effort, estimated_tokens=tokens,
                dependencies=[item.strip() for item in dependencies.split(',') if item.strip()],
            )
            self.refreshDevelopmentTasks()
            QTimer.singleShot(0, self._run_next_development_task)
            return True
        except ValueError as exc:
            self._fail(str(exc))
            return False

    @Slot(str, result='QVariantList')
    def developmentTaskHistory(self, task_id: str) -> list[dict]:
        return self._development_tasks.sessions(task_id) if self._development_tasks else []

    def _run_next_development_task(self) -> None:
        if self._shutting_down or self._development_tasks is None or self._active_development_task:
            return
        if self._development_busy or self._text_busy or self.voiceActive or self._replay_active or self._tasks_service.is_processing:
            return
        task = self._development_tasks.next_approved(available_tokens=self._development_available_tokens)
        if task is not None:
            self.runDevelopmentTask(task['id'])

    @Slot(str, result=bool)
    def runDevelopmentTask(self, task_id: str) -> bool:
        if self._development_busy or self._text_busy or self.voiceActive or self._tasks_service.is_processing:
            return False
        task = self._development_tasks.get(task_id) if self._development_tasks else None
        if task is None or not next((item for item in self.developmentTasks if item['id'] == task_id), {}).get('eligible'):
            return False
        history = self._development_tasks.sessions(task_id)
        previous = history[0] if history else None
        prompt = development_task_prompt(task, previous)
        try:
            session_id = self._development_tasks.start(task_id, prompt,
                                                        available_tokens=self._development_available_tokens)
        except ValueError as exc:
            self._fail(str(exc))
            return False
        self._active_development_task = (task_id, session_id)
        self.refreshDevelopmentTasks()
        self.newDevelopmentChat()
        self._selected_project_id = task['project_id']
        self.developmentProjectsChanged.emit()
        if self.sendDevelopmentRequest(prompt):
            self._development_task_timer = threading.Timer(780, self._development_cancel.set)
            self._development_task_timer.daemon = True
            self._development_task_timer.start()
            return True
        self._development_tasks.finish(task_id, session_id, result='Could not start Development run.',
                                       success=False, interrupted=True)
        self._active_development_task = None
        self.refreshDevelopmentTasks()
        return False

    @Property(bool, notify=developmentChanged)
    def developmentBusy(self) -> bool:
        return self._development_busy

    @Property(bool, notify=developmentChanged)
    def developmentFullAccess(self) -> bool:
        from ..development.access import full_access_enabled
        return full_access_enabled()

    @Slot(bool, result=bool)
    def setDevelopmentFullAccess(self, enabled: bool) -> bool:
        if self._development_busy:
            return False
        from ..development.access import set_full_access
        try:
            set_full_access(enabled)
        except OSError:
            self._fail("Could not save Development access mode.")
            return False
        self.developmentChanged.emit()
        return True

    @Property(bool, notify=developmentChanged)
    def developmentRecording(self) -> bool:
        return self._dictation is not None and self._dictation.is_active

    @Property(bool, notify=developmentChanged)
    def developmentTranscribing(self) -> bool:
        return self._development_transcribing

    @Slot(result=bool)
    def copyChat(self) -> bool:
        return self._copy_messages(self._messages)

    @Slot(result=bool)
    def copyDevelopmentChat(self) -> bool:
        return self._copy_messages(self._development_messages)

    @staticmethod
    def _copy_messages(messages: list[dict[str, str]]) -> bool:
        if not messages:
            return False
        transcript = "\n\n".join(
            f"{'You' if turn['speaker'] == 'user' else 'Nandi'}: {turn['text']}"
            for turn in messages
        )
        QGuiApplication.clipboard().setText(transcript)
        return True

    @Property(list, notify=sessionsChanged)
    def sessions(self) -> list[dict[str, str]]:
        return self._sessions

    @Property(str, notify=messagesChanged)
    def selectedSessionTitle(self) -> str:
        return next((item["title"] for item in self._sessions
                     if item["id"] == self._selected_session_id), "")

    @Slot(str, result=bool)
    def renameSelectedSession(self, title: str) -> bool:
        session_id = self._selected_session_id
        title = title.strip()
        if not session_id or not any(item["id"] == session_id for item in self._sessions):
            return False
        if not title:
            self._fail("Conversation title cannot be empty.")
            return False
        if self._memory_service is None:
            self._fail("Conversation title storage is unavailable.")
            return False
        try:
            self._memory_service.update_session_title(session_id, title, preserve_title=True)
            self.refreshSessions()
        except Exception as exc:
            self._fail(f"Conversation title could not be saved: {exc}")
            return False
        self.messagesChanged.emit()
        return True

    @Property(bool, notify=messagesChanged)
    def canContinueVoice(self) -> bool:
        return self._selected_session_id is not None

    @Property(list, notify=tasksChanged)
    def tasks(self) -> list[dict[str, str]]:
        return self._tasks

    @Property(list, notify=tasksChanged)
    def archivedTasks(self) -> list[dict[str, str]]:
        return self._archived_tasks

    @Property(list, notify=promptsChanged)
    def prompts(self) -> list[dict[str, str]]:
        return self._prompts

    @Property(list, notify=promptsChanged)
    def archivedPrompts(self) -> list[dict[str, str]]:
        return self._archived_prompts

    @Property(list, notify=memoryChanged)
    def memoryResults(self) -> list[dict[str, str]]:
        return self._memory

    @Property(list, notify=activityChanged)
    def activity(self) -> list[str]:
        return self._activity

    @Property(list, notify=consoleChanged)
    def consoleLines(self) -> list[dict[str, str]]:
        return self._console_lines

    @Property(dict, notify=minimizedDevelopmentStatusChanged)
    def minimizedDevelopmentStatus(self) -> dict[str, str]:
        return self._minimized_development_status

    def _set_minimized_development_status(self, label: str, detail: str = "", tone: str = "running") -> None:
        compact = " ".join(str(detail).split())
        self._minimized_development_status = {
            "label": label, "detail": compact[:67] + ("..." if len(compact) > 67 else ""), "tone": tone,
        }
        self.minimizedDevelopmentStatusChanged.emit()

    @Slot()
    def clearMinimizedDevelopmentStatus(self) -> None:
        self._set_minimized_development_status("", "", "")

    def _show_development_activity(self, event: DevelopmentEvent) -> None:
        details = event.details
        kind = event.kind
        if kind == "command":
            self._set_minimized_development_status("RUNNING COMMAND", details.get("command") or event.summary)
        elif kind == "command_result":
            code = details.get("exit_code")
            self._set_minimized_development_status(
                "COMMAND DONE" if code in (None, 0) else "COMMAND FAILED",
                details.get("command") or event.summary,
                "done" if code in (None, 0) else "error",
            )
        elif kind == "files_changed":
            paths = details.get("paths") or details.get("changed_files") or []
            self._set_minimized_development_status("FILES CHANGED", paths[0] if paths else event.summary)
        elif kind == "error" or kind == "limitation":
            self._set_minimized_development_status("ERROR", event.summary, "error")
        elif kind == "result":
            failed = details.get("success") is False or "failed" in event.summary.lower()
            self._set_minimized_development_status(
                "FAILED" if failed else "COMPLETED", event.summary, "error" if failed else "done",
            )
        elif kind in {"checkpoint", "codex_session", "request", "plan", "activity", "test_result", "assistant_message"}:
            self._set_minimized_development_status("DEVELOPING", event.summary)

    @Slot()
    def clearConsole(self) -> None:
        self._console_lines = []
        self.consoleChanged.emit()

    def _recent_log_lines(self) -> list[dict[str, str]]:
        file_handler = next(
            (handler for handler in self._logger.handlers if isinstance(handler, RotatingFileHandler)),
            None,
        )
        if file_handler is None:
            return []
        try:
            with open(file_handler.baseFilename, encoding="utf-8", errors="replace") as log_file:
                lines = deque(log_file, maxlen=80)
        except OSError:
            return []
        entries = []
        for line in lines:
            parts = line.rstrip().split(" | ", 3)
            if len(parts) == 4:
                entries.append({"time": parts[0][-8:], "level": parts[1], "message": parts[3]})
        return entries

    @Property(list, notify=settingsChanged)
    def microphones(self) -> list[dict[str, Any]]:
        return self._microphones

    @Property(list, notify=providersChanged)
    def aiProviders(self) -> list[dict[str, object]]:
        if self._provider_manager is None:
            return []
        active = self._provider_manager.active_config
        return [{**item.public(self._provider_manager.credentials.has(item.id, item.credential_env)),
                 "active": active is not None and active.id == item.id,
                 "status": self._provider_status.get(item.id, "Not tested")}
                for item in self._provider_manager.list()]

    @Property(str, notify=providersChanged)
    def activeAIProvider(self) -> str:
        active = self._provider_manager.active_config if self._provider_manager else None
        return f"{active.name} / {active.model}" if active else "Legacy automatic (Codex, Ollama, cloud)"

    @Property(str, notify=localModelsChanged)
    def genieMode(self) -> str:
        return self._local_models.mode if self._local_models else "online"

    @Property(str, notify=localModelsChanged)
    def nandiMode(self) -> str:
        return self.genieMode

    @Property(str, notify=localModelsChanged)
    def localModelRoot(self) -> str:
        return str(self._local_models.root) if self._local_models else "E:\\LocalModel"

    @Property(str, notify=localModelsChanged)
    def activeLocalModel(self) -> str:
        return self._local_models.selected_model if self._local_models else ""

    @Property(str, notify=localModelsChanged)
    def localComputeMode(self) -> str:
        return self._local_models.compute_mode if self._local_models else "auto"

    @Slot(str, result=str)
    def setLocalComputeMode(self, mode: str) -> str:
        if self._local_models is None:
            return "Local models are unavailable."
        try:
            self._local_models.set_compute_mode(mode)
            self._local_test = {}
            self.localModelsChanged.emit()
            return ""
        except (OSError, ValueError) as exc:
            return str(exc)

    @Property('QVariantMap', notify=localModelsChanged)
    def localModelState(self) -> dict[str, object]:
        status = ("Downloading" if self._local_cancel is not None else
                  "Loading" if self._local_test.get("error") == "Loading model..." else self._local_snapshot["status"])
        return {**self._local_snapshot, "status": status, "progress": self._local_progress,
                "percent": self._local_percent, "downloading": self._local_cancel is not None,
                "test": self._local_test}

    @Slot(str, result=str)
    def setGenieMode(self, mode: str) -> str:
        if self._local_models is None:
            return "Local models are unavailable."
        try:
            self._local_models.set_mode(mode)
            self.localModelsChanged.emit()
            return ""
        except (OSError, ValueError) as exc:
            return str(exc)

    @Slot(str, result=str)
    def setNandiMode(self, mode: str) -> str:
        return self.setGenieMode(mode)

    @Slot(str, result=str)
    def setNandiMode(self, mode: str) -> str:
        return self.setGenieMode(mode)

    @Slot()
    def refreshLocalModels(self) -> None:
        if self._local_models is None:
            return
        self._local_progress = "Checking Ollama..."
        self.localModelsChanged.emit()

        def work() -> None:
            self._event.emit("local_snapshot", self._local_models.provider.inspect())

        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def installOllama(self) -> None:
        if self._local_models is None:
            return
        self._local_progress = "Checking E: storage for Ollama installation..."
        self.localModelsChanged.emit()

        def work() -> None:
            try:
                self._local_models.provider.install(lambda value: self._event.emit("local_progress", value))
                message = f"Ollama installed. Models: {self._local_models.provider.storage}"
            except Exception as exc:
                message = f"Install failed: {exc}"
            self._event.emit("local_operation_done", (message, self._local_models.provider.inspect()))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str)
    def deleteLocalModel(self, model: str) -> None:
        if self._local_models is None or not model:
            return
        self._local_progress = f"Deleting {model}..."
        self.localModelsChanged.emit()

        def work() -> None:
            try:
                self._local_models.provider.delete(model)
                message = f"Deleted {model} from {self._local_models.provider.storage}"
            except Exception as exc:
                message = f"Delete failed: {exc}"
            self._event.emit("local_operation_done", (message, self._local_models.provider.inspect()))

        threading.Thread(target=work, daemon=True).start()

    @Slot(str, result=str)
    def downloadLocalModel(self, model: str) -> str:
        if self._local_models is None:
            return "Local models are unavailable."
        model = model.strip()
        if not model or any(char.isspace() for char in model):
            return "Enter a valid Ollama model name."
        if self._local_cancel is not None:
            return "A download is already running."
        cancel = threading.Event()
        self._local_cancel = cancel
        self._local_progress = "Starting download..."
        self._local_percent = -1
        self.localModelsChanged.emit()

        def work() -> None:
            snapshot: dict[str, object] = {}
            try:
                self._local_models.provider.pull(model, lambda value: self._event.emit("local_progress", value), cancel)
                snapshot = self._local_models.provider.inspect()
                installed = {str(item.get("name", "")) for item in snapshot.get("models", [])}
                expected = model if ":" in model else f"{model}:latest"
                if expected not in installed:
                    raise RuntimeError(f"Ollama did not report {model} as installed after download.")
                message = f"{model} is ready. Test the model before activation."
            except Exception as exc:
                message = f"Download failed: {exc}"
                if not snapshot:
                    try:
                        snapshot = self._local_models.provider.inspect()
                    except Exception as refresh_exc:
                        snapshot = {"installed": False, "status": "Offline", "models": [],
                                    "storage_verified": False, "error": str(refresh_exc)}
            self._event.emit("local_download_done", (message, snapshot))

        threading.Thread(target=work, daemon=True).start()
        return ""

    @Slot()
    def cancelLocalDownload(self) -> None:
        if self._local_cancel is not None:
            self._local_cancel.set()
            self._local_progress = "Cancelling download..."
            self.localModelsChanged.emit()

    @Slot(str, str)
    def testLocalModel(self, model: str, prompt: str) -> None:
        if self._local_models is None:
            return
        self._local_test = {"ok": False, "response": "", "error": "Loading model...", "seconds": 0}
        self.localModelsChanged.emit()

        def work() -> None:
            result = self._local_models.test_model(model, prompt.strip() or "Say hello in one sentence.")
            self._event.emit("local_test", result)

        threading.Thread(target=work, daemon=True).start()

    @Slot()
    def testOllamaConnection(self) -> None:
        self.refreshLocalModels()

    @Slot(str, result=str)
    def setActiveLocalModel(self, model: str) -> str:
        if self._local_models is None:
            return "Local models are unavailable."
        try:
            self._local_models.set_active(model)
            self.localModelsChanged.emit()
            return ""
        except (OSError, ValueError) as exc:
            return str(exc)

    @Slot()
    def openLocalModelFolder(self) -> None:
        if self._local_models is None:
            return
        path = self._local_models.provider.storage
        if path.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        else:
            self._fail(f"Model folder is unavailable: {path}")

    @Slot(str, str, str, str, str, str, result=str)
    def addAIProvider(self, name: str, kind: str, model: str, base_url: str, credential: str, api_style: str) -> str:
        try:
            assert self._provider_manager is not None
            self._provider_manager.add(name, kind, model, base_url, credential=credential, api_style=api_style)
            self.providersChanged.emit()
            return ""
        except (ValueError, OSError) as exc:
            return str(exc)

    @Slot(str, str, str, str, bool, str, str, result=str)
    def editAIProvider(self, provider_id: str, name: str, model: str, base_url: str,
                       enabled: bool, credential: str, api_style: str) -> str:
        try:
            assert self._provider_manager is not None
            self._provider_manager.edit(provider_id, name=name, model=model, base_url=base_url,
                                        enabled=enabled, credential=credential, api_style=api_style)
            self.providersChanged.emit()
            return ""
        except (KeyError, ValueError, OSError) as exc:
            return "Provider could not be saved." if isinstance(exc, KeyError) else str(exc)

    @Slot(str, result=str)
    def removeAIProvider(self, provider_id: str) -> str:
        try:
            assert self._provider_manager is not None
            self._provider_manager.remove(provider_id)
            self._provider_status.pop(provider_id, None)
            self.providersChanged.emit()
            return ""
        except (KeyError, OSError):
            return "Provider could not be removed."

    @Slot(str, result=str)
    def setActiveAIProvider(self, provider_id: str) -> str:
        try:
            assert self._provider_manager is not None
            self._provider_manager.set_active(provider_id or None)
            self.providersChanged.emit()
            return ""
        except (ValueError, OSError):
            return "Provider is unavailable."

    @Slot(str)
    def testAIProvider(self, provider_id: str) -> None:
        if self._provider_manager is None:
            return
        self._provider_status[provider_id] = "Testing..."
        self.providersChanged.emit()

        def check() -> None:
            try:
                result = self._provider_manager.connection_status(provider_id)
                message = str(result["message"])
            except (KeyError, OSError, ValueError):
                message = "Connection test unavailable"
            self._event.emit("provider_status", (provider_id, message))

        threading.Thread(target=check, daemon=True).start()

    @Property(int, notify=settingsChanged)
    def microphoneIndex(self) -> int:
        return self._microphone_index

    @Property(bool, notify=settingsChanged)
    def microphoneEnabled(self) -> bool:
        return self._microphone_enabled

    @Slot(result=bool)
    def toggleMicrophone(self) -> bool:
        self._microphone_enabled = not self._microphone_enabled
        self._microphone_stream.set_enabled(self._microphone_enabled)
        if not self._microphone_enabled:
            if self._live.is_active:
                self._live.end_conversation()
            if self._recording.is_active:
                self._recording.cancel_recording()
            if self._dictation is not None and self._dictation.is_active:
                self._dictation.cancel()
            self._set_level(0.0)
            self._set_state("IDLE", "Microphone off")
        else:
            self._set_state("IDLE", "Ready")
        self.settingsChanged.emit()
        self.stateChanged.emit()
        self._notice("Microphone on" if self._microphone_enabled else "Microphone off")
        return self._microphone_enabled

    @Property(str, notify=settingsChanged)
    def language(self) -> str:
        return self._language

    @Property(bool, notify=stateChanged)
    def voiceActive(self) -> bool:
        return self._live.is_active or self._recording.is_active or self.developmentRecording

    @Property(bool, notify=stateChanged)
    def recordingActive(self) -> bool:
        return self._recording.is_active

    @Property(bool, notify=statusChanged)
    def voiceListening(self) -> bool:
        return self._live.is_active and self._status == "Listening"

    def _set_state(self, state: str, status: str | None = None) -> None:
        if self._state != state:
            self._state = state
            self.stateChanged.emit()
        if status is not None and self._status != status:
            self._status = status
            self.statusChanged.emit()
            self._logger.info("Assistant status: %s", status)
        if state not in {"LISTENING", "SPEAKING"}:
            self._set_level(0.0)

    def _set_level(self, level: float) -> None:
        value = max(0.0, min(1.0, float(level)))
        if abs(value - self._level) >= 0.015:
            self._level = value
            self.levelChanged.emit()

    def _notice(self, message: str) -> None:
        self._activity = ([message] + self._activity)[:40]
        self.activityChanged.emit()
        self._logger.info(message)

    def _fail(self, message: str, *, status: str = "Something went wrong") -> None:
        self._error = message
        self.errorChanged.emit()
        self._notice(message)
        self._set_state("ERROR", status)

    def _callbacks(self) -> ConversationCallbacks:
        return ConversationCallbacks(
            on_session_started=lambda value: self._event.emit("session_started", value),
            on_session_ended=lambda value: self._event.emit("session_ended", value),
            on_status_changed=lambda value: self._event.emit("voice_status", value),
            on_user_turn=lambda value: self._event.emit("user_turn", value),
            on_assistant_turn=lambda turn, source: self._event.emit("assistant_turn", (turn, source)),
            on_error=lambda value: self._event.emit("error", value),
        )

    @Slot(result=bool)
    def toggleVoice(self) -> bool:
        if self._live.is_active:
            self._live.end_conversation()
            self._set_state("THINKING", "Finishing conversation")
            return True
        if not self._microphone_enabled:
            return False
        if self._recording.is_active or self.developmentRecording or self._read_aloud_busy or self._replay_active or self._text_busy or self._tasks_service.is_processing:
            self._fail("Genie is busy with another request.")
            return False
        resume_id = self._selected_session_id if self.canContinueVoice else None
        try:
            session_id = self._live.start_conversation(
                language_preference=self._language,
                input_device_index=None if self._microphone_index < 0 else self._microphone_index,
                callbacks=self._callbacks(),
                session_id=resume_id,
            )
        except Exception as exc:
            self._fail(f"Microphone could not start: {exc}")
            return False
        self._active_session_id = session_id
        self._selected_session_id = session_id
        self._text_session_id = session_id
        if resume_id is None:
            self._messages = []
        self.messagesChanged.emit()
        self._set_state("LISTENING", "Listening")
        self._notice("Voice conversation continued" if resume_id else "Voice conversation started")
        return True

    @Slot(result=bool)
    def sendVoiceTurn(self) -> bool:
        if not self.voiceListening:
            return False
        if self._live.finish_turn():
            self._set_state("THINKING", "Sending voice")
            return True
        return False

    @Slot(result=bool)
    def toggleRecording(self) -> bool:
        if self._recording.is_active:
            self._recording.stop_recording()
            self._set_state("THINKING", "Processing recording")
            return True
        if not self._microphone_enabled:
            return False
        if self._live.is_active or self.developmentRecording or self._read_aloud_busy or self._replay_active or self._text_busy or self._tasks_service.is_processing:
            self._fail("Genie is busy with another request.")
            return False
        try:
            session_id = self._recording.start_recording(
                language_preference=self._language,
                input_device_index=None if self._microphone_index < 0 else self._microphone_index,
                callbacks=self._callbacks(),
            )
        except Exception as exc:
            self._fail(f"Recording could not start: {exc}")
            return False
        self._active_session_id = session_id
        self._selected_session_id = session_id
        self._messages = []
        self.messagesChanged.emit()
        self._set_state("LISTENING", "Recording")
        self._notice("Recording started")
        return True

    @Property(bool, notify=browserCircleChanged)
    def browserCircleActive(self) -> bool:
        return self._browser_circle_active

    @Slot(bool)
    def setBrowserCircleActive(self, active: bool) -> None:
        self._browser_circle_active = active
        self.browserCircleChanged.emit()

    @Slot()
    def restoreBrowserWindow(self) -> None:
        self.setBrowserCircleActive(False)
        self.browserWindowRequested.emit()

    @Property("QVariantList", notify=browserLinksChanged)
    def browserLinks(self):
        return self._browser_links

    @Slot(str, str, result=bool)
    def saveBrowserLink(self, url: str, label: str) -> bool:
        from urllib.parse import urlsplit

        try:
            parsed = urlsplit(url if "://" in url else "//" + url)
            parsed.port
            if parsed.scheme not in {"", "http", "https"} or not parsed.hostname or "." not in parsed.hostname or parsed.username or parsed.password or any(c.isspace() for c in url):
                return False
        except ValueError:
            return False
        previous = next((item for item in self._browser_links if item["url"] == url), None)
        name = label.strip() or (previous["label"] if previous else parsed.hostname)
        links = [{**(previous or {}), "url": url, "label": name}] + [item for item in self._browser_links if item["url"] != url]
        return self._write_browser_links(links)

    def _write_browser_links(self, links):
        try:
            self._browser_links_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._browser_links_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(links, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self._browser_links_path)
        except OSError:
            self._fail("Could not save the browser link.")
            return False
        self._browser_links = links
        self.browserLinksChanged.emit()
        return True

    @Slot(str)
    def sendBrowserRequest(self, message: str) -> None:
        mode = self.genieMode

        def work():
            try:
                if re.fullmatch(r"(?:please\s+)?(?:find and save|collect|save)\s+(?:all\s+)?(?:the\s+)?links(?:\s+(?:on|from)\s+(?:this|the current) page)?[.!]?", message.strip(), re.I):
                    self._event.emit("browser_links_collected", self._browser_workspace.collect_links())
                    return
                if message == "close browser":
                    self._browser_workspace.close()
                    answer = "Tor Browser closed."
                elif not message:
                    answer = self._browser_workspace.open()
                else:
                    if mode == "local":
                        provider = self._local_models.llm_provider(self._logger) if self._local_models else None
                    else:
                        from ..llm.codex_provider import CodexCLIProvider
                        provider = CodexCLIProvider(logger=self._logger)
                    if message.strip().casefold().rstrip(".!?") == "summarize and save this page":
                        driver = self._browser_workspace.driver
                        if driver is None or provider is None:
                            answer = "Open a page and select a working model first."
                        else:
                            url, title = driver.current_url, driver.title
                            answer = self._browser_workspace.reply(
                                "Summarize the purpose of this page in two short sentences. Omit link lists.",
                                provider, self._language)
                            self._event.emit("browser_summary_saved", (url, title, answer))
                            return
                    else:
                        answer = self._browser_workspace.reply(message, provider, self._language)
            except Exception as exc:
                from ..tor_browser.launcher import LaunchError
                answer = str(exc) if isinstance(exc, LaunchError) else "The browser request failed. Check that Tor Browser is connected and the page is open."
            self.browserReply.emit(answer)

        threading.Thread(target=work, name="nandi-browser", daemon=True).start()

    @Slot(result=bool)
    def toggleBrowserRecording(self) -> bool:
        if getattr(self, "_browser_recording", False):
            self._dictation.stop()
            self._browser_recording = False
            return False
        if (not self._dictation or not self._microphone_enabled or self._dictation.is_active
                or self.voiceActive or self._text_busy or self._read_aloud_busy or self._development_transcribing):
            self.browserTranscript.emit("")
            return False
        try:
            self._dictation.start(
                language_preference=self._language,
                input_device_index=None if self._microphone_index < 0 else self._microphone_index,
                on_finished=lambda text, error: self.browserTranscript.emit(str(text or "") if not error else ""),
            )
        except Exception:
            self.browserTranscript.emit("")
            return False
        self._browser_recording = True
        return True

    @Slot(result=bool)
    def toggleDevelopmentRecording(self) -> bool:
        if self._dictation is None:
            self._fail("Voice input is unavailable.")
            return False
        if self._development_transcribing:
            return False
        if not self._microphone_enabled:
            return False
        if self.developmentRecording:
            self._dictation.stop()
            self._development_transcribing = True
            self.developmentChanged.emit()
            self._set_state("THINKING", "Transcribing")
            return True
        if self._live.is_active or self._recording.is_active or self._read_aloud_busy or self._replay_active or self._text_busy or self._tasks_service.is_processing:
            self._fail("Genie is busy with another request.")
            return False
        try:
            self._dictation.start(
                language_preference=self._language,
                input_device_index=None if self._microphone_index < 0 else self._microphone_index,
                on_finished=lambda text, error: self._event.emit("dictation_done", (text, error)),
            )
        except Exception as exc:
            self._fail(f"Microphone could not start: {exc}")
            return False
        self.developmentChanged.emit()
        self.stateChanged.emit()
        self._set_state("LISTENING", "Recording development request")
        return True

    @Slot()
    def openDevelopmentRecordingFolder(self) -> None:
        store = getattr(self._dictation, "debug_store", None)
        if store is None:
            self._fail("Development recordings are unavailable.")
            return
        store.directory.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(store.directory)))

    @Slot(str)
    def playDevelopmentRecording(self, kind: str) -> None:
        store = getattr(self._dictation, "debug_store", None)
        path = store.latest(kind) if store and kind in {"raw", "prepared"} else None
        if path is None:
            self._fail(f"No {kind} development recording is available.")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    @Property(bool, notify=readAloudChanged)
    def readAloudBusy(self) -> bool:
        return self._read_aloud_busy

    @Property(bool, notify=replayChanged)
    def replayActive(self) -> bool:
        return self._replay_active

    @Slot(str, bool, result=bool)
    def replaySession(self, session_id: str, with_audio: bool) -> bool:
        if (self._replay_active or self._read_aloud_busy or self.voiceActive
                or self._text_busy or self._development_busy or self._tasks_service.is_processing):
            return False
        if not any(item["id"] == session_id for item in self._sessions):
            return False
        try:
            turns = self._search.get_session_turns(session_id)
        except Exception as exc:
            self._fail(f"Conversation replay could not load: {exc}")
            return False
        if not turns:
            return False
        self._replay_turns = [
            {**self._turn_data(turn), "language": str(getattr(turn, "language", "en"))}
            for turn in turns
        ]
        self._replay_index = 0
        self._replay_session_id = session_id
        self._replay_with_audio = with_audio
        self._replay_token += 1
        self._replay_active = True
        self._selected_session_id = session_id
        self._text_session_id = session_id
        self._messages = []
        self.messagesChanged.emit()
        self.replayChanged.emit()
        self._advance_replay()
        return True

    @Slot()
    def stopReplay(self) -> None:
        if not self._replay_active:
            return
        session_id = self._replay_session_id
        self._replay_active = False
        self._replay_token += 1
        self._replay_timer.stop()
        self._replay_turns = []
        self._replay_session_id = None
        self.replayChanged.emit()
        if session_id:
            self._load_messages(session_id)

    def _advance_replay(self) -> None:
        if not self._replay_active:
            return
        if self._replay_index >= len(self._replay_turns):
            self.stopReplay()
            return
        turn = self._replay_turns[self._replay_index]
        self._replay_index += 1
        self._messages = [*self._messages, turn]
        self.messagesChanged.emit()
        if not self._replay_with_audio or not turn["text"].strip():
            self._replay_timer.start(900)
            return
        self._read_aloud_busy = True
        self.readAloudChanged.emit()
        token = self._replay_token

        def speak() -> None:
            error = None
            try:
                self._speaker.speak(turn["text"], language=turn["language"])
            except Exception as exc:
                error = str(exc)
            self._event.emit("replay_spoken", (token, error))

        threading.Thread(target=speak, name="genie-history-replay", daemon=True).start()

    @Slot(str, result=bool)
    def readBrowserReply(self, message: str) -> bool:
        if self._read_aloud_busy:
            return False
        cancellation = threading.Event()
        started = self._read_message_aloud(message, cancellation)
        if started:
            self._browser_speech_cancel = cancellation
        return started

    @Slot()
    def stopBrowserReply(self) -> None:
        cancellation = getattr(self, "_browser_speech_cancel", None)
        if cancellation is not None:
            cancellation.set()

    @Slot(str, result=bool)
    def readMessageAloud(self, message: str) -> bool:
        return self._read_message_aloud(message)

    def _read_message_aloud(self, message: str, cancellation: threading.Event | None = None) -> bool:
        text = message.strip()
        if not text or self._read_aloud_busy or self._replay_active or self.voiceActive or self.developmentRecording:
            return False
        self._read_aloud_busy = True
        self.readAloudChanged.emit()
        language = "bn" if contains_bengali_script(text) else "en"

        def work() -> None:
            error = None
            try:
                if cancellation is None:
                    self._speaker.speak(text, language=language)
                else:
                    for sentence in re.split(r"(?<=[.!?।])\s+|\n+", text):
                        if cancellation.is_set():
                            break
                        if sentence.strip():
                            self._speaker.speak(sentence, language=language)
            except Exception as exc:
                error = str(exc)
            self._event.emit("read_aloud_done", error)

        threading.Thread(target=work, name="genie-read-message", daemon=True).start()
        return True

    @Slot(bool, result=bool)
    def readLatestReplyAloud(self, development: bool) -> bool:
        messages = self._development_messages if development else self._messages
        reply = next((item["text"] for item in reversed(messages)
                      if item["speaker"] == "assistant" and item["text"].strip()), None)
        return self.readMessageAloud(reply) if reply is not None else False

    @Slot(str, result=bool)
    def sendMessage(self, message: str) -> bool:
        text = message.strip()
        if not text:
            return False
        if self.voiceActive or self._replay_active or self._text_busy or self._tasks_service.is_processing:
            self._fail("Finish the current voice or queued task first.")
            return False
        self._text_busy = True
        self._pending_chat_text = text
        model_mode = self.genieMode
        self._set_state("THINKING", "Thinking")
        self._messages = [*self._messages, {"speaker": "user", "text": text, "source": "text"}]
        self.messagesChanged.emit()

        def work() -> None:
            try:
                result = self._text.send_message(
                    text=text, language_preference=self._language, session_id=self._text_session_id,
                    model_mode=model_mode,
                )
                self._event.emit("chat_done", result)
            except Exception as exc:
                self._event.emit("chat_error", f"Chat failed: {exc}")

        threading.Thread(target=work, name="genie-qt-chat", daemon=True).start()
        return True

    @Slot(str, result=bool)
    def sendDevelopmentRequest(self, request: str) -> bool:
        text = request.strip()
        if not text:
            return False
        if self._development_busy:
            self._development_followups.append(text)
            self._development_messages = [*self._development_messages, {
                "speaker": "assistant", "text": "Queued for after this run: " + text,
                "source": "development_progress",
            }]
            self.developmentChanged.emit()
            return True
        if self.voiceActive or self._replay_active or self._text_busy or self._tasks_service.is_processing:
            self._fail("Finish the current voice or queued task first.")
            return False
        self._text_busy = True
        self._development_busy = True
        self._development_events = [*self._development_events[-199:], {
            "kind": "request", "summary": "Starting Development request for " + next(
                (item["name"] for item in self._development_projects if item["id"] == self._selected_project_id),
                "selected project"), "detail": "Preparing project context and starting Codex",
            "time": datetime.now().strftime("%H:%M:%S"),
        }]
        self.developmentEventsChanged.emit()
        self._set_minimized_development_status("DEVELOPING", "Starting Development run")
        cancel_event = threading.Event()
        self._development_cancel = cancel_event
        self._development_messages = [
            *self._development_messages, {"speaker": "user", "text": text, "source": "development"},
        ]
        self.developmentChanged.emit()
        self._set_state("THINKING", "Developing")

        def work() -> None:
            try:
                result = self._text.send_message(
                    text=text, language_preference=self._language,
                    session_id=self._development_session_id,
                    session_metadata={"conversation_mode": "development"},
                    user_source_type="development", development_mode=True,
                    project_id=self._selected_project_id,
                    on_development_event=lambda event: self._event.emit("development_activity", event),
                    cancel_event=cancel_event,
                )
                self._event.emit("development_done", result)
            except Exception as exc:
                self._event.emit("development_error", f"Development failed: {exc}")

        threading.Thread(target=work, name="genie-qt-development", daemon=True).start()
        return True

    def _send_next_development_followup(self) -> None:
        if self._development_followups and not self._development_busy and not self._shutting_down:
            text = self._development_followups[0]
            if self.sendDevelopmentRequest(text):
                self._development_followups.pop(0)

    @Slot(result=str)
    def captureDevelopmentScreenshot(self) -> str:
        window = QGuiApplication.focusWindow()
        screen = window.screen() if window is not None else QGuiApplication.primaryScreen()
        if screen is None:
            self._fail("No screen is available for a screenshot.")
            return ""
        image = screen.grabWindow(0)
        if image.isNull():
            self._fail("Could not capture the screen.")
            return ""
        folder = self._root / "data" / "screenshots"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"screenshot-{datetime.now():%Y%m%d-%H%M%S}-{uuid4().hex[:8]}.png"
            if not image.save(str(path), "PNG"):
                raise OSError("PNG image could not be saved")
        except OSError as exc:
            self._fail(f"Could not save screenshot: {exc}")
            return ""
        return str(path)

    @Slot()
    def stopDevelopmentRun(self) -> None:
        self._development_followups.clear()
        if self._development_busy and self._development_cancel is not None:
            self._development_cancel.set()
            self._set_state("THINKING", "Stopping development run")
            self.developmentChanged.emit()

    @Slot()
    def newDevelopmentChat(self) -> None:
        if self._text_busy or self.developmentRecording:
            return
        if self._development_session_id:
            self._text.end_session(self._development_session_id)
        self._development_session_id = None
        self._development_messages = []
        self._development_events = []
        self.developmentChanged.emit()
        self.developmentEventsChanged.emit()
        self.refreshSessions()

    @Slot(str)
    def selectDevelopmentSession(self, session_id: str) -> None:
        if self._text_busy or self.voiceActive:
            return
        if not any(item["id"] == session_id for item in self._development_sessions):
            return
        self._development_session_id = session_id
        selected = next(item for item in self._development_sessions if item["id"] == session_id)
        self._selected_project_id = selected.get("project_id", "genie")
        self._save_development_project()
        self.developmentProjectsChanged.emit()
        self.projectIntegrationsChanged.emit()
        self._development_messages = [
            self._turn_data(turn) for turn in self._search.get_session_turns(session_id)
        ]
        self.developmentChanged.emit()
        self._load_development_events(session_id)

    @Slot()
    def refreshDevelopmentProjects(self) -> None:
        if self._development_store is None:
            return
        self._development_projects = [
            {"id": project.id, "name": project.name, "path": str(project.path)}
            for project in self._development_store.list_projects()
        ]
        self.developmentProjectsChanged.emit()
        self.projectIntegrationsChanged.emit()

    def _restore_development_project(self) -> str:
        store = self._development_store
        if store is None:
            return "genie"
        try:
            saved = json.loads((store.database_path.parent / "development_ui.json").read_text(encoding="utf-8"))
            selected = str(saved.get("selected_project_id", ""))
            if store.get_project(selected) is not None:
                return selected
        except (OSError, ValueError, AttributeError):
            pass
        if getattr(store, "allowed_roots", None) is not None:
            partner = next((project for project in store.list_projects() if project.name == "KamaSutra"), None)
            if partner is not None:
                return partner.id
        return "genie"

    def _save_development_project(self) -> None:
        if self._development_store is None:
            return
        try:
            path = self._development_store.database_path.parent / "development_ui.json"
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"selected_project_id": self._selected_project_id}), encoding="utf-8")
            temporary.replace(path)
        except OSError:
            self._logger.warning("Could not save the selected Development project.")

    @Slot(str, result=bool)
    def addDevelopmentProject(self, path: str) -> bool:
        if self._development_store is None or self._development_busy:
            return False
        try:
            project = self._development_store.add_project(Path(path))
        except ValueError as exc:
            self._fail(str(exc))
            return False
        self.refreshDevelopmentProjects()
        self.selectDevelopmentProject(project.id)
        return True

    @Slot(str, result=bool)
    def removeDevelopmentProject(self, project_id: str) -> bool:
        if (self._development_store is None or self._development_busy or self._text_busy
                or self.voiceActive or self.developmentRecording or self._replay_active
                or self._tasks_service.is_processing or project_id == "genie"):
            return False
        if self._development_store.get_project(project_id) is None:
            return False
        if project_id == self._selected_project_id:
            self.newDevelopmentChat()
            self._selected_project_id = "genie"
        if not self._development_store.remove_project(project_id):
            return False
        self.refreshDevelopmentProjects()
        self.developmentChanged.emit()
        return True

    @Slot(str)
    def selectDevelopmentProject(self, project_id: str) -> None:
        if self._development_busy or self.developmentRecording or not any(item["id"] == project_id for item in self._development_projects):
            return
        if project_id == self._selected_project_id:
            return
        self.newDevelopmentChat()
        self._selected_project_id = project_id
        self._save_development_project()
        self.developmentProjectsChanged.emit()

    def _load_development_events(self, session_id: str) -> None:
        events = self._development_store.recent_events(session_id) if self._development_store else ()
        self._development_events = [self._event_data(event) for event in events]
        self.developmentEventsChanged.emit()

    @staticmethod
    def _event_data(event: DevelopmentEvent) -> dict[str, str]:
        details = event.details
        detail = details.get("output") or details.get("command") or details.get("paths") or details.get("path") or ""
        if isinstance(detail, list):
            detail = "\n".join(str(value) for value in detail)
        return {
            "kind": event.kind, "summary": event.summary, "detail": str(detail),
            "time": event.created_at.astimezone().strftime("%H:%M:%S"),
        }

    @Slot()
    def newChat(self) -> None:
        if self.voiceActive or self._text_busy:
            self._fail("Finish the current conversation first.")
            return
        self.stopReplay()
        if self._text_session_id:
            self._text.end_session(self._text_session_id)
        self._text_session_id = None
        self._selected_session_id = None
        self._messages = []
        self.messagesChanged.emit()
        self.refreshSessions()
        self._set_state("IDLE", "Ready")

    @Slot(str)
    def selectSession(self, session_id: str) -> None:
        if self.voiceActive or self._text_busy:
            return
        self.stopReplay()
        self._selected_session_id = session_id
        self._text_session_id = session_id
        self._load_messages(session_id)

    def _load_messages(self, session_id: str) -> None:
        turns = self._search.get_session_turns(session_id)
        self._messages = [self._turn_data(turn) for turn in turns]
        self.messagesChanged.emit()

    @Slot(int, result="QVariantMap")
    def conversationTaskDraft(self, message_index: int) -> dict[str, object]:
        if self._text_busy or self.voiceActive or not self._messages:
            return {}
        if message_index < -1 or message_index >= len(self._messages):
            return {}
        selected = self._messages[message_index] if message_index >= 0 else None
        user_turn = next((item for item in reversed(self._messages)
                          if item["speaker"] == "user" and item["text"].strip()), None)
        action_turn = selected if selected and selected["speaker"] == "user" else user_turn
        if action_turn is None:
            action_turn = selected or self._messages[-1]
        action = action_turn["text"].strip()
        if not action:
            return {}
        context = "\n".join(
            f"{'Nandi' if item['speaker'] == 'assistant' else 'You'}: {item['text']}"
            for item in self._messages if item["text"].strip()
        )
        return {
            "title": " ".join(action.split())[:72].rstrip(),
            "nextAction": action,
            "context": context,
            "sourceSessionId": self._selected_session_id or self._text_session_id or "",
            "sourceMessageIndex": message_index,
        }

    @Slot(str, str, str, str, int, result=bool)
    def saveConversationTask(self, title: str, next_action: str, context: str,
                             source_session_id: str, message_index: int) -> bool:
        if not next_action.strip():
            return False
        instructions = f"Next action:\n{next_action.strip()}"
        if context.strip():
            instructions += f"\n\nConversation context:\n{context.strip()}"
        metadata: dict[str, object] = {"task_origin": "conversation"}
        if source_session_id:
            metadata["source_session_id"] = source_session_id
        if message_index >= 0:
            metadata["source_message_index"] = message_index
        try:
            submission = self._tasks_service.submit_task(
                title=title, instructions_text=instructions,
                language_preference=self._language, task_type="conversation_followup",
                metadata=metadata, start_immediately=False,
            )
            self._notice(f"Task saved: {submission.task.title}")
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Conversation task could not be saved: {exc}")
            return False

    @Slot(int, result=bool)
    def saveChatMessageAsTask(self, message_index: int) -> bool:
        source_session_id = self._selected_session_id or self._text_session_id
        if self._text_busy or self.voiceActive or source_session_id is None:
            return False
        if message_index < 0 or message_index >= len(self._messages):
            return False
        selected = self._messages[message_index]
        observation = selected["text"].strip()
        if not observation:
            return False
        conversation = "\n".join(
            f"{'Nandi' if item['speaker'] == 'assistant' else 'You'}: {item['text']}"
            for item in self._messages
        )
        title = " ".join(observation.split())[:72].rstrip()
        instructions = (
            "Develop the selected conversation observation into a useful result. "
            "Use the conversation for context, and address the selected observation directly.\n\n"
            f"Selected observation:\n{observation}\n\nFull chat:\n{conversation}"
        )
        try:
            submission = self._tasks_service.submit_task(
                title=title, instructions_text=instructions,
                language_preference=self._language, task_type="conversation_followup",
                metadata={"source_session_id": source_session_id,
                          "source_message_index": message_index},
                start_immediately=False,
            )
            self._notice(f"Task saved: {submission.task.title}")
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Conversation task could not be saved: {exc}")
            return False

    @staticmethod
    def _turn_data(turn: Any, source: str | None = None) -> dict[str, str]:
        metadata = getattr(turn, "metadata", {}) or {}
        response_source = source or str(metadata.get("response_source", getattr(turn, "source_type", "")))
        model_used = str(metadata.get("model_used") or "")
        provider = "Codex CLI" if model_used == "codex-cli" else model_used
        if not provider and response_source in {"memory", "evolution"}:
            provider = response_source.title()
        return {
            "speaker": str(getattr(turn, "speaker", "assistant")), "text": str(turn.text),
            "source": response_source, "provider": provider,
        }

    @Slot()
    def refreshSessions(self) -> None:
        try:
            sessions = self._search.recent_sessions(limit=120)
            snapshot = [
                {"id": session.id, "title": session.title,
                 "date": session.started_at.astimezone().strftime("%b %d, %H:%M"),
                 "mode": session.metadata.get("conversation_mode", "text"),
                 "project_id": str(session.metadata.get("project_id", "genie"))}
                for session in sessions
            ]
            self._sessions = [item for item in snapshot if item["mode"] not in {"development", "task_queue"}][:40]
            self._development_sessions = [item for item in snapshot if item["mode"] == "development"][:40]
            self.sessionsChanged.emit()
            self.developmentSessionsChanged.emit()
            if self._selected_session_id:
                self.messagesChanged.emit()
        except Exception as exc:
            self._fail(f"Conversation history could not load: {exc}")

    @Slot()
    def refreshTasks(self) -> None:
        try:
            tasks = self._search.recent_tasks(limit=80)
            archived_tasks = self._search.recent_tasks(limit=80, archived=True)

            def snapshot_task(task):
                return {"id": task.id, "title": task.title, "status": task.status,
                        "instructions": task.instructions_text,
                        "nextAction": self._task_edit_fields(task.instructions_text)[0],
                        "context": self._task_edit_fields(task.instructions_text)[1],
                        "summary": task.result_summary or task.error_message or task.instructions_text,
                        "date": task.created_at.astimezone().strftime("%b %d, %H:%M")}

            snapshot = [snapshot_task(task) for task in tasks]
            archived_snapshot = [snapshot_task(task) for task in archived_tasks]
            if snapshot != self._tasks or archived_snapshot != self._archived_tasks:
                self._tasks = snapshot
                self._archived_tasks = archived_snapshot
                self.tasksChanged.emit()
                self.refreshSessions()
        except Exception as exc:
            self._fail(f"Tasks could not load: {exc}")

    @staticmethod
    def _task_edit_fields(instructions: str) -> tuple[str, str]:
        prefix = "Next action:\n"
        separator = "\n\nConversation context:\n"
        if not instructions.startswith(prefix):
            return instructions, ""
        action, _, context = instructions[len(prefix):].partition(separator)
        return action, context

    @Slot(str, str, result=bool)
    def queueTask(self, title: str, instructions: str) -> bool:
        if not instructions.strip():
            return False
        try:
            submission = self._tasks_service.submit_task(
                title=title, instructions_text=instructions,
                language_preference=self._language, task_type="structured_prompt",
            )
            self._notice(f"Task queued: {submission.task.title}")
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Task could not be queued: {exc}")
            return False

    @Slot(str, str, result=bool)
    def saveTask(self, title: str, instructions: str) -> bool:
        if not instructions.strip():
            return False
        try:
            submission = self._tasks_service.submit_task(
                title=title, instructions_text=instructions,
                language_preference=self._language, task_type="structured_prompt",
                start_immediately=False,
            )
            self._notice(f"Task saved: {submission.task.title}")
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Task could not be saved: {exc}")
            return False

    @Slot(str, str, str, str, result=bool)
    def editTask(self, task_id: str, title: str, next_action: str, context: str) -> bool:
        if not title.strip() or not next_action.strip():
            return False
        try:
            current = next((item for item in self._tasks if item["id"] == task_id), None)
            if current is None or current["status"] != "draft":
                self._fail("Only saved tasks can be edited.")
                return False
            instructions = f"Next action:\n{next_action.strip()}"
            if context.strip():
                instructions += f"\n\nConversation context:\n{context.strip()}"
            updated = self._tasks_service.edit_task(
                task_id, title=title, instructions_text=instructions,
            )
            self._notice(f"Task updated: {updated.title}")
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Task could not be edited: {exc}")
            return False

    @Slot(str)
    def runTask(self, task_id: str) -> None:
        try:
            self._tasks_service.run_task(task_id)
            self.refreshTasks()
        except Exception as exc:
            self._fail(f"Task could not be started: {exc}")

    @Slot()
    def runAllSavedTasks(self) -> None:
        try:
            count = self._tasks_service.run_all_saved_tasks()
            self._notice(f"Queued {count} saved task(s).")
            self.refreshTasks()
        except Exception as exc:
            self._fail(f"Saved tasks could not be started: {exc}")

    @Slot(str, result=bool)
    def copyTask(self, task_id: str) -> bool:
        task = next((item for item in self._tasks if item["id"] == task_id), None)
        if task is None:
            return False
        text = f"{task['title']}\n\n{task['instructions']}"
        if task["status"] in {"completed", "failed"}:
            text += f"\n\nStatus: {task['status']}\nResult: {task['summary']}"
        QGuiApplication.clipboard().setText(text)
        return True

    @Slot(str)
    def cancelTask(self, task_id: str) -> None:
        try:
            self._tasks_service.cancel_task(task_id)
            self.refreshTasks()
        except Exception as exc:
            self._fail(f"Task could not be cancelled: {exc}")

    @Slot(str, result=bool)
    def archiveTask(self, task_id: str) -> bool:
        try:
            self._tasks_service.archive_task(task_id)
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Task could not be archived: {exc}")
            return False

    @Slot(str, result=bool)
    def restoreTask(self, task_id: str) -> bool:
        try:
            self._tasks_service.restore_task(task_id)
            self.refreshTasks()
            return True
        except Exception as exc:
            self._fail(f"Task could not be restored: {exc}")
            return False

    @Slot(str)
    def searchMemory(self, query: str) -> None:
        phrase = query.strip()
        if not phrase:
            self._memory = []
            self.memoryChanged.emit()
            return
        try:
            knowledge = self._search.search_knowledge(phrase, limit=12)
            turns = self._search.search_turns(phrase, limit=12)
            self._memory = [
                {"title": item.title, "text": item.summary or item.content, "kind": "Memory"}
                for item in knowledge
            ] + [
                {"title": turn.speaker.title(), "text": turn.text, "kind": "Conversation"}
                for turn in turns
            ]
            self.memoryChanged.emit()
        except Exception as exc:
            self._fail(f"Memory search failed: {exc}")

    @Slot()
    def refreshPrompts(self) -> None:
        try:
            prompts = self._prompts_service.recent_prompts(limit=120)
            archived_prompts = self._prompts_service.recent_prompts(limit=120, archived=True)
            execution = build_prompt_execution_index(self._search.recent_tasks(limit=200, archived=None))
            def display_items(items):
                return [
                    {"id": item.id, "title": item.title, "text": item.text,
                     "status": execution[item.id].status if item.id in execution else "Saved"}
                    for item in items
                ]
            self._prompts = display_items(prompts)
            self._archived_prompts = display_items(archived_prompts)
            self.promptsChanged.emit()
        except Exception as exc:
            self._fail(f"Prompt library could not load: {exc}")

    @Slot(str, str, str, result=bool)
    def addPrompt(self, text: str, title: str = "", language: str = "en") -> bool:
        try:
            if not text.strip():
                return False
            self._prompts_service.add_prompt(text, title=title, language=language)
            self.refreshPrompts()
            self._notice("Prompt added.")
            return True
        except Exception as exc:
            self._fail(f"Prompt could not be added: {exc}")
            return False

    @Slot(str, result=bool)
    def archivePrompt(self, prompt_id: str) -> bool:
        try:
            if not self._prompts_service.archive_prompt(prompt_id):
                return False
            self.refreshPrompts()
            return True
        except Exception as exc:
            self._fail(f"Prompt could not be archived: {exc}")
            return False

    @Slot(str, result=bool)
    def restorePrompt(self, prompt_id: str) -> bool:
        try:
            if not self._prompts_service.restore_prompt(prompt_id):
                return False
            self.refreshPrompts()
            return True
        except Exception as exc:
            self._fail(f"Prompt could not be restored: {exc}")
            return False

    @Slot(str, str, result=bool)
    def editPrompt(self, prompt_id: str, text: str) -> bool:
        try:
            if not self._prompts_service.edit_prompt(prompt_id, text):
                self._fail("Prompt could not be found or is archived.")
                return False
            self.refreshPrompts()
            return True
        except Exception as exc:
            self._fail(f"Prompt could not be edited: {exc}")
            return False

    @Slot(str)
    def queuePrompt(self, prompt_id: str) -> None:
        try:
            prompt = next(item for item in self._prompts_service.recent_prompts(limit=120) if item.id == prompt_id)
            self._tasks_service.submit_task(
                title=prompt.title, instructions_text=prompt.text,
                language_preference=prompt.language, task_type="voice_memory_prompt",
                metadata={
                    "task_origin": "voice_memory_prompt_library",
                    "voice_memory_prompt_id": prompt.id,
                    "voice_memory_prompt_session_id": prompt.session_id,
                    "voice_memory_prompt_source_type": prompt.source_type,
                    "voice_memory_prompt_database": str(self._prompts_service.database_path),
                },
            )
            self.refreshTasks()
            self.refreshPrompts()
            self._notice(f"Prompt queued: {prompt.title}")
        except Exception as exc:
            self._fail(f"Prompt could not be queued: {exc}")

    @Slot()
    def openVoiceMemory(self) -> None:
        if self._voice_memory_process is not None and self._voice_memory_process.poll() is None:
            return
        try:
            launcher = self._root / "run_voice_memory_app.py"
            environment = self._runtime_environment.build(self._provider_manager.active_config) if self._runtime_environment and self._provider_manager else None
            self._voice_memory_process = subprocess.Popen([sys.executable, str(launcher)], cwd=self._root, env=environment)
            self._notice("Voice Memory opened")
        except Exception as exc:
            self._fail(f"Voice Memory could not open: {exc}")

    @Slot(str)
    def setLanguage(self, language: str) -> None:
        if language in {"Auto", "English", "Bengali"} and not self.voiceActive:
            self._language = language
            self.settingsChanged.emit()

    @Slot(str, result=str)
    def changePassword(self, password: str) -> str:
        try:
            self._password_store.save(password)
        except (OSError, ValueError) as exc:
            return str(exc)
        return ""

    @Slot(int)
    def setMicrophone(self, index: int) -> None:
        if not self.voiceActive and any(device["id"] == index for device in self._microphones):
            self._microphone_index = index
            self.settingsChanged.emit()

    @Slot()
    def clearError(self) -> None:
        self._error = ""
        self.errorChanged.emit()
        if self._state == "ERROR":
            self._set_state("IDLE", "Ready")

    @Slot(str, object)
    def _handle_event(self, kind: str, payload: object) -> None:
        if kind == "browser_links_collected":
            from urllib.parse import urlsplit

            known = {item["url"] for item in self._browser_links}
            added = []
            for item in payload:
                url = item["url"]
                try:
                    parsed = urlsplit(url)
                    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
                            or parsed.username or parsed.password or url in known):
                        continue
                except ValueError:
                    continue
                known.add(url)
                added.append(item)
            if not added:
                self.browserReply.emit("No new links found on this page.")
            elif self._write_browser_links(added + self._browser_links):
                self.browserReply.emit(f"Saved {len(added)} new links with labels and source notes.")
            else:
                self.browserReply.emit("Could not save the discovered links.")
            return
        if kind == "browser_summary_saved":
            url, title, summary = payload
            previous = next((item for item in self._browser_links if item["url"] == url), None)
            if (summary.startswith(("The selected provider", "This tab", "Tor Browser shows"))
                    or not self.saveBrowserLink(url, "" if previous else title[:150])):
                self.browserReply.emit(summary)
                return
            links = [{**item, "summary": summary[:1000]} if item["url"] == url else item
                     for item in self._browser_links]
            saved = self._write_browser_links(links)
            self.browserReply.emit(summary + ("\nSaved to research links." if saved else "\nCould not save the summary."))
            return
        if kind == "git_backup_snapshot":
            if payload.get("root") == str(self._git_backup_root):
                self._git_backup_snapshot = payload
                self._git_backup_busy = False
                self.gitBackupChanged.emit()
        elif kind == "git_backup_changed":
            if self._git_backup_root is not None and not self._git_backup_busy:
                self._git_backup_action("inspect")
        elif kind == "community_ai":
            self.communityAiChanged.emit()
            self.projectIntegrationsChanged.emit()
        elif kind == "lead_alert":
            self.projectIntegrationsChanged.emit()
            self.leadAlertReceived.emit()
            control = getattr(self._atlas_market, "lead_alerts", None)
            if control and control.dashboard()["sound"] and os.name == "nt":
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
                except Exception:
                    pass
        elif kind == "local_snapshot":
            self._local_snapshot = payload
            if self._local_cancel is None:
                self._local_progress = ""
            self.localModelsChanged.emit()
        elif kind == "local_progress":
            self._local_progress = str(payload)
            if self._local_progress.endswith("%"):
                try:
                    self._local_percent = int(self._local_progress.rsplit(" ", 1)[-1][:-1])
                except ValueError:
                    self._local_percent = -1
            self.localModelsChanged.emit()
        elif kind == "local_test":
            self._local_test = payload
            self.localModelsChanged.emit()
        elif kind == "local_download_done":
            self._local_cancel = None
            self._local_percent = -1
            self._local_progress, self._local_snapshot = payload
            self.localModelsChanged.emit()
        elif kind == "local_operation_done":
            self._local_progress, self._local_snapshot = payload
            self.localModelsChanged.emit()
        elif kind == "provider_status":
            provider_id, message = payload
            self._provider_status[str(provider_id)] = str(message)
            self.providersChanged.emit()
        elif kind == "log_record":
            self._console_lines = [*self._console_lines[-159:], payload]
            self.consoleChanged.emit()
        elif kind == "input_level" and self._state == "LISTENING":
            self._set_level(float(payload))
        elif kind == "speech_level" and self._state == "SPEAKING":
            self._set_level(float(payload))
        elif kind == "read_aloud_done":
            self._read_aloud_busy = False
            self.readAloudChanged.emit()
            if payload:
                self._fail(f"Could not read message aloud: {payload}")
        elif kind == "replay_spoken":
            token, error = payload
            # A stopped replay may still finish speaking on its worker thread.
            # Ignore that completion before changing state owned by a newer run.
            if token != self._replay_token or not self._replay_active:
                return
            self._read_aloud_busy = False
            self.readAloudChanged.emit()
            if error:
                self.stopReplay()
                self._fail(f"Conversation replay audio failed: {error}")
            else:
                self._replay_timer.start(350)
        elif kind == "voice_status":
            if not self._microphone_enabled:
                return
            state = {"Listening": "LISTENING", "Recording": "LISTENING",
                     "Processing": "THINKING", "Speaking": "SPEAKING", "Idle": "IDLE"}.get(str(payload), "IDLE")
            if self._state != "ERROR" or state != "IDLE":
                self._set_state(state, str(payload))
        elif kind == "session_started":
            self._active_session_id = str(payload)
            self.stateChanged.emit()
        elif kind == "session_ended":
            self._active_session_id = None
            self.refreshSessions()
            self.stateChanged.emit()
            if self._state != "ERROR" and self._microphone_enabled:
                self._set_state("IDLE", "Ready")
        elif kind == "user_turn":
            if not self._microphone_enabled:
                return
            self._messages = [*self._messages, self._turn_data(payload)]
            self.messagesChanged.emit()
        elif kind == "assistant_turn":
            if not self._microphone_enabled:
                return
            turn, source = payload
            self._messages = [*self._messages, self._turn_data(turn, source)]
            self.messagesChanged.emit()
        elif kind == "dictation_done":
            if self._shutting_down:
                return
            text, error = payload
            self._development_transcribing = False
            self.developmentChanged.emit()
            self.stateChanged.emit()
            if not self._microphone_enabled:
                return
            if error:
                self._fail(
                    f"Voice request failed: {error}",
                    status="Speech recognition timed out" if error.startswith("TIMEOUT:")
                    else "Something went wrong",
                )
            elif text:
                self._set_state("IDLE", "Ready")
                self.developmentTranscriptReady.emit(str(text).strip())
        elif kind == "chat_done":
            self._text_busy = False
            self._pending_chat_text = None
            self._text_session_id = payload.session_id
            self._selected_session_id = payload.session_id
            self._load_messages(payload.session_id)
            self.refreshSessions()
            self._set_state("IDLE", "Ready")
        elif kind == "development_done":
            if self._development_task_timer is not None:
                self._development_task_timer.cancel()
                self._development_task_timer = None
            cancelled = self._development_cancel is not None and self._development_cancel.is_set()
            if self._active_development_task is not None:
                task_id, task_session_id = self._active_development_task
                self._development_tasks.finish(
                    task_id, task_session_id, result=payload.answer_text,
                    success=payload.response_source == 'development_change'
                            and payload.development_success is True and not cancelled,
                    interrupted=cancelled, development_session_id=payload.session_id,
                    auto_verify=True,
                )
                self._active_development_task = None
                self.refreshDevelopmentTasks()
            self._text_busy = False
            self._development_busy = False
            self._development_cancel = None
            self._development_session_id = payload.session_id
            self._development_messages = [message for message in self._development_messages
                                          if message.get("source") != "development_progress"]
            self._development_messages = [
                *self._development_messages[:-1],
                self._turn_data(payload.user_turn),
                self._turn_data(payload.assistant_turn),
            ]
            self.developmentChanged.emit()
            self._load_development_events(payload.session_id)
            self.refreshSessions()
            self._set_state("IDLE", "Ready")
            if cancelled:
                self._set_minimized_development_status("STOPPED", "Development run stopped", "done")
            elif (self._minimized_development_status["tone"] != "error"
                    and self._minimized_development_status["label"] != "COMPLETED"):
                self._set_minimized_development_status("COMPLETED", "Development run finished", "done")
            if getattr(payload, "response_source", "") == "development_history":
                self.developmentHistoryRequested.emit()
            if not cancelled and self._development_followups:
                QTimer.singleShot(0, self._send_next_development_followup)
            elif not cancelled:
                QTimer.singleShot(0, self._run_next_development_task)
        elif kind == "development_activity":
            if self._active_development_task is not None:
                self._development_tasks.note(self._active_development_task[1], payload.kind, payload.summary)
            self._development_events = [*self._development_events[-199:], self._event_data(payload)]
            self.developmentEventsChanged.emit()
            self._show_development_activity(payload)
            if payload.kind == "assistant_message" and payload.summary:
                self._development_messages = [*self._development_messages, {
                    "speaker": "assistant", "text": payload.summary, "source": "development_progress",
                }]
                self.developmentChanged.emit()
        elif kind == "development_error":
            self._development_followups.clear()
            if self._development_task_timer is not None:
                self._development_task_timer.cancel()
                self._development_task_timer = None
            if self._active_development_task is not None:
                task_id, task_session_id = self._active_development_task
                self._development_tasks.finish(task_id, task_session_id, result=str(payload),
                                               success=False, interrupted=True)
                self._active_development_task = None
                self.refreshDevelopmentTasks()
            self._text_busy = False
            self._development_busy = False
            self._development_cancel = None
            self._development_messages = [
                *self._development_messages,
                {"speaker": "assistant", "text": str(payload), "source": "error"},
            ]
            self.developmentChanged.emit()
            self._fail(str(payload))
            self._set_minimized_development_status("ERROR", str(payload), "error")
        elif kind == "error":
            self._text_busy = False
            self._fail(str(payload))
        elif kind == "chat_error":
            self._text_busy = False
            if self._pending_chat_text is not None:
                self._messages = self._messages[:-1]
                self.messagesChanged.emit()
                self.chatDraftRestored.emit(self._pending_chat_text)
                self._pending_chat_text = None
            self._fail(str(payload))

    @Property(str, notify=settingsChanged)
    def backupStatus(self) -> str:
        return self._backup_service.status if self._backup_service else "Backups unavailable"

    @Property("QVariantMap", notify=gitBackupChanged)
    def gitBackupSnapshot(self) -> dict:
        return self._git_backup_snapshot

    @Property(bool, notify=gitBackupChanged)
    def gitBackupBusy(self) -> bool:
        return self._git_backup_busy

    @Slot(str)
    def refreshGitBackup(self, project_id: str) -> None:
        project = self._development_store.get_project(project_id) if self._development_store else None
        if project is not None and not self._git_backup_busy:
            self._git_backup_root = project.path.resolve()
            self._git_backup_action("inspect")

    @Slot(str)
    def authorizeGitBackup(self, remote: str) -> None:
        self._git_backup_action("authorize", remote)

    @Slot(str)
    def disableGitBackup(self, policy_id: str) -> None:
        self._git_backup_action("disable", policy_id)

    @Slot()
    def commitAndPushNow(self) -> None:
        self._git_backup_action("sync")

    def _git_backup_action(self, action: str, value: str = "") -> None:
        if self._git_backup_service is None or self._git_backup_root is None or self._git_backup_busy:
            return
        root = self._git_backup_root
        self._git_backup_busy = True
        self.gitBackupChanged.emit()
        expected_branch = self._git_backup_snapshot.get("branch", "")
        expected_url = self._git_backup_snapshot.get("destinations", {}).get(value, "")
        def work() -> None:
            try:
                if action == "authorize":
                    self._git_backup_service.authorize(root, value, expected_branch=expected_branch, expected_url=expected_url)
                elif action == "disable":
                    self._git_backup_service.disable(value)
                elif action == "sync":
                    self._git_backup_service.sync_current(root)
                result = self._git_backup_service.snapshot(root)
            except Exception as exc:
                result = {"root": str(root), "status": str(exc), "policies": [], "history": [], "remotes": [], "authorized": False}
            self._event.emit("git_backup_snapshot", result)
        self._git_backup_service.submit(work)

    @Slot()
    def backupMemory(self) -> None:
        if self._backup_service is not None:
            self._backup_service.request_backup()

    @Slot()
    def openBackupFolder(self) -> None:
        if self._backup_service is not None:
            destination = self._backup_service.destination
            if destination.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(destination)))
            else:
                self._fail("Backup folder does not exist yet. Run Back up now first.")

    @Slot(str)
    def restoreMemory(self, url: str) -> None:
        if self._backup_service is not None:
            try:
                self._backup_service.queue_restore(Path(QUrl(url).toLocalFile()))
                self.settingsChanged.emit()
            except Exception as exc:
                self._fail(f"Cannot restore backup: {exc}")

    @Slot()
    def restartGenie(self) -> None:
        QGuiApplication.exit(75)

    @Slot()
    def restartNandi(self) -> None:
        self.restartGenie()

    @Slot()
    def restartNandi(self) -> None:
        self.restartGenie()

    def shutdown(self) -> None:
        self._backup_status_timer.stop()
        self._shutting_down = True
        approvals = getattr(getattr(self._community_ai, "bridge", None), "approvals", None)
        if approvals is not None:
            approvals.close()
        self.stopReplay()
        if self._development_cancel is not None:
            self._development_cancel.set()
        self._task_timer.stop()
        if self._trading is not None:
            self._trading.shutdown()
        self._logger.removeHandler(self._log_handler)
        self._log_handler.close()
        self._microphone_stream.set_level_callback(None)
        self._speaker.set_activity_callback(None)
        if self._live.is_active:
            self._live.end_conversation()
        if self._recording.is_active:
            self._recording.stop_recording()
        if self.developmentRecording:
            self._dictation.stop()
