"""Text generation helpers for memory and tool sourced replies."""

from __future__ import annotations

import re

from ..actions import ActionResult
from ..memory import MemorySearchHit


class ResponseGenerator:
    """Render direct answers without requiring an LLM."""

    def greeting_answer(self, user_text: str, *, language: str) -> str | None:
        if language.startswith("bn"):
            return None
        if re.fullmatch(r"(?:hi|hello|hey),?(?:\s+(?:genie|nandi))?[!.?]*", user_text.strip(), re.IGNORECASE):
            return "Hi, I'm Nandi. What would you like to accomplish?"
        return None

    def answer_from_memory(self, user_text: str, memory_hits: tuple[MemorySearchHit, ...], *, language: str) -> str:
        del user_text
        snippets = [hit.content.strip() for hit in memory_hits[:3] if hit.content.strip()]
        if language.startswith("bn"):
            if not snippets:
                return "আমার মেমরিতে এই প্রশ্নের জন্য যথেষ্ট তথ্য পাওয়া যায়নি।"
            return "আমার সংরক্ষিত মেমরি অনুযায়ী: " + " ".join(snippets)
        if not snippets:
            return "I could not find enough stored memory for that question."
        return "Based on stored memory: " + " ".join(snippets)

    def answer_from_tool(self, result: ActionResult, *, language: str) -> str:
        if language.startswith("bn"):
            return f"টুল `{result.tool_name}` এই ফল দিয়েছে:\n{result.output_text}"
        return f"The tool `{result.tool_name}` returned:\n{result.output_text}"

    def fallback_answer(self, *, language: str) -> str:
        if language.startswith("bn"):
            return "আমি এখন যথেষ্ট তথ্য বা সক্ষমতা পাইনি। চাইলে প্রশ্নটি আরেকটু নির্দিষ্ট করে বলুন।"
        return "I do not have enough information or capability for that yet. Try asking more specifically."
