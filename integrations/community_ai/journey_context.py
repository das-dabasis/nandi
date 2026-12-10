"""Read-only projection of Community AI's persisted journey, never a second engine."""
from __future__ import annotations

from typing import Any


def snapshot(journey: Any, *, conversation_id: str, message_id: str) -> dict | None:
    if (str(journey.conversation_id) != conversation_id or not message_id
            or str(journey.understanding.latest_message_id) != message_id):
        return None
    stage = journey.current_stage.value
    metadata = journey.context.metadata
    action = metadata.get("last_next_best_action", {})
    progress = metadata.get("conversation_progress", {})
    if not isinstance(action, dict) or not isinstance(progress, dict):
        return None
    def text(value: Any, limit: int = 400) -> str:
        return value[:limit] if isinstance(value, str) else ""
    def strings(values: Any) -> list[str]:
        return [text(value) for value in values[:8] if isinstance(value, str)] if isinstance(values, list) else []
    questions = progress.get("open_questions", [])
    return {"version": 1, "conversation_id": conversation_id, "message_id": message_id,
            "stage": stage, "stage_owner": "community_ai", "scenario": text(metadata.get("active_scenario")),
            "scenario_step": text(metadata.get("active_scenario_step_id")),
            "strategy": text(journey.reply.selected_reply_strategy),
            "action": text(action.get("action") or progress.get("recommended_next_action")),
            "purpose": text(action.get("reason")), "goal": text(progress.get("current_goal")),
            "allowed_to_continue": journey.trust.allowed_to_continue is True,
            "interests": strings(journey.user_profile.discovered_interests),
            "unresolved_needs": strings(progress.get("unresolved_user_needs")),
            "open_questions": [text(q.get("prompt")) for q in questions[:6] if isinstance(q, dict) and q.get("status") == "open"] if isinstance(questions, list) else [],
            "recent_rule_drafts": strings(journey.reply.reply_history[-4:])}


def read_journey_context(conversation: Any) -> dict | None:
    # Imports resolve in the Community AI worker's existing environment only.
    # Do not load_journey on a missing file: that API creates new state by design.
    try:
        from reply_intelligence.engines.memory_engine import MemoryEngine
        path = MemoryEngine.journey_path_for_conversation(conversation.conversation_id)
        if not path.is_file() or path.stat().st_size > 2_000_000:
            return None
        journey = MemoryEngine(journey_path=path).load_journey(conversation.conversation_id)
        return snapshot(journey, conversation_id=str(conversation.conversation_id),
                        message_id=str(conversation.latest_customer_message_id or ""))
    except Exception:
        # Missing/old/corrupt/incompatible state keeps existing rules as the fallback.
        return None
