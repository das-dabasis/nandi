"""Join verified Atlas attribution with uniquely mapped Meta ad reporting."""
from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

from .ads_reporting import ACCOUNT, metric
from .marketing import today

AD_FIELDS = "account_id,account_currency,account_timezone,ad_id,ad_name,spend,impressions,actions_link_click"
ID = re.compile(r"[A-Za-z0-9_-]{1,48}")


def validate_attribution(payload: dict, days: int) -> dict:
    if payload.get("service") != "atlas-partner-performance" or payload.get("schemaVersion") != 1 or payload.get("complete") is not True:
        raise ValueError("Incomplete attribution")
    start, end = date.fromisoformat(payload["from"]), date.fromisoformat(payload["to"])
    if (end-start).days+1 != days or payload.get("days") != days:
        raise ValueError("Attribution period mismatch")
    datetime.fromisoformat(payload["generatedAt"].replace("Z", "+00:00"))
    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) > 1000:
        raise ValueError("Invalid attribution rows")
    seen, mappings, clean = set(), set(), []
    for row in rows:
        partner, campaign = row.get("partnerId", ""), row.get("campaignId", "")
        if not ID.fullmatch(partner) or not ID.fullmatch(campaign) or campaign in seen:
            raise ValueError("Invalid tracking campaign")
        seen.add(campaign)
        item = {"partnerId": partner, "campaignId": campaign}
        for key in ("partnerName", "label", "creative", "hypothesis"):
            item[key] = str(row.get(key, ""))[:240]
        for key in ("visits", "telegramStarts", "orders", "verifiedSales", "cohortOrders", "cohortSales", "convertedVisits", "legacyOrders", "pendingReview", "pendingDelivery"):
            item[key] = metric(row[key], count=True)
            if item[key] is None:
                raise ValueError("Missing attribution count")
        if item["convertedVisits"] > item["visits"] or item["convertedVisits"] > item["cohortSales"]:
            raise ValueError("Invalid cohort counts")
        account, ad = row.get("metaAccountId"), row.get("metaAdId")
        if bool(account) != bool(ad) or account and (not re.fullmatch(r"[0-9]{1,30}", account) or not re.fullmatch(r"[0-9]{1,30}", ad)):
            raise ValueError("Invalid mapping")
        if account:
            if (account, ad) in mappings:
                raise ValueError("Duplicate Meta ad mapping")
            mappings.add((account, ad))
        item.update(metaAccountId=account, metaAdId=ad)
        item["revenue"] = []
        currencies = set()
        for money in row.get("revenue", []):
            currency = money.get("currency", "")
            if not re.fullmatch(r"[A-Z]{3,5}", currency) or currency in currencies:
                raise ValueError("Invalid revenue currency")
            currencies.add(currency)
            value = metric(money["value"])
            if value is None:
                raise ValueError("Missing revenue")
            item["revenue"].append({"currency": currency, "value": value})
        item["revenueKnownSales"] = metric(row.get("revenueKnownSales", 0), count=True)
        if item["revenueKnownSales"] is None or item["revenueKnownSales"] > item["cohortSales"]:
            raise ValueError("Invalid revenue coverage")
        clean.append(item)
    return {"from": str(start), "to": str(end), "generatedAt": payload["generatedAt"], "rows": clean}


def validate_ads(payload: dict) -> dict[str, dict]:
    if payload.get("error") or payload.get("status", "done") != "done" or payload.get("paging") or payload.get("next"):
        raise ValueError("Incomplete Meta reporting")
    rows = payload.get("data")
    if not isinstance(rows, list) or len(rows) > 5000 or payload.get("total_rows", len(rows)) != len(rows):
        raise ValueError("Incomplete Meta rows")
    result = {}
    for row in rows:
        ad = str(row.get("ad_id", ""))
        if str(row.get("account_id")) != ACCOUNT or not ad.isdigit() or ad in result or not re.fullmatch(r"[A-Z]{3}", row.get("account_currency", "")):
            raise ValueError("Invalid ad identity")
        result[ad] = {"currency": row["account_currency"], "timezone": str(row.get("account_timezone", ""))[:80], "spend": metric(row["spend"]),
                      "impressions": metric(row["impressions"], count=True), "clicks": metric(row["actions_link_click"], count=True)}
    return result


