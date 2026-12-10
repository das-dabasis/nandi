"""Explain reported targeting and propose manual tests; no advertising mutations."""
from __future__ import annotations

import json
from typing import Any


def audience_summary(raw: Any) -> dict:
    """Retain a small human-readable allowlist, not custom-audience IDs or raw specs."""
    try:
        if isinstance(raw, str):
            if len(raw) > 100000:
                raise ValueError("Oversize targeting")
            raw = json.loads(raw)
        if not isinstance(raw, dict) or not raw:
            raise ValueError("Missing targeting")
        lines = []
        geo = raw.get("geo_locations", {})
        countries = geo.get("countries", []) if isinstance(geo, dict) else []
        if isinstance(countries, list) and countries:
            lines.append("Location: " + ", ".join("Bangladesh" if c == "BD" else str(c)[:10] for c in countries[:20]))
        low, high = raw.get("age_min"), raw.get("age_max")
        if type(low) is int and type(high) is int:
            lines.append(f"Age settings: {low}–{high}")
        groups = raw.get("flexible_spec", [])
        if isinstance(groups, list):
            for group in groups[:10]:
                if not isinstance(group, dict):
                    continue
                values = []
                for key, label in (("interests", "Interests"), ("education_majors", "Study subjects")):
                    options = group.get(key, [])
                    names = [str(o["name"])[:120] for o in options[:20] if isinstance(o, dict) and o.get("name")] if isinstance(options, list) else []
                    if names:
                        values.append(label + ": " + ", ".join(names))
                if 2 in group.get("education_statuses", []):
                    values.append("Education: in college")
                if values:
                    lines.append("Targeting group · " + " / ".join(values))
        automation = raw.get("targeting_automation", {})
        advantage = automation.get("advantage_audience") if isinstance(automation, dict) else None
        if advantage in (0, 1):
            lines.append("Advantage audience: " + ("enabled; targeting may be expanded" if advantage == 1 else "reported disabled; other delivery expansion can still apply"))
        platforms = raw.get("publisher_platforms", [])
        if isinstance(platforms, list) and platforms:
            lines.append("Platforms: " + ", ".join(str(p).replace("_", " ")[:40] for p in platforms[:10]))
        if raw.get("custom_audiences") or raw.get("excluded_custom_audiences"):
            lines.append("Custom audiences or exclusions are configured; inspect them in Meta.")
        if raw.get("exclusions") or raw.get("excluded_geo_locations"):
            lines.append("Additional exclusions are configured; inspect them in Meta.")
        return {"available": True, "lines": lines or ["Targeting exists but its details need inspection in Meta."],
                "note": "Reported settings are not a full targeting specification. Groups may combine alternatives; they do not prove all recipients are university students. Verify exact logic and expansion in Meta."}
    except (ValueError, TypeError, KeyError):
        return {"available": False, "lines": ["Audience settings unavailable from Windsor."],
                "note": "Inspect the audience in Meta before proposing targeting changes."}
