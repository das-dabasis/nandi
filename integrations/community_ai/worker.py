"""Child entrypoint; runs with Community AI's Python and working directory."""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
from urllib.request import Request, urlopen

if __package__:
    from .journey_context import read_journey_context
    from .conversation_history import history_snapshot
else:
    from journey_context import read_journey_context
    from conversation_history import history_snapshot


def publish(kind: str, **fields: object) -> None:
    print(json.dumps({"kind": kind, **fields}), flush=True)


def failure_reason(error: object) -> str:
    """Map failures to safe descriptions without exposing Graph URLs or secrets."""
    text = str(error or "").lower()
    if not text:
        return ""
    if "another app" in text and "controlling" in text:
        return "Another Facebook app controls this conversation."
    if "access token" in text or "session has expired" in text:
        return "Facebook authentication needs attention."
    if "permission" in text:
        return "Facebook permissions need attention."
    if "reply window" in text or "24 hour" in text:
        return "Facebook rejected the reply window."
    if any(word in text for word in ("connection", "timed out", "timeout", "urlopen")):
        return "A network connection failed."
    return "A Facebook check or reply failed."


class BridgeReplyGenerator:
    def __init__(self, original: object, endpoint: str, token: str) -> None:
        self.original = original
        self.endpoint = endpoint
        self.token = token
        self.approved: dict | None = None

    def generate(self, conversation: object) -> str | None:
        while True:
            result = self._generate_once(conversation)
            if not isinstance(result, dict):
                return result
            from reply_intelligence.services.manual_stage import assign_stage
            assign_stage(str(conversation.conversation_id),
                         str(conversation.latest_customer_message_id or ""), result["stage_change"])
            publish("stage_changed", summary="Customer journey stage assigned; preparing a fresh draft.")

    def _generate_once(self, conversation: object) -> str | dict | None:
        self.approved = None
        draft = self.original.generate(conversation)
        # An intentional empty result from existing rules must not become an AI reply.
        if not draft:
            return None
        # Worker.py is executed directly from the other project's environment.
        journey = read_journey_context(conversation)
        publish("generating")
        context = json.dumps({
            "page_name": conversation.page_name,
            "messages": sorted(list(conversation.messages), key=lambda item: str(item.get("created_time", "")))[-12:],
        }, ensure_ascii=False)
        generation_input = {"draft": draft, "message": conversation.latest_customer_message,
                           "context": context, "journey": journey, "require_journey": True,
                           "conversation_id": str(conversation.conversation_id),
                           "message_id": str(conversation.latest_customer_message_id or "")}
        data = json.dumps(generation_input, ensure_ascii=False).encode("utf-8")
        request = Request(self.endpoint, data=data, headers={
            "Authorization": "Bearer " + self.token, "Content-Type": "application/json",
        })
        # If Genie disappears, fail this generation rather than send an unattended fallback.
        with urlopen(request, timeout=150) as response:
            result = json.load(response)
        reply = str(result.get("reply") or "").strip()
        if not reply or len(reply) > 2000:
            raise ValueError("Genie returned an invalid Facebook reply")
        with Path("genie_reply_history.jsonl").open("a", encoding="utf-8") as history:
            history.write(json.dumps({
                "created_at": datetime.now(timezone.utc).isoformat(),
                "conversation_id": conversation.conversation_id,
                "message_id": conversation.latest_customer_message_id,
                "reply": reply, "model": result.get("model"), "source": result.get("source"),
                "status": "generated",
            }, ensure_ascii=False) + "\n")
        publish("generated", model=result.get("model"), source=result.get("source"))
        preview = {"page": str(conversation.page_name or "Configured Facebook Page"),
                   "page_id": str(conversation.page_id or ""),
                   "recipient": str(conversation.customer_name or "Facebook customer"),
                   "recipient_id": str(conversation.customer_id),
                   "conversation_id": str(conversation.conversation_id),
                   "message_id": str(conversation.latest_customer_message_id or ""),
                   "incoming": str(conversation.latest_customer_message or ""), "reply": reply,
                   "stage": str((journey or {}).get("stage", "")),
                   "scenario": str((journey or {}).get("scenario", "")),
                   "journey_action": str((journey or {}).get("action", "")),
                   "rule_draft": draft, "draft_source": str(result.get("source") or "existing_rules"),
                   "generation_payload": generation_input,
                   "conversation_history": history_snapshot(conversation.messages, page_id=str(conversation.page_id or ""), recipient_id=str(conversation.customer_id))}
        request = Request(self.endpoint.rsplit("/", 1)[0] + "/approval", data=json.dumps(preview, ensure_ascii=False).encode("utf-8"),
                          headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
        with urlopen(request, timeout=130) as response:
            decision = json.load(response)
        if decision.get("stage_change") and decision.get("approved") is False:
            return {"stage_change": decision["stage_change"]}
        if decision.get("approved") is not True:
            publish("approval_rejected")
            return None
        approved_reply = decision.get("reply", reply)
        if not isinstance(approved_reply, str) or not 0 < len(approved_reply.strip()) <= 2000:
            raise ValueError("Invalid approved reply")
        reply = approved_reply.strip()
        preview["reply"] = reply
        self.approved = {**preview, "deadline": time.monotonic() + 15}
        return reply


class ApprovedSender:
    """Consume one exact approval and recheck the conversation before the existing send."""
    def __init__(self, sender: object, generator: BridgeReplyGenerator, stop: threading.Event) -> None:
        self.original = sender
        self.generator = generator
        self.stop = stop

    def send(self, recipient_id: str, message: str) -> object:
        approval = self.generator.approved
        self.generator.approved = None  # Never reuse approval after failure or uncertain outcome.
        if (not approval or self.stop.is_set() or approval["recipient_id"] != str(recipient_id)
                or approval["reply"] != message or approval["deadline"] <= time.monotonic()):
            raise ValueError("Facebook message has no current exact approval")
        client = self.original._client
        if str(client._config.page_id) != approval["page_id"]:
            raise ValueError("Facebook Page changed; review a new draft")
        messages = client.get_messages(approval["conversation_id"])
        latest = max(messages, key=lambda item: datetime.fromisoformat(item["created_time"]), default=None)
        if (not latest or str(latest.get("id")) != approval["message_id"]
                or str(latest.get("from", {}).get("id")) != str(recipient_id)):
            raise ValueError("Conversation changed; review a new draft")
        if approval.get("stage"):
            current = read_journey_context(SimpleNamespace(conversation_id=approval["conversation_id"],
                                                          latest_customer_message_id=approval["message_id"]))
            if (not current or current.get("stage") != approval["stage"]
                    or current.get("scenario", "") != approval.get("scenario", "")
                    or current.get("action", "") != approval.get("journey_action", "")):
                raise ValueError("Journey changed; review a new draft")
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(latest["created_time"])).total_seconds()
        if not 0 <= age < 24 * 3600 or self.stop.is_set() or time.monotonic() >= approval["deadline"]:
            raise ValueError("Approval or Facebook reply window expired")
        return self.original.send(recipient_id, message)


