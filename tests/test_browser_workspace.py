import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from genie_assistant.tor_browser.workspace import BrowserWorkspace, research_approved
from genie_assistant.tor_browser.site_login import sign_in_origin, choose_username, fill_login, save_login


class BrowserWorkspaceTests(unittest.TestCase):
    def test_model_can_select_only_an_existing_username_candidate(self):
        driver, provider = Mock(), Mock()
        fields = [Mock(), Mock()]
        driver.execute_script.return_value = [{"index": 0, "label": "Search"}, {"index": 1, "label": "Email"}]
        provider.generate.return_value = SimpleNamespace(text="1")
        self.assertIs(choose_username(driver, fields, provider), fields[1])
        provider.generate.return_value.text = "2"
        self.assertIsNone(choose_username(driver, fields, provider))

    def test_explicit_research_decision_overrides_settings(self):
        with patch.dict("os.environ", {"NANDI_RESEARCH_SITES": "https://example.org"}):
            self.assertTrue(research_approved({"url": "https://example.org/story"}))
            self.assertFalse(research_approved({"url": "https://example.org/story", "research_approved": False}))
            self.assertTrue(research_approved({"url": "https://example.net/story", "research_approved": True}))
            self.assertFalse(research_approved({"url": "https://example.onion/", "research_approved": True}))

    def test_batch_skips_sign_in_and_continues_with_next_public_page(self):
        provider = Mock()
        provider.generate.return_value = SimpleNamespace(text="Public research notes.")
        first = "https://example.org/login"
        second = "https://example.org/research"
        page = {"title": "Research", "text": "Public example"}
        self.driver.window_handles = ["tab"]
        self.driver.get.side_effect = lambda url: setattr(self.driver, "current_url", url)
        self.driver.execute_script.side_effect = [page, True, page, False]
        with patch.dict("os.environ", {"NANDI_RESEARCH_SITES": "https://example.org"}):
            summaries, report = self.workspace.research_saved_pages(
                [{"url": first}, {"url": second, "summary": "Listed on Index."}],
                provider, "en",
            )
        self.assertEqual(summaries, {second: {"summary": "Public research notes.", "title": "Research"}})
        self.assertIn("requires sign-in", report)
        provider.generate.assert_called_once()

    def test_saved_login_is_loaded_and_submitted_on_the_approved_form(self):
        with TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"NANDI_SIGNIN_SITES": "https://mail.example.org"},
        ), patch("genie_assistant.tor_browser.site_login.login_path", return_value=Path(directory) / "login.db"):
            driver = Mock(current_url="https://mail.example.org/login")
            form, username, password = Mock(), Mock(), Mock()
            form.get_attribute.side_effect = {"action": driver.current_url, "method": "post"}.__getitem__
            form.find_elements.return_value = [username]
            driver.find_elements.return_value = [password]
            driver.execute_script.side_effect = [form, True]
            self.assertTrue(save_login(driver.current_url, "test-user", "test-password"))
            self.assertIn("request submitted", fill_login(driver))
            password.send_keys.assert_called_once_with("test-password")
            self.assertIn("requestSubmit", driver.execute_script.call_args.args[0])

    def test_saved_login_requires_https_and_matches_the_exact_origin(self):
        self.assertEqual(sign_in_origin("https://mail.example.org/login"), "https://mail.example.org")
        for url in ("http://mail.example.org", "https://mail.example.org:8443", "https://example.onion"):
            self.assertEqual(sign_in_origin(url), "")
        with TemporaryDirectory() as directory, patch(
            "genie_assistant.tor_browser.site_login.login_path", return_value=Path(directory) / "login.db",
        ):
            save_login("https://mail.example.org", "test-user", "test-password")
            driver = Mock(current_url="https://mail.example.org.evil.test")
            self.assertIn("No saved sign-in", fill_login(driver))
            driver.find_elements.assert_not_called()

    def test_last_page_survives_restart_and_new_capture_replaces_it(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "browser_memory.sqlite3"
            self.workspace.memory_path = path
            self.driver.execute_script.return_value.update({
                "address": "https://example.org/old", "html": "<h1>Old</h1>",
            })
            self.workspace.reply("open example.org/old", None, "en")
            reopened = BrowserWorkspace(path)
            self.assertIn("example.org/old", reopened.reply("last page", None, "en"))
            self.driver.execute_script.return_value["address"] = "https://example.org/new"
            self.workspace.reply("open example.org/new", None, "en")
            self.assertIn("example.org/new", reopened.reply("last page", None, "en"))
            self.assertIsNone(reopened.driver)

    def test_reuses_surviving_tab_when_selected_tab_closes(self):
        from selenium.common.exceptions import NoSuchWindowException

        self.driver.window_handles = ["remaining"]
        self.driver.current_window_handle = "closed"
        self.driver.get.side_effect = [NoSuchWindowException(), None]
        with patch("genie_assistant.tor_browser.workspace.start_browser") as start:
            self.assertEqual(self.workspace.reply("open example.org", None, "en"), "Opened example.org.")
            start.assert_not_called()
        self.driver.switch_to.window.assert_called_once_with("remaining")

    def test_go_reopens_closed_browser_after_validating_address(self):
        self.workspace.driver = None
        with patch("genie_assistant.tor_browser.workspace.start_browser", return_value=self.driver) as start:
            self.workspace.reply("open unknownsite", None, "en")
            start.assert_not_called()
            self.assertEqual(self.workspace.reply("open example.org", None, "en"), "Opened example.org.")
        self.driver.get.assert_called_once_with("https://example.org")

    def setUp(self):
        self.workspace = BrowserWorkspace()
        readiness = patch.object(self.workspace, "_wait_for_connection", return_value=True)
        self.ready = readiness.start()
        self.addCleanup(readiness.stop)
        self.driver = self.workspace.driver = Mock()
        self.driver.execute_script.return_value = {
            "title": "Library", "origin": "https://example.org",
            "text": "Search the book catalog", "headings": ["Catalog"],
            "links": ["Browse books"], "fields": ["Search"],
        }

    def test_navigation_waits_for_tor(self):
        self.ready.return_value = False
        self.assertIn("still connecting", self.workspace.reply("open example.org", None, "en"))
        self.driver.get.assert_not_called()

    def test_summary_uses_visible_text_and_local_provider(self):
        provider = Mock()
        provider.generate.return_value = SimpleNamespace(text="This is a library catalog.")
        result = self.workspace.reply("What kind of website is this?", provider, "en")
        self.assertEqual(result, "This is a library catalog.")
        request = provider.generate.call_args.args[0]
        self.assertIn("Search the book catalog", request.session_context)
        self.assertIn("Browse books", request.session_context)
        self.assertIn("https://example.org", request.session_context)
        self.driver.get.assert_not_called()

    def test_navigation_and_typing_are_browser_actions(self):
        provider = Mock()
        self.workspace.reply("open example.com", provider, "en")
        self.driver.get.assert_called_once_with("https://example.com")
        self.workspace.reply("go back", provider, "en")
        self.driver.back.assert_called_once()
        field = self.driver.switch_to.active_element
        field.tag_name = "input"
        field.get_attribute.return_value = "password"
        self.workspace.reply("type hello", provider, "en")
        field.send_keys.assert_not_called()
        field.get_attribute.return_value = "text"
        self.workspace.reply("type hello", provider, "en")
        field.send_keys.assert_called_once_with("hello")
        provider.generate.assert_not_called()

    def test_spoken_wikipedia_name_resolves_and_unknown_name_does_not_navigate(self):
        for request in ("open Wikipedia", "Could you open the Wikipedia website?", "go to Wikipedia dot org"):
            with self.subTest(request=request):
                self.assertIn("wikipedia.org", self.workspace.reply(request, None, "en"))
        self.assertEqual(self.driver.get.call_args_list[0].args, ("https://www.wikipedia.org/",))
        self.assertEqual(self.driver.get.call_args_list[-1].args, ("https://Wikipedia.org",))
        self.driver.get.reset_mock()
        self.assertIn("full address", self.workspace.reply("open unknownsite", None, "en"))
        self.driver.get.assert_not_called()
