import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from genie_assistant.tor_browser.workspace import BrowserWorkspace


class BrowserWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.workspace = BrowserWorkspace()
        self.driver = self.workspace.driver = Mock()
        self.driver.execute_script.return_value = ["Library", "Search the book catalog"]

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
