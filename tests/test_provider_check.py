import unittest
from unittest.mock import patch, MagicMock
from minaaihub.provider_check import check

class ProviderCheckTests(unittest.TestCase):
    @patch("minaaihub.provider_check.http.client.HTTPSConnection")
    @patch.dict("os.environ", {"GEMINI_API_KEY":"test-only"})
    def test_gemini_read_only(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"models":[]}'
        self.assertEqual(check("gemini"), "http_200_models_listed")
        args = conn.return_value.request.call_args
        self.assertEqual(args.args[0], "GET")
        self.assertEqual(args.kwargs["headers"]["x-goog-api-key"], "test-only")
        conn.return_value.close.assert_called_once()
    @patch("minaaihub.provider_check.http.client.HTTPSConnection")
    @patch.dict("os.environ", {"MISTRAL_API_KEY":"test-only"})
    def test_mistral_no_redirect(self, conn):
        response = conn.return_value.getresponse.return_value
        response.status = 302
        self.assertEqual(check("mistral"), "http_302")
        conn.return_value.request.assert_called_once()
        response.read.assert_not_called()
    @patch("minaaihub.provider_check.http.client.HTTPSConnection")
    @patch.dict("os.environ", {}, clear=True)
    def test_no_key(self, conn):
        self.assertEqual(check("gemini"), "missing_or_invalid_key")
        conn.assert_not_called()
