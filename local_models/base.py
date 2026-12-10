"""Interface for local model backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
import threading


class LocalModelProvider(ABC):
    name: str

    @abstractmethod
    def inspect(self) -> dict[str, object]: ...

    @abstractmethod
    def pull(self, model: str, progress: Callable[[str], None], cancel: threading.Event) -> None: ...

    @abstractmethod
    def test(self, model: str, prompt: str) -> dict[str, object]: ...
