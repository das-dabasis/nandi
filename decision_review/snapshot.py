"""Immutable, deliberately limited input for a model review."""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any


FIELDS = ("id", "session", "phase", "time_ms", "engine_time_ms", "published_ms",
          "event_occurrence_ms", "event_received_ms", "symbol", "timeframe", "decision",
          "score", "threshold", "threshold_status", "event_layer", "confidence",
          "indicator_bias", "microstructure_bias", "price", "reasons", "events",
          "event_type", "event_score", "event_confidence", "direction", "event_price",
          "event_source", "detail", "event_reasons")
EVENT_FIELDS = ("event_type", "event_score", "confidence", "direction", "price",
                "source", "detail", "reasons", "decision", "event_occurrence_ms", "event_received_ms")
CONTEXT_FIELDS = ("timeline_sums", "timeline_contributions", "timeline_candle_patterns",
                  "scoring_mode")
RISK_FIELDS = ("entry_mode", "bot_risk", "leverage", "safe_entry_enabled",
               "position_side", "position_size", "trailing_enabled")


def _clean(value: Any, depth: int = 0) -> Any:
    if depth > 5:
        return None
    if isinstance(value, str):
        value = value[:1000]
        if re.search(r"(?i)\b(?:api[_ -]?key|secret|token|password|credential|account[_ -]?id|"
                     r"private[_ -]?key|recovery[_ -]?code|signed[_ -]?url|account)\b", value):
            return "[redacted sensitive text]"
        value = re.sub(r"(?i)(api[_ -]?key|secret|token|password|credential)\s*[:=]\s*\S+",
                       r"\1=[redacted]", value)
        value = re.sub(r"(?i)\b(?:sk-[a-z0-9_-]{12,}|bearer\s+\S+)\b", "[redacted]", value)
        value = re.sub(r"\b[A-Za-z0-9+/]{48,}={0,2}\b", "[redacted]", value)
        value = re.sub(r"(?i)https?://\S+", "[url redacted]", value)
        value = re.sub(r"(?i)\b[A-Z]:\\(?:[^\s]+\\)*[^\s]+", "[path redacted]", value)
        return value
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, list):
        return [_clean(item, depth + 1) for item in value[:60]]
    if isinstance(value, dict):
        return {str(key)[:80]: _clean(item, depth + 1) for key, item in list(value.items())[:100]
                if isinstance(key, str) and not _secret_key(key)}
    return None


def _secret_key(key: str) -> bool:
    lowered = key.lower()
    return any(word in lowered for word in ("secret", "token", "password", "credential", "api_key",
                                             "account", "database", "path", "url", "signature"))


def capture(row: dict[str, Any]) -> tuple[dict[str, Any], str]:
    if not row.get("id") or row.get("decision") not in {"LONG", "SHORT", "WAIT", "NO DECISION"}:
        raise ValueError("Select a captured engine moment.")
    snapshot = {key: _clean(row[key]) for key in FIELDS if key in row}
    if isinstance(snapshot.get("events"), list):
        snapshot["events"] = [{key: _clean(event[key]) for key in EVENT_FIELDS if key in event}
                              for event in snapshot["events"] if isinstance(event, dict)]
    context = row.get("context")
    if isinstance(context, dict):
        snapshot["indicator_context"] = {key: _clean(context[key]) for key in CONTEXT_FIELDS if key in context}
    # Captured groups currently expose formatted timeline rows but not raw context.
    if isinstance(row.get("timeline_rows"), list):
        snapshot["timeframe_contributions"] = _clean(row["timeline_rows"])
    if isinstance(row.get("risk_settings"), dict):
        snapshot["captured_risk_settings"] = {key: _clean(row["risk_settings"][key])
                                              for key in RISK_FIELDS if key in row["risk_settings"]}
    snapshot["engine_confidence_kind"] = "heuristic, not a calibrated profit probability"
    snapshot["data_origin"] = "captured engine evidence; missing fields were not recorded"
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return snapshot, hashlib.sha256(encoded.encode("utf-8")).hexdigest()
