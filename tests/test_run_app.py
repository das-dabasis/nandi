import os
import runpy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from run_app import load_local_environment


class LauncherStartupTests(unittest.TestCase):
    def test_batch_uses_local_entry_point_and_nandi_error_label(self):
        root = Path(__file__).resolve().parents[1]
        batch = (root / "run_app.bat").read_text(encoding="utf-8")
        self.assertIn('cd /d "%~dp0"', batch)
        self.assertEqual(batch.count('"%~dp0run_app.py"'), 4)
        self.assertNotIn("run_genie_assistant.py", batch)
        self.assertIn("Nandi could not start.", batch)
        self.assertIn('set "APP_EXIT_CODE=%errorlevel%"', batch)
        self.assertIn("exit /b %APP_EXIT_CODE%", batch)

    def test_python_entry_point_calls_local_app_and_preserves_exit_code(self):
        root = Path(__file__).resolve().parents[1]
        import genie_assistant.app as app

        self.assertEqual(Path(app.__file__).resolve(), root / "app.py")
        with patch.object(app, "main", return_value=7) as main:
            with patch.dict(os.environ), self.assertRaises(SystemExit) as result:
                runpy.run_path(str(root / "run_app.py"), run_name="__main__")
        main.assert_called_once_with()
        self.assertEqual(result.exception.code, 7)


class LauncherEnvironmentTests(unittest.TestCase):
    def test_explicit_local_provider_key_overrides_stale_inherited_key(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {
            "VNAI_KEY": "old-key", "PARENT_SETTING": "inherited",
        }, clear=True):
            path = Path(directory) / ".env"
            path.write_text("VNAI_KEY=new-key\nPARENT_SETTING=file\n", encoding="utf-8")
            load_local_environment(path, override_keys=("VNAI_KEY",))
            self.assertEqual(os.environ["VNAI_KEY"], "new-key")
            self.assertEqual(os.environ["PARENT_SETTING"], "inherited")

    def test_loads_dotenv_and_preserves_inherited_values(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"PARENT_SETTING": "inherited"}, clear=True):
            path = Path(directory) / ".env"
            path.write_text("TEST_SETTING=primary\nPARENT_SETTING=file\n", encoding="utf-8")
            load_local_environment(path)
            self.assertEqual(os.environ["TEST_SETTING"], "primary")
            self.assertEqual(os.environ["PARENT_SETTING"], "inherited")

    def test_dotenv_replaces_empty_inherited_value(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"OPENAI_API_KEY": ""}, clear=True):
            path = Path(directory) / ".env"
            path.write_text("OPENAI_API_KEY=file-value\n", encoding="utf-8")
            load_local_environment(path)
            self.assertEqual(os.environ["OPENAI_API_KEY"], "file-value")
