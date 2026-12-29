"""Live check of: failure -> one alert -> undo failure -> retry finishes the case once.
Uses the real inbox and your real earlier email, but a throwaway database/data folder.
It sends real emails TO THE OWNER ONLY (one alert, one 'Case 1 opened')."""
import sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, store, pipeline
from app.agentmail import AgentMail

tmp = Path(tempfile.mkdtemp())
real_logs = config.LOGS
config.DATA, config.LOGS = tmp / "data", tmp / "logs"
owner = config.get("OWNER_EMAIL")

class Client(AgentMail):
    broken = True
    def download_attachment(self, *a):
        if self.broken: raise OSError("deliberate test failure")
        return super().download_attachment(*a)

c = Client(config.get("AGENTMAIL_API_KEY"), config.get("AGENTMAIL_INBOX_ID"))
item = next(m for m in c.list_messages(20) if "received" in m["labels"] and owner.lower() in m["from"].lower() and m.get("attachments"))
db = store.connect()
def sent(): return sorted(m["subject"] for m in c.list_messages(50) if m["labels"] == ["sent"])
before = sent()
def new(): 
    time.sleep(6); a = sent(); r = list(a)
    for s in before: r.remove(s)
    return r

pipeline.handle(c, db, owner, dict(item)); time.sleep(0)
print("1) failure run   -> new emails sent:", new(), "| cases saved:", db.execute("select count(*) from cases").fetchone()[0])
pipeline.handle(c, db, owner, dict(item))
print("2) retry, still broken -> new emails sent:", new(), "(no second alert)")
c.broken = False
pipeline.handle(c, db, owner, dict(item))
print("3) failure undone, retry -> new emails sent:", new(), "| cases saved:", db.execute("select count(*) from cases").fetchone()[0], "| files:", sorted(p.name for p in (config.DATA/'cases/case-0001').iterdir()))
pipeline.handle(c, db, owner, dict(item)); pipeline.retry_unreplied(c, db, owner)
print("4) run again     -> new emails sent:", new(), "(no second reply)")
print("\nLog of this test:"); print((config.LOGS / "app.log").read_text())
