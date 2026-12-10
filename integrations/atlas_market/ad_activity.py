"""Read-only ad inventory for the two explicitly selected reporting accounts.

Separate from paid controls and attribution: observing dip grants no write access.
Budgets are shared configuration, not additive per-ad spending authorizations.
"""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable

import requests

from .ads_reporting import ACCOUNT, metric
from .marketing import today
from .ad_suggestions import audience_summary
from .ad_advisor import AdAdvisor, evidence

ACCOUNTS = {ACCOUNT: "Chat-Ad account", "1919820702182511": "dip"}
BUDGETS = ("adset_daily_budget", "adset_lifetime_budget", "campaign_daily_budget", "campaign_lifetime_budget")
FIELDS = ",".join(("account_id", "account_name", "account_currency", "account_status", "ad_id", "ad_name",
    "campaign_id", "campaign", "adset_id", "adset_name", "effective_status", "adset_effective_status",
    "campaign_effective_status", *BUDGETS, "adset_start_time", "adset_end_time", "spend", "impressions", "actions_link_click",
    "adset_targeting", "adset_destination_type", "adsset_optimization_goal", "adset_learning_stage_info"))
WHOLE_UNIT = {"CLP", "COP", "CRC", "HUF", "IDR", "ISK", "JPY", "KRW", "PYG", "TWD", "VND"}


def timestamp(value: Any) -> str | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError("Invalid time")
    try:
        result = datetime.fromtimestamp(float(value), timezone.utc) if isinstance(value, (int, float)) or \
            re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", str(value)) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.tzinfo is None:
            raise ValueError("Missing timezone")
        return result.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        raise ValueError("Invalid schedule timestamp") from None


def validate(payload: dict, account: str) -> dict:
    if account not in ACCOUNTS or not isinstance(payload, dict) or payload.get("error") or payload.get("status", "done") != "done":
        raise ValueError("Report unavailable")
    rows = payload.get("data")
    if not isinstance(rows, list) or len(rows) > 5000 or payload.get("total_rows", len(rows)) != len(rows) or payload.get("paging") or payload.get("next"):
        raise ValueError("Incomplete ad report")
    result: dict = {"name": ACCOUNTS[account], "currency": "", "accountStatus": "Unknown", "ads": []}
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or str(row.get("account_id")) != account:
            raise ValueError("Account mismatch")
        currency = row.get("account_currency")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency) or result["currency"] not in {"", currency}:
            raise ValueError("Currency mismatch")
        result["currency"] = currency
        if row.get("account_status"):
            result["accountStatus"] = str(row["account_status"])[:60]
        # Windsor can return an account-only row alongside actual ads.
        if row.get("ad_id") is None:
            continue
        identity = str(row["ad_id"])
        if not re.fullmatch(r"[0-9]{5,30}", identity) or identity in seen:
            raise ValueError("Duplicate or invalid ad")
        seen.add(identity)
        item = {"id": identity, "name": str(row.get("ad_name") or "Unnamed ad")[:240],
                "campaign": str(row.get("campaign") or "Campaign name unavailable")[:240],
                "campaignId": str(row.get("campaign_id") or ""), "adsetId": str(row.get("adset_id") or ""),
                "metaStatus": str(row.get("effective_status") or "UNKNOWN")[:60],
                "adsetStatus": str(row.get("adset_effective_status") or "UNKNOWN")[:60],
                "campaignStatus": str(row.get("campaign_effective_status") or "UNKNOWN")[:60],
                "start": timestamp(row.get("adset_start_time")), "end": timestamp(row.get("adset_end_time")),
                "audience": audience_summary(row.get("adset_targeting")),
                "destination": str(row.get("adset_destination_type") or "Unavailable")[:80],
                "optimization": str(row.get("adsset_optimization_goal") or "Unavailable")[:80],
                "learning": str(row.get("adset_learning_stage_info") or "Unavailable")[:80]}
        for key in ("spend", "impressions", "actions_link_click", *BUDGETS):
            item[key] = metric(row.get(key), count=key in {"impressions", "actions_link_click"})
        result["ads"].append(item)
    return result


