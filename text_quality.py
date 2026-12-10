"""Shared heuristics for transcript and memory text quality."""

from __future__ import annotations

import re

_GENERIC_FALLBACK_SNIPPETS = (
    "আমি এখন যথেষ্ট তথ্য বা সক্ষমতা পাইনি",
    "আমার সংরক্ষিত মেমরি অনুযায়ী",
    "I could not transcribe that clearly. Please say it again.",
    "hear audio here",
    "Based on stored memory:",
)

_PROBLEM_SCRIPT_RANGES = {
    "devanagari": (0x0900, 0x097F),
    "odia": (0x0B00, 0x0B7F),
    "thai": (0x0E00, 0x0E7F),
    "cyrillic": (0x0400, 0x04FF),
    "hiragana": (0x3040, 0x309F),
    "katakana": (0x30A0, 0x30FF),
    "cjk_unified": (0x4E00, 0x9FFF),
}


def compact_text(value: str) -> str:
    """Collapse repeated whitespace for safer text heuristics."""
    return " ".join(part.strip() for part in value.splitlines() if part.strip())


def contains_bengali_script(text: str) -> bool:
    """Return True when the text includes Bengali script characters."""
    return any("\u0980" <= character <= "\u09ff" for character in text)


def latin_ratio(text: str) -> float:
    """Estimate how much of the visible text is Latin script."""
    letters = re.findall(r"[A-Za-z]", text)
    if not letters:
        return 0.0
    return len(letters) / max(1, len(re.findall(r"\S", text)))


def has_problem_script_noise(text: str, *, min_ratio: float = 0.12, min_count: int = 4) -> bool:
    """Detect mixed-script corruption that usually indicates a bad transcript."""
    compact = compact_text(text)
    visible_characters = [character for character in compact if not character.isspace()]
    if not visible_characters:
        return False

    total_problem_characters = 0
    triggered_scripts = 0
    for start, end in _PROBLEM_SCRIPT_RANGES.values():
        count = sum(1 for character in visible_characters if start <= ord(character) <= end)
        total_problem_characters += count
        if count >= 2:
            triggered_scripts += 1

    replacement_count = compact.count("\ufffd")
    total_problem_characters += replacement_count
    if replacement_count:
        triggered_scripts += 1
        return True

    if total_problem_characters >= min_count:
        return True
    if (total_problem_characters / max(1, len(visible_characters))) >= min_ratio:
        return True
    return triggered_scripts >= 2


def is_generic_fallback_text(text: str) -> bool:
    """Return True when the text is a generic assistant fallback, not knowledge."""
    compact = compact_text(text)
    if not compact:
        return False
    lowered = compact.casefold()
    return any(snippet.casefold() in lowered for snippet in _GENERIC_FALLBACK_SNIPPETS)
