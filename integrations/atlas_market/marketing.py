"""Private campaign planning and read-only Meta reporting. Never buys advertisements."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit

import requests


LANDING = "https://atlascrm-c5722.web.app/?catalog=1&utm_source=facebook&utm_medium=paid_social&utm_campaign=atlas_bd_pilot"
BD = timezone(timedelta(hours=6))
COPY = [
    {"language": "English", "headline": "Find your next digital tool",
     "body": "Explore AI and productivity products at Atlas Market. Compare available options and prices, then ask our team on Telegram before ordering.",
     "cta": "Explore the catalog"},
    {"language": "বাংলা", "headline": "আপনার কাজের ডিজিটাল টুল খুঁজুন",
     "body": "Atlas Market-এ AI ও প্রোডাক্টিভিটি পণ্য দেখুন। বিকল্প ও দাম তুলনা করুন। অর্ডারের আগে Telegram-এ আমাদের টিমের সঙ্গে কথা বলুন।",
     "cta": "ক্যাটালগ দেখুন"},
]


def today() -> str:
    return datetime.now(BD).date().isoformat()


def amount(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("Invalid metric")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Invalid metric") from None
    if not number.is_finite() or number < 0 or number > Decimal("1e15"):
        raise ValueError("Invalid metric")
    return number


def configuration(path: Path) -> dict[str, str]:
    names = {"META_ADS_ACCESS_TOKEN", "META_AD_ACCOUNT_ID", "META_PAGE_ID", "META_CAMPAIGN_ID", "META_GRAPH_VERSION"}
    saved: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in names:
                saved[key.strip()] = value.strip().strip("\"").strip("'")
    return {key: os.getenv(key, saved.get(key, "")) for key in names}


class MarketingStore:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "marketing.sqlite"
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS plan (id INTEGER PRIMARY KEY CHECK(id=1), since TEXT, monitor INTEGER)")
            db.execute("INSERT OR IGNORE INTO plan VALUES(1,?,1)", (today(),))
            db.execute("CREATE TABLE IF NOT EXISTS snapshots (id INTEGER PRIMARY KEY, at TEXT, campaign TEXT, payload TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def policy(self) -> tuple[str, bool]:
        with self.connect() as db:
            since, enabled = db.execute("SELECT since,monitor FROM plan WHERE id=1").fetchone()
        return since, bool(enabled)

    def set_monitor(self, enabled: bool) -> None:
        with self.connect() as db:
            db.execute("UPDATE plan SET monitor=? WHERE id=1", (int(enabled),))

    def set_page_url(self, url: str) -> None:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname not in {"www.facebook.com", "facebook.com"}
                or parsed.username or parsed.password or parsed.port not in {None, 443}
                or parsed.query or parsed.fragment or not re.fullmatch(r"/[A-Za-z0-9._-]+/?", parsed.path)):
            raise ValueError("Use the HTTPS address of the intended Facebook Page.")
        with self.connect() as db:
            db.execute("INSERT OR REPLACE INTO settings VALUES('page_url',?)", (url,))

    def page_url(self) -> str:
        with self.connect() as db:
            row = db.execute("SELECT value FROM settings WHERE key='page_url'").fetchone()
        return row[0] if row else ""

    def save(self, campaign: str, payload: dict) -> None:
        with self.connect() as db:
            db.execute("INSERT INTO snapshots(at,campaign,payload) VALUES(?,?,?)",
                       (datetime.now(timezone.utc).isoformat(), campaign, json.dumps(payload)))

    def latest(self, campaign: str) -> tuple[str, dict] | None:
        with self.connect() as db:
            row = db.execute("SELECT at,payload FROM snapshots WHERE campaign=? ORDER BY id DESC LIMIT 1", (campaign,)).fetchone()
        return (row[0], json.loads(row[1])) if row else None


class MarketingControl:
    interval_seconds = 900

    def __init__(self, directory: Path, *, http: Any = None, on_change: Callable[[], None] | None = None) -> None:
        self.directory = directory
        self.store = MarketingStore(directory)
        self.http = http or requests
        self.on_change = on_change or (lambda: None)
        self.status = "Campaign draft saved. Refresh metrics to check Facebook reporting access."
        self._operation = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._retry_after = 0.0

    def _config(self) -> dict[str, str]:
        return configuration(self.directory / ".env")

    def dashboard(self) -> dict:
        try:
            cfg = self._config()
        except (OSError, UnicodeError):
            cfg = {}
        since, monitor = self.store.policy()
        checks = [
            {"label": "Facebook Page ID", "ready": bool(re.fullmatch(r"[0-9]+", cfg.get("META_PAGE_ID", "")))},
            {"label": "Ad account ID", "ready": bool(re.fullmatch(r"(?:act_)?[0-9]+", cfg.get("META_AD_ACCOUNT_ID", "")))},
            {"label": "Private reporting credential", "ready": bool(cfg.get("META_ADS_ACCESS_TOKEN"))},
            {"label": "Campaign selected for monitoring", "ready": bool(re.fullmatch(r"[0-9]+", cfg.get("META_CAMPAIGN_ID", "")))},
            {"label": "Graph API version specified", "ready": bool(re.fullmatch(r"v[0-9]+\.0", cfg.get("META_GRAPH_VERSION", "")))},
            {"label": "10 USDT converted to an all-in billing limit, fees included", "ready": False},
            {"label": "Final creative, duration and Meta lifetime limit verified", "ready": False},
        ]
        source = cfg.get("META_AD_ACCOUNT_ID", "").removeprefix("act_") + ":" + cfg.get("META_CAMPAIGN_ID", "")
        latest = self.store.latest(source)
        at, facts = latest if latest else ("", {})
        stale = bool(at and (datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() > 1800)
        metrics = [{"label": "Ad spend", "value": f"{facts['currency']} {facts['spend']}", "note": "Meta reported; taxes and fees may be separate"},
                   {"label": "People reached", "value": str(facts["reach"]), "note": "Meta estimated reach"},
                   {"label": "Impressions", "value": str(facts["impressions"]), "note": "Times the ad was shown"},
                   {"label": "Link clicks", "value": str(facts["linkClicks"]), "note": "Not confirmed customers"}] if facts else [
                       {"label": key, "value": "—", "note": "No verified ad data"} for key in ["Ad spend", "People reached", "Impressions", "Link clicks"]]
        ctr = f"{100 * facts['linkClicks'] / facts['impressions']:.2f}%" if facts and facts["impressions"] else "—"
        cpc = f"{facts['currency']} {Decimal(facts['spend']) / facts['linkClicks']:.2f}" if facts and facts["linkClicks"] else "—"
        return {"budget": "10.00 USDT", "audience": "Bangladesh · English + বাংলা · adults 18+ (draft)",
                "name": "Atlas Market · Bangladesh discovery pilot", "state": "Launch pending setup",
                "status": self.status, "checks": checks, "copy": COPY, "landing": LANDING, "pageUrl": self.store.page_url(),
                "monitor": monitor, "metrics": metrics, "ctr": ctr, "cpc": cpc,
                "since": since, "asOf": at or "Not synced", "stale": stale,
                "hasData": bool(facts), "customers": "Not measured", "launchAvailable": False,
                "budgetNote": "10 USDT total authorization, never a daily budget. Billing currency and fees remain unverified. Genie has not launched or spent money.",
                "progress": [
                    {"label": "Campaign plan", "detail": "Saved locally", "ready": True},
                    {"label": "Meta account & creative", "detail": "Needs account setup and final ad", "ready": False},
                    {"label": "Launch & delivery", "detail": "Not launched by Genie", "ready": False},
                    {"label": "Customers & revenue", "detail": "Attribution not connected", "ready": False}],
                "limitations": "Meta spend stays in the ad account currency. USDT is not assumed equal to USD. Clicks and existing Atlas orders are not attributed sales. Customer counts, acquisition cost and ROAS need a separate attribution integration. Monitoring runs every 15 minutes while Genie is open; pausing monitoring does not pause a live ad. No advertising write API is enabled."}

    def refresh(self) -> None:
        if not self._operation.acquire(blocking=False):
            return
        try:
            if time.monotonic() < self._retry_after:
                self.status = "Meta rate limit: waiting before another refresh. Saved data retained."
                return
            cfg = self._config()
            account = cfg["META_AD_ACCOUNT_ID"].removeprefix("act_")
            campaign, version = cfg["META_CAMPAIGN_ID"], cfg["META_GRAPH_VERSION"]
            if not (re.fullmatch(r"[0-9]+", account) and re.fullmatch(r"[0-9]+", campaign)
                    and re.fullmatch(r"v[0-9]+\.0", version) and cfg["META_ADS_ACCESS_TOKEN"]):
                self.status = "Add the ad account, campaign ID, supported API version and read-only credential to the private marketing .env. No ad was launched."
                return
            since, _ = self.store.policy()
            response = self.http.request("GET", f"https://graph.facebook.com/{version}/{campaign}/insights",
                headers={"Authorization": "Bearer " + cfg["META_ADS_ACCESS_TOKEN"]},
                params={"fields": "campaign_id,account_id,account_currency,spend,impressions,reach,inline_link_clicks",
                        "level": "campaign", "time_range": json.dumps({"since": since, "until": today()})},
                timeout=20, allow_redirects=False)
            if response.status_code == 429:
                self._retry_after = time.monotonic() + self.interval_seconds
                raise ValueError("Rate limit")
            if response.status_code != 200:
                raise ValueError("Meta unavailable")
            payload = response.json()
            if "error" in payload:
                if payload["error"].get("code") in {4, 17, 32, 613}:
                    self._retry_after = time.monotonic() + self.interval_seconds
                raise ValueError("Meta error")
            rows = payload.get("data")
            if rows == []:
                self.status = "Meta returned no performance rows for this campaign and period. Saved data retained."
                return
            if not isinstance(rows, list) or len(rows) != 1 or payload.get("paging", {}).get("next"):
                raise ValueError("Incomplete insights")
            row = rows[0]
            if str(row.get("account_id")) != account or str(row.get("campaign_id")) != campaign:
                raise ValueError("Campaign mismatch")
            if row.get("date_start") != since or row.get("date_stop") != today():
                raise ValueError("Reporting period mismatch")
            currency = row.get("account_currency", "")
            if not re.fullmatch(r"[A-Z]{3}", currency):
                raise ValueError("Unknown billing currency")
            facts: dict[str, Any] = {"currency": currency, "spend": str(amount(row["spend"]))}
            for source, target in [("impressions", "impressions"), ("reach", "reach"), ("inline_link_clicks", "linkClicks")]:
                count = amount(row[source])
                if count != count.to_integral_value():
                    raise ValueError("Invalid count")
                facts[target] = int(count)
            self.store.save(account + ":" + campaign, facts)
            self.status = "Campaign performance synced from Meta. Customer attribution is not connected."
        except Exception:
            self.status = "Meta reporting unavailable. Check private settings, ads_read permission and account access. Saved data retained; no spend action taken."
        finally:
            self._operation.release()
            self.on_change()

    def set_monitor(self, enabled: bool) -> None:
        self.store.set_monitor(enabled)
        self.on_change()

    def start_monitor(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._monitor, name="atlas-marketing", daemon=True)
        self._thread.start()

    def _monitor(self) -> None:
        while not self._stop.is_set():
            try:
                if self.store.policy()[1]:
                    self.refresh()
            except Exception:
                self.status = "Marketing monitor unavailable; check local storage. No spending action was taken."
                self.on_change()
            self._stop.wait(self.interval_seconds)

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=22)
