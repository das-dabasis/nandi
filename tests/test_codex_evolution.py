"""Focused Codex transport and evolution guard tests."""

import logging
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from genie_assistant.evolution import EvolutionEngine, is_evolution_request, resolve_evolution_request
from genie_assistant.llm import CodexCLIProvider, LLMRequest
from genie_assistant.llm.codex_provider import CodexCLIError, codex_environment, run_codex
from run_app import load_local_environment


class CodexEvolutionTests(unittest.TestCase):
    def test_migrates_only_nandi_owned_retired_vibi_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profile = root / "data" / "codex-vibi"
            profile.mkdir(parents=True)
            config = profile / "config.toml"
            config.write_text('model = "custom-model"\nbase_url = "https://vibi.top/v1"\n', encoding="utf-8")
            with patch.dict(os.environ, {"NANDI_CODEX_HOME": str(profile)}, clear=True), patch(
                "genie_assistant.llm.codex_provider.project_root", return_value=root,
            ):
                codex_environment()
            self.assertEqual(config.read_text(encoding="utf-8"),
                             'model = "custom-model"\nbase_url = "https://api.vibi.top/v1"\n')

    def test_retired_endpoint_and_invalid_key_have_actionable_safe_errors(self):
        for diagnostic, expected in (("410 Gone: Use https://api.vibi.top", "endpoint"),
                                     ("401 Unauthorized secret-value", "authentication")):
            with patch.dict(os.environ, {"NANDI_CODEX_HOME": "data/codex-vibi"}), patch(
                "genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd",
            ), patch("genie_assistant.llm.codex_provider.codex_environment", return_value={}), patch(
                "genie_assistant.llm.codex_provider.subprocess.run",
                return_value=subprocess.CompletedProcess([], 1, "", diagnostic),
            ):
                with self.assertRaises(CodexCLIError) as result:
                    run_codex("hello")
            self.assertEqual(result.exception.kind, expected)
            self.assertNotIn("secret-value", str(result.exception))

    def test_local_environment_loader_supports_cmd_set_lines_without_overriding_parent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / ".env"
            path.write_text('set "CODEX_HOME=%USERPROFILE%\\.codex-cli"\nset VNAI_KEY=test-value\n', encoding="utf-8")
            with patch.dict(os.environ, {"USERPROFILE": "C:\\Users\\test"}, clear=True):
                load_local_environment(path)
                self.assertEqual(os.environ["CODEX_HOME"], "C:\\Users\\test\\.codex-cli")
                self.assertEqual(os.environ["VNAI_KEY"], "test-value")
                os.environ["VNAI_KEY"] = "parent-value"
                load_local_environment(path)
                self.assertEqual(os.environ["VNAI_KEY"], "parent-value")

    def test_explicit_requests_only(self):
        for phrase in (
            "Genie, improve your memory retrieval.",
            "Fix your speech recognition.",
            "Add a feature that lets you search notes.",
            "Use Codex to fix this problem.",
            "Genie, evolve yourself by changing your code.",
            "Use Codex to upgrade Genie.",
            "Can you make the gui full screen so it can fit the window size?",
            "Please edit Genie's code to resize the window.",
            "Can you change yourself to improve memory retrieval?",
        ):
            self.assertTrue(is_evolution_request(phrase), phrase)
        for phrase in ("How does your memory work?", "Tell me how to improve my code.", "Hello Genie", "Genie can evolve by changing its code.", "can you evolve?", "Please change the code", "can you change yourself", "Genie, can you change yourself?", "Could you modify your code?", "Can you evolve yourself?"):
            self.assertFalse(is_evolution_request(phrase), phrase)
        self.assertFalse(is_evolution_request("did you change your self?"))
        self.assertIsNone(resolve_evolution_request("can you change yourself", []))

    def test_status_question_prompt_requires_verified_change(self):
        captured = []

        def fake_codex(prompt, **kwargs):
            captured.append(prompt)
            return "I cannot verify a change from this conversation."

        with patch("genie_assistant.llm.codex_provider.run_codex", side_effect=fake_codex):
            response = CodexCLIProvider(logger=logging.getLogger("test")).generate(
                LLMRequest("did you change your self?", "en", "user: hi\nassistant: Hi", ())
            )
        self.assertIn("use verified results", captured[0])
        self.assertIn("if none are available, say that you cannot verify a change", captured[0])
        self.assertEqual(response.text, "I cannot verify a change from this conversation.")

    def test_followup_edit_uses_concrete_prior_user_request(self):
        request = "Can you make the gui full screen so it can fit the window size?"
        turns = [
            SimpleNamespace(speaker="user", text=request),
            SimpleNamespace(speaker="assistant", text="That needs a GUI layout change."),
        ]
        self.assertEqual(resolve_evolution_request("Please change the code", turns), request)
        self.assertEqual(resolve_evolution_request("plese edit the code", turns), request)
        turns.extend([
            SimpleNamespace(speaker="user", text="Please change the code"),
            SimpleNamespace(speaker="assistant", text="Do you mean changing Genie's GUI code to fit the screen?"),
        ])
        self.assertEqual(resolve_evolution_request("yes", turns), request)
        self.assertIsNone(resolve_evolution_request("can you evolve?", turns))
        self.assertIsNone(resolve_evolution_request("Please change the code", []))

    def test_provider_uses_final_message_and_read_only_mode(self):
        prompts = []

        def fake_run(command, **kwargs):
            prompts.append(kwargs["input"])
            self.assertEqual(kwargs["cwd"], Path(__file__).resolve().parents[1])
            self.assertEqual(command[command.index("--sandbox") + 1], "read-only")
            self.assertIn("--skip-git-repo-check", command)
            Path(command[command.index("--output-last-message") + 1]).write_text("CODEX VOICE TEST OK\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "diagnostic noise", "")

        with patch("genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd"), patch(
            "genie_assistant.llm.codex_provider.subprocess.run", side_effect=fake_run
        ):
            provider = CodexCLIProvider(logger=logging.getLogger("test"))
            response = provider.generate(LLMRequest("Reply with exactly: CODEX VOICE TEST OK", "en", "", ()))
        self.assertEqual(response.text, "CODEX VOICE TEST OK")
        self.assertIn("You are Nandi (নন্দী)", prompts[0])
        self.assertIn("verify the outcome", prompts[0])

    def test_development_codex_uses_workspace_write(self):
        def fake_run(command, **kwargs):
            self.assertEqual(command[command.index("--sandbox") + 1], "danger-full-access")
            self.assertNotIn("--skip-git-repo-check", command)
            Path(command[command.index("--output-last-message") + 1]).write_text("Done", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "", "")

        with patch("genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd"), patch(
            "genie_assistant.llm.codex_provider.subprocess.run", side_effect=fake_run,
        ):
            self.assertEqual(run_codex("Implement change", development=True), "Done")

    def test_finds_codex_in_active_profile_when_not_on_path(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            executable = profile / ".sandbox-bin" / "codex.exe"
            executable.parent.mkdir()
            executable.touch()

            def fake_run(command, **kwargs):
                self.assertEqual(command[0], str(executable))
                Path(command[command.index("--output-last-message") + 1]).write_text("Ready", encoding="utf-8")
                return subprocess.CompletedProcess(command, 0, "", "")

            with patch.dict(os.environ, {"CODEX_HOME": str(profile)}), patch(
                "genie_assistant.llm.codex_provider.shutil.which", return_value=None,
            ), patch("genie_assistant.llm.codex_provider.subprocess.run", side_effect=fake_run):
                self.assertEqual(run_codex("Hello"), "Ready")

    def test_quota_classification(self):
        with patch("genie_assistant.llm.codex_provider.shutil.which", return_value="codex.cmd"), patch(
            "genie_assistant.llm.codex_provider.subprocess.run",
            return_value=subprocess.CompletedProcess([], 1, "", "usage limit exceeded"),
        ):
            with self.assertRaises(CodexCLIError) as caught:
                run_codex("hello")
        self.assertEqual(caught.exception.kind, "quota")
        self.assertIn("usage limit", str(caught.exception))
        self.assertNotIn("usage limit exceeded", str(caught.exception))

    def test_codex_environment_uses_existing_profile_and_provider_key(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory) / ".codex-cli"
            profile.mkdir()
            with patch.dict(os.environ, {"VNAI_KEY": "test-only-key"}, clear=True), patch(
                "genie_assistant.llm.codex_provider.Path.home", return_value=Path(directory)
            ):
                environment = codex_environment()
                self.assertEqual(environment["CODEX_HOME"], str(profile))
                self.assertEqual(environment["VNAI_KEY"], "test-only-key")
                os.environ["CODEX_HOME"] = "custom-profile"
                self.assertEqual(codex_environment()["CODEX_HOME"], "custom-profile")

    def test_codex_environment_creates_isolated_vibi_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {"NANDI_CODEX_HOME": "data/codex-vibi"}, clear=True), patch(
                "genie_assistant.llm.codex_provider.project_root", return_value=root,
            ):
                environment = codex_environment()
            profile = root / "data" / "codex-vibi"
            config = (profile / "config.toml").read_text(encoding="utf-8")
            self.assertEqual(environment["CODEX_HOME"], str(profile))
            self.assertIn('base_url = "https://api.vibi.top/v1"', config)
            self.assertIn('wire_api = "responses"', config)
            self.assertIn('env_key = "VNAI_KEY"', config)

    def test_outside_scope_change_is_reported_and_checkpoint_kept(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "genie_assistant").mkdir()
            (root / "genie_assistant" / "sample.py").write_text("original\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "genie_assistant/sample.py"], cwd=root, check=True)

            def fake_codex(*args, **kwargs):
                (root / "unrelated.py").write_text("unexpected\n", encoding="utf-8")
                return "Done"

            with patch("genie_assistant.evolution.engine.run_codex", side_effect=fake_codex):
                result = EvolutionEngine(root=root).run("Improve your memory retrieval")
            self.assertFalse(result.success)
            self.assertIn("outside Genie", result.message)
            self.assertTrue(result.checkpoint.exists())
            self.assertEqual((root / "genie_assistant" / "sample.py").read_text(encoding="utf-8"), "original\n")

    def test_successful_mocked_development_requires_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "genie_assistant").mkdir()
            source = root / "genie_assistant" / "sample.py"
            source.write_text("original\n", encoding="utf-8")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "genie_assistant/sample.py"], cwd=root, check=True)
            real_run = subprocess.run

            def fake_process(command, **kwargs):
                if command[0] == "git":
                    return real_run(command, **kwargs)
                return subprocess.CompletedProcess(command, 0, "", "")

            def fake_codex(*args, **kwargs):
                source.write_text("improved\n", encoding="utf-8")
                return "Improved sample and checked tests."

            with patch("genie_assistant.evolution.engine.run_codex", side_effect=fake_codex), patch(
                "genie_assistant.evolution.engine.subprocess.run", side_effect=fake_process
            ):
                self.assertFalse(is_evolution_request("Align the header"))
                result = EvolutionEngine(root=root).run("Align the header", explicit=True)
            self.assertTrue(result.success, result.message)
            self.assertTrue(result.restart_required)
            self.assertEqual(result.changed_files, ("genie_assistant/sample.py",))
            self.assertTrue(result.checkpoint.exists())


if __name__ == "__main__":
    unittest.main()
