"""Constrain model assistance to a rule-owned stage; never write journey state."""
from __future__ import annotations

import json
import re


def context_for_model(payload: dict) -> dict | None:
    value = payload.get("journey")
    if not isinstance(value, dict) or value.get("version") != 1 or value.get("stage_owner") != "community_ai":
        return None
    if (not isinstance(value.get("stage"), str) or not re.fullmatch(r"[a-z][a-z_]{0,63}", value["stage"])
            or not payload.get("message_id") or not payload.get("conversation_id")
            or value.get("message_id") != payload["message_id"] or value.get("conversation_id") != payload["conversation_id"]):
        return None
    result = {key: value[key][:400] for key in ("stage", "scenario", "scenario_step", "strategy", "action", "purpose", "goal")
              if isinstance(value.get(key), str)}
    result["allowed_to_continue"] = value.get("allowed_to_continue") is True
    for key in ("interests", "unresolved_needs", "open_questions", "recent_rule_drafts"):
        result[key] = [item[:400] for item in value.get(key, [])[:8] if isinstance(item, str)] if isinstance(value.get(key), list) else []
    return result


def constrained_reply(raw: str, *, stage: str, rule_draft: str) -> str | None:
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return None
    if not isinstance(value, dict) or set(value) != {"stage", "reply"} or value["stage"] != stage:
        return None
    reply = value["reply"]
    if not isinstance(reply, str) or not 0 < len(reply.strip()) <= 2000:
        return None
    # Avoid new amounts, phone numbers, discounts or resource links from paraphrasing.
    numbers = lambda text: set(re.findall(r"\b\d+(?:[.,]\d+)?%?", text))
    links = lambda text: set(re.findall(r"(?:https?://|www\.)[^\s<>]+", text, flags=re.I))
    currencies = lambda text: set(re.findall(r"\b(?:USD|USDT|BDT|TK|EUR|GBP)\b|[$€£৳]", text, flags=re.I))
    if not numbers(reply).issubset(numbers(rule_draft)) or not links(reply).issubset(links(rule_draft)):
        return None
    if not {x.upper() for x in currencies(reply)}.issubset({x.upper() for x in currencies(rule_draft)}):
        return None
    return reply.strip()
