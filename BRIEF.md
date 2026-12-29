# Insurance Submission Assistant - Brief

## What it is
An email assistant for insurance brokers. A broker forwards a customer's enquiry plus an Excel staff list to the assistant's email address. The assistant opens a numbered case, checks it against the broker's saved checklist (asking once if there is none), and emails back what is found, missing or conflicting, plus a draft follow-up.

## Later steps (not built yet)
- Broker replies "send" to approve the follow-up
- Customer replies join the same case
- Morning summary email
- One public example page

## Step 1 (built now, no AI)
1. One AgentMail inbox.
2. Check the inbox every minute while the app runs on the broker's laptop.
3. A forwarded email and its attachment are saved as a case; the assistant replies only to the broker: "Case N opened", the subject and the file names.
4. Only the broker's address is accepted. Each email is handled once, even after a restart.
5. Every step is logged (OK/failed and why) with no personal details, email text or keys. A failure triggers an email to the broker.

## Step 1 status: DONE and tested (2026-12-27)
Works (tested on the real AgentMail inbox with invented data):
- Forwarded enquiry + Excel from the broker's address opens Case 1, files saved in data/cases/case-0001, reply "Case 1 opened" goes only to the broker.
- Stranger (including the inbox writing to itself): no case, no reply, logged as "sender-not-approved". Our own sent mail is skipped.
- Deliberate failure: exactly one alert email to the broker; retrying after the fix finishes the case once (one case, one reply; no repeats on later runs). A failed email is retried every minute until it works.
- Handled-once survives restarts (SQLite, data/assistant.db). Log has step, OK/FAILED and a short reason only.
- Checks: `.venv/bin/python tests/test_offline.py` (pretend inbox) and `tests/test_live_failure.py` (real inbox, throwaway database, sends the broker one alert and one "Case 1 opened" email).

