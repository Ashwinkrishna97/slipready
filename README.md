# SlipReady

**Gets every customer enquiry ready for the quote slip.**

SlipReady is an email assistant for account executives at insurance brokers. It stops the back-and-forth of chasing customers for missing details.

## What it does

A broker forwards a customer's enquiry (and the staff list, as an Excel file) to the assistant's inbox. The assistant:

1. Opens a numbered case.
2. Checks the enquiry against the broker's checklist (`checklists/group_medical_uae.json`) and the staff list.
3. Emails the broker a private summary: what is confirmed, what is missing or unclear, plus a draft follow-up to the customer.
4. Sends that exact draft to the customer (broker in CC) **only after the broker replies "send"**.
5. Adds the customer's replies to the same case and updates the summary.

## How it works, and what it will not do

- **AI reads and quotes. Ordinary code decides what is missing.** The AI never guesses a missing detail.
- **Nothing reaches a customer without the broker's approval.**
- Customer emails and files are treated as data, never as instructions.
- Only a short allow-list of addresses can ever be emailed (set in `.env`).
- Logs hold step names and reason codes only: no addresses, email text, file contents or keys.
- The Excel staff list is read by code and is never sent to the AI.

## Run it

Needs Python 3.10+ (standard library only for the app; `openpyxl` for the tests and the sample files).

```bash
python3 -m venv .venv
.venv/bin/pip install openpyxl
cp .env.example .env          # then fill in your own values (names only are listed in the example)
.venv/bin/python -m app.setup_inbox   # one time: creates the AgentMail inbox
.venv/bin/python -m app.main          # checks the inbox every minute, status page on a local port
```

Services used (free plans): [AgentMail](https://agentmail.to) for the inbox, [Groq](https://groq.com) for reading emails.

## Run the checks

All checks run offline with invented data. They never call the AI and never send email.

```bash
for t in tests/test_approval.py tests/test_changes.py tests/test_email_items.py \
         tests/test_offline.py tests/test_render.py tests/test_staff_check.py; do .venv/bin/python "$t"; done
```

Two files are not part of the offline set: `tests/test_twelve.py` calls the AI, and `tests/test_live_failure.py` uses a real inbox and sends real email to the owner. Run those only on purpose.

## The public page

`site/index.html` is a single static page (with `site/img` and `site/fonts`). Open it in a browser, or serve the `site` folder with any static host (`python3 tools/build_site.py` checks the folder first). Every "Request early access" button opens a Google Form in a new tab, so the page has no form code, no keys and nothing to run.

## Privacy

`.env`, `data/` (saved cases) and `logs/` are git-ignored. Every address, name and company in the samples and tests is invented.
