import contextlib
import io
import json
import unittest
from unittest.mock import MagicMock, patch

from minaaihub import connection_health as h


class HealthTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual(set(h.PROBES), {"cloudflare", "tavily", "openrouter", "firecrawl",
                                        "huggingface", "groq", "gemini", "mistral", "kaggle"})

    @patch.object(h, "probe_http")
    @patch.object(h, "probe_groq")
    @patch.object(h, "probe_kaggle")
    def test_missing_invalid_and_dry_run_never_call(self, kaggle, groq, http):
        for provider, probe in h.PROBES.items():
            for value, expected in [("", "missing_secret"), ("bad\nkey", "invalid_secret_format"),
                                    ("synthetic-key", "present_not_tested")]:
                self.assertEqual(h.check(provider, environ={probe.secret: value})["status"], expected)
            self.assertEqual(h.check(provider, live=True, environ={})["status"], "missing_secret")
        for fn in (kaggle, groq, http):
            fn.assert_not_called()

    @patch.object(h.http.client, "HTTPSConnection")
    def test_http_fixed_get_and_headers(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"models": []}'
        report = h.check("gemini", live=True, environ={"GEMINI_API_KEY": "synthetic-key"})
        self.assertEqual(report["status"], "authenticated")
        self.assertEqual(report["free_plan"], "not_verified")
        self.assertNotIn("synthetic-key", json.dumps(report))
        connection.assert_called_once_with("generativelanguage.googleapis.com", timeout=h.TIMEOUT)
        connection.return_value.request.assert_called_once()
        args, kwargs = connection.return_value.request.call_args
        self.assertEqual(args, ("GET", "/v1beta/models?pageSize=1"))
        self.assertEqual(kwargs["headers"]["x-goog-api-key"], "synthetic-key")
        self.assertNotIn("Authorization", kwargs["headers"])
        response.read.assert_called_once_with(h.MAX_BODY + 1)
        connection.return_value.close.assert_called_once()

    @patch.object(h.http.client, "HTTPSConnection")
    def test_status_and_redirect_never_followed(self, connection):
        response = connection.return_value.getresponse.return_value
        for code, status in [(302, "redirect_blocked"), (401, "unauthorized"),
                             (403, "forbidden_or_edge_block"), (402, "billing_required"),
                             (429, "rate_limited"), (500, "provider_error"), (404, "unexpected_http")]:
            with self.subTest(code=code):
                connection.reset_mock()
                response.status = code
                report = h.check("tavily", live=True, environ={"TAVILY_API_KEY": "fake"})
                self.assertEqual((report["status"], report["http"]), (status, code))
                connection.return_value.request.assert_called_once()
                response.read.assert_not_called()

    @patch.object(h.http.client, "HTTPSConnection")
    def test_malformed_and_oversize_not_authenticated(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 200
        for body in (b"<!DOCTYPE html>", b"{}", b"x" * (h.MAX_BODY + 1)):
            response.read.return_value = body
            self.assertEqual(h.check("mistral", live=True,
                                     environ={"MISTRAL_API_KEY": "fake"})["status"], "unverified_response")

    def test_shapes(self):
        examples = {"cf_models": {"success": True, "result": []},
                    "cf_verify": {"success": True, "result": {"status": "active"}},
                    "usage": {"key": {}, "account": {}},
                    "key": {"data": {"usage": 0}},
                    "credits": {"success": True, "data": {"remainingCredits": 0}},
                    "identity": {"name": "synthetic-identity"}, "data": {"data": []}}
        for shape, data in examples.items():
            self.assertTrue(h.verified(shape, data))
            self.assertFalse(h.verified(shape, {}))
        self.assertFalse(h.verified("cf_verify", {"success": True, "result": {"status": "disabled"}}))

    @patch.object(h, "probe_http", return_value=("authenticated", 200))
    def test_cloudflare_paths_and_account_privacy(self, probe):
        secret = {"CLOUDFLARE_API_TOKEN": "fake"}
        partial = h.check("cloudflare", live=True, environ=secret)
        self.assertEqual(partial["status"], "token_active_account_id_missing")
        self.assertEqual(probe.call_args.args[2], "/client/v4/user/tokens/verify")
        probe.reset_mock()
        invalid = dict(secret, CLOUDFLARE_ACCOUNT_ID="../invalid")
        self.assertEqual(h.check("cloudflare", live=True, environ=invalid)["status"], "invalid_account_id_format")
        probe.assert_not_called()
        account = "a" * 32
        result = h.check("cloudflare", live=True, environ=dict(secret, CLOUDFLARE_ACCOUNT_ID=account))
        self.assertEqual(result["status"], "authenticated")
        self.assertEqual(probe.call_args.args[2], "/client/v4/accounts/" + account + "/ai/models/search")
        self.assertNotIn(account, json.dumps(result))

    @patch.object(h, "probe_http", side_effect=RuntimeError("private value"))
    def test_exception_is_sanitized(self, probe):
        report = h.check("firecrawl", live=True, environ={"FIRECRAWL_API_KEY": "fake"})
        self.assertEqual(report["status"], "internal_error")
        self.assertNotIn("private value", json.dumps(report))

    @patch.object(h.subprocess, "run")
    def test_kaggle_only_read_only_and_suppressed_output(self, run):
        run.return_value.returncode = 0
        self.assertEqual(h.probe_kaggle("fake"), ("authenticated", None))
        args, kwargs = run.call_args
        self.assertEqual(args[0], ["kaggle", "kernels", "list", "--mine"])
        self.assertEqual(kwargs["stdout"], h.subprocess.DEVNULL)
        self.assertEqual(kwargs["stderr"], h.subprocess.PIPE)
        self.assertEqual(kwargs["timeout"], 45)
        self.assertNotIn("GROQ_API_KEY", kwargs["env"])
        run.return_value.returncode = 1
        run.return_value.stderr = b"private diagnostic text"
        self.assertEqual(h.probe_kaggle("fake"), ("cli_failed", None))
        run.return_value.stderr = b"403 private diagnostic text"
        self.assertEqual(h.probe_kaggle("fake"), ("forbidden_or_edge_block", 403))

    @patch.object(h, "probe_groq", return_value=("authenticated", 200))
    def test_groq_routes_to_sdk_probe(self, probe):
        self.assertEqual(h.check("groq", live=True, environ={"GROQ_API_KEY": "fake"})["status"], "authenticated")
        probe.assert_called_once_with("fake")

    @patch.object(h, "check", return_value={"status": "missing_secret"})
    def test_cli_reports_every_provider_opt_in(self, check):
        output = io.StringIO()
        with patch("sys.argv", ["health", "all", "--live"]), contextlib.redirect_stdout(output):
            self.assertEqual(h.main(), 0)
        self.assertEqual(check.call_count, 9)
        self.assertTrue(all(call.kwargs["live"] for call in check.call_args_list))
        self.assertEqual(len(output.getvalue().splitlines()), 9)


if __name__ == "__main__":
    unittest.main()
