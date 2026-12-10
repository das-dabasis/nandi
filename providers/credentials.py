"""Per-user credential storage; DPAPI on Windows, private file elsewhere."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path


class CredentialStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self, provider_id: str, env_name: str = "") -> str:
        records = self._read()
        stored = records.get(provider_id)
        if stored:
            try:
                raw = base64.b64decode(stored, validate=True)
                return (_unprotect(raw) if os.name == "nt" else raw).decode("utf-8")
            except (ValueError, OSError, UnicodeError):
                return ""
        return os.environ.get(env_name, "") if env_name else ""

    def has(self, provider_id: str, env_name: str = "") -> bool:
        return bool(self.get(provider_id, env_name))

    def set(self, provider_id: str, secret: str) -> None:
        if not secret:
            raise ValueError("Credential cannot be empty.")
        records = self._read()
        raw = secret.encode("utf-8")
        records[provider_id] = base64.b64encode(_protect(raw) if os.name == "nt" else raw).decode("ascii")
        self._write(records)

    def delete(self, provider_id: str) -> None:
        records = self._read()
        if provider_id in records:
            del records[provider_id]
            self._write(records)

    def _read(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid credential store.")
        return data

    def _write(self, records: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        with temporary.open("w", encoding="utf-8") as stream:
            os.chmod(temporary, 0o600)
            json.dump(records, stream)
        temporary.replace(self.path)


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    source = ctypes.create_string_buffer(data)
    input_blob = _Blob(len(data), ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)))
    output_blob = _Blob()
    crypt = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    crypt.argtypes = [ctypes.POINTER(_Blob), wintypes.LPCWSTR, ctypes.POINTER(_Blob),
                      ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_Blob)]
    crypt.restype = wintypes.BOOL
    success = crypt(ctypes.byref(input_blob), None, None, None, None, 0, ctypes.byref(output_blob))
    if not success:
        raise OSError("Windows credential protection failed.")
    try:
        return ctypes.string_at(output_blob.pbData, output_blob.cbData)
    finally:
        local_free = ctypes.windll.kernel32.LocalFree
        local_free.argtypes = [ctypes.c_void_p]
        local_free.restype = ctypes.c_void_p
        local_free(ctypes.cast(output_blob.pbData, ctypes.c_void_p))


def _protect(data: bytes) -> bytes:
    return _dpapi(data, True)


def _unprotect(data: bytes) -> bytes:
    return _dpapi(data, False)
