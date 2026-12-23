import io
import json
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
        payload = {"model": "test-model", "choices": [{"message": {"content": "OK"}}]}
        with patch.dict(os.environ, {"GROQ_API_KEY": "test-placeholder"}), patch("minaaihub.__main__.urlopen") as call:
            call.return_value.__enter__.return_value = io.BytesIO(json.dumps(payload).encode())
            self.assertEqual(groq("test-model", "public sample")["answer"], "OK")
            req = call.call_args.args[0]
            self.assertEqual(req.full_url, "https://api.groq.com/openai/v1/chat/completions")
            self.assertEqual(json.loads(req.data)["max_tokens"], 256)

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
