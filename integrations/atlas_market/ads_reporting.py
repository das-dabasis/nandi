"""Account-scoped Windsor reporting; no advertising write operations."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from html import escape
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Callable

import requests

from ...providers.credentials import CredentialStore
from .marketing import amount, today

ACCOUNT = "1808230676979752"
FIELDS = "account_id,account_name,account_status,account_currency,spend,impressions,reach,clicks,actions_link_click"
CAMPAIGN_FIELDS = "account_id,account_currency,campaign_id,campaign,spend,impressions,actions_link_click"


def metric(value: Any, *, count: bool = False) -> str | int | None:
    if value is None:
        return None
    number = amount(value)
    if count and number != number.to_integral_value():
        raise ValueError("Invalid count")
    return int(number) if count else str(number)


def validate_rows(payload: dict, *, campaigns: bool = False) -> list[dict]:
    if not isinstance(payload, dict) or payload.get("error") or payload.get("status", "done") != "done":
        raise ValueError("Unavailable report")
    rows = payload.get("data")
    if not isinstance(rows, list) or len(rows) > 5000:
        raise ValueError("Invalid rows")
    if payload.get("total_rows", len(rows)) != len(rows) or payload.get("paging") or payload.get("next"):
        raise ValueError("Incomplete report")
    if not campaigns and len(rows) != 1:
        raise ValueError("Missing account summary")
    clean = []
    seen = set()
    for row in rows:
        if str(row.get("account_id")) != ACCOUNT or not re.fullmatch(r"[A-Z]{3}", row.get("account_currency", "")):
            raise ValueError("Account or currency mismatch")
        item = {"account_id": ACCOUNT, "account_currency": row["account_currency"]}
        keys = ("spend", "impressions", "actions_link_click") if campaigns else ("spend", "impressions", "reach", "clicks", "actions_link_click")
        for key in keys:
            if key not in row:
                raise ValueError("Missing metric")
            item[key] = metric(row[key], count=key != "spend")
        if campaigns:
            identity = str(row.get("campaign_id", ""))
            if not identity.isdigit() or identity in seen:
                raise ValueError("Invalid campaign")
            seen.add(identity)
            item.update(campaign_id=identity, campaign=str(row.get("campaign", "Unnamed campaign"))[:240])
        else:
            item.update(account_name=str(row.get("account_name", "Chat-Ad account"))[:240],
                        account_status=str(row.get("account_status", "Unknown"))[:40])
        clean.append(item)
    return clean


class AdsReporting:
    interval_seconds = 900

    def __init__(self, directory: Path, *, http: Any = None, on_change: Callable[[], None] | None = None):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "reports.sqlite"
        self.credentials = CredentialStore(directory / "credentials.json")
        self.http = http or requests
        self.on_change = on_change or (lambda: None)
        self.status = "Saved reporting snapshots. Add a Windsor API key for automatic refresh."
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, at TEXT, days INTEGER, payload TEXT)")

    def save_key(self, key: str) -> None:
        key = key.strip()
        if not key or len(key) > 512 or any(c.isspace() for c in key):
            raise ValueError("Enter a valid Windsor API key in this private field.")
        self.credentials.set("windsor-reporting", key)
        self.status = "Credential saved. Refresh to verify reporting access."
        self.on_change()

    def ingest(self, summary: dict, campaigns: dict, since: str, until: str, *, source: str = "Windsor API") -> None:
        start, end = date.fromisoformat(since), date.fromisoformat(until)
        days = (end - start).days + 1
        if days not in {7, 30, 90}:
            raise ValueError("Unsupported period")
        account = validate_rows(summary)[0]
        rows = validate_rows(campaigns, campaigns=True)
        if any(row["account_currency"] != account["account_currency"] for row in rows):
            raise ValueError("Currency mismatch")
        report = {"summary": account, "campaigns": rows, "since": since, "until": until, "source": source}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO reports(at,days,payload) VALUES(?,?,?)",
                       (datetime.now(timezone.utc).isoformat(), days, json.dumps(report)))
        self.status = "Reporting snapshot saved. Campaigns remain managed by your specialist."
        self.on_change()

    def refresh(self, days: int = 7) -> None:
        if days not in {7, 30, 90} or not self._lock.acquire(blocking=False):
            return
        try:
            key = self.credentials.get("windsor-reporting", "WINDSOR_API_KEY")
            if not key:
                self.status = "Automatic refresh needs your Windsor API key. Saved snapshots are still available."
                return
            end = date.fromisoformat(today())
            since, until = (end - timedelta(days=days - 1)).isoformat(), end.isoformat()
            results = []
            for fields in (FIELDS, CAMPAIGN_FIELDS):
                response = self.http.request("GET", "https://connectors.windsor.ai/facebook",
                    params={"api_key": key, "select_accounts": ACCOUNT, "fields": fields,
                            "date_from": since, "date_to": until, "include_objects_without_insights": "true"},
                    timeout=25, allow_redirects=False)
                if response.status_code != 200:
                    raise ValueError("Reporting unavailable")
                results.append(response.json())
            self.ingest(results[0], results[1], since, until)
        except Exception:
            # Never expose request URLs: Windsor authenticates in the query string.
            self.status = "Refresh failed. Check Windsor access and plan limits. Previous snapshots retained."
        finally:
            self._lock.release()
            self.on_change()

    def dashboard(self, days: int = 7) -> dict:
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute("SELECT at,payload FROM reports WHERE days=? ORDER BY id DESC LIMIT 1", (days,)).fetchone()
        base = {"status": self.status, "ready": bool(row), "metrics": [], "campaigns": [],
                "account": ACCOUNT, "accountName": "Chat-Ad account", "portfolio": "SMM Client",
                "days": days, "hasCredential": self.credentials.has("windsor-reporting", "WINDSOR_API_KEY"),
                "asOf": "Not synced", "period": "No snapshot for this period", "stale": False,
                "ctr": "—", "cpc": "—", "insight": "Refresh or choose a saved period to see reporting.",
                "limitations": "Windsor may serve cached data depending on your plan. Spend excludes any separately billed taxes and fees. Link clicks are not customers. Sales, acquisition cost and ROAS require verified attribution. Your specialist manages campaign changes."}
        if not row:
            return base
        at, report = row[0], json.loads(row[1])
        summary, campaigns = report["summary"], report["campaigns"]
        currency = summary["account_currency"]
        def display(value: Any, money: bool = False) -> str:
            return "—" if value is None else f"{currency} {Decimal(str(value)):,.2f}" if money else f"{int(value):,}"
        base.update(accountName=summary["account_name"], accountStatus=summary["account_status"],
                    currency=currency, asOf=at, period=report["since"] + " to " + report["until"], source=report["source"],
                    stale=(datetime.now(timezone.utc) - datetime.fromisoformat(at)).total_seconds() > 1800 or report["until"] != today())
        base["metrics"] = [{"label": label, "value": display(summary[key], key == "spend")} for key, label in
                           [("spend", "Ad spend"), ("impressions", "Impressions"), ("reach", "People reached"),
                            ("actions_link_click", "Link clicks")]]
        clicks, impressions, spend = summary["actions_link_click"], summary["impressions"], summary["spend"]
        if clicks is not None and impressions:
            base["ctr"] = f"{100 * clicks / impressions:.2f}%"
        if clicks and spend is not None:
            base["cpc"] = display(Decimal(spend) / clicks, True)
        maximum = max((Decimal(r["spend"]) for r in campaigns if r["spend"] is not None), default=Decimal(0))
        for item in campaigns:
            base["campaigns"].append({"name": item["campaign"], "spend": display(item["spend"], True),
                "impressions": display(item["impressions"]), "linkClicks": display(item["actions_link_click"]),
                "fraction": float(Decimal(item["spend"]) / maximum) if maximum and item["spend"] is not None else 0})
        base["insight"] = ("No delivery measurements are available for this period. This is not evidence of zero sales."
                           if impressions is None else "No impressions reported for this period. Confirm launch and delivery with your specialist."
                           if impressions == 0 else "Ads have delivery. Compare cost per link click across campaigns; confirm attributed orders before judging profitability.")
        return base

    def export(self, days: int = 7, *, collaborators: dict | None = None, activity: dict | None = None) -> Path:
        model = self.dashboard(days)
        if not model["ready"] and not (activity and activity.get("ready")):
            raise ValueError("No report available for this period.")
        e = lambda value: escape(str(value))
        cards = "".join(f"<section><small>{e(m['label'])}</small><h2>{e(m['value'])}</h2></section>" for m in model["metrics"])
        rows = "".join(f"<tr><td>{e(c['name'])}</td><td>{e(c['spend'])}</td><td>{e(c['impressions'])}</td><td>{e(c['linkClicks'])}</td></tr>" for c in model["campaigns"])
        partners = ""
        activity_html = ""
        if activity:
            activity_html = "<h2>Ad activity across selected accounts</h2><p>" + e(activity.get("note", "")) + "</p>"
            for account in activity.get("accounts", []):
                activity_html += f"<h3>{e(account['name'])}</h3><p>{e(account['period'])} · Retrieved: {e(account['asOf'])} · {'STALE' if account['stale'] else 'Saved snapshot'}</p><p>{e(account.get('error', ''))}</p>"
                activity_html += "<table><tr><th>Ad</th><th>Status</th><th>Budget / scope</th><th>Spend</th><th>Impressions</th><th>Link clicks</th></tr>"
                for ad in account.get("ads", []):
                    activity_html += f"<tr><td>{e(ad['name'])}</td><td>{e(ad['status'])}</td><td>{e(ad['budget'])}<br>{e(ad['budgetScope'])}</td><td>{e(ad['spend'])}</td><td>{e(ad['impressions'])}</td><td>{e(ad['clicks'])}</td></tr>"
                activity_html += "</table>"
                for ad in account.get("ads", []):
                    review = ad.get("suggestions")
                    if review and review.get("body"):
                        activity_html += "<section><h3>AI suggestions · " + e(ad["name"]) + "</h3><p>Model: " + e(review["model"]) + " · Generated: " + e(review["at"]) + (" · OUTDATED EVIDENCE" if review["outdated"] else "") + "</p>"
                        for line in ad["audience"]["lines"]:
                            activity_html += "<p>" + e(line) + "</p>"
                        activity_html += "<pre style='white-space:pre-wrap;font:inherit'>" + e(review["body"]) + "</pre><p>" + e(review["note"]) + "</p></section>"
                if not account.get("ads"):
                    activity_html += "<p>No ad rows available. This does not prove there are no ads in Meta.</p>"
        if collaborators:
            partners = "<h2>Collaborator attribution</h2><p>Retrieved: " + e(collaborators["asOf"]) + (" · STALE" if collaborators.get("stale") else "") + "</p>"
            partners += "<p>" + e(collaborators.get("status", "")) + "</p>"
            for item in collaborators.get("rows", []):
                partners += f"<section><h3>{e(item['partnerName'])} · {e(item['label'])}</h3><p>{e(item['visits'])} tracked visits · {e(item['cohortOrders'])} attributed orders · {e(item['cohortSales'])} verified and delivered sales</p><p>Media spend: {e(item['spend'])} · Cost per completed sale: {e(item['costPerSale'])} · Visit conversion: {e(item['conversion'])}</p><p>Next test: {e(item['suggestion'])}</p></section>"
            partners += "<p>" + e(collaborators.get("limitations", "")) + "</p>"
        html = f'''<!doctype html><meta charset="utf-8"><title>Genie advertising report</title>
<style>body{{font:16px 'Segoe UI',sans-serif;background:#eef3f7;color:#213547;margin:40px}}h1{{color:#14594d}}.cards{{display:flex;gap:18px;flex-wrap:wrap}}section{{background:white;padding:24px;min-width:150px;border-radius:12px}}table{{width:100%;border-collapse:collapse;background:white}}td,th{{padding:14px;text-align:left;border-bottom:1px solid #ddd}}@media print{{button{{display:none}}body{{background:white;margin:0}}}}</style>
<h1>Genie · Advertising report</h1>{activity_html}<h2>Chat-Ad account · Campaign results</h2><p>{e(model['portfolio'])} · {e(model['period'])}</p>
<p>Retrieved: {e(model['asOf'])} · {'STALE SNAPSHOT' if model['stale'] else 'Saved snapshot'} · {e(model.get('source', 'No saved campaign summary'))}</p>
<div class="cards">{cards}</div><p>Link click rate: {e(model['ctr'])} · Cost / link click: {e(model['cpc'])}</p>
<p>{e(model['insight'])}</p><table><tr><th>Campaign</th><th>Spend</th><th>Impressions</th><th>Link clicks</th></tr>{rows}</table>
<p>{'No campaign rows returned for this period.' if not rows else ''}</p><p>{e(model['limitations'])}</p>{partners}
<button onclick="window.print()">Print / Save as PDF</button>'''
        directory = self.directory / "exports"
        directory.mkdir(exist_ok=True)
        path = directory / f"ads-{days}days-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.html"
        path.write_text(html, encoding="utf-8")
        return path

    def start_monitor(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        def run():
            while not self._stop.is_set():
                self.refresh()
                self._stop.wait(self.interval_seconds)
        self._thread = threading.Thread(target=run, name="ads-reporting", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=52)
