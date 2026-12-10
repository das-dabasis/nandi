"""Persist Genie's local mode and tested model selection."""

from __future__ import annotations

import json
import logging
from pathlib import Path
import threading

import requests

from ..llm import OllamaLocalProvider
from .ollama import OllamaProvider


class LocalModelManager:
    def __init__(self, path: Path, *, root: Path = Path("E:/LocalModel")) -> None:
        self.path = path
        self.root = root
        self.provider = OllamaProvider(root / "Models")
        self._lock = threading.RLock()
        self.mode = "online"
        self.compute_mode = "auto"
        self.selected_model = ""
        self._tested_model = ""
        self.last_error = ""
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                self.mode = data.get("mode") if data.get("mode") in {"online", "local"} else "online"
                self.selected_model = str(data.get("selected_model") or "")
                self.compute_mode = data.get("compute_mode") if data.get("compute_mode") in {"auto", "cpu", "gpu"} else "auto"
            except (OSError, ValueError):
                pass
        self.provider.compute_mode = self.compute_mode

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"mode": self.mode, "compute_mode": self.compute_mode,
                                         "selected_model": self.selected_model,
                                         "root": str(self.root), "ollama_models": str(self.provider.storage)}, indent=2), encoding="utf-8")
        temporary.replace(self.path)

    def set_mode(self, mode: str) -> None:
        if mode not in {"online", "local"}:
            raise ValueError("Unknown Genie mode.")
        with self._lock:
            self.mode = mode
            if mode == "local" and not self.selected_model and self._tested_model:
                self.selected_model = self._tested_model
            self._save()

    def set_compute_mode(self, mode: str) -> None:
        if mode not in {"auto", "cpu", "gpu"}:
            raise ValueError("Unknown compute mode.")
        with self._lock:
            self.compute_mode = mode
            self.provider.compute_mode = mode
            self._tested_model = ""
            self._save()

    def test_model(self, model: str, prompt: str) -> dict[str, object]:
        with self._lock:
            self._tested_model = ""
        result = self.provider.test(model, prompt)
        if result["ok"]:
            with self._lock:
                self._tested_model = model
                if self.mode == "local" and not self.selected_model:
                    self.selected_model = model
                    self._save()
        return result

    def set_active(self, model: str) -> None:
        with self._lock:
            if model != self._tested_model:
                raise ValueError("Test this model successfully before setting it active.")
            self.selected_model = model
            self._save()

    def _activate_after_reply(self, model: str) -> None:
        with self._lock:
            if not self.selected_model:
                self.selected_model = model
                self._save()

    def llm_provider(self, logger: logging.Logger) -> OllamaLocalProvider | None:
        with self._lock:
            self.last_error = ""
            model = self.selected_model
        if not model:
            try:
                installed = self.provider.available_models()
            except (requests.RequestException, RuntimeError, OSError, ValueError) as exc:
                self.last_error = str(exc)
                logger.info("Local model discovery failed: %s", exc)
                return None
            if not installed:
                self.last_error = "No Ollama models are installed. Download a model in Local Models."
                return None
            model = next((name for name in installed if name == "gemma3:1b"), installed[0])
        return OllamaLocalProvider(logger=logger, model_name=model, backend=self.provider,
                                   on_success=self._activate_after_reply)
