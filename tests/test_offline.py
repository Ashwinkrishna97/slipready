"""Offline checks with a pretend inbox (no internet, invented data). Uses a throwaway data folder."""
import shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, store, pipeline, ai
ai.PROVIDERS["groq"] = lambda *a: (_ for _ in ()).throw(SystemExit("offline test must never call the AI"))

tmp = Path(tempfile.mkdtemp())
config.DATA, config.LOGS = tmp / "data", tmp / "logs"
OWNER = "broker@example.com"


class Fake:
    inbox = "assistant@agentmail.to"
    def __init__(s): s.sent, s.fail_download = [], False
    def get_message(s, mid):
        return {"subject": "Insurance enquiry - Green Fork", "text": "hello", "authentication_results": {"dmarc": "pass"},
                "attachments": [{"attachment_id": "a1", "filename": "../../evil/notes.pdf"}]}
    def download_attachment(s, mid, aid, mx):
        if s.fail_download: raise OSError("boom with secret text")
        return b"data"
    def send(s, to, subject, text, cc=None, html=None): s.sent.append((to, subject, text)); return {'message_id': f'<m{len(s.sent)}@x>', 'thread_id': 't1'}
    def find_sent(s, subject): return None
    def reply(s, message_id, to, text, html=None):
        import re as _re
        n = _re.match(r"CASE (\d+) - ", text).group(1); news = text.split("\n")[1]
        s.sent.append((to, f"Case {n} - corrected reply" if "corrected" in news else f"Case {n} opened", text))   # (the real subject is "Re: <forward's subject>")
        return {'message_id': f'<m{len(s.sent)}@x>', 'thread_id': 't1'}

def ok(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond: sys.exit(1)

c, db = Fake(), store.connect()
m = lambda i, frm: {"message_id": f"<{i}@x>", "from": frm, "labels": ["received"]}
pipeline.handle(c, db, OWNER, m(1, "Pat <broker@example.com>"))
ok(len(c.sent) == 1 and c.sent[0][1] == "Case 1 opened" and c.sent[0][0] == OWNER, "owner email opens Case 1, reply goes only to owner")
hd = c.sent[0][2].split("\n")
ok(hd[0].startswith("CASE 1 - ") and hd[1].startswith("WHAT'S NEW: ") and hd[2].startswith("PRIVATE - "), "the email starts with case number + client, what is new, then PRIVATE")
ok("notes.pdf" in c.sent[0][2] and "evil" not in c.sent[0][2], "file name cleaned (no folder tricks)")
ok((config.DATA / "cases/case-0001/notes.pdf").exists(), "attachment saved inside the case folder")
pipeline.handle(c, db, OWNER, m(1, "broker@example.com"))
ok(len(c.sent) == 1, "same email again is ignored (handled once)")
db2 = store.connect(); pipeline.handle(c, db2, OWNER, m(1, "broker@example.com"))
ok(len(c.sent) == 1, "still ignored after a restart (new database connection)")
pipeline.handle(c, db, OWNER, m(2, "stranger@evil.test"))
pipeline.handle(c, db, OWNER, m(9, "assistant@agentmail.to"))  # inbox writing to itself counts as a stranger
pipeline.handle(c, db, OWNER, {"message_id": "<10@x>", "from": "assistant@agentmail.to", "labels": ["sent"]})  # our own reply: skipped
ok(len(c.sent) == 1, "unapproved sender: no reply, no case")
ok(db.execute("select count(*) from cases").fetchone()[0] == 1, "unapproved sender: nothing saved")
c.fail_download = True
pipeline.handle(c, db, OWNER, m(3, "broker@example.com"))
ok(c.sent[-1][1].startswith("Assistant problem"), "failure: broker gets an alert email")
n = len(c.sent); pipeline.handle(c, db, OWNER, m(3, "broker@example.com"))
ok(len(c.sent) == n, "same failure is not re-alerted every minute")
c.fail_download = False
pipeline.handle(c, db, OWNER, m(3, "broker@example.com"))
ok(c.sent[-1][1] == "Case 2 opened", "after the problem clears, the email is retried and becomes Case 2")
c.sent.clear()
c.get_message = lambda mid: {"subject": "Broken file", "text": "x", "authentication_results": {}, "attachments": [{"attachment_id": "a1", "filename": "list.xlsx"}]}
pipeline.handle(c, db, OWNER, m(4, "broker@example.com"))
subjects = [x[1] for x in c.sent]
ok(subjects.count("Case 3 opened") == 1 and sum(x.startswith("Assistant problem") for x in subjects) == 1, "unreadable Excel file: case still opens, broker told it was NOT checked, one alert")
ok("NOT checked" in [x for x in c.sent if x[1] == "Case 3 opened"][0][2], "reply says the staff list was not checked")
ok(all(x[0] == OWNER for x in c.sent), "every email in the whole test went only to the owner")
log = (config.LOGS / "app.log").read_text()
ok("broker@example.com" not in log and "stranger" not in log and "secret" not in log and "Green Fork" not in log, "log has no addresses, subjects or error text")
print(log)
shutil.rmtree(tmp)

# the sending lock: owner + test customer + the extra address the broker approved, nobody else
import os
os.environ.update(OWNER_EMAIL="broker@example.com", TEST_CUSTOMER_EMAIL="customer@example.com", ALLOW_OTHER_RECIPIENTS="no")
os.environ["EXTRA_ALLOWED_EMAILS"] = "noor@example.com"
ok(config.allowed_recipients() == {"broker@example.com", "customer@example.com", "noor@example.com"}, "lock allows exactly the three approved addresses")
ok("other@example.com" not in config.allowed_recipients(), "any other address is still blocked")
os.environ["EXTRA_ALLOWED_EMAILS"] = ""
