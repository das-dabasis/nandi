"""Durable business reports and a narrow, auditable Atlas operating policy."""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
import threading
import math
from typing import Any


def validate_report(raw: dict[str, Any]) -> dict[str, Any]:
    """Keep only aggregate fields; never persist arbitrary API bodies or buyer data."""
    if not isinstance(raw, dict) or raw.get("service") != "atlas-market" or raw.get("version") != 1:
        raise ValueError("Unsupported Atlas report")
    fields = ("ordersCreated", "paymentsVerified", "deliveriesCompleted", "pendingPayment", "awaitingReview", "awaitingDelivery", "reviewOver24h", "deliveryOver24h")
    def count(value: Any) -> int:
        if type(value) is not int or value < 0:
            raise ValueError("Invalid report count")
        return value
    def amount(value: Any) -> float:
        if type(value) not in {int, float} or not math.isfinite(value) or value < 0:
            raise ValueError("Invalid report amount")
        return value
    generated = datetime.fromisoformat(raw["generatedAt"].replace("Z", "+00:00"))
    if generated.tzinfo is None:
        raise ValueError("Missing report timezone")
    generated = generated.astimezone(timezone.utc)
    result = {"service": "atlas-market", "version": 1, "generatedAt": generated.isoformat(),
        "window": {"days": count(raw["window"]["days"])},
        "coverage": {"scanned": count(raw["coverage"]["scanned"]), "invalid": count(raw["coverage"]["invalid"]), "complete": raw["coverage"]["complete"] is True},
        "totals": {field: count(raw["totals"][field]) for field in fields}, "money": []}
    if not 1 <= result["window"]["days"] <= 365 or len(raw["money"]) > 100:
        raise ValueError("Invalid reporting period")
    for money in raw["money"]:
        if not re.fullmatch(r"[A-Z]{3,5}", money["currency"]):
            raise ValueError("Invalid currency")
        result["money"].append({"currency": money["currency"], "orderValue": amount(money["orderValue"]), "verifiedReceipts": amount(money["verifiedReceipts"])})
    result["topProducts"] = [{"name": str(item["name"])[:180], "orders": count(item["orders"])} for item in raw.get("topProducts", [])[:10]]
    return result


class BusinessStore:
    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "atlas_business.sqlite"
        with closing(self.connect()) as db:
            db.executescript("""CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, created_at TEXT, payload TEXT);
                CREATE TABLE IF NOT EXISTS policy(id INTEGER PRIMARY KEY CHECK(id=1), enabled INTEGER, bot24h INTEGER);
                CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, at TEXT, action TEXT, outcome TEXT);""")
            db.execute("INSERT OR IGNORE INTO policy VALUES(1,1,1)")
            db.commit()

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=15)

    def policy(self) -> dict[str, bool]:
        with closing(self.connect()) as db:
            row = db.execute("SELECT enabled,bot24h FROM policy WHERE id=1").fetchone()
            return {"enabled": bool(row[0]), "bot24h": bool(row[1])}

    def configure(self, *, enabled: bool | None = None, bot24h: bool | None = None) -> None:
        previous = self.policy()
        with closing(self.connect()) as db:
            db.execute("UPDATE policy SET enabled=?,bot24h=? WHERE id=1", (
                previous["enabled"] if enabled is None else bool(enabled), previous["bot24h"] if bot24h is None else bool(bot24h)))
            db.commit()
        self.audit("policy", "saved")

    def audit(self, action: str, outcome: str) -> None:
        with closing(self.connect()) as db:
            db.execute("INSERT INTO audit(at,action,outcome) VALUES(?,?,?)", (datetime.now(timezone.utc).isoformat(), action, outcome))
            db.commit()

    def save(self, report: dict[str, Any]) -> None:
        with closing(self.connect()) as db:
            db.execute("INSERT INTO reports(created_at,payload) VALUES(?,?)", (report["generatedAt"], json.dumps(report)))
            db.commit()

    def latest(self) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT payload FROM reports ORDER BY created_at DESC,id DESC LIMIT 1").fetchone()
            return json.loads(row[0]) if row else None

    def recent_actions(self) -> str:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT at,action,outcome FROM audit ORDER BY id DESC LIMIT 10").fetchall()
        return "\n".join(f"{at}: {action} — {outcome}" for at, action, outcome in rows) or "No actions recorded."


