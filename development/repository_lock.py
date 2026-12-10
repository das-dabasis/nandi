"""Cross-process ownership of Genie operations in a Git repository."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
from typing import Iterator


class RepositoryBusyError(RuntimeError):
    pass


class RepositoryUnavailableError(ValueError):
    pass


@contextmanager
def repository_operation(root: Path) -> Iterator[None]:
    result = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=root,
                            capture_output=True, text=True, timeout=15)
    if result.returncode:
        raise RepositoryUnavailableError("Choose a Git repository before running this operation.")
    directory = Path(result.stdout.strip())
    if not directory.is_absolute():
        directory = root / directory
    lock_path = directory.resolve() / "genie-operation.lock"
    with lock_path.open("a+b") as handle:
        if lock_path.stat().st_size == 0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RepositoryBusyError("Another Genie operation is using this repository. Try again when it finishes.") from exc
        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
