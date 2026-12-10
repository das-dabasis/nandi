"""Prepare a selected local folder for an approved development run."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import subprocess


@dataclass(frozen=True)
class ProjectPreparation:
    root: Path
    initialized: bool


def prepare_project(root: Path) -> ProjectPreparation:
    """Initialize only when Git confirms this is not already inside a repository."""
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError("The selected project folder is unavailable. Add an existing folder first.")
    environment = os.environ.copy()
    environment["LC_ALL"] = "C"
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        environment.pop(key, None)

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", *args], cwd=root, env=environment, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=30)

    inspected = git("rev-parse", "--show-toplevel")
    if inspected.returncode == 0:
        actual = Path(inspected.stdout.strip()).resolve()
        if actual != root:
            raise ValueError(f"The selected folder is inside another Git repository. Select its root: {actual}")
        return ProjectPreparation(root, False)
    # Errors such as unsafe ownership, damaged metadata or permissions must not
    # be treated as an invitation to reinitialize an existing repository.
    if (root / ".git").exists() or "not a git repository" not in inspected.stderr.lower():
        raise ValueError("Git could not inspect the selected project. Check repository ownership, permissions and metadata.")
    if (root / "HEAD").exists() and (root / "objects").is_dir():
        raise ValueError("Select a working-tree folder, rather than a bare Git repository.")
    initialized = git("init", "--quiet")
    if initialized.returncode:
        raise ValueError("Git initialization failed. Check the selected folder's write permissions.")
    verified = git("rev-parse", "--show-toplevel")
    if verified.returncode or Path(verified.stdout.strip()).resolve() != root:
        raise ValueError("Git initialization could not be verified. Development has not started.")
    return ProjectPreparation(root, True)