def main() -> int:
    sys.path.insert(0, str(Path.cwd()))
    from dotenv import load_dotenv
    load_dotenv(Path.cwd() / ".env", override=True)
    from reply_facebook.auto_reply.pipeline import build_pipeline
    from reply_facebook.auto_reply.reply_generator import build_reply_generator
    from reply_facebook.auto_reply.worker_lock import ReplyWorkerLock

    if "--check" in sys.argv:
        from reply_facebook.auto_reply.config import load_config
        load_config()
        with ReplyWorkerLock():
            publish("checked", summary="Dependencies, Facebook configuration and worker lock are ready.")
        return 0

    stop = threading.Event()

    def watch_parent() -> None:
        # EOF also stops the worker if Genie exits unexpectedly.
        sys.stdin.readline()
        stop.set()

    threading.Thread(target=watch_parent, daemon=True).start()
    generator = BridgeReplyGenerator(build_reply_generator(), os.environ["GENIE_REPLY_ENDPOINT"],
                                    os.environ["GENIE_REPLY_TOKEN"])
    with ReplyWorkerLock():
        pipeline = build_pipeline(reply_generator=generator)
        pipeline._sender = ApprovedSender(pipeline._sender, generator, stop)
        publish("ready", summary="Monitoring the configured Facebook Page every five seconds.")
        while not stop.is_set():
            result = pipeline.run_once(initialize_unknown=False)
            # Omit Graph API error text; it can contain sensitive request details.
            summary = asdict(result)
            publish("poll", sent=summary["sent_count"], failed=summary["failed_count"],
                    checked=summary.get("error_message") is None,
                    reason=failure_reason(summary.get("error_message")))
            stop.wait(5)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        publish("error", summary="Community AI worker failed. Check its environment and Facebook configuration.")
        raise SystemExit(1)
