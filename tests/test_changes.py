"""Customer changes something they already told us. PRETEND inbox and AI, invented data."""
import os, re, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.update(OWNER_EMAIL="broker@example.com", TEST_CUSTOMER_EMAIL="customer@example.com", ALLOW_OTHER_RECIPIENTS="no")
from app import config, store, pipeline, ai, email_items, approval
from app.agentmail import BlockedRecipient

def ok(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: sys.exit(1)

its = email_items.items()
R = lambda quotes, *srcs: email_items.resolve_changes(quotes, list(srcs), its)
def one(res, iid): return [c for c in res["changes"] if c["id"] == iid]

# ---- logic only ----
r = R({"annual_limit": ["annual limit of AED 150,000", "annual limit to AED 200,000"]}, "We want an annual limit of AED 150,000.", "Please change the annual limit to AED 200,000.")
c = one(r, "annual_limit")[0]
ok(c["status"] == "clear" and r["effective"]["annual_limit"] == ["annual limit to AED 200,000"] and c["old"] == ["annual limit of AED 150,000"], "clear change: the new value is used and the old one is kept")
r = R({"annual_limit": ["AED 150,000", "AED 150,000"]}, "annual limit AED 150,000.", "Yes, the limit is AED 150,000 as said.")
ok(not r["changes"], "the same value repeated is not a change")
r = R({"annual_limit": ["AED 150,000", "150k"]}, "annual limit AED 150,000.", "annual limit is 150k.")
ok(not r["changes"], "'150k' means the same as 'AED 150,000'")
r = R({"co_pay": ["20% co-pay", "10% co-pay"]}, "We want 20% co-pay.", "We might want a 10% co-pay for the kitchen staff only.")
c = one(r, "co_pay")[0]
ok(c["status"] == "unclear" and r["effective"]["co_pay"] == ["20% co-pay"] and "co_pay" in r["pending"], "hedged AND only some employees: unclear, the old value is kept")
r = R({"co_pay": ["20% co-pay", "co-pay to 10%"]}, "We want 20% co-pay.", "Change the co-pay to 10%. This is for managers only.")
ok(one(r, "co_pay")[0]["status"] == "unclear", "'only for managers' in the next sentence is still caught")
r = R({"co_pay": ["20% co-pay", "co-pay to 10%"]}, "We want 20% co-pay.", "Change the co-pay to 10%.")
ok(one(r, "co_pay")[0]["status"] == "clear", "a plain, definite co-pay change is clear")
r = R({"hospital_network": ["the Standard hospital network", "the Premier hospital network"]}, "We want the Standard hospital network.", "We like the Premier hospital network.")
ok(one(r, "hospital_network")[0]["status"] == "unclear", "a different network with no 'change/instead' wording: unclear (could be an extra, not a replacement)")
r = R({"hospital_network": ["the Standard hospital network", "the Premier hospital network"]}, "We want the Standard hospital network.", "Please change to the Premier hospital network instead.")
ok(one(r, "hospital_network")[0]["status"] == "clear", "'change ... instead' makes a network change clear")
r = R({"employee_count": ["30 staff", "28 staff"]}, "We have 30 staff.", "Correction: we have 28 staff.")
ok(one(r, "employee_count")[0]["status"] == "clear", "staff count change is clear")
r = R({"employee_count": ["30 staff", "5 chefs"]}, "We have 30 staff.", "We have 5 chefs.")
ok(one(r, "employee_count")[0]["status"] == "unclear", "'5 chefs' is not taken as the new staff total")
r = R({"start_date": ["1 March 2027", "1 April 2027"]}, "start on 1 March 2027.", "Actually the cover should start on 1 April 2027.")
ok(one(r, "start_date")[0]["status"] == "clear", "start date change is clear")
r = R({"start_date": ["1 March 2027", "April"]}, "start on 1 March 2027.", "Actually make it April.")
ok(one(r, "start_date")[0]["status"] == "unclear", "'April' alone is not a full date: unclear")
r = R({"start_date": ["1 March 2027", "1 April 2027"], "current_insurer": ["Acme Health"]}, "start on 1 March 2027.", "Actually start on 1 April 2027. Our insurer is Acme Health.")
ok(len(r["changes"]) == 1 and r["effective"]["current_insurer"] == ["Acme Health"], "a change plus a new detail: only the first is a change; the new detail just fills in")
dec = {d["id"]: d for d in email_items.decide(r["effective"], its, {"employees": 18, "employees_unique": 17, "unclear": 0})}
ok(dec["start_date"]["status"] == "found" and "01 Apr 2027" in dec["start_date"]["note"], "the checker uses the NEW start date")

# ---- the whole flow ----
root = Path(__file__).resolve().parent.parent
tmp = Path(tempfile.mkdtemp()); config.DATA, config.LOGS = tmp / "data", tmp / "logs"
config.AI_MIN_SECONDS_BETWEEN_CALLS = 0
ai.PROVIDERS["groq"] = lambda *a: (_ for _ in ()).throw(SystemExit("must not call the real AI"))
OWNER, CUST = "broker@example.com", "customer@example.com"
BODY = (root / "samples/step3_email_body.txt").read_text()
FWD = "---------- Forwarded message ---------\nFrom: Pat <customer@example.com>\nSubject: Group medical enquiry\nTo: Broker <broker@example.com>\n\n" + BODY
PAT = {"annual_limit": r"annual limit (?:of |to |from )?AED [\d,]+(?: to AED [\d,]+)?(?: per employee)?", "co_pay": r"\d+% co-pay", "start_date": r"1 (?:March|April) 2027", "employee_count": r"\d+ staff",
       "current_insurer": r"[Cc]urrent insurer is Acme Health", "company_name": r"The Green Fork Bistro LLC", "trade_licence": r"DED-884213", "dependents": r"spouses and children"}
def ai_fake(system, user, schema):
    if "<draft>" in user: return {"draft": user.split("<draft>\n")[1].split("\n</draft>")[0] + "\n\nThanks."}, 50
    text = user.split("<email>")[1]
    return {"items": [{"id": i["id"], "quotes": list(dict.fromkeys(re.findall(PAT[i["id"]], text))) if i["id"] in PAT else []} for i in its]}, 300

class Fake:
    inbox = "assistant@agentmail.to"
    def __init__(s): s.sent, s.store, s.n = [], {}, 0
    def get_message(s, mid): return s.store[mid]
    def download_attachment(s, *a): return (root / "samples/staff_list_28_check.xlsx").read_bytes()
    def send(s, to, subject, text, cc=None, html=None):
        allowed = config.allowed_recipients()
        if allowed is not None and not {to.lower(), *[x.lower() for x in (cc or [])]} <= allowed: raise BlockedRecipient("x")
        s.n += 1; s.sent.append(dict(to=to, subject=subject, text=text, cc=cc or [], id=f"<s{s.n}@agentmail.to>", thread=f"t{s.n}", root=subject, html=html))
        return {"message_id": f"<s{s.n}@agentmail.to>", "thread_id": f"t{s.n}"}
    def find_sent(s, subject): return None
    def reply(s, message_id, to, text, html=None):
        root = next((x for x in s.sent if x["id"] == message_id), None)
        allowed = config.allowed_recipients()
        if allowed is not None and to.lower() not in allowed: raise BlockedRecipient("x")
        s.n += 1
        if root is None:      # replying to an email that CAME IN (the broker's forward): that email starts the conversation
            inc = s.store[message_id]; root = dict(subject=inc["subject"], thread=inc["thread_id"], root=message_id)
        s.sent.append(dict(to=to, subject="Re: " + root["subject"].removeprefix("Re: "), text=text, cc=[], id=f"<s{s.n}@agentmail.to>", thread=root["thread"], root=root["root"], html=html))
        return {"message_id": f"<s{s.n}@agentmail.to>", "thread_id": root["thread"]}
db, c = store.connect(), Fake(); mc = [0]
def deliver(msg):
    mc[0] += 1; mid = f"<in{mc[0]}@x>"
    m = {"message_id": mid, "labels": ["received"], "authentication_results": {"dmarc": "pass"}, "thread_id": f"in-t{mc[0]}", **msg}
    c.store[mid] = m
    pipeline.handle(c, db, OWNER, {"message_id": mid, "from": m["from"], "labels": ["received"]}, ai_call=ai_fake)
    pipeline.retry_unreplied(c, db, OWNER, ai_fake); approval.process_pending(c, db, OWNER, ai_fake)
ROOT = lambda n: db.execute("SELECT message_id FROM cases WHERE case_no=?", (n,)).fetchone()[0]     # the email the broker forwarded
news_of = lambda x: x["text"].split("\n")[1]
def last(prefix):
    m = re.match(r"Case (\d+) - (customer replied|draft for your approval)", prefix)
    if not m: return [x for x in c.sent if x["root"] == ROOT(1)][0]
    key = "the customer replied" if m.group(2).startswith("customer") else "A new draft is ready"
    return [x for x in c.sent if x["root"] == ROOT(int(m.group(1))) and news_of(x).startswith("WHAT'S NEW: " + key)][-1]
def section(t, name):
    """The lines of one section of the broker email, e.g. section(t, "WHAT CHANGED")."""
    heads = ("WHAT CHANGED", "STILL NEEDED", "CONFIRMED DETAILS", "CASE HISTORY", "NOTES", "DRAFT FOLLOW-UP TO THE CUSTOMER (NOT SENT YET)", "SEND APPROVAL")
    lines, out, on = t.splitlines(), [], False
    for l in lines:
        if l in heads: on = (l == name); continue
        if on: out.append(l)
    return "\n".join(out)
def nth_reply(n): return [x for x in c.sent if x["root"] == ROOT(1) and news_of(x).startswith("WHAT'S NEW: the customer replied")][n - 1]
def broker(text, case, tail, msg):
    deliver({"from": OWNER, "subject": "Re: Fwd: enquiry", "text": text, "in_reply_to": msg["id"], "thread_id": msg["thread"]})
def customer(text):
    st = approval.state_row(db, 1)
    deliver({"from": CUST, "subject": "Re: Group medical enquiry", "text": text, "in_reply_to": st["sent_msg_id"], "thread_id": st["sent_thread_id"]})
to_cust = lambda: [x for x in c.sent if x["to"] == CUST]

deliver({"from": OWNER, "subject": "Fwd: enquiry", "text": FWD, "attachments": [{"attachment_id": "a", "filename": "staff_list_28_check.xlsx"}]})
broker("name: Priya Broker", 1, "Case 1 opened", last("Case 1 opened"))
broker("send", 1, "Case 1 - draft", last("Case 1 - draft for your approval"))
ok(len(to_cust()) == 1, "setup: the first draft was approved and sent once")

# A: a clear change
customer("Please change the annual limit to AED 200,000.")
A = nth_reply(1)
top = A["text"]
ok(top.index("WHAT CHANGED") < top.index("STILL NEEDED") and 'Annual limit wanted: was "annual limit of AED 150,000" (the original email), now "annual limit to AED 200,000"' in section(top, "WHAT CHANGED"), '"was X, now Y" comes FIRST, with the customer\'s exact words')
ok("I have not asked any insurer for a quote and I never invent a price." in section(top, "NOTES") and "must be requested again" in section(top, "NOTES"), "the note about re-requesting quotes is there, with no invented price")
ok(re.search(r"AED\s*\d+(?:,\d{3})*\s*(?:per|a|/)", A["text"].replace("AED 200,000", "").replace("AED 150,000", "")) is None, "no price or premium appears anywhere")
ok('was "annual limit of AED 150,000"' in section(A["text"], "CASE HISTORY"), "the old value is kept in the case history")
ok('Annual limit wanted: AED 200,000 (customer\'s words: "annual limit to AED 200,000")' in section(A["text"], "CONFIRMED DETAILS"), "confirmed details now use the new value")
dA = A["text"].split("(NOT SENT YET)")[1].split("\nSEND APPROVAL")[0]
ok("We have noted these changes" in dA and "annual limit to AED 200,000" in dA, "the draft to the customer notes the change")
n = len(to_cust())
# B: unclear change (hedged and only some employees)
customer("We might want a 10% co-pay for the kitchen staff only.")
B = nth_reply(2)
ok("Co-pay wanted (unclear change)" in section(B["text"], "STILL NEEDED") and 'still using "20% co-pay"' in section(B["text"], "STILL NEEDED") and "Co-pay wanted" not in section(B["text"], "WHAT CHANGED"), "unclear change: not applied, old value kept, listed under STILL NEEDED")
ok('Co-pay wanted: "20% co-pay"' in section(B["text"], "CONFIRMED DETAILS") or "Co-pay wanted" not in section(B["text"], "CONFIRMED DETAILS"), "the unclear co-pay is not shown as confirmed with the new value")
dB = B["text"].split("(NOT SENT YET)")[1].split("\nSEND APPROVAL")[0]
ok("does it apply to all employees or only some" in dB and '"10% co-pay"' in dB, "the draft ASKS the customer instead of guessing (scope question only because the customer limited it)")
ok("annual limit to AED 200,000" in section(B["text"], "CASE HISTORY"), "history keeps the earlier clear change too")
# the broker's "use new" must NOT give everyone a change that was for some employees only
nB, dB_count = len(c.sent), len([x for x in c.sent if "SEND APPROVAL" in x["text"]])
broker("use new: co-pay wanted", 1, "Case 1 opened", B)
ok(len(c.sent) == nB + 1 and "I did NOT apply it" in c.sent[-1]["text"] and '"20% co-pay"' in c.sent[-1]["text"], '"use new: co-pay wanted" on a kitchen-staff-only change is refused and says 20% is kept')
ok(not db.execute("SELECT 1 FROM decisions WHERE case_no=1").fetchall() and len([x for x in c.sent if "SEND APPROVAL" in x["text"]]) == dB_count, "nothing was saved and no new draft appeared")
ok(len(to_cust()) == n, "nothing went to the customer")
# older drafts stop working
broker("send", 1, "Case 1 - customer replied (update 1)", A)
ok(len(to_cust()) == n and "older draft" in c.sent[-1]["text"] and "PRIVATE - reply to this email to approve" in c.sent[-1]["text"], 'a "send" on the OLDER draft sends nothing and names the newest draft email')
# C: a change plus a new detail
customer("Actually the cover should start on 1 April 2027. Our current insurer is Acme Health.")
C = nth_reply(3)
ok('Policy start date: was "1 March 2027" (the original email), now "1 April 2027"' in section(C["text"], "WHAT CHANGED"), "start date change shown in WHAT CHANGED with exact words")
ok("Current insurer" in section(C["text"], "CONFIRMED DETAILS") and "Acme Health" in section(C["text"], "CONFIRMED DETAILS"), "the new detail (insurer) is filled in as confirmed")
ok("Co-pay wanted (unclear change)" in section(C["text"], "STILL NEEDED") and "Co-pay wanted" not in section(C["text"], "WHAT CHANGED"), "the earlier unclear co-pay is still open until confirmed")
dC = C["text"].split("(NOT SENT YET)")[1].split("\nSEND APPROVAL")[0]
ok("Who is your current medical insurer" not in dC and "1 April 2027" in dC, "the draft no longer asks for the insurer, and notes the new start date")
broker("send", 1, "Case 1 - customer replied (update 2)", B)
ok(len(to_cust()) == n and "older draft" in c.sent[-1]["text"], "the update-2 draft no longer works either")
note = c.sent[-1]     # the "I sent NOTHING, older draft" note: it was sent about the newest draft
broker("send", 1, "Case 1 opened", note)
ok(len(to_cust()) == n + 1 and to_cust()[-1]["text"] == dC.strip(), "only the NEWEST draft can be approved, and exactly that text is sent (a reply to the note about it also counts)")
ok(all(x["text"].split("\n")[0].startswith("CASE 1 - ") and x["text"].split("\n")[1].startswith("WHAT'S NEW: ") and x["subject"] == "Re: Fwd: enquiry" for x in c.sent if x["to"] == OWNER and x["root"] == ROOT(1)), "all broker emails are one thread with a what's-new line")

# D: "from X to Y" that matches what we have = clear, for everyone
customer("Please increase the annual limit from AED 200,000 to AED 500,000 per employee.")
D = nth_reply(4)
ok('Annual limit wanted: was "annual limit to AED 200,000" (reply 1), now "annual limit from AED 200,000 to AED 500,000 per employee"' in section(D["text"], "WHAT CHANGED"), "'from AED 200,000 to AED 500,000 per employee' is a CLEAR change for everyone")
ok("Annual limit wanted" not in section(D["text"], "STILL NEEDED") and "YOUR DECISION" not in D["text"], "no question asked about the limit (the earlier co-pay question is a different item)")
# E: the 'from' amount does not match what is saved: ask the BROKER, not the customer
customer("Please increase the annual limit from AED 300,000 to AED 900,000.")
E = nth_reply(5)
top = section(E["text"], "STILL NEEDED")
ok("YOUR DECISION" in top and "says it was 300,000 before, but we have 500,000 saved" in top, "a 'from' amount that does not match what is saved asks the BROKER")
dE = E["text"].split("(NOT SENT YET)")[1].split("\nSEND APPROVAL")[0]
ok("900,000" not in dE and "300,000" not in dE, "the customer is not asked about it in the draft")
ok('still using "annual limit from AED 200,000 to AED 500,000 per employee"' in section(E["text"], "STILL NEEDED") and "Annual limit wanted" not in section(E["text"], "CONFIRMED DETAILS"), "the saved value stays unchanged (and is not shown as confirmed) until the broker decides")
nE = len(c.sent)
broker("use new: annual limit", 1, "Case 1 opened", E)
F = c.sent[-1]
ok(len(c.sent) == nE + 1 and "you decided: use new" in F["text"].split("\n")[1] and "now \"annual limit from AED 300,000 to AED 900,000\"" in section(F["text"], "WHAT CHANGED"), "broker says 'use new: annual limit': the change is applied and a new summary comes")
ok(len(to_cust()) == n + 1, "deciding emails nobody but the broker")
broker("send", 1, "Case 1 opened", E)
ok(len(to_cust()) == n + 1 and "older draft" in c.sent[-1]["text"], "the draft that existed before the decision no longer works")
rows = db.execute("select k,item_id,status from case_history where case_no=1 order by k").fetchall()
ok(rows == [(1, "annual_limit", "clear"), (2, "co_pay", "unclear"), (3, "start_date", "clear"), (4, "annual_limit", "clear"), (5, "annual_limit", "clear")], "the case history is saved in the database (the last one became clear after the broker decided)")
log = (config.LOGS / "app.log").read_text()
ok(not [w for w in ["example.com", "AED", "kitchen", "Acme", "Priya", "10%", "1 April"] if w in log], "logs hold no values, quotes, names or addresses")
shutil.rmtree(tmp); print("all change checks passed")
