"""Persist the user's Development runner access mode."""
import json
from pathlib import Path

from ..config import build_application_paths


def access_settings_path() -> Path:
    return build_application_paths().data_dir / "development_access.json"


def full_access_enabled() -> bool:
    try:
        value = json.loads(access_settings_path().read_text(encoding="utf-8"))
        return value.get("full_access", True) is not False
    except (OSError, ValueError, AttributeError):
        return True


def set_full_access(enabled: bool) -> None:
    path = access_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"full_access": bool(enabled)}), encoding="utf-8")
    temporary.replace(path)
