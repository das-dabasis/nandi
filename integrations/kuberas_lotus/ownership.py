"""Local process ownership checks; no runtime startup or network activity."""
from __future__ import annotations

import json
import os
from pathlib import Path


def process_alive(pid: int) -> bool | None:
    """None means ownership is uncertain and must not be treated as stopped."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    if os.name == 'nt':
        try:
            import psutil
        except ImportError:
            pass
        else:
            # Windows may report access denied for a stale PID. Verify absence
            # directly before treating that error as uncertain ownership.
            if not psutil.pid_exists(pid):
                return False
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False if ctypes.get_last_error() == 87 else None
        try:
            code = wintypes.DWORD()
            return code.value == 259 if kernel.GetExitCodeProcess(handle, ctypes.byref(code)) else None
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return None


def trading_process_alive(pid: int, started: float | None = None) -> bool | None:
    """A reused PID belonging to another process is not a trading owner."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        import psutil
        process=psutil.Process(pid)
        if process.name().lower() not in {'python.exe','pythonw.exe','python','python3'}:
            return False
        if isinstance(started,(int,float)) and process.create_time()>started+2:
            return False
    except ImportError:
        pass
    except psutil.NoSuchProcess:
        return False
    except psutil.Error:
        return None
    return process_alive(pid)


def lock_present(session: Path) -> bool:
    path = session / 'runtime-lock.json'
    if not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding='utf-8'))
        pid = record['pid']
    except (OSError, ValueError, KeyError, TypeError):
        return True
    # Stale records stay available for diagnosis. They do not hold resources.
    return trading_process_alive(pid,record.get('started')) is not False


def active_jobs(root: Path, session: Path) -> list[dict]:
    """Restore ownership after Genie closes while durable database jobs run."""
    try:
        paths=json.loads((session/'database-jobs.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):return []
    records=[]
    for value in paths:
        path=Path(value).resolve()
        if not path.is_relative_to((root/'artifacts/independent-runs').resolve()) or path.name!='status.json':continue
        try:record=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):continue
        if record.get('status') not in {'running','launching'}:continue
        states=[process_alive(record[key]) for key in ('worker_pid','child_pid') if record.get(key)]
        if not states or any(state is not False for state in states):
            records.append({**record,'record_path':str(path)})
    return records
