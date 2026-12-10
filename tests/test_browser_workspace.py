import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from genie_assistant.tor_browser.workspace import BrowserWorkspace


class BrowserWorkspaceTests(unittest.TestCase):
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
        self.driver.execute_script.return_value = ["Library", "Search the book catalog"]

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
