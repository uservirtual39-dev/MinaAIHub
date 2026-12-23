import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parents[1]
KERNEL = re.compile(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+\Z")

def smoke():
    values = [2, 4, 6, 8, 10]
    return {"task": "python-smoke", "count": len(values), "mean": statistics.mean(values),
            "median": statistics.median(values), "status": "ok"}

def groq(model, prompt):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise ValueError("GROQ_API_KEY is not configured")
    if not model or len(model) > 128 or not prompt or len(prompt) > 8000:
        raise ValueError("Specify a valid model and a prompt of 1–8000 characters")
    data = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                       "max_tokens": 256}).encode()
    req = Request("https://api.groq.com/openai/v1/chat/completions", data=data,
                  headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=45) as response:
            result = json.load(response)
        return {"task": "groq", "model": result["model"], "answer": result["choices"][0]["message"]["content"]}
    except HTTPError as exc:
        raise RuntimeError(f"Groq HTTP {exc.code}") from None
    except (URLError, TimeoutError):
        raise RuntimeError("Groq network error or timeout") from None

def kaggle_args(action, kernel, output=None):
    if not kernel or not KERNEL.fullmatch(kernel):
        raise ValueError("Invalid Kaggle kernel identifier (owner/slug)")
    if action == "status":
        return ["kaggle", "kernels", "status", kernel]
    if action == "output" and output:
        return ["kaggle", "kernels", "output", kernel, "-p", str(output)]
    raise ValueError("Invalid action/output")

def kaggle(action, kernel, output=None):
    args = kaggle_args(action, kernel, output)
    completed = subprocess.run(args, capture_output=True, text=True, timeout=120, check=False)
    if completed.returncode:
        raise RuntimeError(f"Kaggle CLI failed (exit {completed.returncode}); inspect locally")
    return {"task": "kaggle-" + action, "status": "ok", "message": completed.stdout.strip()}

def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("smoke")
    g = sub.add_parser("groq")
    g.add_argument("--model", required=True)
    g.add_argument("--prompt-file", type=Path, required=True)
    for name in ("status", "output"):
        k = sub.add_parser("kaggle-" + name)
        k.add_argument("--kernel", required=True)
        if name == "output":
            k.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "smoke":
            result = smoke()
        elif args.command == "groq":
            result = groq(args.model, args.prompt_file.read_text(encoding="utf-8"))
        else:
            result = kaggle(args.command.removeprefix("kaggle-"), args.kernel, getattr(args, "output", None))
        print(json.dumps(result, ensure_ascii=False))
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired, KeyError) as exc:
        print(f"Task failed: {type(exc).__name__}: {exc if isinstance(exc, (ValueError, RuntimeError)) else 'inspect locally'}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())
