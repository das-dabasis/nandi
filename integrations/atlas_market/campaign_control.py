"""Durable, approval-gated repeat runs; never scheduled or called by an LLM tool.

Copies the known source ad set into an isolated paused campaign. The source is
never edited. Dates and a lifetime cap are applied before activation. Unknown
outcomes and interrupted writes must be reconciled manually, never replayed.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any, Callable
from uuid import uuid4

from .campaign_actions import CampaignActions, CampaignError, SOURCE, confirmed, result_id


class CampaignControl:
    def __init__(self, directory: Path, credentials: Any, *, http: Any = None,
                 on_change: Callable[[], None] | None = None, clock: Callable | None = None):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "campaign_runs.sqlite"
        self.actions = CampaignActions(credentials, http=http)
        self.on_change = on_change or (lambda: None)
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()
        self.status = "Each run is prepared paused and needs a separate spending approval."
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, state TEXT NOT NULL, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS actions (run TEXT, step INTEGER, action TEXT, state TEXT, entity TEXT, at TEXT, PRIMARY KEY(run,step))")

    def _get(self, identity: str) -> tuple[str, dict]:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT state,payload FROM runs WHERE id=?", (identity,)).fetchone()
        if not row:
            raise CampaignError("Select a saved run first.")
        return row[0], json.loads(row[1])

    def _save(self, identity: str, state: str, data: dict) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE runs SET state=?,payload=? WHERE id=?", (state, json.dumps(data), identity))
        self.on_change()

    def _claim(self, identity: str, expected: str, state: str) -> dict:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if expected == "draft":
                for other_id, other_state, payload in db.execute("SELECT id,state,payload FROM runs WHERE id<>?", (identity,)):
                    old = json.loads(payload)
                    if other_state in {"preparing", "activating", "uncertain", "pausing"} or \
                       (other_state in {"ready", "submitted"} and datetime.fromisoformat(old["end"]) > self.clock()):
                        raise CampaignError("Another run is unresolved or overlaps this test. Review or pause it first.")
            changed = db.execute("UPDATE runs SET state=? WHERE id=? AND state=?", (state, identity, expected)).rowcount
        if changed != 1:
            raise CampaignError("This run has already changed. Refresh its saved state; do not submit twice.")
        return self._get(identity)[1]

    def plan(self, cents: int = 100, days: int = 1) -> str:
        if type(cents) is not int or type(days) is not int or not 1 <= days <= 3 or not 100 * days <= cents <= 900:
            raise CampaignError("Choose 1–3 days and a total media budget of USD 1 per day minimum, USD 9 maximum.")
        now = self.clock()
        identity = uuid4().hex
        data = {"created": now.isoformat(), "expires": (now + timedelta(minutes=10)).isoformat(),
                "start": (now + timedelta(minutes=15)).isoformat(),
                "end": (now + timedelta(minutes=15, days=days)).isoformat(),
                "cents": cents, "days": days, "campaign_id": "", "adset_id": "", "ad_id": "",
                "message": "Local plan only. Prepare a paused copy, then review before paid submission."}
        with closing(sqlite3.connect(self.path)) as db, db:
            # Serializes the overlap check across Genie instances as well as threads.
            db.execute("BEGIN IMMEDIATE")
            for state, payload in db.execute("SELECT state,payload FROM runs"):
                old = json.loads(payload)
                if state in {"preparing", "activating", "uncertain", "pausing"} or \
                   (state in {"ready", "submitted"} and datetime.fromisoformat(old["end"]) > now):
                    raise CampaignError("An existing run is unresolved or overlaps this test. Review or pause it first.")
            db.execute("INSERT INTO runs VALUES(?,?,?)", (identity, "draft", json.dumps(data)))
        self.status = data["message"]
        self.on_change()
        return identity

    def _check_time(self, data: dict) -> None:
        if self.clock() >= datetime.fromisoformat(data["expires"]):
            raise CampaignError("Review expired. Leave the copy paused and prepare a new plan.")

    @staticmethod
    def steps(identity: str, data: dict) -> list[tuple[str, dict, str]]:
        """Placeholders are replaced only with confirmed IDs, never source IDs."""
        name = "Genie WhatsApp test " + identity[:12]
        return [
            ("create_campaign", {"name": name, "objective": "OUTCOME_ENGAGEMENT", "status": "paused",
                                 "special_ad_categories": [], "is_adset_budget_sharing_enabled": False}, "campaign"),
            ("duplicate_adset", {"adset_id": SOURCE["adset_id"], "campaign_id": data.get("campaign_id") or "123456789",
                                 "deep_copy": False, "status_option": "paused"}, "adset"),
            ("update_adset", {"adset_id": data.get("adset_id") or "123456789", "name": name,
                              "start_time": data["start"], "end_time": data["end"]}, ""),
            ("set_adset_budget", {"adset_id": data.get("adset_id") or "123456789", "budget_type": "lifetime", "amount": data["cents"]}, ""),
            ("create_ad", {"adset_id": data.get("adset_id") or "123456789", "name": name, "status": "paused",
                           "creative": {"creative_id": SOURCE["creative_id"]}}, "ad"),
        ]

    def _write(self, identity: str, step: int, action: str, params: dict, kind: str = "") -> str:
        # Journal BEFORE network I/O. A crash or timeout leaves a pending receipt.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO actions VALUES(?,?,?,?,?,?)",
                       (identity, step, action, "pending", "", self.clock().isoformat()))
        result = self.actions.execute(action, params)
        entity = result_id(result, kind) if kind else ""
        if not kind:
            confirmed(result)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE actions SET state='confirmed',entity=? WHERE run=? AND step=?", (entity, identity, step))
        return entity

    def prepare(self, identity: str) -> None:
        self._operate(identity, "draft", "preparing", paid=False)

    def publish(self, identity: str, approved: bool = False) -> None:
        if approved is not True:
            raise CampaignError("Approve the displayed budget, dates, taxes and Meta terms before submitting.")
        self._operate(identity, "ready", "activating", paid=True)

    def _operate(self, identity: str, expected: str, working: str, *, paid: bool) -> None:
        if not self._lock.acquire(blocking=False):
            raise CampaignError("Another campaign action is running.")
        claimed = False
        wrote = False
        data: dict = {}
        try:
            data = self._claim(identity, expected, working)
            claimed = True
            self.status = "Submitting the approved run." if paid else "Preparing a paused copy."
            self._check_time(data)
            self.actions.verify_source()
            catalog = self.actions.catalog()
            steps = self.steps(identity, data) if not paid else [
                ("enable_ad", {"ad_id": data["ad_id"]}, ""),
                ("enable_adset", {"adset_id": data["adset_id"]}, ""),
                ("enable_campaign", {"campaign_id": data["campaign_id"]}, "")]
            # Validate every required action before the first mutation.
            for action, params, _ in steps + [("pause_campaign", {"campaign_id": "123456789"}, "")]:
                self.actions.validate(catalog, action, params)
            if not paid:
                for action, field in [("enable_ad", "ad_id"), ("enable_adset", "adset_id"), ("enable_campaign", "campaign_id")]:
                    self.actions.validate(catalog, action, {field: "123456789"})
            for index in range(len(steps)):
                self._check_time(data)
                action, params, kind = self.steps(identity, data)[index] if not paid else steps[index]
                self.actions.validate(catalog, action, params)
                wrote = True
                entity = self._write(identity, index + (10 if paid else 0), action, params, kind)
                if kind:
                    if entity in SOURCE.values() or entity in [data.get("campaign_id"), data.get("adset_id"), data.get("ad_id")]:
                        raise CampaignError("Returned entity is not a distinct new copy. Check Meta before continuing.")
                    data[kind + "_id"] = entity
                self._save(identity, working, data)
            state = "submitted" if paid else "ready"
            data["message"] = ("Submission confirmed. Delivery still depends on Meta review; refresh Ad reports for results."
                               if paid else "Paused copy prepared. Review its Meta preview before approving submission.")
            self.status = data["message"]
            self._save(identity, state, data)
        except Exception as exc:
            self.status = str(exc) if isinstance(exc, CampaignError) else "Operation interrupted. Check Meta before continuing."
            if claimed:
                data["message"] = self.status
                self._save(identity, "uncertain" if wrote else "blocked", data)
        finally:
            self._lock.release()
            self.on_change()

    def pause(self, identity: str) -> None:
        """Emergency stop for this controller's own campaign, also after a timeout."""
        if not self._lock.acquire(blocking=False):
            raise CampaignError("Another campaign action is running.")
        try:
            state, data = self._get(identity)
            if state not in {"ready", "submitted", "uncertain", "blocked"} or not data.get("campaign_id"):
                raise CampaignError("No managed campaign is available to pause.")
            catalog = self.actions.catalog()
            self.actions.validate(catalog, "pause_campaign", {"campaign_id": data["campaign_id"]})
            self._save(identity, "pausing", data)
            with closing(sqlite3.connect(self.path)) as db:
                step = db.execute("SELECT COALESCE(MAX(step),19)+1 FROM actions WHERE run=?", (identity,)).fetchone()[0]
            try:
                self._write(identity, step, "pause_campaign", {"campaign_id": data["campaign_id"]})
                data["message"] = "Managed campaign paused. Its history is retained."
                self.status = data["message"]
                self._save(identity, "paused", data)
            except Exception:
                data["message"] = "Pause was not confirmed. Check Meta immediately; no automatic retry."
                self.status = data["message"]
                self._save(identity, "uncertain", data)
        finally:
            self._lock.release()
            self.on_change()

    def dashboard(self) -> dict:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT id,state,payload FROM runs ORDER BY rowid DESC LIMIT 30").fetchall()
            receipts = db.execute("SELECT run,step,action,state,entity,at FROM actions ORDER BY rowid DESC LIMIT 100").fetchall()
        runs = []
        for identity, state, payload in rows:
            data = json.loads(payload)
            if state in {"preparing", "activating", "pausing"} and not self._lock.locked():
                data["message"] = "Interrupted operation. Inspect Meta and receipts; Genie will not replay it."
            runs.append({"id": identity, "state": state, **data,
                         "expired": self.clock() >= datetime.fromisoformat(data["expires"]),
                         "media": f"USD {data['cents'] / 100:.2f}",
                         "estimatedTax": f"USD {data['cents'] * .15 / 100:.2f}",
                         "estimatedTotal": f"USD {data['cents'] * 1.15 / 100:.2f}"})
        return {"runs": runs, "busy": self._lock.locked(), "status": self.status, "receipts": [dict(zip(
            ("run", "step", "action", "state", "entity", "at"), r)) for r in receipts]}

    def reconcile(self, identity: str, verified_paused: bool = False) -> None:
        """Operator attestation, never an automatic inference from cached reports."""
        if verified_paused is not True or self._lock.locked():
            raise CampaignError("Check all copies are paused in Meta before clearing an interrupted run.")
        state, data = self._get(identity)
        if state not in {"uncertain", "preparing", "activating", "pausing"}:
            raise CampaignError("Only an interrupted run needs reconciliation.")
        data["message"] = "Operator confirmed every related copy is paused in Meta. This run cannot be resumed."
        self.status = data["message"]
        self._save(identity, "reconciled", data)
