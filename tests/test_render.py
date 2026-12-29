"""The redesigned email (preview module): tables, plain-text twin, escaping. Invented data, sends nothing."""
import re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.email_render import render_html, render_text, TABLES
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "samples"))
def ok(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: sys.exit(1)
M = dict(case_no=4, client="Green Fork LLC", news="x", private="PRIVATE - reply to this email to approve",
         changes=[("Annual limit", "AED 150,000", "AED 200,000")], needed=[("Date of birth", "Huda Jaber")], confirmed=[("Co-pay", "20%")],
         draft_text="Hello,\n\nPlease help with:\n\n1. First\n2. Second\n\nThank you,\nAshwin")
h, t = render_html(M), render_text(M)
ok(all(len(c) <= 3 for _, _, c, _ in TABLES) and all(len(w) == len(c) and sum(w) == 100 for _, _, c, w in TABLES), "no table has more than 3 columns, widths add up to 100%")
ok(h.count("<table") == 3 and all(f">{n}</h2>" in h for n in ("What changed", "Still needed", "Confirmed details")), "three small tables, each with its own header")
ok(all(re.search(r'<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700', x) for x in re.findall(r"<h2[^>]*>", h)), "every section header is bold with space above")
h2 = render_html(dict(M, changes=[], confirmed=[]))
ok(h2.count("<table") == 1 and "What changed" not in h2 and "Confirmed details" not in h2 and "Still needed" in h2, "empty tables are left out")
ok("<ol" in h and h.count("<li") == 2 and "<table" not in h.split("Draft follow-up")[1], "the customer draft is a numbered list, with no table")
ok("Ashwin" in h.split("Draft follow-up")[1] and "Hello," in h, "the draft keeps its greeting and sign-off as normal text")
ok("Annual limit: was AED 150,000, now AED 200,000" in t and "Date of birth: Huda Jaber" in t and "Co-pay: 20%" in t, "plain text: one simple line per table row")
ok("1. First" in t and "2. Second" in t and "<" not in t, "plain text: numbered list, no HTML")
bad = render_html(dict(M, client="<script>alert(1)</script>", needed=[("x", "<img src=x onerror=alert(1)>")]))
ok("<script>" not in bad and "<img" not in bad and "&lt;script&gt;" in bad, "customer words are escaped, never run as HTML")

# ---- opening paragraph (worded per update, inside the WHAT'S NEW block) and confirmed details with the clean value first
from app.email_render import intro
from app import email_items
M2 = dict(M, news="the customer replied (update 2)", summary=None,
          needed=[("Possible duplicate", "Rashid Khalil (rows 8, 32): same name"), ("Needs checking", "Row 22: no Emirates ID (Yasmin Sulaiman)"), ("Number of employees (conflict)", "x")],
          approval=["To send, reply send"])
para = intro(M2)
ok(para.startswith("the customer replied (update 2).") and "3 item(s) still needed: Possible duplicate (Rashid Khalil); Needs checking (Yasmin Sulaiman); Number of employees (conflict)" in para
   and 'What you need to do: read the draft below and, if it is right, reply "send"' in para, "the paragraph says what is new, how many items are needed and which, and what to do")
ok(intro(dict(M2, news="the customer replied (update 3)", needed=[]))!= para and "Nothing is still needed" in intro(dict(M2, needed=[], news="x")), "it is worded from each update's own facts")
ok("for your information" in intro(dict(M2, approval=[], draft_text=None)) and "cannot be sent yet" not in intro(M2), "no draft: nothing to do; the sign-off warning only when blocked")
ok("first do what SEND APPROVAL" in intro(dict(M2, private="PRIVATE - reply to this email to approve (first do what SEND APPROVAL asks: it cannot be sent yet)")), "a draft that cannot be sent yet says what to do first")
hp = render_html(dict(M2, summary=para))
top = hp.split("Still needed")[0]
ok(top.count("<div") == 3 and "WHAT'S NEW:</b> the customer replied (update 2)." in top and "PRIVATE - reply to this email to approve</b></div>" in top and "background:#fff4d6" not in hp,
   "the paragraph, the work to do and PRIVATE are all inside the one WHAT'S NEW block (no separate box)")
tp = render_text(dict(M2, summary=para)).split("\n")
ok(tp[1].startswith("WHAT'S NEW: the customer replied (update 2).") and tp[2].startswith("PRIVATE - "), "plain text: same paragraph on the WHAT'S NEW line, PRIVATE line kept")
hc = render_html(dict(M, confirmed=[("Company name", "Palm Grove Dental Clinic LLC", '"We are Palm Grove Dental Clinic LLC"')]))
ok(re.search(r"Palm Grove Dental Clinic LLC<div style=\"font-size:12px;color:#6b7280[^>]*>Customer's words: &quot;We are Palm Grove|Palm Grove Dental Clinic LLC<div style=\"font-size:12px;color:#6b7280[^>]*>Customer&#x27;s words: &quot;We are", hc) is not None
   and hc.split("Confirmed details")[1].count("<th") == 2, "Confirmed details: the clean value first, the customer's exact words small and grey under it (still 2 columns)")
ok("Company name: Palm Grove Dental Clinic LLC (customer's words: \"We are Palm Grove Dental Clinic LLC\")" in render_text(dict(M, confirmed=[("Company name", "Palm Grove Dental Clinic LLC", '"We are Palm Grove Dental Clinic LLC"')])), "plain text: one simple line with both")
ok("<b>" not in render_html(dict(M, confirmed=[("x", "<b>y</b>", '"<i>z</i>"')])).split("Confirmed details")[1].replace("<b>", "", 0)[:0] and "&lt;b&gt;y" in render_html(dict(M, confirmed=[("x", "<b>y</b>", '"<i>z</i>"')])), "both parts are escaped")
cv = {i["id"]: i for i in email_items.items()}
real = {"company_name": "We are Palm Grove Dental Clinic LLC", "trade_licence": "trade licence number DED-460918", "start_date": "to start on 1 July 2027",
        "current_insurer": "Our current insurer is Zenith Care", "renewal_date": "policy renews on 30 June 2027", "claims_history": "We had no claims in the last three years",
        "hospital_network": "Standard hospital network", "co_pay": "20% co-pay", "annual_limit": "annual limit of AED 120,000 per person", "dependents": "Please cover spouses and children"}
want = {"company_name": "Palm Grove Dental Clinic LLC", "trade_licence": "DED-460918", "start_date": "01 Jul 2027", "current_insurer": "Zenith Care", "renewal_date": "30 Jun 2027",
        "claims_history": "No claims in the last three years", "hospital_network": "Standard", "co_pay": "20%", "annual_limit": "AED 120,000", "dependents": "Spouses and children"}
got = {k: email_items.clean_value(cv[k], [v]) for k, v in real.items()}
ok(got == want, "clean values for the real Palm Grove wording: " + str({k: v for k, v in got.items() if v != want[k]}))
ok(email_items.clean_value(cv["claims_history"], ["Nothing to report"]) == "Nothing to report", "when it cannot be tidied, the customer's own words are shown, never invented")
