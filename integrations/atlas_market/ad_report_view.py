"""Plain-text presentation for model reports, without executing or rendering HTML."""
from __future__ import annotations

import re

HEADINGS = {
    "current situation": "What is happening",
    "existing audience": "Who the ad is set up to reach",
    "evidence and gaps": "What we know · What is missing",
    "suggested tests": "Ideas to test next",
    "manual next steps": "What you can do now",
    "summary": "At a glance",
}


def plain(value: str) -> str:
    value = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", value)
    value = re.sub(r"\*\*(.*?)\*\*|__(.*?)__", lambda m: m[1] or m[2], value)
    value = re.sub(r"`([^`]+)`", r"\1", value)
    return value.strip()


def report_sections(body: str) -> list[dict]:
    sections: list[dict] = []
    title = "At a glance"
    lines: list[str] = []

    def flush() -> None:
        if lines:
            text = "\n".join(lines).strip()
            if text:
                sections.append({"title": title, "text": text})
            lines.clear()

    for raw in body.splitlines():
        line = raw.strip()
        if re.fullmatch(r"(?:[-*_]\s*){3,}", line) or line.startswith("```"):
            continue
        cleaned = plain(line)
        heading = re.match(r"^#{1,6}\s+(.+?)\s*#*$", line)
        bold_heading = re.fullmatch(r"\*\*([^*]+)\*\*:?", line)
        known = cleaned.rstrip(":").lower() in HEADINGS
        if heading or bold_heading or known:
            flush()
            label = plain((heading or bold_heading)[1] if heading or bold_heading else cleaned).rstrip(":")
            title = HEADINGS.get(label.lower(), label)
            continue
        # Handle smaller models returning a section heading and its text on one line.
        match = re.match(r"^([^:]{1,45}):\s+(.+)$", cleaned)
        if match and match[1].lower() in HEADINGS:
            flush(); title = HEADINGS[match[1].lower()]; lines.append(match[2]); continue
        if re.match(r"^[-*+]\s+", cleaned):
            cleaned = "• " + re.sub(r"^[-*+]\s+", "", cleaned)
            if lines and lines[-1]:
                lines.append("")
        lines.append(cleaned)
    flush()
    return sections


def copy_report(review: dict, *, ad_name: str, account: str, period: str) -> str:
    if not review.get("body"):
        return ""
    meta = ["Ad improvement report", ad_name, "Account: " + account, "Period: " + period,
            "Model: " + review["model"], "Generated: " + review["at"]]
    if review.get("outdated"):
        meta.append("OUTDATED EVIDENCE: refresh and generate again before relying on this report.")
    if review.get("error"):
        meta.append("Latest generation failed; this is the previously saved report.")
    sections = report_sections(review["body"])
    return "\n".join(meta) + "\n\n" + "\n\n".join(s["title"] + "\n" + s["text"] for s in sections) + "\n\n" + review["note"]
