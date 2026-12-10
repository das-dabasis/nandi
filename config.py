"""Configuration helpers for the standalone genie assistant."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ApplicationPaths:
    """Resolved filesystem locations used by the app."""

    base_dir: Path
    data_dir: Path
    log_dir: Path
    cache_dir: Path
    database_path: Path
    log_path: Path


def get_setting(name: str, default: str = "") -> str:
    """Read a Nandi setting first, with the former Genie name as fallback."""
    nandi_name = name.replace("GENIE_", "NANDI_", 1) if name.startswith("GENIE_") else name
    return os.getenv(nandi_name, os.getenv(name, default))


def build_application_paths() -> ApplicationPaths:
    """Resolve app runtime paths without touching the trading runtime."""
    base_dir = Path(__file__).resolve().parent
    configured_data_dir = os.getenv("NANDI_ASSISTANT_DATA_DIR", "").strip()
    data_dir = Path(configured_data_dir).expanduser().resolve() if configured_data_dir else base_dir / "data"
    log_dir = data_dir / "logs"
    cache_dir = data_dir / "cache"
    database_path = data_dir / "genie_assistant.db"
    log_path = log_dir / "genie_assistant.log"
    return ApplicationPaths(
        base_dir=base_dir,
        data_dir=data_dir,
        log_dir=log_dir,
        cache_dir=cache_dir,
        database_path=database_path,
        log_path=log_path,
    )


def ensure_runtime_directories(paths: ApplicationPaths) -> ApplicationPaths:
    """Create the directories required by the app."""
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    paths.log_dir.mkdir(parents=True, exist_ok=True)
    paths.cache_dir.mkdir(parents=True, exist_ok=True)
    return paths
