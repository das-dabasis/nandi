"""Manage the Messenger worker without importing Community AI into Genie."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import threading
from typing import Callable, Any

from .model_bridge import ModelBridge


class CommunityAiService:
    def __init__(self, data_dir: Path, default_project: Path, bridge: ModelBridge) -> None:
        self.data_dir = data_dir / "community_ai"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.config_path = self.data_dir / "config.json"
        self.activity_path = self.data_dir / "activity.json"
        self.project = default_project
        self.enabled = default_project.is_dir()
        self.bridge = bridge
        self._lock = threading.RLock()
        self._lifecycle = threading.Lock()
        self._process: subprocess.Popen[str] | None = None
        self._events: deque[dict[str, object]] = deque(maxlen=200)
        self.status = "Stopped"
        self.sent = 0
        self.failed = 0
        self.total_sent = 0
        self.total_failed = 0
        self.last_check = ""
        self.last_reply = ""
        self.last_error = ""
        self._stopping = False
        self.metrics_path = self.data_dir / "metrics.json"
        self.on_change: Callable[[], None] = lambda: None
        if hasattr(self.bridge, "approvals"):
            self.bridge.approvals.on_change = lambda: self.on_change()
        try:
            config = json.loads(self.config_path.read_text(encoding="utf-8"))
            self.project = Path(config["project"])
            self.enabled = bool(config["enabled"])
        except (OSError, ValueError, KeyError):
            pass
        try:
            self._events.extend(json.loads(self.activity_path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            pass
        try:
            metrics = json.loads(self.metrics_path.read_text(encoding="utf-8"))
            self.total_sent = int(metrics.get("total_sent", 0))
            self.total_failed = int(metrics.get("total_failed", 0))
            self.last_check = str(metrics.get("last_check") or "")
            self.last_reply = str(metrics.get("last_reply") or "")
            self.last_error = str(metrics.get("last_error") or "")
        except (OSError, ValueError, TypeError):
            pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"status": self.status, "running": self._process is not None and self._process.poll() is None,
                    "enabled": self.enabled, "project": str(self.project), "sent": self.sent,
                    "failed": self.failed, "activity": list(reversed(self._events)),
                    "total_sent": self.total_sent, "total_failed": self.total_failed,
                    "last_check": self.last_check, "last_reply": self.last_reply, "last_error": self.last_error}

    def _save_metrics(self) -> None:
        temporary = self.metrics_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"total_sent": self.total_sent, "total_failed": self.total_failed,
            "last_check": self.last_check, "last_reply": self.last_reply, "last_error": self.last_error}), encoding="utf-8")
        temporary.replace(self.metrics_path)

    def _consume_event(self, event: dict[str, Any]) -> None:
        with self._lock:
            kind = event.get("kind")
            if kind == "ready":
                if not self._stopping:
                    self.status = "Waiting for first Facebook check"
                self._record("Monitoring the configured Facebook Page every five seconds")
            elif kind == "generating":
                if not self._stopping:
                    self.status = "Preparing a Facebook reply"
                self.on_change()
            elif kind == "generated":
                self._record("Reply prepared using " + str(event.get("model") or "Community AI"))
            elif kind == "stage_changed":
                self._record("Customer journey stage assigned; preparing a fresh draft for review")
            elif kind == "poll":
                sent, failed = int(event.get("sent", 0)), int(event.get("failed", 0))
                self.sent += sent
                self.failed += failed
                self.total_sent += sent
                self.total_failed += failed
                self.last_error = str(event.get("reason") or "A Facebook check or reply failed.") if failed else ""
                now = datetime.now(timezone.utc).astimezone().strftime("%d %b %Y, %H:%M:%S")
                if event.get("checked", True):
                    self.last_check = now
                if sent:
                    self.last_reply = now
                if not self._stopping:
                    self.status = "Attention needed: Facebook check or reply failed" if failed else "Monitoring Facebook"
                self._save_metrics()
                if sent or failed:
                    self._record(f"Replies sent: {sent}; failures: {failed}" + (" · " + self.last_error if failed else ""))
                else:
                    self.on_change()
            elif kind == "error":
                self.status = "Worker failed; check Community AI configuration"
                self._record(self.status)

    def set_enabled(self, enabled: bool) -> None:
        with self._lock:
            self.enabled = enabled
            self.config_path.write_text(json.dumps({"project": str(self.project), "enabled": enabled}), encoding="utf-8")
        self.on_change()

    def _record(self, summary: str) -> None:
        with self._lock:
            self._events.append({"time": datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S"), "summary": summary})
            temporary = self.activity_path.with_suffix(".tmp")
            temporary.write_text(json.dumps(list(self._events)), encoding="utf-8")
            temporary.replace(self.activity_path)
        self.on_change()

    def start(self) -> None:
        with self._lifecycle:
            self._start()

    def fetch_conversation_history(self, conversation_id: str) -> dict:
        """Separate read process; does not start monitoring or acquire a send lock."""
        python = next((path for path in (
            self.project/'venv/Scripts/python.exe', self.project/'.venv/Scripts/python.exe',
            self.project/'venv/bin/python', self.project/'.venv/bin/python',
        ) if path.is_file()),None)
        if python is None:
            raise ValueError('Community AI environment unavailable')
        result=subprocess.run([str(python),str(Path(__file__).with_name('read_history.py'))],
            cwd=self.project,input=json.dumps({'conversation_id':conversation_id}),
            capture_output=True,text=True,encoding='utf-8',timeout=40,
            env=dict(os.environ,PYTHONIOENCODING='utf-8'),
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if result.returncode or len(result.stdout.encode('utf-8'))>1_500_000:
            raise ValueError('History refresh unavailable')
        snapshot=json.loads(result.stdout)
        if snapshot.get('ready') is not True or snapshot.get('conversation_id')!=conversation_id or not isinstance(snapshot.get('messages'),list):
            raise ValueError('Invalid history response')
        return snapshot

    def _start(self) -> None:
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return
            if not (self.project / "reply_facebook" / "auto_reply" / "pipeline.py").is_file():
                self.status = "Community AI project unavailable"
                self._record(self.status)
                return
            python = next((path for path in (
                self.project / "venv/Scripts/python.exe", self.project / ".venv/Scripts/python.exe",
                self.project / "venv/bin/python", self.project / ".venv/bin/python",
            ) if path.is_file()), None)
            if python is None:
                self.status = "Community AI Python environment unavailable"
                self._record(self.status)
                return
            # Close an exited worker's old server before restarting.
            self.bridge.close()
            endpoint = self.bridge.start()
            env = dict(os.environ, GENIE_REPLY_ENDPOINT=endpoint, GENIE_REPLY_TOKEN=self.bridge.token,
                       PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
            try:
                process = subprocess.Popen(
                    [str(python), str(Path(__file__).with_name("worker.py"))], cwd=self.project, env=env,
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    text=True, encoding="utf-8", errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError:
                self.bridge.close()
                self.status = "Could not start Community AI"
                self._record(self.status)
                return
            self._process = process
            self._stopping = False
            self.status = "Starting"
            self._record("Community AI worker starting")
            threading.Thread(target=self._read, args=(process,), daemon=True).start()

    def _read(self, process: subprocess.Popen[str]) -> None:
        for line in process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict):
                self._consume_event(event)
        code = process.wait()
        with self._lock:
            if self._process is process:
                self.status = "Stopped" if code == 0 else "Worker exited; check Community AI configuration"
                self._record(self.status)

    def stop(self) -> None:
        with self._lifecycle:
            self._stop()

    def _stop(self) -> None:
        if hasattr(self.bridge, "approvals"):
            self.bridge.approvals.close()
        with self._lock:
            process = self._process
            if process is not None and process.poll() is None:
                self._stopping = True
                self.status = "Stopping after the current polling cycle"
                self.on_change()
                try:
                    process.stdin.write("stop\n")
                    process.stdin.flush()
                except (OSError, ValueError):
                    pass
        if process is not None:
            try:
                process.wait(timeout=45)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)
            for stream in (process.stdin, process.stdout):
                if stream is not None:
                    stream.close()
        self.bridge.close()
