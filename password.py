"""Simple local password storage for the Genie desktop gate."""

from __future__ import annotations

from pathlib import Path


class PasswordStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def is_set(self) -> bool:
        return self.path.is_file()

    def matches(self, candidate: str) -> bool:
        return candidate == self.path.read_text(encoding="utf-8").rstrip("\r\n")

    def save(self, password: str) -> None:
        if not password or "\n" in password or "\r" in password:
            raise ValueError("Enter a password without line breaks.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(password, encoding="utf-8")
