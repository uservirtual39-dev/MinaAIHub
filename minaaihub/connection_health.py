"""Opt-in, bounded authentication probes. Never performs billable work."""
import argparse
import http.client
import json
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass

MAX_BODY = 1024 * 1024
TIMEOUT = 15

@dataclass(frozen=True)
class Probe:
    secret: str
    host: str
    path: str
    shape: str
    header: str = "Authorization"

# No arbitrary URL, user prompt, model generation, search, scrape or compute.
PROBES = {
    "cloudflare": Probe("CLOUDFLARE_API_TOKEN", "api.cloudflare.com",
                        "/client/v4/accounts/{account}/ai/models/search", "cf_models"),
    "tavily": Probe("TAVILY_API_KEY", "api.tavily.com", "/usage", "usage"),
    "openrouter": Probe("OPENROUTER_API_KEY", "openrouter.ai", "/api/v1/key", "key"),
    "firecrawl": Probe("FIRECRAWL_API_KEY", "api.firecrawl.dev", "/v2/team/credit-usage", "credits"),
    "huggingface": Probe("HF_TOKEN", "huggingface.co", "/api/whoami-v2", "identity"),
    "groq": Probe("GROQ_API_KEY", "api.groq.com", "/openai/v1/models", "data"),
    "gemini": Probe("GEMINI_API_KEY", "generativelanguage.googleapis.com",
                    "/v1beta/models?pageSize=1", "models", "x-goog-api-key"),
    "mistral": Probe("MISTRAL_API_KEY", "api.mistral.ai", "/v1/models", "data"),
    "kaggle": Probe("KAGGLE_API_TOKEN", "", "", "cli"),
}

def valid_key(key):
    return bool(key) and len(key) <= 8192 and all(33 <= ord(c) <= 126 for c in key)

def http_status(code):
    if code == 401:
        return "unauthorized"
    if code == 403:
        return "forbidden_or_edge_block"
    if code == 402:
        return "billing_required"
    if code == 429:
        return "rate_limited"
    if 300 <= code < 400:
        return "redirect_blocked"
    if 500 <= code < 600:
        return "provider_error"
    return "unexpected_http"

def verified(shape, data):
    if not isinstance(data, dict):
        return False
    if shape in ("data", "models"):
        return isinstance(data.get(shape), list)
    if shape == "cf_models":
        return data.get("success") is True and isinstance(data.get("result"), list)
    if shape == "cf_verify":
        result = data.get("result")
        return (data.get("success") is True and isinstance(result, dict)
                and result.get("status") == "active")
    if shape == "usage":
        return isinstance(data.get("key"), dict) and isinstance(data.get("account"), dict)
    if shape == "key":
        return isinstance(data.get("data"), dict) and "usage" in data["data"]
    if shape == "credits":
        return (data.get("success") is True and isinstance(data.get("data"), dict)
                and "remainingCredits" in data["data"])
    if shape == "identity":
        return isinstance(data.get("name"), str) and bool(data["name"])
    return False

def probe_http(probe, key, path, shape):
    # HTTPSConnection uses TLS verification by default and never follows redirects.
    conn = http.client.HTTPSConnection(probe.host, timeout=TIMEOUT)
    try:
        value = "Bearer " + key if probe.header == "Authorization" else key
        conn.request("GET", path, headers={probe.header: value, "Accept": "application/json",
                                         "User-Agent": "MinaAIHub-health-check/1.0"})
        response = conn.getresponse()
        if response.status != 200:
            return http_status(response.status), response.status
        body = response.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            return "unverified_response", 200
        if verified(shape, json.loads(body)):
            return "authenticated", 200
        return "unverified_response", 200
    except (ValueError, UnicodeError):
        return "unverified_response", None
    except (OSError, http.client.HTTPException):
        return "network_error", None
    finally:
        conn.close()

