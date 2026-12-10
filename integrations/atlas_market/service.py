"""Manage the Atlas Worker bot gate without owning its process or Telegram token."""
from __future__ import annotations

from datetime import datetime, timezone
import os
from pathlib import Path
import threading
from typing import Callable, Any
from urllib.parse import urlsplit

import requests


class AtlasMarketService:
    def __init__(self, project: Path, *, http: Any = None, data_dir: Path | None = None) -> None:
        self.project = project
        self._http = http or requests
        self.on_change: Callable[[], None] = lambda: None
        self._lock = threading.RLock()
        self._operation = threading.Lock()
        self._known = False
        self._bot_enabled = False
        self._busy = False
        self._status = "Check status to connect to the Atlas Worker"
        self._error = ""
        self._checked = ""
        self.on_lead_alert: Callable[[], None] = lambda: None
        from .lead_alerts import LeadAlerts
        self.lead_alerts = LeadAlerts(data_dir / "atlas_market" / "ads_reporting", self._configuration,
            on_change=lambda: self.on_change(), on_alert=lambda: self.on_lead_alert()) if data_dir else None
        from .business import AtlasBusinessControl
        self.business = AtlasBusinessControl(self, data_dir / "atlas_market") if data_dir else None
        from .marketing import MarketingControl
        self.marketing = MarketingControl(data_dir / "atlas_market" / "marketing", on_change=lambda: self.on_change()) if data_dir else None
        from .ads_reporting import AdsReporting
        self.ads_reporting = AdsReporting(data_dir / "atlas_market" / "ads_reporting", on_change=lambda: self.on_change()) if data_dir else None
        from .ad_activity import AdActivity
        self.ad_activity = AdActivity(data_dir / "atlas_market" / "ads_reporting", self.ads_reporting.credentials,
            on_change=lambda: self.on_change()) if data_dir else None
        from .campaign_control import CampaignControl
        self.campaign_control = CampaignControl(data_dir / "atlas_market" / "ads_reporting", self.ads_reporting.credentials,
            on_change=lambda: self.on_change()) if data_dir else None
        from .partner_performance import PartnerPerformance
        self.partner_performance = PartnerPerformance(self, self.ads_reporting, data_dir / "atlas_market" / "ads_reporting") if data_dir else None

    def _configuration(self) -> tuple[str, str]:
        # Read only the admin settings; do not load supplier or Telegram secrets.
        saved: dict[str, str] = {}
        path = self.project / ".env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8").splitlines():
                name, separator, value = line.partition("=")
                if separator and name.strip() in {"ATLAS_WORKER_URL", "ATLAS_ADMIN_TOKEN"}:
                    saved[name.strip()] = value.strip().strip('"').strip("'")
        url = os.getenv("ATLAS_WORKER_URL", saved.get("ATLAS_WORKER_URL", "https://atlas.meshstocks.workers.dev")).rstrip("/")
        token = os.getenv("ATLAS_ADMIN_TOKEN", saved.get("ATLAS_ADMIN_TOKEN", ""))
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.hostname != "atlas.meshstocks.workers.dev" or parsed.port not in {None, 443} or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path:
            raise ValueError("Atlas control requires the configured Atlas HTTPS Worker origin.")
        if not token or len(token) < 32:
            raise ValueError("Add ATLAS_ADMIN_TOKEN to AtlasCRM's private .env and matching Cloudflare Secret.")
        return url, token

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {"project": str(self.project), "remote_control": True, "running": self._known and self._bot_enabled,
                    "bot_enabled": self._known and self._bot_enabled, "state_known": self._known,
                    "enabled": False, "busy": self._busy, "status": self._status,
                    "last_error": self._error, "last_check": self._checked, "sent": 0, "failed": 0,
                    "activity": [], "business_enabled": bool(self.business and self.business.store.policy()["enabled"]),
                    "bot24h": bool(self.business and self.business.store.policy()["bot24h"]),
                    "business_status": self.business.status if self.business else "Business reporting unavailable",
                    "detail": "Controls the hosted bot and saved business rules. Manual Bot off pauses the 24-hour rule. Closing Genie leaves the hosted setting unchanged; local monitoring resumes when Genie reopens."}

    def refresh(self) -> None:
        self._request(None)

    def start(self) -> None:
        self._request(True)

    def stop(self) -> None:
        if self.business:
            self.business.store.configure(bot24h=False)
        self._request(False, wait=True)

    def ensure_enabled(self) -> None:
        self._request(True, automatic=True)

    def fetch_business_report(self) -> dict[str, Any]:
        from .business import validate_report
        url, token = self._configuration()
        response = self._http.request("GET", url + "/api/admin/business-report?days=30",
            headers={"Authorization": "Bearer " + token, "Accept": "application/json"}, timeout=20, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError("Atlas business-report endpoint is unavailable.")
        return validate_report(response.json())

    def _request(self, enabled: bool | None, *, wait: bool = False, automatic: bool = False) -> None:
        if not self._operation.acquire(blocking=wait):
            return
        try:
            if automatic and self.business:
                policy = self.business.store.policy()
                if not policy["enabled"] or not policy["bot24h"] or self.business._stop.is_set():
                    return
            with self._lock:
                self._busy = True
                self._error = ""
                self._status = "Checking hosted bot…" if enabled is None else "Updating hosted bot…"
            self.on_change()
            url, token = self._configuration()
            response = self._http.request("GET" if enabled is None else "POST", url + "/api/admin/bot-state",
                headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
                **({"json": {"enabled": enabled}} if enabled is not None else {}),
                timeout=12, allow_redirects=False)
            if response.status_code == 401 or response.status_code == 403:
                raise ValueError("Atlas rejected the admin credential. Check its matching Cloudflare Secret.")
            if response.status_code != 200:
                raise ValueError("Atlas bot control is unavailable. The Worker control endpoint may not be deployed yet.")
            payload = response.json()
            if not isinstance(payload, dict) or payload.get("service") != "atlas-market" or type(payload.get("enabled")) is not bool:
                raise ValueError("Atlas returned an unsupported status. Deploy the prepared Worker control endpoint first.")
            if enabled is not None and payload["enabled"] != enabled:
                raise ValueError("Atlas did not confirm the requested switch state. Check status before retrying.")
            with self._lock:
                self._known = True
                self._bot_enabled = payload["enabled"]
                self._checked = datetime.now(timezone.utc).isoformat()
                self._status = "Hosted bot enabled" if self._bot_enabled else "Hosted bot disabled"
        except Exception as exc:
            # Never display raw HTTP exceptions, URLs with credentials or provider bodies.
            safe = str(exc) if isinstance(exc, ValueError) and str(exc).startswith(("Atlas ", "Add ATLAS_")) else "Could not reach Atlas safely. Check the Worker endpoint and private admin configuration."
            with self._lock:
                self._known = False
                self._error = safe
                self._status = "Hosted bot status unknown"
        finally:
            with self._lock:
                self._busy = False
            self._operation.release()
            self.on_change()
