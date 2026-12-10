"""Memory-first retrieval over knowledge entries and prior conversation turns."""

from __future__ import annotations

from dataclasses import dataclass
from contextlib import closing
from pathlib import Path
import re
import sqlite3
from typing import Sequence

from .repository import AssistantRepository
from ..text_quality import compact_text, has_problem_script_noise, is_generic_fallback_text


_SEARCH_STOPWORDS = frozenset({
    "a", "about", "am", "an", "are", "at", "can", "could", "did", "do", "does",
    "for", "from", "have", "how", "i", "in", "is", "it", "me", "my", "of",
    "on", "our", "please", "s", "say", "t", "that", "the", "this", "to",
    "was", "we", "were", "what", "when", "where", "who", "why", "with",
    "you", "your",
})


@dataclass(frozen=True, slots=True)
class MemorySearchHit:
    """Ranked memory hit."""

    source_kind: str
    record_id: str
    title: str
    content: str
    language: str | None
    score: float
    metadata: dict[str, object]


class MemorySearchEngine:
    """Search knowledge memory and previous turns for grounded responses."""

    def __init__(
        self, repository: AssistantRepository, *, voice_memory_database_path: Path | None = None,
    ) -> None:
        self._repository = repository
        self._voice_memory_database_path = voice_memory_database_path

    def search(self, query: str, *, limit: int = 6) -> Sequence[MemorySearchHit]:
        """Rank specific recall by query terms; include all saved facts for broad recall."""
        tokens = tuple(token for token in _tokenize(query) if token not in _SEARCH_STOPWORDS)
        personal_recall = _is_personal_recall_query(query)
        broad_recall = personal_recall and set(tokens).issubset({"remember", "memory", "know", "recall"})
        if not tokens and not personal_recall:
            return ()
        search_terms = " ".join(tokens)
        knowledge = list(self._repository.search_knowledge_memory(search_terms, limit=max(limit * 4, 20))) if tokens else []
        turns = self._repository.search_turns(search_terms, limit=max(limit * 4, 20)) if tokens else ()
        if broad_recall:
            known_ids = {entry.id for entry in knowledge}
            for entry in self._repository.search_knowledge_memory("", limit=100):
                if entry.domain == "personal" and entry.id not in known_ids:
                    knowledge.append(entry)

        hits: list[MemorySearchHit] = []
        for entry in knowledge:
            if not _should_include_knowledge_entry(entry):
                continue
            score = _score_text(search_terms, tokens, f"{entry.title}\n{entry.summary}\n{entry.content}") + entry.importance_score
            if broad_recall and entry.domain == "personal":
                score = max(score, 8.0)
            if score <= 0:
                continue
            hits.append(
                MemorySearchHit(
                    source_kind="knowledge_memory",
                    record_id=entry.id,
                    title=entry.title,
                    content=entry.summary or entry.content,
                    language=None,
                    score=score,
                    metadata={"domain": entry.domain, "source_ref": entry.source_ref},
                )
            )

        for turn in turns:
            if not _should_include_turn(turn):
                continue
            score = _score_text(search_terms, tokens, turn.text)
            if score <= 0:
                continue
            hits.append(
                MemorySearchHit(
                    source_kind="conversation_turn",
                    record_id=turn.id,
                    title=f"{turn.speaker.title()} turn #{turn.turn_index}",
                    content=turn.text,
                    language=turn.language,
                    score=score,
                    metadata={"session_id": turn.session_id, "speaker": turn.speaker},
                )
            )

        hits.extend(self._search_voice_memory_archive(search_terms, tokens, limit, broad_recall=broad_recall))
        ranked = sorted(hits, key=lambda item: item.score, reverse=True)
        return tuple(ranked[:limit])

    def _search_voice_memory_archive(
        self, search_terms: str, tokens: tuple[str, ...], limit: int, *, broad_recall: bool,
    ) -> list[MemorySearchHit]:
        path = self._voice_memory_database_path
        if path is None or not path.is_file():
            return []
        clauses = " OR ".join("lower(user_text) LIKE ?" for _ in tokens)
        statement = "SELECT id, session_id, user_text, language FROM conversation_memory WHERE source_type <> 'prompt'"
        if not broad_recall and clauses:
            statement += f" AND ({clauses})"
        statement += " ORDER BY timestamp DESC LIMIT ?"
        params = () if broad_recall else tuple(f"%{token}%" for token in tokens)
        try:
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
                rows = connection.execute(
                    statement, (*params, min(limit, 6) if broad_recall else max(limit * 4, 20))
                ).fetchall()
        except sqlite3.Error:
            return []
        return [
            MemorySearchHit(
                source_kind="voice_memory", record_id=row[0], title="Voice Memory",
                content=row[2], language=row[3],
                score=2.0 if broad_recall else _score_text(search_terms, tokens, row[2]),
                metadata={"domain": "voice_memory", "session_id": row[1]},
            )
            for row in rows if row[2] and not _is_low_value_memory_text(row[2])
        ]


def _tokenize(value: str) -> tuple[str, ...]:
    tokens = tuple(dict.fromkeys(token.lower() for token in re.findall(r"[A-Za-z0-9\u0980-\u09ff]+", value)))
    if len(tokens) <= 24:
        return tokens
    return tuple(dict.fromkeys((*tokens[:12], *tokens[-12:])))


def _is_personal_recall_query(query: str) -> bool:
    words = set(_tokenize(query))
    return bool(words & {"remember", "memory", "know", "recall"} and words & {"me", "my", "mine"})


def _score_text(query: str, tokens: tuple[str, ...], text: str) -> float:
    haystack = text.lower()
    query_text = query.strip().lower()
    score = 0.0
    if query_text and query_text in haystack:
        score += 5.0
    for token in tokens:
        score += haystack.count(token)
    return round(score, 4)


def _should_include_knowledge_entry(entry) -> bool:  # noqa: ANN001
    source_type = str(entry.source_type).strip().lower()
    domain = str(entry.domain).strip().lower()
    if domain == "conversation" and source_type in {"memory", "hybrid"}:
        return False
    if _is_low_value_memory_text(f"{entry.title}\n{entry.summary}\n{entry.content}"):
        return False
    return True


def _should_include_turn(turn) -> bool:  # noqa: ANN001
    speaker = str(turn.speaker).strip().lower()
    if speaker == "user":
        return not _is_low_value_memory_text(turn.text)
    if speaker != "assistant":
        return False
    if str(turn.source_type).strip().lower() in {"memory", "hybrid", "unknown"}:
        return False
    if _is_low_value_memory_text(turn.text):
        return False
    return True


def _is_low_value_memory_text(text: str) -> bool:
    compact = compact_text(text)
    if not compact:
        return True
    if is_generic_fallback_text(compact):
        return True
    if has_problem_script_noise(compact):
        return True
    return False
