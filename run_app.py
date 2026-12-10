"""Simple launcher for the standalone Nandi assistant."""

from __future__ import annotations

import os
from pathlib import Path
import re
import sys

# Direct execution sets sys.path to this package directory, not its parent.
# Use this repository's parent for the established package import path.
if __package__ in (None,''):
    project_root=str(Path(__file__).resolve().parents[1])
    if project_root not in sys.path:sys.path.insert(0,project_root)

def load_local_environment(path: Path, *, override_keys: tuple[str, ...] = ()) -> None:
    """Load KEY=VALUE settings, preserving inherited values unless explicitly overridden."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("set "):
            line = line[4:].strip()
        elif line.startswith("export "):
            line = line[7:].strip()
        if len(line) >= 2 and line[0] == '"' and line[-1] == '"':
            line = line[1:-1]
        if "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.strip()
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if not os.environ.get(name) or name in override_keys:
            os.environ[name] = os.path.expandvars(value)


if __name__ == "__main__":
    load_local_environment(Path(__file__).resolve().parent / ".env", override_keys=("VNAI_KEY",))
    from genie_assistant.app import main

    raise SystemExit(main())
