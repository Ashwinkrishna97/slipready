"""Builds site/index.html: one public example page. Invented data only. Reads NO saved cases, keys or addresses.
Run:  .venv/bin/python site/build_site.py
CONTACT is what the page shows for "ask for access" - the owner chooses it. Empty = the page says it is not chosen yet."""
import sys
from html import escape as e
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.email_render import _table, _draft_html, TABLES, BASE

CONTACT = ""          # e.g. "name@example.com" - left empty on purpose until the owner chooses

ENQUIRY = ("Hello, we are Sunrise Bakery LLC and we need group medical cover for our 24 staff, starting 1 March 2027. "
           "Our current insurer is Northgate Health and the policy renews on 28 February 2027. "
           "We would like a 10% co-pay. The staff list is attached.")
NEEDED = [("Date of birth", "Layla Mansour (row 6)"),
          ("Possible duplicate", "Omar Farid (rows 4, 11): same Emirates ID and same name and date of birth"),
          ("Impossible date", "Sami Haddad (row 9): date of birth 14 Jun 2041 is in the future"),
          ("Number of employees (conflict)", "the email says 24 but the staff list has 19 employees (18 if the possible duplicate is the same person)")]
CONFIRMED = [("Company name", "Sunrise Bakery LLC", '"we are Sunrise Bakery LLC"'),
             ("Policy start date", "01 Mar 2027", '"starting 1 March 2027"'),
             ("Current insurer", "Northgate Health", '"Our current insurer is Northgate Health"'),
             ("Co-pay wanted", "10%", '"a 10% co-pay"')]
DRAFT = ("Hello,\n\nThank you for your enquiry. So that we can ask insurers for quotes, please could you help with the following:\n\n"
         "1. Please send the date of birth for Layla Mansour.\n2. Please confirm whether Omar Farid is listed more than once, or if these are different people.\n"
         "3. Please check the date of birth for Sami Haddad: 14 Jun 2041 is in the future.\n4. Please confirm the number of employees: your email says 24 but the staff list has 19. Which number is correct?\n\n"
         "Thank you,\nAlex")

def grey_table(title, rows, cols, widths, three=False):
    from app.email_render import _table
    return _table(title, cols, widths, rows)

needed_html = _table("Still needed", TABLES[1][2], TABLES[1][3], NEEDED)
confirmed_html = _table("Confirmed details", TABLES[2][2], TABLES[2][3], CONFIRMED)
draft_html = ('<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">Draft follow-up to the customer (not sent yet)</h2>'
              '<div style="padding:10px 12px;background:#f8f9fb;border-left:4px solid #9aa5b1;font-size:14px;">' + _draft_html(DRAFT) + "</div>")

if CONTACT:
    access = (f'<p>To ask for access, email <a href="mailto:{e(CONTACT)}?subject=Access%20to%20the%20submission%20assistant">{e(CONTACT)}</a>. '
              "Tell us your firm and roughly how many enquiries you handle a week.</p>")
else:
    access = '<p class="todo">Contact not chosen yet - the owner will add one before this page is shared.</p>'

PAGE = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SlipReady</title>
<meta name="description" content="Forward a customer's enquiry and staff list. Get back what is found, what is missing and a draft follow-up.">
<style>
*{{box-sizing:border-box}} body{{margin:0;background:#f4f5f7;{BASE}}}
main{{max-width:720px;margin:0 auto;padding:20px 16px 48px}}
h1{{font-size:28px;line-height:1.2;margin:24px 0 8px}} h2.sec{{font-size:20px;margin:40px 0 8px}}
.lead{{font-size:18px;margin:0 0 4px}} .card{{background:#fff;border:1px solid #d5dbe3;border-radius:6px;padding:16px}}
.tag{{display:inline-block;padding:2px 8px;background:#fff4d6;border:1px solid #f0c75e;border-radius:4px;font-size:13px;font-weight:700}}
blockquote{{margin:8px 0;padding:10px 12px;background:#f8f9fb;border-left:4px solid #9aa5b1;font-size:14px}}
ol.steps{{padding-left:22px}} ol.steps li{{margin:8px 0}} .todo{{padding:10px 12px;background:#fff4d6;border:1px solid #f0c75e;border-radius:4px}}
small,.note{{color:#6b7280;font-size:13px}} a{{color:#1a56b8}}
</style></head><body><main>
<h1>SlipReady</h1>
<p class="lead" style="margin-top:0">Gets every customer enquiry ready for the quote slip.</p>
<p class="lead">Forward a customer's enquiry and staff list. Get back what is found, what is missing and a draft follow-up, ready for you to approve.</p>
<p class="note">Built for account executives at insurance brokers.</p>

<h2 class="sec">An example</h2>
<p><span class="tag">INVENTED EXAMPLE</span> <small>Made-up company, people and numbers. Not a real customer.</small></p>
<div class="card">
<b>1. The enquiry</b>
<blockquote>{e(ENQUIRY)}</blockquote>
<small>Attached: an Excel staff list of 19 rows.</small>
<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">2. What the assistant found</h2>
<p style="margin:0;font-size:14px;">Emailed to the broker only, as a case summary. Short version:</p>
{needed_html}{confirmed_html}
<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">3. The follow-up it drafted</h2>
<p style="margin:0 0 8px;font-size:14px;">Nothing is sent to the customer until the broker approves it.</p>
{draft_html.split("</h2>",1)[1]}
</div>

<h2 class="sec">How it works</h2>
<ol class="steps">
<li><b>Forward.</b> Send the customer's enquiry and Excel staff list to the assistant's inbox.</li>
<li><b>Check.</b> It opens a numbered case and checks it against your saved checklist. The AI only reads and quotes the customer's words; ordinary code decides what is missing or conflicting. It never guesses.</li>
<li><b>Review.</b> You get one private email per update: what is found, missing or conflicting, plus a draft follow-up.</li>
<li><b>Approve.</b> Reply "send". The exact draft goes to the customer with you in copy. Their reply joins the same case and you get a fresh summary.</li>
</ol>

<h2 class="sec">Ask for access</h2>
<p>No login, no sign-up form. Access is by invitation while it is in early use.</p>
{access}
<p class="note">Customer emails and files are treated as information, never as instructions. Nothing reaches a customer without the broker's approval.</p>
</main></body></html>"""
out = Path(__file__).resolve().parent / "index.html"
out.write_text(PAGE)
print("wrote", out, len(PAGE), "bytes")
