"""Official Groq SDK integration. No credential or raw error output."""
import os
import json
from pathlib import Path

def error_category(response):
    # Emit only fixed categories, never raw response or headers.
    body = response.text[:8192].lower()
    if "error code: 1010" in body or "browser signature" in body:
        return "edge_client_restriction"
    if "error code: 1020" in body or "access denied" in body and "cloudflare" in body:
        return "edge_access_denied"
    if "cloudflare" in body and "403" in body:
        return "edge_forbidden"
    try:
        error = response.json().get("error", {})
        if isinstance(error, dict):
            if "model" in str(error.get("code", "")).lower():
                return "model_error"
            return "provider_json_error"
    except (ValueError, AttributeError):
        pass
    return "unclassified"

def _client():
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        raise ValueError("Groq secret missing")
    if any(ord(ch) < 33 or ord(ch) > 126 for ch in key):
        raise ValueError("Groq secret has invalid characters")
    try:
        from groq import Groq
    except ImportError:
        raise RuntimeError("Install groq SDK first") from None
    return Groq(api_key=key, base_url="https://api.groq.com", timeout=30.0, max_retries=0)

def request(model, prompt, check_models=False, *, max_tokens=256, low_reasoning=False):
    if not model or len(model) > 128 or not prompt or len(prompt) > 8000:
        raise ValueError("Specify a valid model and prompt")
    if not isinstance(max_tokens, int) or not 1 <= max_tokens <= 1024:
        raise ValueError("Invalid completion budget")
    if low_reasoning and model not in {"openai/gpt-oss-120b", "openai/gpt-oss-20b"}:
        raise ValueError("Unsupported reasoning option")
    client = _client()
    from groq import APIStatusError, APIConnectionError, APIError
    phase = "model list" if check_models else "completion"
    try:
        if check_models:
            models = client.models.list()
            if not any(item.id == model for item in models.data):
                raise RuntimeError("Groq configured model unavailable")
            print("Groq model list HTTP 200; configured model listed: True", flush=True)
            phase = "completion"
        result = client.chat.completions.create(
            model=model, messages=[{"role": "user", "content": prompt}],
            max_completion_tokens=max_tokens,
            **({"reasoning_effort": "low"} if low_reasoning else {}),
        )
        answer = result.choices[0].message.content
        if not answer:
            raise RuntimeError("Groq returned an empty completion")
        return {"task":"groq", "model":result.model, "answer":answer}
    except APIStatusError as exc:
        raise RuntimeError(f"Groq {phase} HTTP {exc.status_code}; category={error_category(exc.response)}") from None
    except APIConnectionError:
        raise RuntimeError(f"Groq {phase} connection error") from None
    except APIError:
        raise RuntimeError(f"Groq {phase} API error") from None
    finally:
        client.close()

def main():
    try:
        result = request(os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile"),
                         "Return the word OK only.", check_models=True)
        print("Groq response received:", bool(result["answer"]))
        # Only a fixed synthetic test is publicly displayed, never arbitrary provider output.
        print("Groq completion matches expected:", result["answer"].strip().upper() == "OK")
    except (RuntimeError, ValueError) as exc:
        print(str(exc))
        return 1
    except Exception:
        print("Groq unexpected SDK error (details withheld)")
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
