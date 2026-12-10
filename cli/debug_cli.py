"""Debug CLI for inspecting sessions, memory, routing, and tool events."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from genie_assistant.config import build_application_paths, ensure_runtime_directories
from genie_assistant.memory import SQLiteAssistantStore, SQLiteAssistantStoreConfig
from genie_assistant.services import AssistantSearchService


def build_parser() -> argparse.ArgumentParser:
    """Build the debug CLI parser."""
    parser = argparse.ArgumentParser(
        prog="python -m genie_assistant.cli.debug_cli",
        description="Inspect stored Genie Assistant sessions and memory.",
    )
    parser.add_argument("--database", help="Optional SQLite database path override.")
    subparsers = parser.add_subparsers(dest="command")

    db_path_parser = subparsers.add_parser("db-path", help="Print the active database path.")
    db_path_parser.set_defaults(handler=_handle_db_path)

    sessions_parser = subparsers.add_parser("recent-sessions", help="Show recent sessions.")
    sessions_parser.add_argument("--limit", type=int, default=20)
    sessions_parser.set_defaults(handler=_handle_recent_sessions)

    show_session_parser = subparsers.add_parser("show-session", help="Show one session with its turns.")
    show_session_parser.add_argument("session_id")
    show_session_parser.set_defaults(handler=_handle_show_session)

    search_turns_parser = subparsers.add_parser("search-turns", help="Search stored turns by text.")
    search_turns_parser.add_argument("query")
    search_turns_parser.add_argument("--language")
    search_turns_parser.add_argument("--speaker")
    search_turns_parser.add_argument("--limit", type=int, default=20)
    search_turns_parser.set_defaults(handler=_handle_search_turns)

    search_memory_parser = subparsers.add_parser("search-memory", help="Search knowledge memory.")
    search_memory_parser.add_argument("query")
    search_memory_parser.add_argument("--limit", type=int, default=20)
    search_memory_parser.set_defaults(handler=_handle_search_memory)

    response_parser = subparsers.add_parser("response-events", help="Show recent routing events.")
    response_parser.add_argument("--session")
    response_parser.add_argument("--limit", type=int, default=20)
    response_parser.set_defaults(handler=_handle_response_events)

    tool_parser = subparsers.add_parser("tool-events", help="Show recent tool events.")
    tool_parser.add_argument("--session")
    tool_parser.add_argument("--limit", type=int, default=20)
    tool_parser.set_defaults(handler=_handle_tool_events)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Execute the requested debug command."""
    parser = build_parser()
    args = parser.parse_args(argv)
    handler = getattr(args, "handler", None)
    if handler is None:
        parser.print_help()
        return 1
    return int(handler(args))


def _handle_db_path(args: argparse.Namespace) -> int:
    print(_resolve_database_path(args.database))
    return 0


def _handle_recent_sessions(args: argparse.Namespace) -> int:
    search_service = _build_search_service(args.database)
    for session in search_service.recent_sessions(limit=args.limit):
        print(
            f"{session.id} | {session.started_at.isoformat()} | ended={session.ended_at.isoformat() if session.ended_at else '-'} | {session.title}"
        )
    return 0


def _handle_show_session(args: argparse.Namespace) -> int:
    search_service = _build_search_service(args.database)
    session = search_service.get_session(args.session_id)
    if session is None:
        print(f"No session found: {args.session_id}")
        return 1
    print(f"Session: {session.id}")
    print(f"Title: {session.title}")
    print(f"Started: {session.started_at.isoformat()}")
    print(f"Ended: {session.ended_at.isoformat() if session.ended_at else '-'}")
    print("")
    for turn in search_service.get_session_turns(args.session_id):
        print(f"#{turn.turn_index} {turn.speaker} [{turn.language}] ({turn.source_type})")
        print(turn.text)
        print("")
    return 0


def _handle_search_turns(args: argparse.Namespace) -> int:
    search_service = _build_search_service(args.database)
    turns = search_service.search_turns(
        args.query,
        language=args.language,
        speaker=args.speaker,
        limit=args.limit,
    )
    for turn in turns:
        print(f"{turn.id} | {turn.session_id} | #{turn.turn_index} | {turn.speaker} | {turn.language}")
        print(turn.text)
        print("")
    return 0


def _handle_search_memory(args: argparse.Namespace) -> int:
    search_service = _build_search_service(args.database)
    items = search_service.search_knowledge(args.query, limit=args.limit)
    for item in items:
        print(f"{item.id} | {item.domain} | {item.title} | score={item.importance_score:.2f}")
        print(item.summary)
        print("")
    return 0


def _handle_response_events(args: argparse.Namespace) -> int:
    search_service = _build_search_service(args.database)
    for event in search_service.recent_response_events(session_id=args.session, limit=args.limit):
        print(
            f"{event.id} | session={event.session_id} | source={event.response_source} | "
            f"memory_hits={event.memory_hit_count} | local={event.local_model_used or '-'} | "
            f"cloud={event.cloud_model_used or '-'} | tool={event.tool_used or '-'} | "
            f"confidence={event.confidence_score:.2f}"
        )
    return 0


def _handle_tool_events(args: argparse.Namespace) -> int:
    search_service = _build_search_service(args.database)
    for event in search_service.recent_tool_events(session_id=args.session, limit=args.limit):
        print(
            f"{event.id} | session={event.session_id} | turn={event.turn_id} | "
            f"tool={event.tool_name} | status={event.status}"
        )
    return 0


def _resolve_database_path(override: str | None) -> Path:
    if override:
        return Path(override).expanduser().resolve()
    paths = ensure_runtime_directories(build_application_paths())
    return paths.database_path


def _build_search_service(override: str | None) -> AssistantSearchService:
    repository = SQLiteAssistantStore(SQLiteAssistantStoreConfig(database_path=_resolve_database_path(override)))
    return AssistantSearchService(repository)


if __name__ == "__main__":
    raise SystemExit(main())
