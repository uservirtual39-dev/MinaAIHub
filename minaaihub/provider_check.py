"""Read-only provider authentication check. No generation or raw output."""
import argparse
import http.client
import json
import os

PROVIDERS = {
    "gemini": ("generativelanguage.googleapis.com", "/v1beta/models?pageSize=1", "GEMINI_API_KEY", "x-goog-api-key"),
    "mistral": ("api.mistral.ai", "/v1/models", "MISTRAL_API_KEY", "Authorization"),
}

def check(provider):
    host, path, var, header = PROVIDERS[provider]
    key = os.environ.get(var, "").strip()
    if not key or any(ord(c)<33 or ord(c)>126 for c in key):
        return "missing_or_invalid_key"
    value = "Bearer " + key if header == "Authorization" else key
    conn = http.client.HTTPSConnection(host, timeout=20)
    try:
        conn.request("GET", path, headers={header: value, "Accept":"application/json", "User-Agent":"MinaAIHub-provider-check/1.0"})
        response = conn.getresponse()
        if response.status != 200:
            return f"http_{response.status}"
        payload = response.read(1048577)
        if len(payload) > 1048576:
            return "http_200_unverified_body"
        data = json.loads(payload)
        models = data.get("models" if provider == "gemini" else "data") if isinstance(data, dict) else data
        return "http_200_models_listed" if isinstance(models, list) else "http_200_unverified_body"
    except (OSError, http.client.HTTPException, ValueError):
        return "connection_or_format_error"
    finally:
        conn.close()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=sorted(PROVIDERS))
    args = parser.parse_args()
    status = check(args.provider)
    print(args.provider + ": " + status + "; generation not tested")
    return 0 if status == "http_200_models_listed" else 1

if __name__ == "__main__":
    raise SystemExit(main())
