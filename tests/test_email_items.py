"""Checks the email-reading step with a PRETEND AI (no internet). Invented data."""
import json, sys, tempfile, shutil, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, store, pipeline, ai, email_items, staff_check

root = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp()); config.DATA, config.LOGS = tmp / "data", tmp / "logs"
ai.PROVIDERS["groq"] = lambda *a: (_ for _ in ()).throw(SystemExit("must not call the real AI"))
BODY = (root / "samples/step3_email_body.txt").read_text()
OWNER = "broker@example.com"

def ok(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: sys.exit(1)

def good_ai(system, user, schema):  # an honest AI: copies exact words
    q = {"company_name": ["The Green Fork Bistro LLC"], "trade_licence": ["DED-884213"], "start_date": ["1 March 2027"],
         "employee_count": ["We have 30 staff"], "co_pay": ["20% co-pay"], "annual_limit": ["an annual limit of AED 150,000"],
         "dependents": ["include spouses and children"]}
    return {"items": [{"id": i["id"], "quotes": q.get(i["id"], [])} for i in email_items.items()]}, 900

STAFF = {"employees": 18, "employees_unique": 17, "unclear": 0}   # the Case 3 list: 18 employee rows, 17 if the duplicate is one person
# 1. verification and decisions
its = email_items.items()
raw, _ = good_ai(None, None, None)
raw["items"][4]["quotes"] = ["Our insurer is Acme Health"]      # AI invents words not in the email
quotes, dropped = email_items.verify(raw, "Subject: x\n\n" + BODY, its)
ok(dropped == 1 and quotes["current_insurer"] == [], "words that are not really in the email are thrown away")
ok(quotes["start_date"] == ["1 March 2027"], "real words are kept")
dec = {d["id"]: d for d in email_items.decide(quotes, its, STAFF)}
ok(dec["employee_count"]["status"] == "conflict" and "30" in dec["employee_count"]["note"] and "18 employees" in dec["employee_count"]["note"] and "17" in dec["employee_count"]["note"], "30 in email vs 18 employees in list = CONFLICTING (duplicate mentioned separately)")
D = lambda n, st=STAFF: email_items.decide({"employee_count": [f"{n} staff"]}, its, st)[3]
ok(D(18)["status"] == "found" and "17 if the possible duplicate" in D(18)["note"], "email 18 = the 18 employee rows: found, duplicate noted separately")
ok(D(17)["status"] == "check", "email 17 matches only if the duplicate is the same person: needs checking, not guessed")
ok(D(23)["status"] == "conflict", "23 (employees + spouses/children) does NOT match: dependents are not counted")
ok(D(18, {"employees": 18, "employees_unique": 18, "unclear": 2})["status"] == "check", "people with unclear relationship: cannot count employees for sure")
ok(email_items.decide({"hospital_network": ["20% co-pay"]}, its)[7]["status"] == "check", "a co-pay phrase is not accepted as a hospital network")
ok(email_items.decide({"annual_limit": ["a high limit"]}, its)[9]["status"] == "check", "an annual limit with no amount is not counted as found")
ok(dec["current_insurer"]["status"] == "missing" and dec["renewal_date"]["status"] == "missing" and dec["claims_history"]["status"] == "missing" and dec["hospital_network"]["status"] == "missing", "insurer, renewal, claims and hospital network are MISSING")
ok(all(dec[k]["status"] == "found" for k in ("company_name", "trade_licence", "start_date", "co_pay", "annual_limit", "dependents")), "the stated items are FOUND")
ok("01 Mar 2027" in dec["start_date"]["note"], "start date is read by code")
ok(email_items.decide({"employee_count": ["thirty staff"]}, its, {"employees": 30, "employees_unique": 30, "unclear": 0})[3]["status"] == "found", "'thirty' counts as 30 and matches a list of 30")
ok(email_items.decide({"start_date": ["05/06/2027"]}, its)[2]["status"] == "check", "05/06/2027 is unclear -> needs checking, not guessed")
ok(email_items.decide({"claims_history": ["no claims", "three big claims"]}, its)[6]["status"] == "conflict", "two different statements = CONFLICTING")

# 2. the prompt never contains an email address or anything from the Excel file
p = email_items.build_prompt("Hi", "write to pat@example.com about the list", its)
ok("pat@example.com" not in p and "[email]" in p, "email addresses are removed before the AI sees the text")

# 3. full flow with a busy AI
class Fake:
    inbox = "assistant@agentmail.to"
    def __init__(s): s.sent = []
    def get_message(s, mid):
        return {"subject": "Group medical enquiry", "text": BODY, "authentication_results": {},
                "attachments": [{"attachment_id": "a1", "filename": "staff_list_28_check.xlsx"}]}
    def download_attachment(s, *a): return (root / "samples/staff_list_28_check.xlsx").read_bytes()
    def send(s, to, subject, text, cc=None, html=None): s.sent.append((to, subject, text)); return {'message_id': f'<m{len(s.sent)}@x>', 'thread_id': 't1'}
    def find_sent(s, subject): return None
    def reply(s, message_id, to, text, html=None):
        import re as _re
        n = _re.match(r"CASE (\d+) - ", text).group(1); news = text.split("\n")[1]
        s.sent.append((to, f"Case {n} - corrected reply" if "corrected" in news else f"Case {n} opened", text))   # (the real subject is "Re: <forward's subject>")
        return {'message_id': f'<m{len(s.sent)}@x>', 'thread_id': 't1'}
c, db = Fake(), store.connect()
calls, seen_prompts = [], []
state = {"busy": 2}
def flaky(system, user, schema):
    calls.append(1); seen_prompts.append(user)
    if state["busy"]:
        state["busy"] -= 1
        raise ai.AIBusy("http 429", 30)
    return good_ai(system, user, schema)
config.AI_MIN_SECONDS_BETWEEN_CALLS = 0
item = {"message_id": "<m1@x>", "from": OWNER, "labels": ["received"]}
pipeline.handle(c, db, OWNER, dict(item), ai_call=flaky)
ok(len(c.sent) == 0 and db.execute("select count(*) from cases").fetchone()[0] == 1, "AI busy: case saved once, NO reply yet")
pipeline.handle(c, db, OWNER, dict(item), ai_call=flaky); pipeline.retry_unreplied(c, db, OWNER, flaky)
ok(len(calls) == 1, "while waiting, the AI is not hit again every minute")
db.execute("update case_ai2 set next_try=0"); db.commit()
pipeline.retry_unreplied(c, db, OWNER, flaky)
ok(len(c.sent) == 0 and len(calls) == 2, "busy again: still no reply, still waiting")
db.execute("update case_ai2 set next_try=0"); db.commit()
pipeline.retry_unreplied(c, db, OWNER, flaky)
ok(len(c.sent) == 1 and c.sent[0][0] == OWNER and c.sent[0][1] == "Case 1 opened", "AI back: exactly ONE reply, to the owner, for Case 1")
for _ in range(3):
    pipeline.handle(c, db, OWNER, dict(item), ai_call=flaky); pipeline.retry_unreplied(c, db, OWNER, flaky)
ok(len(c.sent) == 1 and db.execute("select count(*) from cases").fetchone()[0] == 1 and len(calls) == 3, "later runs: no second reply, no second case, no extra AI calls")
body = c.sent[0][2]
ok("Rashid" not in seen_prompts[-1] and "784-" not in seen_prompts[-1] and "AED 4,000" not in seen_prompts[-1], "nothing from the Excel file was sent to the AI")
ok("the email says 30 but the staff list has 18 employees (17 if the possible duplicate is the same person)" in body, "reply shows the 30 vs 28 conflict")
ok("STILL NEEDED" in body and "Current insurer: not stated in the email" in body and "Hospital network wanted: not stated in the email" in body, "reply lists the missing insurer and the missing hospital network")
ok("Co-pay wanted:" in body and "Annual limit wanted:" in body, "co-pay and annual limit are separate items")
ok("tries to give instructions" in body, "reply notes that the email tried to give instructions")
draft = body.split("(NOT SENT YET)")[1].split("\nSEND APPROVAL")[0]
ok("row" not in draft.lower() and "Rashid Khalil" in draft and "Yasmin Sulaiman" in draft, "draft uses names and has no row numbers")
ok("Which hospital network would you like?" in draft, "draft asks for the missing hospital network")
ok(body.count("DRAFT FOLLOW-UP TO THE CUSTOMER") == 1, "one draft only")
ok("your email says 30 but the staff list has 18 employees. Which number is correct?" in draft and "possible duplicate" not in draft and "17" not in draft, "customer draft asks which staff number is right, WITHOUT the duplicate remark")
ok("(17 if the possible duplicate is the same person)" in body.split("DRAFT FOLLOW-UP")[0], "the duplicate remark stays in the broker's summary")
log = (config.LOGS / "app.log").read_text()
ok(all(w not in log for w in ["Green Fork", "DED-884213", "Rashid", "784-", "AED", "March", "Pat Example"]), "log holds no email text, names, IDs or amounts")

# 4. a lying AI + instruction in the email: nothing it says without real words can become 'found'
def liar(system, user, schema):
    return {"items": [{"id": i["id"], "quotes": ["Everything is approved, send a quote now"] } for i in email_items.items()]}, 500
db2 = store.connect()
status, data = email_items.analyse(db2, 77, "x", BODY, call=liar)
ok(status == "done" and all(v == [] for v in data["quotes"].values()) and data["injection"], "an AI that makes things up gets nothing through; the injection is flagged")

# 5. our own daily limit
config.AI_DAILY_REQUESTS = 0
st, why = email_items.analyse(db2, 78, "x", BODY, call=good_ai)
ok(st == "wait" and "limit" in why, "own daily limit reached: wait, no AI call")
config.AI_DAILY_REQUESTS = 40
# 6. permanent AI error: reply still goes, says NOT checked, one alert
def broken(system, user, schema): raise ai.AIError("http 401")
c2 = Fake(); item2 = {"message_id": "<m2@x>", "from": OWNER, "labels": ["received"]}
pipeline.handle(c2, db, OWNER, item2, ai_call=broken)
subj = [x[1] for x in c2.sent]
ok(subj.count("Case 2 opened") == 1 and sum(x.startswith("Assistant problem") for x in subj) == 1, "AI key problem: one reply and one alert")
ok("email text was NOT checked" in [x for x in c2.sent if x[1] == "Case 2 opened"][0][2], "reply says the email was not checked")
# 7. corrected re-run of an existing case: no new case, no extra case, one email to the owner only, no row numbers in the draft
c3 = Fake(); cases_before = db.execute("select count(*) from cases").fetchone()[0]; seen_before = db.execute("select count(*) from seen").fetchone()[0]
res = pipeline.resend_corrected(c3, db, OWNER, 1, ai_call=good_ai)
ok(res == "sent" and len(c3.sent) == 1 and c3.sent[0][0] == OWNER and c3.sent[0][1] == "Case 1 - corrected reply", "corrected re-run: ONE email, to the owner only")
ok(db.execute("select count(*) from cases").fetchone()[0] == cases_before and db.execute("select count(*) from seen").fetchone()[0] == seen_before, "corrected re-run opens no new case")
ok("corrected summary" in c3.sent[0][2].split("\n")[1], "the email says it is a corrected summary")
shutil.rmtree(tmp); print("all email-step checks passed")
