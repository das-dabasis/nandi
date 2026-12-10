"""One bounded, cancellable advisory review worker outside the trading process."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
import logging
from pathlib import Path
import threading
import time
from uuid import uuid4
from typing import Callable

from ..llm import LLMRequest
from ..llm.local_provider import OllamaLocalProvider
from .contract import PROMPT_VERSION, prompt, validate
from .snapshot import capture
from .store import ReviewStore
from .feedback import voice_summary


class ReviewService:
    def __init__(self, path: Path, providers, local_models, on_change: Callable[[], None],
                 *, logger: logging.Logger | None = None, queue_limit: int = 8,
                 online_analysis_factory: Callable[[], object] | None = None) -> None:
        self.store = ReviewStore(path)
        self.providers = providers
        self.local_models = local_models
        self.on_change = on_change
        self.logger = logger or logging.getLogger(__name__)
        self.online_analysis_factory=online_analysis_factory
        self.on_voice: Callable[[str],None] | None = None
        self.voice_enabled=True
        self.queue_limit = queue_limit
        self._lock = threading.RLock()
        self._queue: deque[dict] = deque()
        self._providers_by_review: dict[str, object] = {}
        self._running: dict | None = None
        self._stopped = False
        self._worker = threading.Thread(target=self._run, name="genie-decision-review", daemon=True)
        self._wake = threading.Event()
        self._worker.start()

    def _route(self, requested: str):
        mode = self.local_models.mode if requested == "follow" else requested
        if mode == "offline" or mode == "local":
            selected = self.local_models.selected_model
            if not selected:
                return "offline", None, "Select and test a model in Genie's Local Models controls."
            return "offline", OllamaLocalProvider(logger=self.logger,
                                                    endpoint="http://127.0.0.1:11434/api/generate",
                                                    model_name=selected), ""
        if mode != "online":
            return mode, None, "Unknown provider mode."
        config = self.providers.active_config if self.providers else None
        if config is None and self.online_analysis_factory is not None:
            provider=self.online_analysis_factory()
            if provider is not None:
                return "online",provider,""
        if config is None or config.kind in {"local", "ollama"}:
            return "online", None, "Select an online provider in Genie's Providers controls."
        return "online", self.providers.provider_for(config) if hasattr(self.providers, "provider_for") else self.providers, ""

    def submit(self, row: dict, requested: str = "follow", *, automatic: bool = False) -> dict:
        if requested not in {"follow", "online", "offline"}:
            raise ValueError("Unknown provider mode.")
        snapshot, digest = capture(deepcopy(row))
        # Local association is private metadata, not model input. The model
        # snapshot redacts long identifiers and must never become a store key.
        return self._enqueue(snapshot, digest, requested, moment_id=str(row['id']),automatic=automatic)

    def retry(self, moment_id: str, review_id: str, requested: str = "follow") -> dict:
        previous = next((item for item in self.store.for_moment(moment_id)
                         if item["review_id"] == review_id), None)
        if previous is None:
            raise ValueError("The selected review is unavailable.")
        if requested not in {"follow", "online", "offline"}:
            raise ValueError("Unknown provider mode.")
        return self._enqueue(previous["snapshot"], previous["snapshot_hash"], requested,
                             moment_id=moment_id,retry_of=review_id)

    def _enqueue(self, snapshot: dict, digest: str, requested: str,
                 *, moment_id: str, automatic: bool = False, retry_of: str | None = None) -> dict:
        now = int(time.time() * 1000)
        mode, provider, unavailable = self._route(requested)
        config = self.providers.active_config if mode == "online" and self.providers else None
        record = {"review_id": uuid4().hex, "moment_id": moment_id, "snapshot_hash": digest,
                  "snapshot": snapshot, "snapshot_ms": max(
                      (value for value in (snapshot.get("published_ms"), snapshot.get("time_ms"),
                                           snapshot.get("engine_time_ms")) if isinstance(value, (int, float))),
                      default=None),
                  "snapshot_received_ms": now,
                  "created_ms": now, "prompt_version": PROMPT_VERSION, "requested_mode": requested,
                  "actual_mode": mode,
                  "requested_provider": config.id if config else "ollama" if mode == "offline" and provider else "genie-online-analysis" if mode == "online" and provider else None,
                  "requested_model": config.model if config else provider.model_name if mode == "offline" and provider else None,
                  "actual_provider": None, "actual_model": None, "started_ms": None, "ended_ms": None,
                  "latency_ms": None, "status": "pending", "output": None, "error": None,
                  "automatic": automatic, "retry_of": retry_of}
        with self._lock:
            if automatic and (self._running and self._running["moment_id"] == record["moment_id"]
                              or any(item["moment_id"] == record["moment_id"] for item in self._queue)
                              or self.store.for_moment(record["moment_id"])):
                return {"status": "duplicate"}
            if unavailable:
                record.update(status="unavailable", error=unavailable, ended_ms=now)
            elif len(self._queue) >= self.queue_limit:
                record.update(status="failed", error="Review queue is full; retry later.", ended_ms=now)
            else:
                self._queue.append(record)
                self._providers_by_review[record["review_id"]] = provider
                self._wake.set()
            self.store.save(record)
        self.on_change()
        return record

    def cancel(self, review_id: str) -> None:
        with self._lock:
            for item in list(self._queue):
                if item["review_id"] == review_id:
                    self._queue.remove(item)
                    self._providers_by_review.pop(review_id, None)
                    item.update(status="cancelled", ended_ms=int(time.time() * 1000))
                    self.store.save(item)
                    break
            if self._running and self._running["review_id"] == review_id:
                self._running["cancel_requested"] = True
                self._running["status"] = "cancelled"
                self._running["error"] = "Review cancelled; provider call may still be finishing."
                self.store.save(self._running)
        self.on_change()

    def cancel_all(self, *, automatic_only: bool = False) -> None:
        with self._lock:
            for item in list(self._queue):
                if not automatic_only or item["automatic"]:
                    self.cancel(item["review_id"])
            if self._running and (not automatic_only or self._running["automatic"]):
                self.cancel(self._running["review_id"])

    def _run(self) -> None:
        while not self._stopped:
            self._wake.wait(0.5)
            with self._lock:
                if not self._queue:
                    self._wake.clear()
                    continue
                record = self._queue.popleft()
                provider = self._providers_by_review.pop(record["review_id"])
                self._running = record
                record.update(status="running", started_ms=int(time.time() * 1000))
                self.store.save(record)
            self.on_change()
            try:
                if provider is not None:
                    request = LLMRequest(user_text=prompt(record["snapshot"]), preferred_language="English",
                                         session_context="", memory_hits=(), conversation_mode="decision_review")
                    response = provider.generate(request)
                    if response is None:
                        record.update(status="failed", error="Selected model did not return a response.")
                    else:
                        record["actual_provider"] = response.provider_name
                        record["actual_model"] = response.metadata.get("actual_model")
                        record["output"] = validate(response.text, record["snapshot"])
                        record["status"] = "completed"
                        usage = response.metadata.get("usage")
                        if isinstance(usage, dict):
                            record["usage"] = {key: value for key, value in usage.items()
                                               if key in {"input_tokens", "output_tokens", "prompt_tokens",
                                                          "completion_tokens", "total_tokens"}
                                               and isinstance(value, int) and value >= 0}
                else:
                    record.update(status="unavailable", error="Selected provider is unavailable.")
            except ValueError as exc:
                record.update(status="failed", error=str(exc)[:150])
            except Exception:
                self.logger.exception("Decision review request failed")
                record.update(status="failed", error="Model request failed; check provider availability.")
            finally:
                with self._lock:
                    if record.get("cancel_requested"):
                        record.update(status="cancelled", output=None, error="Review cancelled.")
                    record.pop("cancel_requested", None)
                    record["ended_ms"] = int(time.time() * 1000)
                    record["latency_ms"] = record["ended_ms"] - record["started_ms"]
                    self.store.save(record)
                    self._running = None
                self.on_change()

                # Speak once on completion, never while rendering/reloading history.
                announcement=voice_summary(record)
                if announcement and self.voice_enabled and self.on_voice and not self._stopped:
                    threading.Thread(target=self._announce, args=(record.copy(), announcement),
                                     name='genie-review-cue',daemon=True).start()

    def _announce(self, record: dict, announcement: str) -> None:
        try:
            self.on_voice(announcement)
            status='spoken'
        except Exception:
            self.logger.warning('Decision review speech failed')
            status='failed'
        record.update(voice_status=status,voice_summary=announcement)
        self.store.save(record)
        self.on_change()

    def close(self) -> None:
        self.on_change = lambda: None
        self.cancel_all()
        self._stopped = True
        self._wake.set()
