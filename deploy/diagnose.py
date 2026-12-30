"""Read-only checks used while moving the assistant to Railway. Prints counts and fingerprints only: never keys, addresses or email text.
  python deploy/diagnose.py reach            can this machine reach the two services the assistant needs? (no key is sent)
  python deploy/diagnose.py data <folder>    row counts per table + a fingerprint of every saved file, to compare two copies"""
import hashlib, sqlite3, sys, urllib.error, urllib.request
from pathlib import Path


def reach():
    for u in ("https://api.agentmail.to/v0/inboxes", "https://api.groq.com/openai/v1/models"):
        host = u.split("/")[2]
        try:
            r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "reach-test"}), timeout=15)
            print(f"reach {host}: reachable (HTTP {r.status})")
        except urllib.error.HTTPError as e:
            print(f"reach {host}: reachable (HTTP {e.code}, expected because no key is sent)")
        except Exception as e:
            print(f"reach {host}: BLOCKED or failed ({type(e).__name__})")


def data(root):
    root = Path(root)
    db = root / "assistant.db"
    if not db.exists():
        print("data: no database here yet")
        return
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    rows = {n: c.execute(f'select count(*) from "{n}"').fetchone()[0]
            for (n,) in c.execute("select name from sqlite_master where type='table' order by 1")}
    files = sorted(p for p in root.rglob("*") if p.is_file() and "logs" not in p.relative_to(root).parts and not p.name.startswith("."))
    h = hashlib.sha256()
    for p in files:
        h.update(str(p.relative_to(root)).encode())
        h.update(hashlib.sha256(p.read_bytes()).digest())
    print("data rows:", rows)
    print(f"data files: {len(files)}  fingerprint: {h.hexdigest()[:16]}")


if __name__ == "__main__":
    reach() if sys.argv[1] == "reach" else data(sys.argv[2])