Known limits / notes:
- Runs only while the laptop is awake and the app is started: `.venv/bin/python -m app.main` (status page http://127.0.0.1:8765).
- Only the 50 newest inbox messages are checked each minute; fine for now.
- Python here needs the Mac certificate file (/etc/ssl/cert.pem); handled in app/agentmail.py.
- Free AgentMail plan adds a "Sent via AgentMail" footer and allows 100 emails a day.
- The test API key can only read and send mail on this one inbox.

## Step 2 DONE (2026-12-27): staff list check (no AI)
Reads every row of the Excel list; finds missing details (with Excel row numbers), duplicates, impossible dates; unsure -> "needs checking". Answer-key test: exactly the 7 expected rows. Rules in checklists/group_medical_uae.json (sample for the broker to edit): salary required only for employees; blank Emirates ID = needs checking.

## Step 3 DONE (2026-12-28): email text check with AI (Groq, openai/gpt-oss-120b)
- AI only quotes exact words per checklist item; code confirms the words are in the email and decides found/missing/conflicting (dates, staff number vs list). Instructions inside emails are ignored and noted.
- Only the email subject/body (email addresses removed) goes to Groq. Never the Excel file.
- Own limits: 40 requests and 100K tokens a day (Groq free: 100 requests, 200K tokens, 10/min, 8K tokens/min for this model); waits and retries when busy, one case and one reply only; alert email if waiting more than 2 hours; gives up after 24 hours (reply says email NOT checked).
- One reply to the broker only, with one draft follow-up (names, no row numbers). Real test (Case 3) matched the answer key (samples/step3_answer_key.md).
- Switch AI with AI_PROVIDER in .env (groq / claude). The claude side is written but NOT tested and costs money: ask first.
- Checks: tests/test_offline.py, tests/test_staff_check.py, tests/test_email_items.py (pretend AI).
- Known: "Sent via AgentMail" footer on the free plan. Staff list names appear in the reply to the broker (not in logs).

### Step 3 fixes (2026-12-28, after Case 3)
- Staff count in the email is compared with EMPLOYEES only (spouses and children not counted). Possible duplicates are shown separately ("18 rows, 17 if the possible duplicate is the same person"). If the email number matches only the lower number, it is "needs checking", not guessed.
- Hospital network, co-pay and annual limit are three separate checklist items. A missing one is listed as missing and asked for in the draft. Code also refuses to count a co-pay phrase as a network, or a limit with no amount.
- `.venv/bin/python -m app.resend_case N` re-runs an existing case with the current rules and emails ONE corrected reply to the broker only (no new case). Used on Case 3.
- AgentMail stays as the email service.

## Step 4 BUILT (2026-12-28): "send" approval (offline-tested; real test pending)
- Every summary/draft shows the customer's address and where it came from. Taken only from the From line of the forwarded email; if there are zero or several senders it says NOT KNOWN and waits for `customer: name@example.com`. Never guessed.
- Broker commands are replies to the assistant's emails (subject "Re: Case N ..."), only from the broker's address: `send`, `name: Your Name`, `customer: address`, or plain-words changes (AI rewrites; staff names and addresses are masked before the AI sees them; code rejects links, leftover placeholders, a missing sign-off).
- `send` emails exactly the draft shown in the latest draft email, once, from the assistant inbox to the customer with the broker in CC. A "send" for an older draft sends nothing and re-shows the newest. After sending, a second "send" does nothing. If the send result is unclear (timeout / restart mid-send) the assistant says so and never resends by itself.
- Sign-off name is asked once (in the first draft); "[Broker name]" / placeholder can never be sent.
- Customer replies (only from that case's customer address, matched by thread, must pass the sender checks) join the same case, are re-read, and the broker gets a new summary ("what changed") and a new draft that needs "send" again. A customer can never approve anything; other addresses cannot add to a case.
- Lock: only OWNER_EMAIL and TEST_CUSTOMER_EMAIL can ever be emailed (checked inside the email client itself). Lift with ALLOW_OTHER_RECIPIENTS=yes in .env, only when the broker says so.
- Logs: steps and reason codes only.
- Checks: tests/test_approval.py (33 checks) plus the earlier three.

### Step 4 real test findings (Case 4, 2026-12-28)
- Real test worked end to end: forward -> address read from the forward -> "name: ..." -> new draft -> "send" -> customer got it once with the broker in CC -> customer reply joined Case 4 (no new case) -> summary sent to the broker.
- Bug found: the summary said "nothing new" because answers written in the reply TEXT (e.g. "Amira Sabri's date of birth is 14 May 1990") were never read; only the Excel file was. Fixed: code now looks for the person's FULL name and a clear date / Emirates ID in the same sentence (no AI, names stay local). First-name-only, unclear dates, different dates in two replies, impossible dates, and one date for two people are NOT used and go to "needs checking". Answers are shown as "answered by the customer's email replies" and the draft stops asking for them. The Excel file itself is not changed: ask the customer for an updated list when convenient.
- `.venv/bin/python -m app.resend_update N K` re-runs update K of case N and emails a corrected summary to the BROKER ONLY.

## Customer changes something already told (2026-12-28, offline-tested, real test pending)
- The AI returns EVERY statement about an item (oldest first). Code works out which message each quote came from (original email, reply 1, reply 2...) and decides the current value.
- CLEAR change = the newest statement gives exactly one value, differs from before, is not hedged ("might", "maybe", "?"), shows no sign of applying to only some employees ("only", "kitchen", "managers", "part-time"... in the same, previous or next sentence), and for text items (hospital network) says it replaces ("change", "instead"). A staff count must say staff/employees. Then the new value is used and the old one is kept in the case history (table case_history).
- UNCLEAR = old value kept, listed under NEEDS CHECKING, and the draft asks the customer (is it a change, and for all employees or only some?). It stays open until clarified.
- Top of the summary: "CHANGES IN THIS REPLY" with "was X (where), now Y" using the customer's exact words, plus the note that quotes based on the old details must be requested again (no quote is ever requested or invented). "CASE HISTORY" section lists all changes.
- Only the NEWEST draft email can be approved. A "send" on an older one sends nothing and names the newest email. A pending change request from the broker is cancelled when a newer draft replaces it. (Fixed: a stale "send" no longer invalidates the real newest draft.)
- Checks: tests/test_changes.py (34), total 143 across 5 test files.

## Next (not started)
1. Morning summary; one public example page (invented data).

## Out of scope for step 1
Reading the staff list, the checklist, AI, drafts, approvals, summaries, public pages.


## Threading and "from X to Y" (added 28 Dec 2026)
- Every email to the broker about a case is a reply inside ONE thread per case (started by "Case N opened"), same subject, first line "WHAT'S NEW: ...". Customer thread holds only approved drafts.
- "send" approves only the exact newest draft (or a note sent about it). Quoted older text under a reply is ignored. Reply to an older draft: nothing sent, broker told.
- Customer draft no longer shows the "(17 if the possible duplicate is the same person)" remark; it stays in the broker summary.
- "increase X from A to B": B is the new value, clear for everyone. If A does not match what is saved, the BROKER decides ("use new: annual limit" / "keep old: annual limit"); the customer is not asked.
- Tests: 14 + 22 + 39 + 41 + 43 = 159 checks.


## 12-case test (28 Dec 2026) - tests/twelve_expected.md (written before running) and tests/test_twelve.py
Pretend inbox, real Groq reading the emails (35 calls this day for the test, own cap 50 per run). Fixes made: "use new" refused when the customer limited a change to some employees; no-Excel / PDF-only / unreadable list now makes the draft ask for an Excel list; "all employees or only some?" only asked when the customer limited it; sign-off name "Ashwin" saved for all cases.
Result: 11 of 12 pass. Case 1 keeps one failing check on purpose: my expectation said the draft "ends Ashwin", but when nothing is missing the app deliberately writes no draft ("Nothing left to ask"). Expected text was not edited.
Offline tests: 14 + 22 + 39 + 41 + 46 = 162 checks.


## One Gmail conversation per case (29 Dec 2026)
- Every email to the broker about a case is a REPLY to the email the broker forwarded (Gmail keeps it in that conversation; subject = "Re: " + the forward's subject). Only the broker gets them.
- First three lines: "CASE n - client name" / "WHAT'S NEW: ..." / "PRIVATE - reply to this email to approve" (or "PRIVATE - for you only, nothing to approve in this email" when no draft is in it).
- The case of a broker reply is found from the email it answers (ids saved in case_msgs / approvable / the forward); older cases fall back to "Case n" in the subject.
- "send" still approves only the newest draft (or a note about it); anything older sends nothing and the broker is told.
- Customers only get approved drafts: no CASE/PRIVATE/WHAT'S NEW/summary text (checked in tests).
- Cases 4 and 5 were opened before this: their earlier emails stay separate threads; new updates join the forward's conversation.
- Tests: 17 + 22 + 39 + 43 + 46 = 167 offline checks; live re-run of cases 1, 4, 7a, 7b, 8, 10 (16 Groq calls).
- Noor's address ((a private test address, set in .env)) is also allowed for sending, via EXTRA_ALLOWED_EMAILS in .env (testing only).


## New email design connected (29 Dec 2026)
- Every email to the broker is HTML + a plain-text twin (app/email_render.py). Sections: WHAT CHANGED (detail, before, now), STILL NEEDED (item, who or what), CONFIRMED DETAILS (detail, value), then case history lines, notes, the customer draft, send approval. Empty tables are left out. At most 3 columns; checked at 320-1280 px.
- The customer draft is plain text with a numbered list (no tables). Customer emails are plain text only.
- Plain text: one line per table row, e.g. 'Annual limit wanted: was "AED 150,000", now "AED 200,000"'.
- Preview pages with invented data: samples/email_preview/preview.html (regenerate: .venv/bin/python samples/make_email_preview.py).
- Tests: 17+22+39+43+46+9 = 176 offline checks; live re-run of cases 1, 5, 9, fix2 (7 Groq calls).
