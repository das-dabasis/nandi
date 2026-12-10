"""Authorized code-only Git backups; never switches, merges, rebases or force-pushes."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import threading
from typing import Callable
from urllib.parse import urlsplit

from ..services.backup_service import BANGLADESH
from .git_backup_store import GitBackupStore, utc_timestamp
from .repository_lock import RepositoryBusyError, repository_operation


SOURCE_SUFFIXES = {".py", ".pyi", ".md", ".rst", ".txt", ".qml", ".js", ".ts", ".tsx", ".jsx",
                  ".css", ".html", ".toml", ".ini", ".cfg", ".yaml", ".yml", ".json", ".sql",
                  ".bat", ".ps1", ".sh", ".c", ".cpp", ".h", ".hpp", ".rs", ".go", ".java",
                  ".kt", ".swift", ".vue", ".svelte", ".svg"}
SOURCE_NAMES = {".gitignore", ".gitattributes", ".editorconfig", "dockerfile", "makefile", "license"}
EXCLUDED_DIRS = {".git", "venv", "env", "__pycache__", ".idea", ".pytest_cache", "node_modules",
                 "data", "logs", "log", "cache", ".cache", "artifacts", "backups", "backtests",
                 "checkpoints", "evolution_checkpoints", "development_checkpoints", "voice_debug",
                 "dist", "build", "recovery", "archived_backtests", "snapshots", "recordings",
                 "screenshots", "database_backups", ".ssh", ".env"}


def eligible_source(name: str) -> bool:
    path = Path(name)
    pieces = [part.lower() for part in path.parts]
    if path.is_absolute() or ".." in pieces:
        return False
    if any(part in EXCLUDED_DIRS or part.startswith(".venv") for part in pieces[:-1]):
        return False
    base = path.name.lower()
    if path.suffix.lower() == ".txt" and (base.startswith("log ") or base.startswith("log_") or base == "log.txt"):
        return False
    if base.startswith(".env") or (path.suffix.lower() not in {".py", ".pyi", ".js", ".ts", ".tsx", ".jsx"}
            and any(word in base for word in ("secret", "credential", "password", "private_key", "token", "api_key"))):
        return False
    return path.suffix.lower() in SOURCE_SUFFIXES or base in SOURCE_NAMES


class GitBackupService:
    def __init__(self, database_path: Path, *, on_change: Callable[[], None] | None = None) -> None:
        self.store = GitBackupStore(database_path)
        self.on_change = on_change or (lambda: None)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._workers: list[threading.Thread] = []
        self._worker_lock = threading.Lock()

    @staticmethod
    def git(root: Path, *args: str, check: bool = True) -> str:
        environment = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never", GIT_LITERAL_PATHSPECS="1")
        # Caller process Git overrides must not redirect operations to another repository/index.
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
            environment.pop(key, None)
        result = subprocess.run(["git", *args], cwd=root, env=environment, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
        if check and result.returncode:
            raise RuntimeError(f"Git {args[0]} failed. Check repository state, Git identity, credentials and connectivity.")
        return result.stdout.strip() if "-z" not in args else result.stdout

    def inspect(self, root: Path) -> dict:
        root = root.expanduser().resolve()
        top = Path(self.git(root, "rev-parse", "--show-toplevel")).resolve()
        if top != root:
            raise ValueError("Select the repository root, rather than a subfolder.")
        branch = self.git(root, "symbolic-ref", "--quiet", "--short", "HEAD", check=False)
        head = self.git(root, "rev-parse", "HEAD")
        remotes = self.git(root, "remote").splitlines()
        return {"root": str(root), "branch": branch, "head": head, "remotes": remotes}

    def remote_url(self, root: Path, remote: str) -> str:
        if remote.startswith("-") or remote not in self.git(root, "remote").splitlines():
            raise ValueError("Select an existing Git remote.")
        if self.git(root, "config", "--bool", "--get", "remote." + remote + ".mirror", check=False) == "true":
            raise ValueError("Mirror remotes cannot be used for branch-specific backup.")
        urls = self.git(root, "remote", "get-url", "--push", "--all", remote).splitlines()
        if len(urls) != 1:
            raise ValueError("Configure one push destination for this remote.")
        url = urls[0]
        parsed = urlsplit(url)
        if parsed.scheme in {"http", "https"} and (parsed.username or parsed.password or parsed.query):
            raise ValueError("Use Git's credential manager instead of credentials embedded in a remote URL.")
        return url

    def authorize(self, root: Path, remote: str, *, expected_branch: str | None = None,
                  expected_url: str | None = None) -> dict:
        with repository_operation(root):
            current = self.inspect(root)
            if not current["branch"]:
                raise ValueError("Detached HEAD cannot receive nightly backup authorization.")
            url = self.remote_url(root, remote)
            if expected_branch is not None and current["branch"] != expected_branch:
                raise ValueError("The branch changed. Refresh and authorize the intended branch.")
            if expected_url is not None and url != expected_url:
                raise ValueError("The destination changed. Refresh and authorize the intended remote.")
            result = self.store.authorize(root, current["branch"], remote, url)
        self.on_change()
        return result

    def disable(self, policy_id: str) -> None:
        self.store.update_policy(policy_id, enabled=0, pending_day="", status="Nightly backup disabled")
        self.on_change()

    def snapshot(self, root: Path) -> dict:
        result = self.inspect(root)
        result["destinations"] = {remote: self.remote_url(root, remote) for remote in result["remotes"]}
        policies = [policy for policy in self.store.policies() if policy["root"] == result["root"]]
        result["policies"] = policies
        current = next((p for p in policies if p["branch"] == result["branch"]), None)
        result["authorized"] = bool(current and current["enabled"])
        result["history"] = self.store.history(current["id"]) if current else []
        result["status"] = current["status"] if current else "Choose a remote and enable this branch once."
        return result

    def _fingerprint(self, root: Path, names: list[str]) -> dict[str, str]:
        return {name: hashlib.sha256((root / name).read_bytes()).hexdigest() if (root / name).is_file()
                else "deleted" for name in names}

    def _candidates(self, root: Path) -> tuple[list[str], int]:
        changed = self.git(root, "ls-files", "--modified", "--deleted", "-z").split("\0")
        changed += self.git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
        all_names = sorted({name for name in changed if name})
        names = []
        for name in all_names:
            source = root / name
            if not eligible_source(name) or source.is_symlink():
                continue
            if source.exists() and (not source.is_file() or root not in source.resolve().parents):
                continue
            if source.is_file() and source.stat().st_size >= 50 * 1024 * 1024:
                raise ValueError("An eligible source file exceeds the 50 MiB backup policy limit. Review it manually.")
            names.append(name)
        return names, len(all_names) - len(names)

    def _ensure_idle(self, root: Path) -> None:
        if self.git(root, "diff", "--name-only", "--diff-filter=U", "-z"):
            raise RepositoryBusyError("Resolve Git conflicts before backup.")
        for marker in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply", "BISECT_LOG"):
            location = Path(self.git(root, "rev-parse", "--git-path", marker))
            if (location if location.is_absolute() else root / location).exists():
                raise RepositoryBusyError("Finish the current Git operation before backup.")
        if self.git(root, "diff", "--cached", "--name-only", "-z"):
            raise RepositoryBusyError("Staged changes are preserved. Commit or unstage them before automatic backup.")

    def sync(self, policy_id: str) -> bool:
        policy = self.store.policy(policy_id)
        if not policy["enabled"]:
            raise ValueError("Enable this repository and branch before committing and pushing.")
        root = Path(policy["root"])
        operation: str | None = None
        try:
            with repository_operation(root):
                policy = self.store.policy(policy_id)
                if not policy["enabled"]:
                    raise ValueError("Backup authorization was disabled.")
                current = self.inspect(root)
                if current["branch"] != policy["branch"]:
                    raise RepositoryBusyError("Active branch differs from the authorized branch. No branch was switched.")
                if self.remote_url(root, policy["remote"]) != policy["remote_url"]:
                    raise ValueError("The push destination changed. Authorize the new destination before backup.")
                self._ensure_idle(root)
                operation = self.store.begin(policy_id)
                names, excluded = self._candidates(root)
                before = self._fingerprint(root, names)
                self.store.progress(operation, "staging", head_before=current["head"], files_json=json.dumps(names))
                if names:
                    for offset in range(0, len(names), 100):
                        self.git(root, "add", "--", *names[offset:offset + 100])
                    staged = set(filter(None, self.git(root, "diff", "--cached", "--name-only", "-z").split("\0")))
                    if not staged <= set(names) or self._fingerprint(root, names) != before:
                        raise RepositoryBusyError("Files or staging changed during backup. Staged work was retained for review.")
                    if self.git(root, "rev-parse", "HEAD") != current["head"] or self.inspect(root)["branch"] != policy["branch"]:
                        raise RepositoryBusyError("Repository changed during backup. Staged work was retained for review.")
                    if self.git(root, "diff", "--name-only", "-z", "--", *names):
                        raise RepositoryBusyError("Files changed after staging. Staged work was retained for review.")
                    self.store.progress(operation, "committing")
                    if staged:
                        self.git(root, "commit", "-m", f"Genie backup {datetime.now(BANGLADESH):%Y-%m-%d %H:%M} [{operation}]")
                    head = self.git(root, "rev-parse", "HEAD")
                    if staged:
                        self.store.update_policy(policy_id, last_local=utc_timestamp(), local_commit=head)
                else:
                    head = current["head"]
                self.store.progress(operation, "local_saved", local_commit=head)
                if self.inspect(root)["branch"] != policy["branch"] or self.git(root, "rev-parse", "HEAD") != head:
                    raise RepositoryBusyError("Repository changed before push. Local progress is preserved.")
                if not self.store.policy(policy_id)["enabled"]:
                    raise ValueError("Backup authorization was disabled before push. Local progress is preserved.")
                if self.remote_url(root, policy["remote"]) != policy["remote_url"]:
                    raise ValueError("The destination changed before push. Local progress is preserved.")
                # Verify first: an interrupted previous push may already have succeeded.
                remote_head = self.git(root, "ls-remote", "--", policy["remote_url"], "refs/heads/" + policy["branch"])
                remote_head = remote_head.split()[0] if remote_head else ""
                if not remote_head:
                    raise ValueError("The remote branch does not exist. Create it explicitly before using code backup.")
                if remote_head != head:
                    self.store.progress(operation, "pushing")
                    self.git(root, "push", "--porcelain", "--no-follow-tags", policy["remote"], head + ":refs/heads/" + policy["branch"])
                self.store.progress(operation, "verifying")
                verified = self.git(root, "ls-remote", "--", policy["remote_url"], "refs/heads/" + policy["branch"])
                if not verified or verified.split()[0] != head:
                    raise RuntimeError("Push could not be verified; the local commit is preserved.")
                message = ("Committed and pushed; remote verified" if head != current["head"] else "Remote verified; no new code changes")
                if excluded:
                    message += f". {excluded} runtime or non-source changes excluded"
                self.store.progress(operation, "verified", remote_commit=head, message=message)
                self.store.update_policy(policy_id, last_remote=utc_timestamp(), remote_commit=head, status=message)
                return True
        except RepositoryBusyError as exc:
            if operation:
                self.store.progress(operation, "deferred", message=str(exc))
            self.store.update_policy(policy_id, status="Deferred: " + str(exc))
            return False
        except Exception as exc:
            if operation:
                self.store.progress(operation, "failed", message=str(exc))
            self.store.update_policy(policy_id, status="Backup failed; local work preserved. " + str(exc))
            return False
        finally:
            self.on_change()

    def sync_current(self, root: Path) -> bool:
        current = self.inspect(root)
        policy = next((p for p in self.store.policies(enabled_only=True)
                       if p["root"] == current["root"] and p["branch"] == current["branch"]), None)
        if policy is None:
            raise ValueError("Enable nightly backup for this repository and branch first.")
        return self.sync(policy["id"])

    def recover(self) -> None:
        for operation in self.store.unfinished():
            try:
                with repository_operation(Path(operation["root"])):
                    current = self.inspect(Path(operation["root"]))
                    message = "Interrupted at " + operation["phase"] + "; current Git state inspected. No Git commands replayed."
                    recovered: dict[str, str] = {}
                    if current["branch"] == operation["branch"]:
                        subject = self.git(Path(operation["root"]), "log", "-1", "--format=%B")
                        if subject.startswith("Genie backup ") and "[" + operation["id"] + "]" in subject:
                            recovered["local_commit"] = current["head"]
                            self.store.update_policy(operation["policy_id"], local_commit=current["head"],
                                last_local=self.git(Path(operation["root"]), "log", "-1", "--format=%cI"))
                    self.store.progress(operation["id"], "interrupted", message=message, **recovered)
                    self.store.update_policy(operation["policy_id"], status=message + " Active branch: " + current["branch"])
            except RepositoryBusyError:
                continue
            except Exception:
                self.store.progress(operation["id"], "interrupted", message="Repository unavailable; review before retrying.")
        self.on_change()

    def run_due(self, now: datetime) -> None:
        now = now.astimezone(BANGLADESH)
        day = now.date().isoformat()
        for policy in self.store.policies(enabled_only=True):
            if self._stop.is_set():
                break
            if now.hour == 0 and now.minute < 10 and policy["last_nightly"] != day:
                self.store.update_policy(policy["id"], pending_day=day)
                policy["pending_day"] = day
            if policy["pending_day"] != day or policy["last_nightly"] == day:
                continue
            if now.timestamp() - policy["last_attempt"] < 300:
                continue
            self.store.update_policy(policy["id"], last_attempt=now.timestamp())
            if self.sync(policy["id"]):
                self.store.update_policy(policy["id"], last_nightly=day, pending_day="")

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._schedule, name="genie-git-schedule", daemon=True)
        self._thread.start()

    def _schedule(self) -> None:
        self.recover()
        while not self._stop.is_set():
            try:
                self.run_due(datetime.now(BANGLADESH))
            except Exception:
                # Keep the scheduler alive; operation/policy failures have durable status.
                pass
            self._stop.wait(30)

    def submit(self, action: Callable[[], None]) -> None:
        with self._worker_lock:
            self._workers = [worker for worker in self._workers if worker.is_alive()]
            worker = threading.Thread(target=action, name="genie-git-action", daemon=True)
            self._workers.append(worker)
            worker.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join()
        for worker in self._workers:
            worker.join()