def budget_model(ad: dict, currency: str) -> tuple[str, str]:
    for scope in ("campaign", "adset"):
        found = [(kind, Decimal(ad[f"{scope}_{kind}_budget"])) for kind in ("daily", "lifetime")
                 if ad.get(f"{scope}_{kind}_budget") is not None and Decimal(ad[f"{scope}_{kind}_budget"]) > 0]
        if len(found) > 1:
            return "Unavailable", "Conflicting budget fields; check Meta"
        if found:
            kind, value = found[0]
            # Metadata: campaign lifetime is in main units; the other three are minor units.
            divisor = 1 if (scope == "campaign" and kind == "lifetime") or currency in WHOLE_UNIT else 100
            amount = f"{currency} {value / divisor:,.2f}"
            label = amount + (" / day" if kind == "daily" else " total")
            return label, "Shared campaign budget" if scope == "campaign" else "Shared ad-set budget"
    return "Unavailable", "Budget not provided by Windsor"


def state_model(ad: dict, now: datetime) -> tuple[str, str]:
    state = ad["metaStatus"]
    parents = {ad["adsetStatus"], ad["campaignStatus"]}
    if state in {"DISAPPROVED", "WITH_ISSUES", "PENDING_BILLING_INFO"} or parents & {"DISAPPROVED", "WITH_ISSUES"}:
        return "Needs attention", "attention"
    if state in {"PAUSED", "CAMPAIGN_PAUSED", "ADSET_PAUSED"} or "PAUSED" in parents:
        return "Paused", "paused"
    if state in {"ARCHIVED", "DELETED"}:
        return "Archived", "ended"
    if state == "PENDING_REVIEW":
        return "In review", "review"
    if state in {"IN_PROCESS", "PREAPPROVED"}:
        return "Preparing", "preparing"
    if state == "ACTIVE":
        if ad["end"] and datetime.fromisoformat(ad["end"]) <= now:
            return "End date passed", "ended"
        if ad["start"] and datetime.fromisoformat(ad["start"]) > now:
            return "Scheduled", "preparing"
        return "Active", "active"
    return "Status unavailable", "unknown"


