"""Presentation-only dashboard and portable shareholder report from validated facts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path
from typing import Any

from .business import validate_report


def dashboard_model(report: dict[str, Any] | None, *, now: datetime | None = None) -> dict[str, Any]:
    if not report:
        return {"ready": False, "summary": "Refresh the business report to load verified Atlas data.",
                "metrics": [], "money": [], "queues": [], "products": [], "limitations": []}
    report = validate_report(report)
    totals = report["totals"]
    generated = datetime.fromisoformat(report["generatedAt"])
    age = max(0, int(((now or datetime.now(timezone.utc)) - generated).total_seconds() / 60))
    review, delivery = totals["awaitingReview"], totals["awaitingDelivery"]
    summary = (f"{totals['ordersCreated']} new orders in the reporting period. "
        f"{totals['paymentsVerified']} payments manually verified and {totals['deliveriesCompleted']} deliveries recorded. "
        + (f"Next priority: review {review} payment submission{'s' if review != 1 else ''}." if review else
           f"Next priority: deliver {delivery} verified order{'s' if delivery != 1 else ''}." if delivery else "No payment-review or verified-delivery backlog found."))
    metrics = [{"label": "New orders", "value": totals["ordersCreated"], "note": "Created in reporting period", "color": "#2563eb"},
        {"label": "Verified payments", "value": totals["paymentsVerified"], "note": "Manually approved in period", "color": "#0e8874"},
        {"label": "Completed deliveries", "value": totals["deliveriesCompleted"], "note": "Recorded in reporting period", "color": "#7353ba"},
        {"label": "Needs attention", "value": review + delivery, "note": "Review + delivery queues, all dates", "color": "#b66a16"}]
    queues = [{"label": "Awaiting payment", "value": totals["pendingPayment"], "overdue": 0, "color": "#7990ac"},
        {"label": "Payment review", "value": review, "overdue": totals["reviewOver24h"], "color": "#d28a29"},
        {"label": "Ready for delivery", "value": delivery, "overdue": totals["deliveryOver24h"], "color": "#258b79"}]
    maximum = max([1, *(row["value"] for row in queues)])
    for row in queues:
        row["fraction"] = row["value"] / maximum
    products = report.get("topProducts", [])
    product_max = max([1, *(row["orders"] for row in products)])
    money = [{**row, "orderLabel": f"{row['currency']} {row['orderValue']:,.2f}",
              "receiptLabel": f"{row['currency']} {row['verifiedReceipts']:,.2f}",
              "orderFraction": row["orderValue"] / max(row["orderValue"], row["verifiedReceipts"], 1),
              "receiptFraction": row["verifiedReceipts"] / max(row["orderValue"], row["verifiedReceipts"], 1)} for row in report["money"]]
    return {"ready": True, "title": "Atlas Market", "subtitle": "Shareholder business overview",
        "period": f"Last {report['window']['days']} days", "asOf": generated.astimezone(timezone(timedelta(hours=6))).strftime("%d %b %Y, %I:%M %p Bangladesh time"),
        "stale": age > 30, "ageMinutes": age, "complete": report["coverage"]["complete"],
        "coverageLabel": f"{report['coverage']['scanned']} order records checked · {report['coverage']['invalid']} invalid records",
        "summary": summary, "metrics": metrics, "money": money, "queues": queues,
        "products": [{**row, "fraction": row["orders"] / product_max} for row in products],
        "priority": " · ".join(([f"Review {review} payment submission{'s' if review != 1 else ''}"] if review else [])
            + ([f"Deliver {delivery} verified order{'s' if delivery != 1 else ''}"] if delivery else [])) or "No payment-review or delivery backlog found.",
        "limitations": ["Order value includes unpaid orders. It is not collected revenue.",
            "Receipts reflect manual payment approval, not independent bank reconciliation.",
            "Currencies are separate. No USD/USDT conversion or combined total is assumed.",
            "Profit is not available: actual costs, fees and refunds are not recorded.",
            "Activity counts are separate period flows, not a customer conversion funnel.",
            "This report covers Telegram shop orders, not Firebase leads or website traffic."]}


def render_dashboard_html(report: dict[str, Any] | None, *, now: datetime | None = None) -> str:
    model = dashboard_model(report, now=now)
    if not model["ready"]:
        raise ValueError("Retrieve an Atlas business report before exporting.")
    e = lambda value: escape(str(value), quote=True)
    def bar(fraction: float, color: str) -> str:
        return f'<div class="track" aria-hidden="true"><span style="width:{fraction * 100:.3f}%;background:{color}"></span></div>'
    metrics = ''.join(f'<article class="metric" style="--tone:{row["color"]}"><span>{e(row["label"])}</span><strong>{row["value"]}</strong><small>{e(row["note"])}</small></article>' for row in model["metrics"])
    queues = ''.join(f'<div class="bar-row"><div><span>{e(row["label"])}</span><b>{row["value"]}</b></div>{bar(row["fraction"], row["color"])}<small>{row["overdue"]} older than 24 hours</small></div>' if row["label"] != 'Awaiting payment' else f'<div class="bar-row"><div><span>{e(row["label"])}</span><b>{row["value"]}</b></div>{bar(row["fraction"], row["color"])}<small>Not yet submitted for review</small></div>' for row in model["queues"])
    money = ''.join(f'<article class="money"><h3>{e(row["currency"])}</h3><div class="bar-row"><div><span>New-order value</span><b>{e(row["orderLabel"])}</b></div>{bar(row["orderFraction"], "#4975d1")}</div><div class="bar-row"><div><span>Verified receipts</span><b>{e(row["receiptLabel"])}</b></div>{bar(row["receiptFraction"], "#208c78")}</div></article>' for row in model["money"]) or '<p>No monetary amounts recorded.</p>'
    products = ''.join(f'<div class="bar-row"><div><span>{e(row["name"])}</span><b>{row["orders"]}</b></div>{bar(row["fraction"], "#7969bf")}</div>' for row in model["products"]) or '<p>No new product orders recorded.</p>'
    warnings = ('<div class="warning">Incomplete coverage: totals may be understated. Review the source records before making decisions.</div>' if not model["complete"] else '') + ('<div class="warning">This saved snapshot is older than 30 minutes. Refresh it before an operating decision.</div>' if model["stale"] else '')
    limitations = ''.join('<li>'+e(line)+'</li>' for line in model["limitations"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Atlas Market — shareholder overview</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#eef2f6;color:#24344b;font:14px 'Segoe UI',Arial,sans-serif}}main{{max-width:1100px;margin:32px auto;padding:0 28px 36px}}header{{display:flex;justify-content:space-between;gap:20px;align-items:center;margin-bottom:25px}}.brand{{font-size:24px;font-weight:750;color:#154f48}}.eyebrow{{font-size:10px;letter-spacing:1.8px;color:#718299;font-weight:700}}h1{{font-size:30px;letter-spacing:-1px;margin:10px 0 6px}}h2{{font-size:17px;margin:0 0 8px}}h3{{font-size:18px;margin:0 0 14px}}p{{line-height:1.6}}.muted,small{{color:#738298}}.period{{border-radius:20px;padding:7px 13px;background:#e1ece8;color:#256958;white-space:nowrap}}button{{padding:9px 15px;background:white;border:1px solid #cfdae2;border-radius:7px;cursor:pointer;color:#304863}}.hero{{background:#173f39;color:white;border-radius:14px;padding:24px 28px;margin-bottom:20px}}.hero .eyebrow{{color:#a5c9b9}}.hero p{{margin:10px 0 0;font-size:16px;max-width:850px}}.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}}.metric{{background:white;border:1px solid #dee5ed;border-radius:10px;padding:20px;border-top:3px solid var(--tone)}}.metric>span{{font-size:12px;color:#6d7c91}}.metric strong{{display:block;font-size:37px;color:var(--tone);margin:9px 0}}.metric small{{font-size:10px;line-height:1.4;display:block}}.two-col{{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:20px}}.panel{{background:white;border:1px solid #dee5ed;border-radius:12px;padding:22px;margin-top:20px}}.two-col .panel{{margin:0}}.panel>p{{font-size:11px;margin:0 0 20px;color:#738298}}.bar-row{{margin:18px 0}}.bar-row>div:first-child{{display:flex;justify-content:space-between;align-items:baseline;gap:15px;font-size:12px}}.bar-row span{{overflow-wrap:anywhere}}.bar-row b{{white-space:nowrap}}.track{{height:9px;background:#edf1f6;border-radius:10px;margin:9px 0;overflow:hidden}}.track span{{display:block;height:100%;border-radius:10px}}small{{font-size:10px}}.money-grid{{display:grid;grid-template-columns:repeat(2,1fr);gap:22px}}.money{{background:#f8fafc;border:1px solid #e6ebf1;border-radius:9px;padding:18px}}.action{{background:#fff7e8;color:#825d28;padding:13px 17px;border-radius:8px;font-size:12px;margin-top:20px}}.warning{{padding:12px 15px;border-radius:8px;border:1px solid #e5bc68;background:#fff5dc;margin:12px 0;font-size:12px}}.notes{{font-size:11px;color:#6b798b;line-height:1.8;padding-left:18px}}footer{{font-size:10px;color:#7d8b9d;display:flex;justify-content:space-between;gap:20px;margin-top:20px}}@media(max-width:700px){{main{{padding:18px;margin:0}}header{{align-items:flex-start;flex-wrap:wrap}}.metrics,.money-grid{{grid-template-columns:repeat(2,1fr)}}.two-col{{grid-template-columns:1fr}}h1{{font-size:25px}}.metric{{padding:16px}}}}@media(max-width:420px){{.money-grid{{grid-template-columns:1fr}}.bar-row>div:first-child{{flex-wrap:wrap;gap:5px}}footer{{flex-direction:column}}}}@media print{{body{{background:white}}main{{margin:0;max-width:none;padding:10px}}button{{display:none}}.panel,.metric,.hero,.money{{break-inside:avoid}}.hero{{print-color-adjust:exact}}.track span,.metric{{print-color-adjust:exact}}@page{{size:A4;margin:13mm}}}}
</style></head><body><main><header><div><div class="brand">atlas market.</div><h1>Shareholder business overview</h1><div class="muted">Data as of {e(model["asOf"])}</div></div><div><span class="period">{e(model["period"])}</span> <button onclick="window.print()">Print / Save as PDF</button></div></header>
{warnings}<section class="hero"><div class="eyebrow">WHAT THE NUMBERS SAY</div><p>{e(model["summary"])}</p></section><section class="metrics" aria-label="Period activity and current attention counts">{metrics}</section>
<section class="panel"><h2>Orders versus verified receipts</h2><p>Amounts for the reporting period. Order value includes unpaid orders; currencies are never combined.</p><div class="money-grid">{money}</div></section>
<div class="two-col"><section class="panel"><h2>Current operating workload</h2><p>Active queues across all dates. Bar lengths compare queue sizes.</p>{queues}<div class="action">{e(model["priority"])}</div></section><section class="panel"><h2>Most ordered products</h2><p>Ranked by new-order count in the reporting period. This is not a profit ranking.</p>{products}</section></div>
<section class="panel"><h2>How to read this report</h2><ul class="notes">{limitations}</ul></section><footer><span>{e(model["coverageLabel"])} · {'Complete scan' if model['complete'] else 'Incomplete scan'}</span><span>Aggregate snapshot · generated by Genie · contains no buyer identities</span></footer></main></body></html>'''


def export_dashboard(report: dict[str, Any] | None, directory: Path) -> Path:
    html = render_dashboard_html(report)
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    path = directory / f"atlas-shareholder-report-{stamp}.html"
    path.write_text(html, encoding="utf-8")
    return path