class PartnerPerformance:
    interval_seconds = 900

    def __init__(self, service: Any, ads: Any, directory: Path):
        self.service, self.ads = service, ads
        self.path = directory / "performance.sqlite"
        directory.mkdir(parents=True, exist_ok=True)
        self.status = "Refresh to load collaborator attribution from Atlas."
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS snapshots(id INTEGER PRIMARY KEY,days INTEGER,at TEXT,payload TEXT)")

    def save(self, attribution: dict, meta: dict | None, days: int) -> None:
        value = {"attribution": validate_attribution(attribution, days), "ads": validate_ads(meta) if meta is not None else None}
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO snapshots(days,at,payload) VALUES(?,?,?)", (days, datetime.now(timezone.utc).isoformat(), json.dumps(value)))

    def refresh(self, days: int = 7) -> None:
        if days not in {7,30,90} or not self._lock.acquire(blocking=False):
            return
        try:
            origin, token = self.service._configuration()
            response = self.service._http.request("GET", origin + "/api/admin/partner-performance", params={"days": days},
                headers={"Authorization": "Bearer " + token}, timeout=25, allow_redirects=False)
            if response.status_code != 200:
                raise ValueError("Atlas endpoint unavailable")
            attribution = response.json()
            validated = validate_attribution(attribution, days)
            meta = None
            key = self.ads.credentials.get("windsor-reporting", "WINDSOR_API_KEY")
            if key:
                try:
                    response = self.ads.http.request("GET", "https://connectors.windsor.ai/facebook",
                        params={"api_key": key, "select_accounts": ACCOUNT, "fields": AD_FIELDS,
                                "date_from": validated["from"], "date_to": validated["to"], "include_objects_without_insights": "true"},
                        timeout=25, allow_redirects=False)
                    if response.status_code == 200:
                        candidate = response.json()
                        validate_ads(candidate)
                        meta = candidate
                except Exception:
                    pass
            self.save(attribution, meta, days)
            self.status = "Attribution synced. " + ("Meta ad reporting synced." if meta is not None else "Meta costs unavailable; no cost estimates shown.")
        except Exception:
            self.status = "Collaborator report unavailable. Check the Atlas endpoint release and private admin settings. Previous snapshot retained."
        finally:
            self._lock.release()
            self.service.on_change()

    def dashboard(self, days: int = 7) -> dict:
        with closing(sqlite3.connect(self.path)) as db, db:
            saved = db.execute("SELECT at,payload FROM snapshots WHERE days=? ORDER BY id DESC LIMIT 1", (days,)).fetchone()
        model = {"ready": bool(saved), "status": self.status, "asOf": "Not synced", "rows": [], "stale": False,
                 "limitations": "Visits are first-touch browser referrals, not Meta clicks. Shared links, bots, blocked storage and cross-device journeys can affect attribution. Recent cohorts are still maturing for 30 days. Recommendations are hypotheses, not automatic campaign or budget changes. Cost per completed sale excludes tax, fees and collaborator charges; it is not profit."}
        if not saved:
            return model
        at, payload = saved[0], json.loads(saved[1])
        attribution, ads = payload["attribution"], payload["ads"]
        model.update(asOf=at, period=attribution["from"] + " to " + attribution["to"],
                     stale=(datetime.now(timezone.utc)-datetime.fromisoformat(at)).total_seconds()>1800 or attribution["to"]!=today())
        for row in attribution["rows"]:
            item = dict(row)
            item["link"] = "https://atlascrm-c5722.web.app/?catalog=1&ref=" + row["partnerId"] + "&campaign=" + row["campaignId"] + "&utm_source=facebook&utm_medium=paid&utm_campaign=" + row["campaignId"] + "&utm_content=" + row["campaignId"]
            ad = ads.get(row["metaAdId"]) if ads is not None and row["metaAccountId"] == ACCOUNT else None
            spend = Decimal(ad["spend"]) if ad and ad["spend"] is not None else None
            aligned = bool(ad and ad.get("timezone") in {"Asia/Dhaka", "Asia/Dacca"})
            item["spend"] = f"{ad['currency']} {spend:,.2f}" if spend is not None else "Unavailable"
            item["costPerSale"] = f"{ad['currency']} {spend / row['cohortSales']:,.2f}" if aligned and spend is not None and row["cohortSales"] else "—"
            item["conversion"] = f"{100 * row['convertedVisits'] / row['visits']:.1f}%" if row["visits"] else "—"
            item["revenueText"] = " · ".join(f"{money['currency']} {Decimal(money['value']):,.2f}" for money in row["revenue"]) or "No completed-sale revenue reported"
            item["mediaReturn"] = "Unavailable"
            if aligned and spend and row["cohortSales"] and row["revenueKnownSales"] == row["cohortSales"] and len(row["revenue"]) == 1 and row["revenue"][0]["currency"] == ad["currency"]:
                item["mediaReturn"] = f"{Decimal(row['revenue'][0]['value']) / spend:.2f}x"
            notes = []
            if not row["metaAdId"]:
                notes.append("Link this tracking campaign to its unique Meta ad ID to compare costs.")
            elif row["metaAccountId"] != ACCOUNT:
                notes.append("Mapped ad belongs to another account; this dashboard cannot read its costs.")
            elif ad is None:
                notes.append("No Meta row available for the mapped ad. Check access and the reporting period.")
            elif not aligned:
                notes.append("Meta timezone is unverified or differs from Atlas Bangladesh dates; cost-per-sale and revenue/spend ratios are withheld.")
            if row["pendingReview"]:
                notes.append("Review submitted payment evidence before judging the creative.")
            if row["pendingDelivery"]:
                notes.append("Complete verified-order delivery before judging completed-sale performance.")
            if row["legacyOrders"]:
                notes.append("Some older orders lack visit IDs and are excluded from cohort conversion.")
            if row["visits"] < 100 or row["cohortSales"] < 5:
                notes.append("Limited evidence: collect more verified outcomes before ranking collaborators or increasing spend.")
            if row["visits"] >= 100 and not row["cohortOrders"]:
                notes.append("Test landing-page clarity and the Telegram handoff; change one element at a time.")
            elif row["cohortSales"] >= 5:
                notes.append("Compare this creative with a separately tagged variant; keep audience and duration comparable.")
            item["suggestion"] = " ".join(notes)
            model["rows"].append(item)
        model["rows"].sort(key=lambda row:(row["partnerName"],row["campaignId"]))
        return model

    def start_monitor(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        def run():
            while not self._stop.is_set():
                self.refresh()
                self._stop.wait(self.interval_seconds)
        self._stop.clear()
        self._thread = threading.Thread(target=run, name="partner-performance", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=52)
