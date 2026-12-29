"""Privacy-safe log: only step name, OK/FAILED, a short reason code, case number.
No addresses, email text, file names, file contents or keys ever go in here."""
import json
import time
from . import config

REASONS_OK = "ok"


def log(step, ok, reason=REASONS_OK, case=None):
    config.LOGS.mkdir(exist_ok=True)
    rec = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "step": step,
           "result": "OK" if ok else "FAILED", "reason": str(reason)[:80]}
    if case is not None:
        rec["case"] = case
    with open(config.LOGS / "app.log", "a") as f:
        f.write(json.dumps(rec) + "\n")
    print(f'{rec["time"]} {step}: {rec["result"]} ({rec["reason"]})', flush=True)


def reason_from(exc):
    """Turn an exception into a safe reason: its type and HTTP code only, never its text."""
    code = getattr(exc, "code", None)
    return f"{type(exc).__name__}" + (f" http {code}" if code else "")