def render_business_report(report: dict[str, Any] | None) -> str:
    if not report:
        return "No Atlas business report has been retrieved. Refresh the report after the protected business-report endpoint is deployed."
    totals = report["totals"]
    lines = [f"Atlas Market — {report['window']['days']}-day business report", f"Data as of {report['generatedAt']}",
        f"New orders: {totals['ordersCreated']}", f"Payments manually verified in period: {totals['paymentsVerified']}",
        f"Deliveries recorded in period: {totals['deliveriesCompleted']}", "", "Current operating backlog (all dates):",
        f"Awaiting payment: {totals['pendingPayment']}", f"Awaiting human payment review: {totals['awaitingReview']} ({totals['reviewOver24h']} older than 24 hours)",
        f"Verified but awaiting delivery: {totals['awaitingDelivery']} ({totals['deliveryOver24h']} older than 24 hours)"]
    for money in report["money"]:
        lines.append(f"{money['currency']}: new-order value {money['orderValue']:.2f}; manually verified receipts {money['verifiedReceipts']:.2f}")
    if report.get("topProducts"):
        lines.extend(["", "Most ordered products in period:"])
        lines.extend(f"{item['name']}: {item['orders']} orders" for item in report["topProducts"])
    if not report["coverage"]["complete"]:
        lines.append("INCOMPLETE COVERAGE: totals may be understated; inspect scan coverage before making decisions.")
    lines.extend(["", "Next operating priorities:"])
    if totals["awaitingReview"]:
        lines.append("Review received-payment evidence in Atlas; actual funds must be checked by an authorized person.")
    if totals["awaitingDelivery"]:
        lines.append("Work through the verified-payment delivery queue; confirm delivery only after it occurs.")
    if not totals["awaitingReview"] and not totals["awaitingDelivery"]:
        lines.append("No payment-review or verified-order delivery backlog was found in the scanned records.")
    lines.extend(["", "Profit is not measurable from the current records: actual procurement costs, fees and refunds are not recorded.",
        "This report covers the Telegram shop order store, not Firebase contacts, website visitors, or independently reconciled bank receipts."])
    return "\n".join(lines)


class AtlasBusinessControl:
    interval_seconds = 900

    def __init__(self, service: Any, directory: Path) -> None:
        self.service = service
        self.store = BusinessStore(directory)
        self.status = "Automatic reports every 15 minutes; 24-hour bot rule saved"
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def refresh(self) -> None:
        try:
            report = self.service.fetch_business_report()
            self.store.save(report)
            totals = report["totals"]
            self.status = f"Report refreshed: {totals['awaitingReview']} awaiting payment review; {totals['awaitingDelivery']} awaiting delivery"
            self.store.audit("report", "success")
        except Exception:
            self.status = "Business report unavailable; last saved report retained"
            self.store.audit("report", "unavailable")
        self.service.on_change()

    def run_once(self) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            policy = self.store.policy()
            if not policy["enabled"]:
                return
            self.refresh()
            if self._stop.is_set():
                return
            if policy["bot24h"]:
                self.service.refresh()
                snapshot = self.service.snapshot()
                if snapshot["state_known"] and not snapshot["bot_enabled"]:
                    # Recheck the persisted manual override immediately before mutation.
                    current = self.store.policy()
                    if current["enabled"] and current["bot24h"] and not self._stop.is_set():
                        self.service.ensure_enabled()
                        after = self.service.snapshot()
                        self.store.audit("ensure_bot_enabled", "confirmed" if after["state_known"] and after["bot_enabled"] else "unconfirmed")
        finally:
            self._lock.release()

    def start_monitor(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._monitor, name="atlas-business", daemon=True)
        self._thread.start()

    def _monitor(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_once()
            except Exception:
                self.store.audit("monitor", "unavailable")
            self._stop.wait(self.interval_seconds)

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=30)

    def respond(self, text: str) -> str | None:
        value = text.lower()
        if not re.search(r"\batlas\b", value) or not re.search(r"\b(report|business|sales|revenue|profit|backlog|orders|operate|operations)\b", value):
            return None
        if re.match(r"^(?:please\s+)?(?:refresh|update|generate|give|show|run|operate)\b", value):
            self.run_once() if re.search(r"\b(operate|operations)\b", value) else self.refresh()
        return self.report_text()

    def report_text(self) -> str:
        policy = self.store.policy()
        return render_business_report(self.store.latest()) + "\n\nAutomation: " + ("on" if policy["enabled"] else "off") + ". " + self.status + ".\n24-hour bot rule: " + ("on" if policy["bot24h"] else "paused") + "\n\nRecent operating actions:\n" + self.store.recent_actions()