class AdActivity:
    interval_seconds = 900

    def __init__(self, directory: Path, credentials: Any, *, http: Any = None,
                 on_change: Callable[[], None] | None = None, clock: Callable | None = None):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "ad_activity.sqlite"
        self.credentials = credentials
        self.http = http or requests
        self.on_change = on_change or (lambda: None)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.advisor = AdAdvisor(directory, self.on_change)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS snapshots(account TEXT, days INTEGER, at TEXT, since TEXT, until TEXT, payload TEXT, PRIMARY KEY(account,days))")
            db.execute("CREATE TABLE IF NOT EXISTS attempts(account TEXT, days INTEGER, at TEXT, error TEXT, PRIMARY KEY(account,days))")

    def ingest(self, payload: dict, account: str, since: str, until: str) -> None:
        days = (date.fromisoformat(until) - date.fromisoformat(since)).days + 1
        if days not in {7, 30, 90}:
            raise ValueError("Unsupported period")
        data = validate(payload, account)
        now = self.clock().isoformat()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?,?,?,?,?)", (account, days, now, since, until, json.dumps(data)))
            db.execute("INSERT OR REPLACE INTO attempts VALUES(?,?,?,?)", (account, days, now, ""))
        self.on_change()

    def refresh(self, days: int = 7) -> None:
        if days not in {7, 30, 90} or not self._lock.acquire(blocking=False):
            return
        try:
            end = date.fromisoformat(today())
            since, until = (end - timedelta(days=days - 1)).isoformat(), end.isoformat()
            for account in ACCOUNTS:
                if self._stop.is_set():
                    break
                try:
                    key = self.credentials.get("windsor-reporting", "WINDSOR_API_KEY")
                    if not key:
                        raise ValueError("No credential")
                    response = self.http.request("GET", "https://connectors.windsor.ai/facebook",
                        params={"api_key": key, "select_accounts": account, "fields": FIELDS,
                                "date_from": since, "date_to": until,
                                "options": json.dumps({"facebook": {"include_objects_without_insights": "true"}})},
                        timeout=30, allow_redirects=False)
                    if response.status_code != 200:
                        raise ValueError("Report unavailable")
                    self.ingest(response.json(), account, since, until)
                except Exception:
                    # The upstream exception may contain the credential-bearing request URL.
                    with closing(sqlite3.connect(self.path)) as db, db:
                        db.execute("INSERT OR REPLACE INTO attempts VALUES(?,?,?,?)", (account, days, self.clock().isoformat(),
                            "Could not refresh this account. Check Windsor access; any saved snapshot is retained."))
        finally:
            self._lock.release()
            self.on_change()

    def dashboard(self, days: int = 7) -> dict:
        now = self.clock()
        accounts = []
        counts = {k: 0 for k in ("active", "preparing", "review", "paused", "attention", "unknown", "ended")}
        with closing(sqlite3.connect(self.path)) as db:
            for account, name in ACCOUNTS.items():
                row = db.execute("SELECT at,since,until,payload FROM snapshots WHERE account=? AND days=?", (account, days)).fetchone()
                attempt = db.execute("SELECT at,error FROM attempts WHERE account=? AND days=?", (account, days)).fetchone()
                item = {"id": account, "name": name, "ads": [], "ready": bool(row), "stale": True,
                        "error": attempt[1] if attempt else "", "lastAttempt": attempt[0] if attempt else "",
                        "asOf": "", "period": "", "currency": "", "spend": "Unavailable", "accountStatus": "Unknown"}
                if row:
                    at, since, until, payload = row
                    data = json.loads(payload)
                    item.update(asOf=at, period=since + " to " + until, currency=data["currency"], accountStatus=data["accountStatus"],
                                stale=bool(item["error"]) or (now - datetime.fromisoformat(at)).total_seconds() > 1800 or until != today())
                    for raw in data["ads"]:
                        label, kind = state_model(raw, now)
                        counts[kind] += 1
                        budget, scope = budget_model(raw, data["currency"])
                        def display(value: Any, money: bool = False) -> str:
                            return "Unavailable" if value is None else f"{data['currency']} {Decimal(str(value)):,.2f}" if money else f"{int(value):,}"
                        friendly = "Chat GTP post · WhatsApp test" if account == ACCOUNT and raw["id"] == "120261326586810370" else raw["name"]
                        clicks, spend, impressions = raw["actions_link_click"], raw["spend"], raw["impressions"]
                        item["ads"].append({"id": raw["id"], "account": account, "name": friendly, "originalName": raw["name"],
                            "campaign": raw["campaign"], "status": label, "kind": kind, "metaStatus": raw["metaStatus"],
                            "budget": budget, "budgetScope": scope, "spend": display(spend, True), "impressions": display(impressions),
                            "clicks": display(clicks), "start": raw["start"] or "", "end": raw["end"] or "",
                            "ctr": f"{100 * clicks / impressions:.2f}%" if clicks is not None and impressions else "Unavailable",
                            "cpc": display(Decimal(spend) / clicks, True) if spend is not None and clicks else "Unavailable",
                            "audience": raw.get("audience", audience_summary(None)), "destination": raw.get("destination", "Unavailable"),
                            "optimization": raw.get("optimization", "Unavailable"), "learning": raw.get("learning", "Unavailable")})
                        current = item["ads"][-1]
                        current["suggestions"] = self.advisor.dashboard(account, current["id"], days, evidence(current, item, days))
                    item["ads"].sort(key=lambda ad: ({"active": 0, "preparing": 1, "review": 2, "attention": 3, "unknown": 4, "paused": 5, "ended": 6}[ad["kind"]], ad["name"]))
                    if data["ads"] and all(a["spend"] is not None for a in data["ads"]):
                        item["spend"] = f"{data['currency']} {sum(Decimal(a['spend']) for a in data['ads']):,.2f}"
                accounts.append(item)
        ready = sum(a["ready"] for a in accounts)
        return {"accounts": accounts, "counts": counts, "totalAds": sum(counts.values()), "busy": self._lock.locked(), "analysisBusy": self.advisor._lock.locked(),
                "ready": bool(ready), "complete": ready == len(ACCOUNTS) and not any(a["error"] for a in accounts),
                "stale": any(a["stale"] for a in accounts), "days": days,
                "note": "Read-only Windsor snapshot. Status and budgets may be cached. Active does not guarantee delivery now. Missing values are unavailable, not zero. Budgets are shared at the stated scope; do not add them per ad. Spend excludes separately billed taxes and fees."}

    def generate_suggestions(self, account: str, identity: str, days: int = 7) -> None:
        if account not in ACCOUNTS or days not in {7, 30, 90}:
            return
        model = self.dashboard(days)
        selected = next(a for a in model["accounts"] if a["id"] == account)
        ad = next((a for a in selected["ads"] if a["id"] == identity), None)
        if ad:
            self.advisor.generate(account, identity, days, evidence(ad, selected, days))

    def start_monitor(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        def run() -> None:
            while not self._stop.is_set():
                self.refresh()
                self._stop.wait(self.interval_seconds)
        self._thread = threading.Thread(target=run, name="ad-activity", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)
