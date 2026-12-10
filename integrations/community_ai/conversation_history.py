"""Bounded, display-only conversation snapshot; never included in model prompts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any


def history_snapshot(messages: Any, *, page_id: str, recipient_id: str) -> dict:
    items = [item for item in messages if isinstance(item, dict)] if isinstance(messages, (list, tuple)) else []
    def timestamp(item: dict) -> float:
        try:
            at = datetime.fromisoformat(str(item.get("created_time", "")))
            return at.replace(tzinfo=timezone.utc).timestamp() if at.tzinfo is None else at.timestamp()
        except (ValueError, TypeError, OverflowError):
            return 0
    rows = []; used = 0; limited = False
    # Keep the newest messages if a very large thread exceeds the local view limit.
    for item in sorted(items, key=timestamp, reverse=True):
        sender = item.get("from") if isinstance(item.get("from"), dict) else {}
        sender_id = str(sender.get("id") or "")
        role = "page" if sender_id == page_id else "customer" if sender_id == recipient_id else "unknown"
        at = timestamp(item)
        text = str(item.get("message") or "")
        attached = bool(item.get("attachments") or item.get("shares") or item.get("sticker"))
        if not text and not attached:
            text = "[Message has no available text]"
        row = {"sender": str(sender.get("name") or ("Page" if role == "page" else "Customer" if role == "customer" else "Unknown sender"))[:180],
               "role": role, "time": datetime.fromtimestamp(at, timezone(timedelta(hours=6))).strftime("%d %b %Y · %I:%M %p") if at else "Time unavailable",
               "text": text, "attachment": attached}
        size = len(json.dumps(row, ensure_ascii=False).encode("utf-8"))
        if size > 1_000_000 or used + size > 1_000_000 or len(rows) >= 5000:
            limited = True
            continue
        used += size; rows.append(row)
    rows.reverse()
    return {"messages": rows, "available_count": len(items), "displayed_count": len(rows), "limited": limited}
