import unittest
from unittest.mock import MagicMock
from minaaihub.groq_sdk import error_category

class GroqDiagnosticTests(unittest.TestCase):
    def test_edge_client_restriction(self):
        response = MagicMock(text="error code: 1010")
        self.assertEqual(error_category(response), "edge_client_restriction")

    def test_provider_error(self):
        response = MagicMock(text='{"error":{"code":"model_not_found"}}')
        response.json.return_value = {"error":{"code":"model_not_found"}}
        self.assertEqual(error_category(response), "model_error")

    def test_redacted_unclassified(self):
        response = MagicMock(text="sensitive arbitrary text")
        response.json.side_effect = ValueError("sensitive details")
        self.assertEqual(error_category(response), "unclassified")
