"""Exercise real Git against disposable repositories, never the user's remote."""
from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from genie_assistant.development.git_backup import GitBackupService, eligible_source
from genie_assistant.development.repository_lock import RepositoryBusyError, repository_operation
from genie_assistant.services.backup_service import BANGLADESH


class GitBackupTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.remote = self.root / "remote.git"
        self.git(self.root, "init", "--bare", str(self.remote))
        self.git(self.repo, "init", "--initial-branch=dev")
        self.git(self.repo, "config", "user.name", "Genie Test")
        self.git(self.repo, "config", "user.email", "test@example.invalid")
        self.git(self.repo, "config", "core.autocrlf", "false")
        self.write("main.py", "value = 1\n")
        self.write("data/settings.json", '{"local":1}')
        self.write(".gitignore", "ignored.py\n.venv/\n")
        self.git(self.repo, "add", ".")
        self.git(self.repo, "commit", "-m", "initial")
        self.git(self.repo, "remote", "add", "origin", str(self.remote))
        self.git(self.repo, "push", "origin", "dev")
        self.service = GitBackupService(self.root / "state.db")
        self.policy = self.service.authorize(self.repo, "origin")

    @staticmethod
    def git(root, *args):
        environment = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
            environment.pop(key, None)
        result = subprocess.run(["git", *args], cwd=root, env=environment,
                                capture_output=True, text=True, encoding="utf-8", timeout=30)
        if result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout.strip()

    def write(self, name, content):
        target = self.repo / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def test_commits_source_but_preserves_runtime_data_and_ignored_files(self):
        self.write("main.py", "value = 2\n")
        self.write("new module.py", "new = True\n")
        self.write("data/settings.json", '{"local":2}')
        self.write("data/memory.db", "local memory")
        self.write("ignored.py", "ignored = True")
        self.write("credentials.json", '{"key":"local"}')
        self.write(".venv/library.py", "environment")
        self.assertTrue(self.service.sync(self.policy["id"]))
        head = self.git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.git(self.remote, "rev-parse", "refs/heads/dev"), head)
        files = self.git(self.repo, "diff-tree", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines()
        self.assertEqual(files, ["main.py", "new module.py"])
        self.assertEqual(self.git(self.repo, "show", "HEAD:data/settings.json"), '{"local":1}')
        self.assertEqual(self.service.store.policy(self.policy["id"])["remote_commit"], head)

    def test_no_changes_does_not_create_empty_commit(self):
        before = self.git(self.repo, "rev-parse", "HEAD")
        self.assertTrue(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)
        self.assertEqual(self.service.store.policy(self.policy["id"])["last_local"], "")

    def test_staged_work_is_preserved(self):
        self.write("main.py", "value = 2\n")
        self.git(self.repo, "add", "main.py")
        before = self.git(self.repo, "diff", "--cached")
        self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.repo, "diff", "--cached"), before)
        self.assertIn("Staged changes", self.service.store.policy(self.policy["id"])["status"])

    def test_wrong_branch_is_not_switched_or_committed(self):
        self.git(self.repo, "switch", "-c", "next")
        self.write("main.py", "value = 3\n")
        before = self.git(self.repo, "rev-parse", "HEAD")
        self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.repo, "branch", "--show-current"), "next")
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)

    def test_changed_remote_requires_new_authorization(self):
        self.git(self.repo, "remote", "set-url", "--push", "origin", str(self.root / "another.git"))
        self.write("main.py", "value = 2\n")
        before = self.git(self.repo, "rev-parse", "HEAD")
        self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)
        self.assertIn("destination changed", self.service.store.policy(self.policy["id"])["status"])

    def test_push_failure_retains_commit_and_retry_does_not_duplicate_it(self):
        self.write("main.py", "value = 2\n")
        actual = self.service.git
        def disconnected(root, *args, **kwargs):
            if args[0] == "push":
                raise RuntimeError("Connection unavailable")
            return actual(root, *args, **kwargs)
        with patch.object(self.service, "git", side_effect=disconnected):
            self.assertFalse(self.service.sync(self.policy["id"]))
        local = self.git(self.repo, "rev-parse", "HEAD")
        policy = self.service.store.policy(self.policy["id"])
        self.assertEqual(policy["local_commit"], local)
        self.assertEqual(policy["last_remote"], "")
        self.assertNotEqual(self.git(self.remote, "rev-parse", "refs/heads/dev"), local)
        self.assertTrue(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), local)
        self.assertEqual(self.git(self.remote, "rev-parse", "refs/heads/dev"), local)

    def test_remote_divergence_does_not_force_push_or_merge(self):
        other = self.root / "other"
        self.git(self.root, "clone", "--branch", "dev", str(self.remote), str(other))
        self.git(other, "config", "user.name", "Other")
        self.git(other, "config", "user.email", "other@example.invalid")
        (other / "other.py").write_text("other = True")
        self.git(other, "add", "other.py")
        self.git(other, "commit", "-m", "remote progress")
        self.git(other, "push", "origin", "dev")
        remote = self.git(self.remote, "rev-parse", "refs/heads/dev")
        self.write("main.py", "value = 2\n")
        self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.remote, "rev-parse", "refs/heads/dev"), remote)
        self.assertEqual(self.git(self.repo, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual(self.git(self.repo, "branch", "--show-current"), "dev")

    def test_shared_lock_defers_backup_without_touching_git(self):
        self.write("main.py", "value = 2\n")
        before = self.git(self.repo, "rev-parse", "HEAD")
        with repository_operation(self.repo):
            self.assertFalse(self.service.sync(self.policy["id"]))
            with self.assertRaises(RepositoryBusyError):
                with repository_operation(self.repo):
                    pass
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)

    def test_midnight_deferral_retries_after_development_finishes(self):
        midnight = datetime(2026, 10, 14, 0, 0, tzinfo=BANGLADESH)
        with patch.object(self.service, "sync", side_effect=[False, True]) as sync:
            self.service.run_due(midnight)
            self.service.run_due(midnight + timedelta(minutes=1))
            self.assertEqual(sync.call_count, 1)
            self.service.run_due(midnight + timedelta(hours=2))
            self.assertEqual(sync.call_count, 2)
            self.service.run_due(midnight + timedelta(hours=3))
            self.assertEqual(sync.call_count, 2)
        restored = GitBackupService(self.root / "state.db")
        self.assertEqual(restored.store.policy(self.policy["id"])["last_nightly"], "2026-10-14")

    def test_restart_recovers_history_without_replaying_git_mutations(self):
        identifier = self.service.store.begin(self.policy["id"])
        self.service.store.progress(identifier, "pushing", local_commit=self.git(self.repo, "rev-parse", "HEAD"))
        head = self.git(self.repo, "rev-parse", "HEAD")
        actual = self.service.git
        commands = []
        def record(root, *args, **kwargs):
            commands.append(args[0])
            return actual(root, *args, **kwargs)
        with patch.object(self.service, "git", side_effect=record):
            self.service.recover()
        self.assertFalse({"add", "commit", "push", "switch", "reset", "merge"} & set(commands))
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(self.service.store.history(self.policy["id"])[0]["phase"], "interrupted")

    def test_manual_backup_requires_enabled_authorization(self):
        self.service.disable(self.policy["id"])
        with self.assertRaises(ValueError):
            self.service.sync_current(self.repo)

    def test_authorization_rejects_stale_branch_or_destination(self):
        with self.assertRaises(ValueError):
            self.service.authorize(self.repo, "origin", expected_branch="wrong")
        with self.assertRaises(ValueError):
            self.service.authorize(self.repo, "origin", expected_url="wrong")

    def test_detached_head_cannot_be_authorized(self):
        self.git(self.repo, "checkout", "--detach")
        with self.assertRaises(ValueError):
            self.service.authorize(self.repo, "origin")

    def test_working_file_change_after_staging_prevents_commit(self):
        self.write("main.py", "value = 2\n")
        actual = self.service.git
        def edit_during_add(root, *args, **kwargs):
            result = actual(root, *args, **kwargs)
            if args[0] == "add":
                self.write("main.py", "value = 3\n")
            return result
        before = self.git(self.repo, "rev-parse", "HEAD")
        with patch.object(self.service, "git", side_effect=edit_during_add):
            self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD"), before)
        self.assertEqual((self.repo / "main.py").read_text(), "value = 3\n")
        self.assertTrue(self.git(self.repo, "diff", "--cached"))

    def test_exclusions_cover_environment_backups_and_credentials(self):
        for name in (".venv-old/site.py", "data/config.json", "logs/run.txt", "artifacts/output.json",
                     "credentials.json", "client_secret.json", "token.json", "archive.zip", "memory.db"):
            self.assertFalse(eligible_source(name), name)
        for name in ("main.py", "tests/test_password.py", "README.md", ".gitignore", "gui/Main.qml"):
            self.assertTrue(eligible_source(name), name)

    def test_missing_remote_branch_is_not_created(self):
        self.git(self.repo, "push", "origin", "--delete", "dev")
        self.write("main.py", "value = 2\n")
        self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.remote, "for-each-ref", "--format=%(refname)", "refs/heads"), "")
        self.assertIn("does not exist", self.service.store.policy(self.policy["id"])["status"])

    def test_backup_does_not_push_release_tags_even_if_follow_tags_configured(self):
        self.git(self.repo, "config", "push.followTags", "true")
        self.git(self.repo, "tag", "-a", "release-test", "-m", "test release")
        self.write("main.py", "value = 2\n")
        self.assertTrue(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.remote, "for-each-ref", "--format=%(refname)", "refs/tags"), "")

    def test_reauthorizing_changed_destination_clears_old_remote_success(self):
        self.assertTrue(self.service.sync(self.policy["id"]))
        self.assertTrue(self.service.store.policy(self.policy["id"])["last_remote"])
        self.git(self.repo, "remote", "set-url", "origin", str(self.root / "changed.git"))
        updated = self.service.authorize(self.repo, "origin")
        self.assertEqual(updated["last_remote"], "")
        self.assertEqual(updated["remote_commit"], "")

    def test_recovery_detects_commit_created_before_journal_update(self):
        identifier = self.service.store.begin(self.policy["id"])
        self.service.store.progress(identifier, "committing")
        self.write("main.py", "value = 2\n")
        self.git(self.repo, "add", "main.py")
        self.git(self.repo, "commit", "-m", "Genie backup interrupted [" + identifier + "]")
        head = self.git(self.repo, "rev-parse", "HEAD")
        self.service.recover()
        policy = self.service.store.policy(self.policy["id"])
        self.assertEqual(policy["local_commit"], head)
        self.assertTrue(policy["last_local"])
        self.assertEqual(policy["last_remote"], "")
        self.assertEqual(self.service.store.history(self.policy["id"])[0]["local_commit"], head)

    def test_disabled_during_commit_does_not_push(self):
        self.write("main.py", "value = 2\n")
        old_remote = self.git(self.remote, "rev-parse", "refs/heads/dev")
        actual = self.service.git
        def disable_after_commit(root, *args, **kwargs):
            result = actual(root, *args, **kwargs)
            if args[0] == "commit":
                self.service.disable(self.policy["id"])
            return result
        with patch.object(self.service, "git", side_effect=disable_after_commit):
            self.assertFalse(self.service.sync(self.policy["id"]))
        self.assertEqual(self.git(self.remote, "rev-parse", "refs/heads/dev"), old_remote)

    def test_push_uses_the_configured_push_url_not_fetch_url(self):
        alternate = self.root / "push.git"
        self.git(self.root, "clone", "--bare", str(self.remote), str(alternate))
        self.git(self.repo, "remote", "set-url", "--push", "origin", str(alternate))
        policy = self.service.authorize(self.repo, "origin")
        old_fetch = self.git(self.remote, "rev-parse", "refs/heads/dev")
        self.write("main.py", "value = 2\n")
        self.assertTrue(self.service.sync(policy["id"]))
        head = self.git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self.git(alternate, "rev-parse", "refs/heads/dev"), head)
        self.assertEqual(self.git(self.remote, "rev-parse", "refs/heads/dev"), old_fetch)


if __name__ == "__main__":
    unittest.main()
