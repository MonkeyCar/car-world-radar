"""Optional LLM fallback for date phrases the rule-based parser cannot resolve.

OFF by default. The deterministic parser in date_normalizer.py handles the
vast majority of announcements at zero token cost; this module is only ever
called for snippets it returns None for, and every result is cached on disk
so the same snippet is never sent twice.

Configuration (environment variables):
  CWR_LLM_ENABLED=1                  enable the fallback
  CWR_LLM_PROVIDER=ollama|openai-compatible   (default: ollama = free & local)
  CWR_LLM_MODEL=llama3.1             model name
  CWR_LLM_BASE_URL=http://localhost:11434     (Ollama) or https://api.…/v1
  CWR_LLM_API_KEY=…                  only for hosted free-tier APIs; never commit it

Free options: a local Ollama model (fully free, no key), or a free-tier
hosted API (e.g. Google Gemini / Groq free tiers) via the OpenAI-compatible
endpoint. Keep request volume tiny: the crawler runs once a day and only
unresolvable, keyword-matching snippets reach this code.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.request
from pathlib import Path

CACHE_PATH = Path(__file__).parent / ".cache" / "llm_date_cache.json"
PROMPT = (
    "Extract the car release date from this snippet. Reply with ONLY a JSON object "
    '{"start":"YYYY-MM-DD","end":"YYYY-MM-DD","precision":"day|month|season|quarter|half|part_of_year|year",'
    '"label":"human readable, English"} or null if no release date is stated. Snippet: '
)


def enabled() -> bool:
    return os.environ.get("CWR_LLM_ENABLED", "").lower() in ("1", "true", "yes")


def _load_cache() -> dict:
    try:
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, indent=2), encoding="utf-8")


def normalize_with_llm(snippet: str) -> dict | None:
    """Return a normalized date dict, or None (disabled / failure / no date)."""
    if not enabled() or not snippet.strip():
        return None
    key = hashlib.sha256(snippet.strip().lower().encode()).hexdigest()
    cache = _load_cache()
    if key in cache:
        return cache[key]
    provider = os.environ.get("CWR_LLM_PROVIDER", "ollama")
    model = os.environ.get("CWR_LLM_MODEL", "llama3.1")
    base = os.environ.get("CWR_LLM_BASE_URL", "http://localhost:11434").rstrip("/")
    try:
        if provider == "ollama":
            req = urllib.request.Request(
                f"{base}/api/generate",
                data=json.dumps({"model": model, "prompt": PROMPT + snippet,
                                 "stream": False, "format": "json"}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=60) as resp:
                text = json.loads(resp.read())["response"]
        else:  # OpenAI-compatible chat completions (free-tier hosted APIs)
            headers = {"Content-Type": "application/json"}
            if os.environ.get("CWR_LLM_API_KEY"):
                headers["Authorization"] = f"Bearer {os.environ['CWR_LLM_API_KEY']}"
            req = urllib.request.Request(
                f"{base}/chat/completions",
                data=json.dumps({"model": model, "temperature": 0, "messages": [
                    {"role": "user", "content": PROMPT + snippet}]}).encode(),
                headers=headers)
            with urllib.request.urlopen(req, timeout=60) as resp:
                text = json.loads(resp.read())["choices"][0]["message"]["content"]
        result = json.loads(text)
        if not isinstance(result, dict) or not result.get("start") or not result.get("end"):
            result = None
        else:
            result = {"start": result["start"], "end": result["end"],
                      "precision": result.get("precision", "month"),
                      "label": result.get("label", result["start"]),
                      "originalText": snippet.strip()}
    except Exception:  # network/parse failure must never break the crawl
        return None
    cache[key] = result
    _save_cache(cache)
    return result
