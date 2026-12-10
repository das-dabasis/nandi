"""Ollama management over its loopback HTTP API."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from collections import deque
from collections.abc import Callable

import requests

from .base import LocalModelProvider
from .storage import (MIN_INSTALLER_FREE, MIN_MODEL_FREE, configured_models_environment,
                      configure_models_environment, prepare_storage)


API = "http://127.0.0.1:11434/api"


class OllamaProvider(LocalModelProvider):
    name = "Ollama"

    def __init__(self, storage: Path) -> None:
        self.storage = storage
        self._owned_server: subprocess.Popen | None = None
        self._server_lines: deque[str] = deque(maxlen=100)
        self._output_thread: threading.Thread | None = None
        self._server_mode = ""
        self._launched_preference = ""
        self._start_cpu_fallback = False
        self.compute_mode = "auto"
        self._lock = threading.RLock()

    def hardware(self) -> dict[str, object]:
        """Expose the detected adapters and whether CUDA is usable."""
        adapters: list[str] = []
        if os.name == "nt":
            try:
                result = subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "(Get-CimInstance Win32_VideoController).Name"],
                    capture_output=True, text=True, timeout=5, check=False)
                adapters = [line.strip() for line in result.stdout.splitlines() if line.strip()]
            except (OSError, subprocess.TimeoutExpired):
                pass
        usable_nvidia = False
        if shutil.which("nvidia-smi"):
            try:
                result = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                                        capture_output=True, text=True, timeout=5, check=False)
                usable_nvidia = result.returncode == 0 and bool(result.stdout.strip())
            except (OSError, subprocess.TimeoutExpired):
                pass
        return {"adapters": adapters, "nvidia_usable": usable_nvidia}

    def _compute_library(self) -> str:
        return "cpu_avx2" if self._start_cpu_fallback or self.compute_mode == "cpu" or (
            self.compute_mode == "auto" and not self.hardware()["nvidia_usable"]) else ""

    def _output_tail(self) -> str:
        return "".join(self._server_lines).strip()[-4000:]

    def _capture_output(self, process: subprocess.Popen) -> None:
        if process.stdout is not None:
            for line in process.stdout:
                self._server_lines.append(line)
            process.stdout.close()

    def _failure(self, message: str, response=None) -> RuntimeError:
        if (self._owned_server is not None and self._owned_server.poll() is not None
                and self._output_thread is not None):
            self._output_thread.join(timeout=0.5)
        details = ""
        if response is not None:
            try:
                body = response.json()
                details = str(body.get("error") or "") if isinstance(body, dict) else ""
            except ValueError:
                details = response.text.strip()[:1000]
        log = self._output_tail() if self._owned_server is not None else ""
        return RuntimeError("\n".join(part for part in (message, details, log) if part))

    def executable(self) -> str | None:
        preferred = self.storage.parent / "Ollama" / "ollama.exe"
        if preferred.is_file():
            return str(preferred)
        found = shutil.which("ollama")
        if found:
            return found
        candidates = []
        if os.getenv("LOCALAPPDATA"):
            candidates.append(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "Ollama" / "ollama.exe")
        if os.getenv("ProgramFiles"):
            candidates.append(Path(os.environ["ProgramFiles"]) / "Ollama" / "ollama.exe")
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return None

    def _tags(self) -> list[dict[str, object]]:
        response = requests.get(f"{API}/tags", timeout=2)
        response.raise_for_status()
        return response.json().get("models", [])

    def _storage_verified(self) -> bool:
        return (self._owned_server is not None and self._owned_server.poll() is None
                and os.path.normcase(os.path.normpath(configured_models_environment())) ==
                os.path.normcase(os.path.normpath(str(self.storage))))

    def install(self, progress: Callable[[str], None]) -> None:
        if os.name != "nt":
            raise RuntimeError("The Ollama Windows installer is only supported on Windows.")
        prepare_storage(self.storage.parent, MIN_INSTALLER_FREE)
        configure_models_environment(self.storage)
        root = self.storage.parent
        installer = root / "Downloads" / "OllamaSetup.exe"
        progress(f"Downloading Ollama installer to {installer}")
        with requests.get("https://ollama.com/download/OllamaSetup.exe", stream=True, timeout=(10, 60)) as response:
            response.raise_for_status()
            length = int(response.headers.get("Content-Length", "0"))
            if length and shutil.disk_usage(root).free < length + 1024 ** 3:
                raise RuntimeError(f"Insufficient space for installer at {installer}.")
            with installer.open("wb") as output:
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        output.write(chunk)
        with installer.open("rb") as downloaded:
            if downloaded.read(2) != b"MZ":
                raise RuntimeError(f"Downloaded installer is not a Windows executable: {installer}")
        environment = os.environ.copy()
        environment.update({"OLLAMA_MODELS": str(self.storage), "TEMP": str(root / "Temp"),
                            "TMP": str(root / "Temp"), "OLLAMA_TMPDIR": str(root / "Temp"),
                            "XDG_CACHE_HOME": str(root / "Cache")})
        progress(f"Installing Ollama to {root / 'Ollama'}")
        completed = subprocess.run([str(installer), "/SILENT", f"/DIR={root / 'Ollama'}"],
                                   env=environment, check=False)
        if completed.returncode:
            raise RuntimeError(f"Ollama installer exited with code {completed.returncode}.")
        if not (root / "Ollama" / "ollama.exe").is_file():
            raise RuntimeError("Installer did not place ollama.exe on E:. Check the actual Windows install path; "
                               "Genie will not claim that the application is installed on E:.")
        progress(f"Ollama installed at {root / 'Ollama'}; models at {self.storage}")

    def close(self) -> None:
        with self._lock:
            if self._owned_server is not None and self._owned_server.poll() is None:
                self._owned_server.terminate()
                try:
                    self._owned_server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._owned_server.kill()
                    self._owned_server.wait(timeout=5)
            self._owned_server = None

    def ensure_running(self) -> None:
        with self._lock:
            self._ensure_running()

    def _ensure_running(self) -> None:
        if (self._owned_server is not None and self._owned_server.poll() is None
                and self._launched_preference != self.compute_mode):
            self.close()
        try:
            self._tags()
            return
        except requests.RequestException:
            pass
        if self._owned_server is not None and self._owned_server.poll() is None:
            raise self._failure("Genie's Ollama server is running but its API is unavailable.")
        prepare_storage(self.storage.parent, 0)
        if configured_models_environment().casefold() != str(self.storage).casefold():
            configure_models_environment(self.storage)
        executable = self.executable()
        if not executable:
            raise RuntimeError("Ollama is not installed. Install Ollama, then refresh models.")
        environment = os.environ.copy()
        root = self.storage.parent
        environment.update({"OLLAMA_MODELS": str(self.storage), "TEMP": str(root / "Temp"),
                            "TMP": str(root / "Temp"), "OLLAMA_TMPDIR": str(root / "Temp"),
                            "XDG_CACHE_HOME": str(root / "Cache")})
        library = self._compute_library()
        if library:
            environment["OLLAMA_LLM_LIBRARY"] = library
        else:
            environment.pop("OLLAMA_LLM_LIBRARY", None)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._server_lines.clear()
        self._server_mode = library or "gpu"
        self._launched_preference = self.compute_mode
        self._owned_server = subprocess.Popen([executable, "serve"], env=environment,
                                               creationflags=flags, stdout=subprocess.PIPE,
                                               stderr=subprocess.STDOUT, text=True, errors="replace")
        self._output_thread = threading.Thread(target=self._capture_output, args=(self._owned_server,), daemon=True)
        self._output_thread.start()
        for _ in range(20):
            try:
                self._tags()
                return
            except requests.RequestException:
                if self._owned_server.poll() is not None:
                    break
                time.sleep(0.25)
        raise self._failure("Ollama did not start at http://127.0.0.1:11434.")

    def inspect(self) -> dict[str, object]:
        executable = self.executable()
        try:
            self.ensure_running()
            models = [{"name": str(item.get("name") or item.get("model") or ""),
                       "size": int(item.get("size") or 0)} for item in self._tags()]
            return {"installed": bool(executable), "status": "Ready", "models": models,
                    "storage_verified": self._storage_verified(), "configured_storage": configured_models_environment(),
                    "server_owner": "Genie" if self._storage_verified() else "External",
                    "compute": self._server_mode if self._storage_verified() else "Unknown", "hardware": self.hardware(), "error": ""}
        except (requests.RequestException, RuntimeError, OSError, ValueError) as exc:
            return {"installed": bool(executable), "status": "Offline", "models": [],
                    "storage_verified": False, "configured_storage": configured_models_environment(), "error": str(exc)}

    def pull(self, model: str, progress: Callable[[str], None], cancel: threading.Event) -> None:
        prepare_storage(self.storage.parent, MIN_MODEL_FREE)
        self.ensure_running()
        if not self._storage_verified():
            raise RuntimeError("Ollama storage is unverified. Stop the existing Ollama service and refresh so Genie can start it with E: storage.")
        with requests.post(f"{API}/pull", json={"name": model, "stream": True},
                           stream=True, timeout=(5, 60)) as response:
            response.raise_for_status()
            for line in response.iter_lines():
                if cancel.is_set():
                    response.close()
                    raise RuntimeError("Download cancelled. Partial Ollama data may remain; retry to resume.")
                if shutil.disk_usage(self.storage.parent.parent).free < 1024 ** 3:
                    response.close()
                    raise RuntimeError(f"Download stopped: less than 1 GB remains at {self.storage.parent}.")
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    raise RuntimeError(str(event["error"]))
                total = int(event.get("total") or 0)
                completed = int(event.get("completed") or 0)
                suffix = f" {completed * 100 // total}%" if total else ""
                progress(str(event.get("status") or "Downloading") + suffix)
        installed = {str(item.get("name") or item.get("model") or "") for item in self._tags()}
        expected = model if ":" in model else f"{model}:latest"
        if expected not in installed:
            raise RuntimeError(f"Ollama did not report {model} as installed after download.")

    def delete(self, model: str) -> None:
        self.ensure_running()
        if not self._storage_verified():
            raise RuntimeError("Ollama storage is unverified; refusing to delete a model from an unknown location.")
        response = requests.delete(f"{API}/delete", json={"name": model}, timeout=30)
        response.raise_for_status()

    def test(self, model: str, prompt: str) -> dict[str, object]:
        with self._lock:
            return self._test(model, prompt)

    def available_models(self) -> list[str]:
        with self._lock:
            self._ensure_running()
            return [str(item.get("name") or item.get("model") or "") for item in self._tags()
                    if item.get("name") or item.get("model")]

    def generate(self, model: str, prompt: str) -> str:
        with self._lock:
            self._ensure_running()
            installed = {str(item.get("name") or item.get("model") or "") for item in self._tags()}
            if model not in installed:
                raise RuntimeError(f"Model {model} is not installed in the running Ollama server.")
            try:
                data = self._generate(model, prompt)
            except (requests.RequestException, RuntimeError) as exc:
                if self.compute_mode != "auto" or self._server_mode == "cpu_avx2" or not self._storage_verified():
                    raise
                self.close()
                self._start_cpu_fallback = True
                try:
                    self._ensure_running()
                    data = self._generate(model, prompt)
                except (requests.RequestException, RuntimeError) as retry_exc:
                    raise RuntimeError(f"GPU attempt: {exc}\nCPU retry: {retry_exc}") from retry_exc
                finally:
                    self._start_cpu_fallback = False
            answer = str(data.get("response") or "").strip()
            if not answer:
                raise RuntimeError(f"Model {model} returned an empty response.")
            return answer

    def _test(self, model: str, prompt: str) -> dict[str, object]:
        start = time.monotonic()
        try:
            self.ensure_running()
            if not self._storage_verified():
                raise RuntimeError("Ollama storage is unverified; model loading is blocked until Genie starts the E: server.")
            installed = {str(item.get("name") or item.get("model")) for item in self._tags()}
            if model not in installed:
                raise RuntimeError(f"Model {model} is not installed.")
            try:
                data = self._generate(model, prompt)
            except (requests.RequestException, RuntimeError) as exc:
                if self.compute_mode != "auto" or self._server_mode == "cpu_avx2" or not self._storage_verified():
                    raise
                self.close()
                self._server_mode = "cpu_avx2"
                self._start_cpu_fallback = True
                try:
                    self.ensure_running()
                    data = self._generate(model, prompt)
                except (requests.RequestException, RuntimeError) as retry_exc:
                    raise RuntimeError(f"GPU attempt: {exc}\nCPU retry: {retry_exc}") from retry_exc
                finally:
                    self._start_cpu_fallback = False
            answer = str(data.get("response") or "").strip()
            if not answer:
                raise RuntimeError("Model returned an empty response.")
            return {"ok": True, "response": answer, "seconds": round(time.monotonic() - start, 2), "error": ""}
        except (requests.RequestException, RuntimeError, ValueError) as exc:
            return {"ok": False, "response": "", "seconds": round(time.monotonic() - start, 2), "error": str(exc)}

    def _generate(self, model: str, prompt: str) -> dict[str, object]:
        response = requests.post(f"{API}/generate", json={"model": model, "prompt": prompt,
                                  "stream": False}, timeout=(5, 180))
        if not response.ok:
            raise self._failure(f"Ollama HTTP {response.status_code} while loading {model}.", response)
        data = response.json()
        if data.get("error"):
            raise self._failure(str(data["error"]))
        return data
