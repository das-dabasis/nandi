import unittest
from unittest.mock import Mock, patch

from genie_assistant.llm.local_provider import OllamaLocalProvider


class GenieAssistantLocalProviderTests(unittest.TestCase):
    @patch("genie_assistant.llm.local_provider.requests.get")
    def test_check_status_online_when_model_is_installed(self, mock_get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"models": [{"model": "gemma3:1b"}]}
        mock_get.return_value = response
        provider = OllamaLocalProvider(logger=Mock(), model_name="gemma3:1b")

        status = provider.check_status()

        self.assertEqual(status.state, "online")
        self.assertEqual(status.model_name, "gemma3:1b")

    @patch("genie_assistant.llm.local_provider.requests.get")
    def test_check_status_model_missing_when_endpoint_is_online(self, mock_get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"models": [{"model": "phi4"}]}
        mock_get.return_value = response
        provider = OllamaLocalProvider(logger=Mock(), model_name="gemma3:1b")

        status = provider.check_status()

        self.assertEqual(status.state, "model_missing")
        self.assertIn("ollama pull gemma3:1b", status.message)


if __name__ == "__main__":
    unittest.main()