def probe_groq(key):
    # The official SDK was previously validated when a generic client was edge-blocked.
    # Use only its model-list method; no retries, redirects or inherited proxy settings.
    try:
        import httpx
        from groq import Groq, APIStatusError, APIConnectionError
    except ImportError:
        return "dependency_missing", None
    try:
        with Groq(api_key=key, base_url="https://api.groq.com", timeout=TIMEOUT,
                  max_retries=0, http_client=httpx.Client(timeout=TIMEOUT, trust_env=False,
                                                        follow_redirects=False)) as client:
            models = client.models.list()
            return ("authenticated" if isinstance(models.data, list)
                    else "unverified_response"), 200
    except APIStatusError as exc:
        return http_status(exc.status_code), exc.status_code
    except APIConnectionError:
        return "network_error", None
    except Exception:
        return "sdk_error", None

def probe_kaggle(key):
    # Fresh config, token only, fixed one-page read-only command. No output retained.
    try:
        with tempfile.TemporaryDirectory() as home:
            env = {name: os.environ[name] for name in
                   ("PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR",
                    "REQUESTS_CA_BUNDLE", "LD_LIBRARY_PATH", "HOME") if name in os.environ}
            env.setdefault("PATH", os.defpath)
            env.setdefault("HOME", home)
            env.update(KAGGLE_CONFIG_DIR=home, KAGGLE_API_TOKEN=key)
            result = subprocess.run(["kaggle", "kernels", "list", "--mine"],
                                    env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.PIPE, timeout=45, check=False)
        if result.returncode == 0:
            return "authenticated", None
        # Classify only allowlisted markers. Never print or retain the raw stderr.
        err = result.stderr or b""
        match = re.search(rb"\b(401|402|403|404|429|500|503)\b", err)
        if match:
            code = int(match.group(1))
            return http_status(code), code
        if b"unrecognized arguments" in err or b"invalid choice" in err:
            return "cli_argument_error", None
        if b"ModuleNotFoundError" in err or b"ImportError" in err:
            return "dependency_missing", None
        return "cli_failed", None
    except FileNotFoundError:
        return "dependency_missing", None
    except subprocess.TimeoutExpired:
        return "timeout", None
    except OSError:
        return "network_or_cli_error", None

def check(provider, *, live=False, environ=None):
    environ = os.environ if environ is None else environ
    probe = PROBES[provider]
    key = environ.get(probe.secret, "")
    if not key:
        status, code = "missing_secret", None
    elif not valid_key(key):
        status, code = "invalid_secret_format", None
    elif not live:
        status, code = "present_not_tested", None
    else:
        try:
            if provider == "groq":
                status, code = probe_groq(key)
            elif provider == "kaggle":
                status, code = probe_kaggle(key)
            elif provider == "cloudflare":
                account = environ.get("CLOUDFLARE_ACCOUNT_ID", "")
                if not account:
                    # User-owned token verification is useful even before account ID setup.
                    status, code = probe_http(probe, key, "/client/v4/user/tokens/verify", "cf_verify")
                    status = ("token_active_account_id_missing" if status == "authenticated"
                              else "account_id_missing_token_unverified")
                elif not re.fullmatch(r"[0-9a-fA-F]{32}", account):
                    status, code = "invalid_account_id_format", None
                else:
                    status, code = probe_http(probe, key, probe.path.format(account=account), probe.shape)
            else:
                status, code = probe_http(probe, key, probe.path, probe.shape)
        except Exception:
            # Never expose exception text, URLs, payloads, headers or account identifiers.
            status, code = "internal_error", None
    return {"provider": provider, "status": status, "http": code,
            "free_plan": "not_verified", "billable_operation": "not_attempted"}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=tuple(PROBES) + ("all",))
    parser.add_argument("--live", action="store_true", help="Opt in to metadata/auth probes only")
    args = parser.parse_args()
    for provider in PROBES if args.provider == "all" else (args.provider,):
        print("HEALTH " + json.dumps(check(provider, live=args.live), sort_keys=True), flush=True)
    # Diagnostic report, not a pass/fail gate: individual status is authoritative.
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
