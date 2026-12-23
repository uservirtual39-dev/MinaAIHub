import sys
from types import SimpleNamespace
import os
import unittest
from unittest.mock import patch, MagicMock
from minaaihub.__main__ import smoke, groq, kaggle_args, kaggle

class HubTests(unittest.TestCase):
    def test_smoke(self):
        self.assertEqual(smoke()["mean"], 6)
        self.assertEqual(smoke()["count"], 5)

    def test_groq_missing_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                groq("test-model", "public sample")

    def test_groq_mock(self):
        from minaaihub.groq_sdk import request
        client = MagicMock()
        client.chat.completions.create.return_value = SimpleNamespace(
            model="test-model", choices=[SimpleNamespace(message=SimpleNamespace(content="OK"))])
        class FakeAPIError(Exception):
            pass
        sdk = SimpleNamespace(APIStatusError=FakeAPIError, APIConnectionError=FakeAPIError, APIError=FakeAPIError)
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-placeholder"}), patch.dict(sys.modules, {"groq": sdk}), patch("minaaihub.groq_sdk._client", return_value=client):
            self.assertEqual(request("test-model", "public sample")["answer"], "OK")
            args = client.chat.completions.create.call_args.kwargs
            self.assertEqual(args["max_completion_tokens"], 256)
            self.assertEqual(args["messages"][0]["content"], "public sample")
            client.close.assert_called_once()

    def test_kaggle_status_args(self):
        self.assertEqual(kaggle_args("status", "owner/notebook"), ["kaggle", "kernels", "status", "owner/notebook"])

    def test_kaggle_reject_injection(self):
        for invalid in ("--help", "owner/name; echo x", "../name", "name", "owner/name\n"):
            with self.assertRaises(ValueError):
                kaggle_args("status", invalid)

    def test_kaggle_mock(self):
        with patch("minaaihub.__main__.subprocess.run") as run:
            run.return_value = MagicMock(returncode=0, stdout="complete")
            self.assertEqual(kaggle("status", "owner/notebook")["message"], "complete")
            self.assertEqual(run.call_args.kwargs["timeout"], 120)

    def test_kaggle_output_args(self):
        self.assertEqual(kaggle_args("output", "owner/notebook", "results")[-2:], ["-p", "results"])

if __name__ == "__main__":
    unittest.main()
