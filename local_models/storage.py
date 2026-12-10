"""Strict storage prerequisites for Genie's Ollama downloads."""

from __future__ import annotations

import os
from pathlib import Path
import shutil


DEFAULT_ROOT = Path("E:/LocalModel")
MIN_MODEL_FREE = 8 * 1024 ** 3
MIN_INSTALLER_FREE = 2 * 1024 ** 3


def prepare_storage(root: Path, required_bytes: int = MIN_MODEL_FREE) -> None:
    drive = root.anchor and Path(root.anchor)
    if not drive or not drive.exists():
        raise RuntimeError(f"Local AI drive is unavailable: {root.anchor or root}")
    for folder in (root, root / "Ollama", root / "Models", root / "Whisper", root / "Downloads", root / "Temp", root / "Cache"):
        folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(root).free
    if free < required_bytes:
        raise RuntimeError(f"Insufficient space at {root}: {free / 1024**3:.1f} GB free; "
                           f"at least {required_bytes / 1024**3:.1f} GB required.")


def configure_models_environment(storage: Path) -> None:
    """Persist the current user's Ollama model path; never alter machine settings."""
    if os.name != "nt":
        return
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "OLLAMA_MODELS", 0, winreg.REG_SZ, str(storage))
    os.environ["OLLAMA_MODELS"] = str(storage)
    import ctypes

    result = ctypes.c_ulong()
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0,
                                              "Environment", 0x0002, 5000, ctypes.byref(result))


def configured_models_environment() -> str:
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
                return str(winreg.QueryValueEx(key, "OLLAMA_MODELS")[0])
        except FileNotFoundError:
            pass
    return os.getenv("OLLAMA_MODELS", "")
