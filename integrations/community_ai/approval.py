"""Session-only, exact-message approval. No durable or blanket send permission."""
from __future__ import annotations

import secrets
from copy import deepcopy
import threading
import time
from typing import Callable

JOURNEY_STAGES = frozenset({"greeting", "reminder", "interest_detection", "present_interest",
    "problem_identification", "capability_presentation", "mentoring", "learning", "networking",
    "find_match", "career_counselling", "previous_beneficiary", "ask_capability", "services_brief",
    "guarantee", "boost_ups", "payment_discussion", "closing"})


class ReplyApprovals:
    def __init__(self, *, timeout: float = 120, on_change: Callable[[], None] | None = None) -> None:
        self.timeout = timeout
        self.on_change = on_change or (lambda: None)
        self._condition = threading.Condition()
        self._pending: dict[str, dict] = {}
        self._closed = False

    def pending(self) -> list[dict]:
        with self._condition:
            return [{key: value for key, value in item.items() if key not in {"decision", "deadline"} and not key.startswith("_")}
                    for item in self._pending.values() if item["deadline"] > time.monotonic() and item["decision"] is None]

    def request(self, payload: dict) -> bool:
        return self.request_result(payload)["approved"]

    def request_result(self, payload: dict) -> dict:
        fields = ("page", "page_id", "recipient", "recipient_id", "message_id", "conversation_id", "incoming", "reply")
        if any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in fields):
            return {"approved": False}
        if len(payload["reply"]) > 2000 or any(len(payload[key]) > 8000 for key in fields):
            return {"approved": False}
        key = secrets.token_urlsafe(24)
        with self._condition:
            if self._closed or self._pending:
                return {"approved": False}
            item = {name: payload[name] for name in fields}
            for name in ("stage", "scenario", "journey_action", "rule_draft", "draft_source"):
                if isinstance(payload.get(name), str):
                    item[name] = payload[name][:2000]
            item.update(id=key, decision=None, deadline=time.monotonic() + self.timeout,
                        revision=0, regenerating=False, generation_status="",
                        _generation_payload=deepcopy(payload.get("generation_payload")),
                        _conversation_history=deepcopy(payload.get("conversation_history")))
            self._pending[key] = item
        self.on_change()
        try:
            with self._condition:
                while not self._closed and item["decision"] is None:
                    remaining = item["deadline"] - time.monotonic()
                    if remaining <= 0:
                        break
                    self._condition.wait(remaining)
                approved = not self._closed and item["decision"] is True and time.monotonic() < item["deadline"]
                if (not self._closed and item["decision"] == "stage_change"
                        and time.monotonic() < item["deadline"]):
                    return {"approved": False, "stage_change": item["_selected_stage"]}
                return {"approved": True, "reply": item["_approved_reply"]} if approved else {"approved": False}
        finally:
            with self._condition:
                self._pending.pop(key, None)
            self.on_change()

    def assign_stage(self, key: str, stage: str) -> bool:
        with self._condition:
            item = self._pending.get(key)
            if (stage not in JOURNEY_STAGES or self._closed or not item
                    or item["decision"] is not None or item["deadline"] <= time.monotonic()
                    or item["regenerating"] or stage == item.get("stage")):
                return False
            item["_selected_stage"] = stage
            item["decision"] = "stage_change"
            self._condition.notify_all()
        self.on_change()
        return True

    def decide(self, key: str, approved: bool, *, reply: str | None = None) -> bool:
        with self._condition:
            item = self._pending.get(key)
            if self._closed or not item or item["decision"] is not None or item["deadline"] <= time.monotonic():
                return False
            if approved:
                if item["regenerating"]:
                    return False
                text = item["reply"] if reply is None else reply
                if not isinstance(text, str) or not text.strip() or len(text.strip()) > 2000:
                    return False
                item["_approved_reply"] = text.strip()
            item["decision"] = approved is True
            self._condition.notify_all()
        self.on_change()
        return True

    def begin_generation(self, key: str) -> tuple[str, dict] | None:
        with self._condition:
            item = self._pending.get(key)
            if (self._closed or not item or item["decision"] is not None or item["deadline"] <= time.monotonic()
                    or item["regenerating"] or not isinstance(item.get("_generation_payload"), dict)):
                return None
            ticket = secrets.token_urlsafe(18)
            item.update(regenerating=True, generation_status="Generating a new draft…", _generation_ticket=ticket)
            payload = deepcopy(item["_generation_payload"])
        self.on_change()
        return ticket, payload

    def conversation(self, key: str) -> dict:
        with self._condition:
            item = self._pending.get(key)
            if self._closed or not item or item["decision"] is not None or item["deadline"] <= time.monotonic():
                return {"ready": False, "messages": [], "status": "This draft expired or is no longer available."}
            history = item.get("_conversation_history")
            if not isinstance(history, dict) or not isinstance(history.get("messages"), list):
                return {"ready": False, "messages": [], "status": "Conversation history was not supplied. Reopen Genie to load the updated worker."}
            return {"ready": True, "recipient": item["recipient"], "page": item["page"], "conversation_id":item['conversation_id'],
                    "status": "Conversation snapshot loaded by Community AI. Times are in Bangladesh time.", **deepcopy(history)}

    def finish_generation(self, key: str, ticket: str, result: dict, mode: str) -> bool:
        with self._condition:
            item = self._pending.get(key)
            if (self._closed or not item or item["decision"] is not None or item["deadline"] <= time.monotonic()
                    or item.get("_generation_ticket") != ticket):
                return False
            item["regenerating"] = False
            reply = result.get("reply")
            if result.get("source") == "model" and isinstance(reply, str) and 0 < len(reply.strip()) <= 2000:
                item.update(reply=reply.strip(), draft_source="model", revision=item["revision"] + 1,
                            generation_status=mode.capitalize() + " model draft ready. Review before sending.")
            else:
                item["generation_status"] = mode.capitalize() + " model unavailable or unsuitable response. Your draft was kept."
        self.on_change()
        return True

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        self.on_change()

    def reopen(self) -> None:
        with self._condition:
            if self._pending:
                raise RuntimeError("Pending approval is still closing")
            self._closed = False
