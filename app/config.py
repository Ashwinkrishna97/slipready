"""Loads settings from .env (never printed or logged)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"


def load_env():
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def get(name, required=True):
    load_env()
    v = os.environ.get(name, "").strip()
    if required and not v:
        raise SystemExit(f"Missing {name} in .env (see .env.example)")
    return v


def set_in_env_file(name, value):
    lines = ENV_FILE.read_text().splitlines() if ENV_FILE.exists() else []
    out, done = [], False
    for ln in lines:
        if ln.startswith(name + "="):
            out.append(f"{name}={value}")
            done = True
        else:
            out.append(ln)
    if not done:
        out.append(f"{name}={value}")
    ENV_FILE.write_text("\n".join(out) + "\n")
    os.chmod(ENV_FILE, 0o600)


# Where saved cases and logs live. On the laptop these are the folders next to the code; on Railway the variables point at the permanent volume.
DATA = Path(os.environ.get("DATA_DIR") or ROOT / "data")
LOGS = Path(os.environ.get("LOGS_DIR") or ROOT / "logs")
POLL_SECONDS = 60
STATUS_PORT = 8765
MAX_ATTACHMENT_BYTES = 20 * 1024 * 1024

# AI limits: kept well under Groq's free limits for openai/gpt-oss-120b (100 requests and 200K tokens a day, 10 a minute, 8K tokens a minute)
AI_DAILY_REQUESTS = 40
AI_DAILY_TOKENS = 100_000
AI_MAX_EMAIL_CHARS = 6000
AI_MIN_SECONDS_BETWEEN_CALLS = 8
AI_GIVE_UP_AFTER_HOURS = 24
AI_ALERT_AFTER_HOURS = 2
DEFAULT_MODELS = {"groq": "openai/gpt-oss-120b", "claude": "claude-haiku-5-5"}


def allowed_recipients():
    """Only these addresses may ever receive email from the assistant, until the broker says otherwise
    (ALLOW_OTHER_RECIPIENTS=yes in .env). Returns None when everyone is allowed."""
    if get("ALLOW_OTHER_RECIPIENTS", False).lower() == "yes":
        return None
    extra = [a.strip() for a in get("EXTRA_ALLOWED_EMAILS", False).split(",")]   # addresses the broker has approved for testing, one by one
    return {a.lower() for a in (get("OWNER_EMAIL", False), get("TEST_CUSTOMER_EMAIL", False), *extra) if a}
