"""Loopback-only read feed, durable dedup and local acknowledgement for enquiries."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, time, timedelta, timezone
import json
import hashlib
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable
from uuid import uuid4

import requests


def validate_feed(data: Any) -> dict:
    if not isinstance(data, dict) or data.get("version") != 1 or type(data.get("hasMore")) is not bool:
        raise ValueError("Invalid lead feed")
    cursor, rows = data.get("cursor"), data.get("items")
    if not isinstance(cursor, str) or cursor and not re.fullmatch(r"[a-f0-9]{64}", cursor) or not isinstance(rows, list) or len(rows) > 50:
        raise ValueError("Invalid cursor or rows")
    cleaned, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or not re.fullmatch(r"[a-f0-9]{64}", str(row.get("id", ""))) or row["id"] in seen:
            raise ValueError("Invalid or duplicate event")
        seen.add(row["id"])
        for key in ("receivedAt", "messageAt"):
            value = datetime.fromisoformat(row[key].replace("Z", "+00:00"))
            if value.tzinfo is None:
                raise ValueError("Missing event timezone")
        masked = row.get("maskedPhone", "")
        if not re.fullmatch(r"•{4}[0-9]{4}", masked):
            raise ValueError("Unmasked customer phone")
        source = row.get("source")
        if source not in {"ad_referral", "post_referral", "manual", "unattributed"}:
            raise ValueError("Invalid source")
        source_id = row.get("sourceId")
        if source_id is not None and not re.fullmatch(r"[0-9]{1,30}", str(source_id)):
            raise ValueError("Invalid source identity")
        cleaned.append({"id": row["id"], "customerId": str(row.get("customerId", ""))[:100],
                        "displayName": str(row.get("displayName", "WhatsApp enquiry"))[:100],
                        "maskedPhone": masked, "receivedAt": row["receivedAt"], "messageAt": row["messageAt"],
                        "newLead": row.get("newLead") is True, "source": source, "sourceId": source_id})
    if rows and cursor != rows[-1]["id"] or data["hasMore"] and not rows:
        raise ValueError("Incomplete feed cursor")
    return {"items": cleaned, "cursor": cursor, "hasMore": data["hasMore"]}


class LeadAlerts:
    def __init__(self, directory: Path, configuration: Callable, *, http: Any = None,
                 on_change: Callable | None = None, on_alert: Callable | None = None):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "lead_alerts.sqlite"
        self.configuration = configuration
        self.http = http or requests.Session()
        if http is None:
            # Never send the local bearer token through an environment-configured proxy.
            self.http.trust_env = False
        self.on_change = on_change or (lambda: None)
        self.on_alert = on_alert or (lambda: None)
        self.status = "Not connected. Live alerts require the Atlas WhatsApp webhook and local bridge."
        self.connected = False
        self.manual_status = ""
        self._manual_lock = threading.Lock()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS alerts(id TEXT PRIMARY KEY, payload TEXT, acknowledged INTEGER DEFAULT 0)")
            db.execute("CREATE TABLE IF NOT EXISTS state(id INTEGER PRIMARY KEY CHECK(id=1), cursor TEXT, initialized INTEGER, sound INTEGER)")
            db.execute("INSERT OR IGNORE INTO state VALUES(1,'',0,1)")
            db.execute("CREATE TABLE IF NOT EXISTS captures(fingerprint TEXT PRIMARY KEY, request TEXT, confirmed INTEGER DEFAULT 0)")

    def refresh(self) -> None:
        if not self._lock.acquire(blocking=False):
            return
        try:
            _, token = self.configuration()
            with closing(sqlite3.connect(self.path)) as db:
                cursor, initialized = db.execute("SELECT cursor,initialized FROM state WHERE id=1").fetchone()
            response = self.http.request("GET", "http://127.0.0.1:3000/api/genie/lead-alerts", params={"cursor": cursor},
                headers={"Authorization": "Bearer " + token}, timeout=8, allow_redirects=False)
            if response.status_code != 200:
                raise ValueError("Feed unavailable")
            feed = validate_feed(response.json())
            if feed["cursor"] == cursor and feed["items"]:
                raise ValueError("Non-advancing cursor")
            inserted = 0
            with closing(sqlite3.connect(self.path)) as db, db:
                for event in feed["items"]:
                    inserted += db.execute("INSERT OR IGNORE INTO alerts(id,payload) VALUES(?,?)", (event["id"], json.dumps(event))).rowcount
                # Backlog from first connection is visible, but never creates a beep storm.
                db.execute("UPDATE state SET cursor=?,initialized=? WHERE id=1", (feed["cursor"], int(initialized or not feed["hasMore"])))
            self.connected = True
            self.status = "CRM bridge connected. Manual capture is available. Automatic message capture still needs a working WhatsApp webhook." + (" Loading earlier enquiries." if feed["hasMore"] else "")
            if inserted and initialized:
                self.on_alert()
        except Exception:
            self.connected = False
            self.status = "Live alerts unavailable. Start the Atlas local service and check its private token and WhatsApp webhook. Saved enquiries remain available."
        finally:
            self._lock.release()
            self.on_change()

    def dashboard(self) -> dict:
        with closing(sqlite3.connect(self.path)) as db:
            records = db.execute("SELECT payload,acknowledged FROM alerts ORDER BY rowid DESC LIMIT 100").fetchall()
            unread = db.execute("SELECT COUNT(*) FROM alerts WHERE acknowledged=0").fetchone()[0]
            sound = db.execute("SELECT sound FROM state WHERE id=1").fetchone()[0]
        return {"items": [{**json.loads(row), "acknowledged": bool(read)} for row, read in records],
                "unread": unread, "sound": bool(sound), "connected": self.connected, "status": self.status,
                "manualStatus": self.manual_status, "manualBusy": self._manual_lock.locked(),
                "note": "An enquiry is not a sale. Ad origin is shown only when Meta supplied referral evidence. Follow-ups and replies remain manual. Alerts work only while Genie and the local bridge are running; webhook reception also needs public HTTPS."}

    def research_snapshot(self) -> dict:
        """Read cached enquiry facts, independently of unread/acknowledged status."""
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT payload FROM alerts ORDER BY rowid DESC LIMIT 1000").fetchall()
            total = db.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
        return {'items':[json.loads(row[0]) for row in rows], 'totalEvents':total,
                'limited':total > len(rows), 'connected':self.connected}

    def capture(self, name: str, phone: str, note: str, interest: str = "", follow_up: str = "") -> None:
        if not self._manual_lock.acquire(blocking=False):
            return
        try:
            if len(name) > 100 or len(note) > 1000 or len(interest) > 160 or not re.fullmatch(r"\+?[0-9 ()-]{8,24}", phone.strip()):
                self.manual_status = "Enter a valid phone number, a name up to 100 characters and a note up to 1,000 characters."
                return
            follow_iso = ""
            if follow_up.strip():
                try:
                    follow_date = date.fromisoformat(follow_up.strip())
                    follow_iso = datetime.combine(follow_date, time(10), timezone(timedelta(hours=6))).isoformat()
                except ValueError:
                    self.manual_status = "Use YYYY-MM-DD for the follow-up date, or leave it empty."
                    return
            payload = {"name": name.strip(), "phone": phone.strip(), "note": note.strip(),
                       "interest": interest.strip(), "followUpAt": follow_iso}
            fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("INSERT OR IGNORE INTO captures(fingerprint,request) VALUES(?,?)", (fingerprint, str(uuid4())))
                request, confirmed = db.execute("SELECT request,confirmed FROM captures WHERE fingerprint=?", (fingerprint,)).fetchone()
            if confirmed:
                self.manual_status = "This enquiry is already saved in Atlas. Open the CRM to follow up."
                return
            _, token = self.configuration()
            self.manual_status = "Saving to Atlas CRM…"
            self.on_change()
            response = self.http.request("POST", "http://127.0.0.1:3000/api/genie/manual-leads", json={**payload, "requestId": request},
                headers={"Authorization": "Bearer " + token}, timeout=10, allow_redirects=False)
            data = response.json() if response.status_code == 200 else {}
            if not isinstance(data.get("customerId"), str) or not data["customerId"] or type(data.get("duplicate")) is not bool:
                raise ValueError("Save not confirmed")
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("UPDATE captures SET confirmed=1 WHERE fingerprint=?", (fingerprint,))
            self.manual_status = "Saved in Atlas CRM. Open the CRM to qualify interest and schedule follow-up."
            self.refresh()
        except Exception:
            self.manual_status = "Save not confirmed. Check Atlas and the local lead bridge. Retrying the same fields reuses the request ID to avoid duplicates."
        finally:
            self._manual_lock.release()
            self.on_change()

    def acknowledge(self, identity: str) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE alerts SET acknowledged=1 WHERE id=?", (identity,))
        self.on_change()

    def set_sound(self, enabled: bool) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE state SET sound=? WHERE id=1", (int(enabled),))
        self.on_change()

    def start_monitor(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        def run() -> None:
            while not self._stop.is_set():
                self.refresh()
                self._stop.wait(15)
        self._thread = threading.Thread(target=run, name="whatsapp-lead-alerts", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1)
