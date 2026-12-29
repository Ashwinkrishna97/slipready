"""The ONE place that talks to an AI service. Switch provider with AI_PROVIDER in .env (groq or claude).
It only ever receives email text (never the Excel file) and returns JSON that matches a schema."""
import json
import time
import urllib.error
import urllib.request
from . import config
from .agentmail import CTX


class AIBusy(Exception):
    """Temporary (busy, rate limit, network). Try again later."""
    def __init__(self, reason, wait_seconds):
        super().__init__(reason)
        self.reason, self.wait = reason, wait_seconds


class AIError(Exception):
    """Permanent (bad key, bad request). Retrying will not help."""


def provider():
    return (config.get("AI_PROVIDER", False) or "groq").lower()


def model():
    return config.get("AI_MODEL", False) or config.DEFAULT_MODELS[provider()]


def _post(url, headers, body):
    headers = {**headers, "Content-Type": "application/json", "User-Agent": "insurance-assistant/1.0"}
    req = urllib.request.Request(url, json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code in (408, 429) or e.code >= 500:
            ra = e.headers.get("retry-after")
            try:
                wait = int(float(ra)) if ra else 60
            except ValueError:
                wait = 60
            raise AIBusy(f"http {e.code}", wait)
        raise AIError(f"http {e.code}")
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise AIBusy(type(e).__name__, 120)


def _groq(system, user, schema):
    key = config.get("GROQ_API_KEY")
    r = _post("https://api.groq.com/openai/v1/chat/completions", {"Authorization": f"Bearer {key}"}, {
        "model": model(), "temperature": 0, "reasoning_effort": "low", "max_completion_tokens": 1500,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "email_items", "strict": True, "schema": schema}}})
    try:
        return json.loads(r["choices"][0]["message"]["content"]), int(r.get("usage", {}).get("total_tokens", 0))
    except (KeyError, IndexError, ValueError, TypeError):
        raise AIError("bad-response")


def _claude(system, user, schema):
    """NOT TESTED YET. Costs money, so ask the broker before switching to it (needs ANTHROPIC_API_KEY)."""
    key = config.get("ANTHROPIC_API_KEY")
    r = _post("https://api.anthropic.com/v1/messages", {"x-api-key": key, "anthropic-version": "2023-06-01"}, {
        "model": model(), "max_tokens": 1500, "system": system,
        "messages": [{"role": "user", "content": user}],
        "tools": [{"name": "report", "description": "Report the items found in the email", "input_schema": schema}],
        "tool_choice": {"type": "tool", "name": "report"}})
    try:
        obj = next(b["input"] for b in r["content"] if b.get("type") == "tool_use")
        u = r.get("usage", {})
        return obj, int(u.get("input_tokens", 0)) + int(u.get("output_tokens", 0))
    except (StopIteration, KeyError, TypeError):
        raise AIError("bad-response")


PROVIDERS = {"groq": _groq, "claude": _claude}


def complete_json(system, user, schema):
    """-> (parsed JSON, tokens used)"""
    name = provider()
    if name not in PROVIDERS:
        raise AIError("unknown-provider")
    return PROVIDERS[name](system, user, schema)
