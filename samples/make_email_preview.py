"""Builds the PREVIEW of the redesigned broker email from INVENTED data. Sends nothing. Run: .venv/bin/python samples/make_email_preview.py"""
import html, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.email_render import render_html, render_text

FULL = dict(case_no=4, client="The Green Fork Bistro LLC", news="the customer replied (update 2). Changed: annual limit, current insurer.",
    private="PRIVATE - reply to this email to approve",
    changes=[("Annual limit", "AED 150,000", "AED 200,000"), ("Current insurer", "not stated", "Acme Health")],
    needed=[("Date of birth", "Huda Jaber, Hamza Hamdan"), ("Possible duplicate", "Rashid Khalil (rows 8 and 32)"), ("Impossible date of birth", "Zayed Zaidi: 09 Mar 2041 is in the future"),
            ("Emirates ID", "Yasmin Sulaiman (may be new, still waiting)"), ("Number of employees", "email says 30, staff list has 18 employees"),
            ("Co-pay", 'customer wrote "10% for the kitchen staff only"; I kept 20% until you decide'),
            ("Policy renewal date", "not stated in the email"), ("Claims history", "not stated in the email"), ("Hospital network", "not stated in the email")],
    confirmed=[("Company name", "The Green Fork Bistro LLC"), ("Trade licence", "DED-884213"), ("Start date", "1 March 2027"), ("Annual limit", "AED 200,000"),
               ("Co-pay", "20%"), ("Current insurer", "Acme Health"), ("Dependents", "spouses and children")],
    notes=["Any quote asked for with the old details must be requested again. I have not asked any insurer for a quote and I never invent a price.",
           "The email contained wording that tries to give instructions to the assistant. It was ignored."],
    draft_text="Hello,\n\nThank you for your enquiry. So that we can ask insurers for quotes, please could you help with the following:\n\n"
               "1. Date of birth for: Huda Jaber, Hamza Hamdan\n2. Please confirm whether Rashid Khalil is listed more than once, or if these are different people.\n"
               "3. Please check the date of birth for Zayed Zaidi: 09 Mar 2041 is in the future.\n4. Emirates ID for Yasmin Sulaiman, if available.\n"
               '5. You wrote "10% co-pay for the kitchen staff only", and earlier we had "20% co-pay". Is this a change, and does it apply to all employees or only some?\n'
               "6. Please confirm the number of employees: your email says 30 but the staff list has 18 employees. Which number is correct?\n"
               "7. When does your current policy renew?\n8. Please share your claims history for the last three years, or confirm there were no claims.\n9. Which hospital network would you like?\n\nThank you,\nAshwin",
    approval=["Customer address: customer@example.com (taken from the From line of the forwarded email)",
              "If approved I will email the draft above to customer@example.com, with you in CC.",
              'Reply "send" to this email to send EXACTLY this draft, once. Nothing is sent until you do.',
              "A customer reply can never approve anything: only you can, from your own address."])
# a second sample: nothing changed and nothing confirmed yet -> those tables are left out completely
SMALL = dict(FULL, case_no=7, client="Palm Grove Dental Clinic LLC", news="Case 7 opened. Here is the first check of the enquiry and a draft follow-up.",
             changes=[], confirmed=[], needed=FULL["needed"][:3], notes=[],
             draft_text="Hello,\n\nThank you for your enquiry. So that we can ask insurers for quotes, please could you help with the following:\n\n1. Date of birth for: Huda Jaber, Hamza Hamdan\n2. Please confirm whether Rashid Khalil is listed more than once, or if these are different people.\n3. Please check the date of birth for Zayed Zaidi: 09 Mar 2041 is in the future.\n\nThank you,\nAshwin")

out = ROOT / "samples/email_preview"
for name, m in (("summary_email", FULL), ("summary_email_short", SMALL)):
    (out / f"{name}.html").write_text(render_html(m)); (out / f"{name}.txt").write_text(render_text(m))

def frame(src, w, h, label):
    return (f'<div class="dev"><div class="lab">{label}</div><iframe style="width:{w}px;height:{h}px" srcdoc="{html.escape(src, quote=True)}"></iframe></div>')
page = ['<!DOCTYPE html><html><head><meta charset="utf-8"><title>Email preview (invented data)</title><style>body{font-family:sans-serif;background:#dfe3e8;margin:0;padding:16px}'
        'h1{font-size:20px}.row{display:flex;gap:24px;align-items:flex-start;flex-wrap:wrap;margin-bottom:32px}.lab{font-weight:700;margin:6px 0}'
        'iframe{border:2px solid #555;background:#fff;border-radius:8px}pre{background:#fff;padding:12px;border:1px solid #bbb;max-width:700px;white-space:pre-wrap}</style></head><body>'
        "<h1>PREVIEW ONLY - invented data, nothing is sent</h1>"]
for name, m, title in (("summary_email", FULL, "Sample 1: full update"), ("summary_email_short", SMALL, "Sample 2: first summary (empty tables left out)")):
    h = render_html(m)
    page.append(f"<h1>{title}</h1><div class='row'>{frame(h, 375, 1500, 'Phone (375 px wide)')}{frame(h, 760, 1500, 'Laptop (760 px wide)')}"
                f"<div><div class='lab'>Plain-text version</div><pre>{html.escape(render_text(m))}</pre></div></div>")
page.append("</body></html>")
(out / "preview.html").write_text("".join(page))
# checker: loads each email at phone and laptop width and reports if anything is wider than the screen
chk = ['<!DOCTYPE html><html><body><pre id="r"></pre><script>var R=[];']
for name, m in (("full", FULL), ("short", SMALL)):
    h = render_html(m)
    for w in (320, 375, 414, 760, 1280):
        chk.append(f'(function(){{var f=document.createElement("iframe");f.style.width="{w}px";f.style.height="900px";f.srcdoc={__import__("json").dumps(h)};'
                   f'f.onload=function(){{var d=f.contentDocument.documentElement;R.push("{name} {w}px: content width "+d.scrollWidth+" -> "+(d.scrollWidth<={w}?"fits":"SCROLLS SIDEWAYS"));document.getElementById("r").textContent=R.join("\\n")}};document.body.appendChild(f)}})();')
chk.append("</script></body></html>")
(out / "check_widths.html").write_text("".join(chk))
print("written:", sorted(p.name for p in out.iterdir()))
