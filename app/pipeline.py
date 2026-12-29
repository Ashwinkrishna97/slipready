"""Step 1: turn one forwarded email into a saved case and tell the broker. No AI."""
import hashlib
import json
import os
import re
import time
from email.utils import parseaddr
from . import approval, config, store, case_reply, email_items
from .log import log, reason_from


def clean(s, n=200):
    """Printable, single-line, length-limited text (so odd characters can't mess up our own emails)."""
    return re.sub(r"[^\x20-\x7E\u00A0-\uFFFF]", " ", s or "").strip()[:n]


def safe_filename(name):
    name = os.path.basename((name or "file").replace("\\", "/"))
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name).lstrip(".") or "file"
    return name[:100]


def tag(message_id):  # short hash so logs can't leak the id
    return hashlib.sha256(message_id.encode()).hexdigest()[:8]


def notify_failure(client, db, owner, step, mid):
    """Email the broker that a step failed (once per email and step, so no spam every minute).
    Contains only the step name, never email content."""
    db.execute("CREATE TABLE IF NOT EXISTS alerts (message_id TEXT, step TEXT, PRIMARY KEY(message_id, step))")
    if db.execute("SELECT 1 FROM alerts WHERE message_id=? AND step=?", (mid, step)).fetchone():
        return
    db.execute("INSERT INTO alerts VALUES(?,?)", (mid, step))
    db.commit()
    try:
        client.send(owner, "Assistant problem: a step failed",
                    f"The step '{step}' failed. Nothing was sent to any customer. "
                    "Details (no personal data) are in logs/app.log on your laptop.")
        log("alert-email", True, step)
    except Exception as e:
        log("alert-email", False, reason_from(e))


def handle(client, db, owner, summary, fail_hook=None, ai_call=None):
    """summary = one item from list_messages. Handles it at most once."""
    mid = summary["message_id"]
    if db.execute("SELECT 1 FROM seen WHERE message_id=?", (mid,)).fetchone():
        return
    sender = parseaddr(summary.get("from", ""))[1].lower()
    labels = summary.get("labels") or []
    if "sent" in labels and "received" not in labels:  # our own outgoing mail, not an incoming email
        db.execute("INSERT INTO seen(message_id,outcome) VALUES(?,?)", (mid, "own-message"))
        db.commit()
        return

    # 1. who may write to the assistant: the broker, or the customer of a case that was already emailed. Nobody else.
    is_owner = sender == owner.lower()
    customer_cases = [] if is_owner else approval.find_customer_cases(db, sender)
    if not is_owner and not customer_cases:
        log("check-sender", False, "sender-not-approved")
        db.execute("INSERT INTO seen(message_id,outcome) VALUES(?,?)", (mid, "rejected"))
        db.commit()
        return
    log("check-sender", True, "broker" if is_owner else "customer-of-a-case")

    step = "read-email"
    try:
        msg = client.get_message(mid)
        dmarc = (msg.get("authentication_results") or {}).get("dmarc")
        if dmarc == "fail":
            log("check-sender", False, "dmarc-failed")
            db.execute("INSERT INTO seen(message_id,outcome) VALUES(?,?)", (mid, "rejected"))
            db.commit()
            return
        log(step, True)
        if not is_owner:
            step = "customer-reply"
            return approval.handle_customer_reply(client, db, owner, mid, msg, customer_cases, ai_call)
        if approval.is_command(msg, db):
            step = "broker-command"
            return approval.handle_command(client, db, owner, mid, msg, ai_call)

        step = "save-case"
        row = db.execute("SELECT case_no, subject, files FROM cases WHERE message_id=?", (mid,)).fetchone()
        if row:  # restart after saving but before replying: reuse the case
            case_no, subject, files = row[0], row[1], json.loads(row[2])
        else:
            subject = clean(msg.get("subject")) or "(no subject)"
            cur = db.execute("INSERT INTO cases(message_id,subject,files,folder) VALUES(?,?,?,?)",
                             (mid, subject, "[]", ""))
            case_no = cur.lastrowid
            folder = config.DATA / "cases" / f"case-{case_no:04d}"
            folder.mkdir(parents=True, exist_ok=True)
            body = msg.get("text") or msg.get("extracted_text") or re.sub(r"<[^>]+>", " ", msg.get("html") or "")
            (folder / "email.txt").write_text(body)
            files = []
            step = "download-attachment"
            if fail_hook:
                fail_hook(step)
            for a in msg.get("attachments") or []:
                fn = safe_filename(a.get("filename"))
                data = client.download_attachment(mid, a["attachment_id"], config.MAX_ATTACHMENT_BYTES)
                (folder / fn).write_bytes(data)
                files.append(fn)
            step = "save-case"
            db.execute("UPDATE cases SET files=?, folder=? WHERE case_no=?",
                       (json.dumps(files), str(folder), case_no))
            db.execute("INSERT INTO seen(message_id,outcome,case_no) VALUES(?,?,?)", (mid, "case", case_no))
            db.commit()
        log("save-case", True, case=case_no)
        summary["case_no"] = case_no

        finish_case(client, db, owner, mid, case_no, ai_call)
    except Exception as e:
        db.rollback()
        log(step, False, reason_from(e))
        notify_failure(client, db, owner, step, mid)  # the email is retried on the next check


def finish_case(client, db, owner, mid, case_no, ai_call=None):
    """Sends the ONE reply for a saved case, once. Safe to call again and again: if the AI is busy or its limit is
    reached it waits and tries later; if the reply was already sent it does nothing."""
    r = db.execute("SELECT reply_sent FROM seen WHERE message_id=?", (mid,)).fetchone()
    if not r or r[0]:
        return
    subject, files = db.execute("SELECT subject, files FROM cases WHERE case_no=?", (case_no,)).fetchone()
    folder = config.DATA / "cases" / f"case-{case_no:04d}"
    body_file = folder / "email.txt"
    text = body_file.read_text() if body_file.exists() else ""
    status, data = email_items.analyse(db, case_no, subject, text, call=ai_call)
    if status == "wait":
        first = db.execute("SELECT first_try FROM case_ai2 WHERE case_no=? AND rev=0", (case_no,)).fetchone()
        if first and first[0] and time.time() - first[0] > config.AI_ALERT_AFTER_HOURS * 3600:
            notify_failure(client, db, owner, "ai-extract-waiting", mid)
        return
    if status == "failed":
        notify_failure(client, db, owner, "ai-extract", mid)
    step = "reply-to-broker"
    try:
        failed = []
        info = approval.prepare(db, case_no, text, owner, client.inbox)
        out, _, extra = case_reply.compose(case_no, subject, json.loads(files), folder, status, data, check_failed=failed,
                                           approval=info, signoff=approval.get_setting(db, "signoff"))
        if failed:
            notify_failure(client, db, owner, failed[0], mid)
        res = approval.to_broker(client, db, owner, case_no, f"Case {case_no} opened. Here is the first check of the enquiry and a draft follow-up.", out)
        db.execute("UPDATE seen SET reply_sent=1 WHERE message_id=?", (mid,))
        db.commit()
        approval.after_summary(db, case_no, extra, res, f"Case {case_no} opened")
        log(step, True, case=case_no)
    except Exception as e:
        log(step, False, reason_from(e), case=case_no)
        notify_failure(client, db, owner, step, mid)


def retry_unreplied(client, db, owner, ai_call=None):
    """Cases saved but not yet answered (restart, or the AI was busy): try again."""
    for mid, case_no in db.execute("SELECT message_id, case_no FROM seen WHERE outcome='case' AND reply_sent=0").fetchall():
        finish_case(client, db, owner, mid, case_no, ai_call)


def resend_corrected(client, db, owner, case_no, ai_call=None):
    """Re-runs an EXISTING case with the current rules and sends one corrected reply to the owner.
    Opens no new case. Returns 'sent' or the reason it did not send."""
    row = db.execute("SELECT message_id, subject, files FROM cases WHERE case_no=?", (case_no,)).fetchone()
    if not row:
        return "no-such-case"
    mid, subject, files = row
    folder = config.DATA / "cases" / f"case-{case_no:04d}"
    text = (folder / "email.txt").read_text() if (folder / "email.txt").exists() else ""
    db.execute("DELETE FROM case_ai2 WHERE case_no=? AND rev=0", (case_no,))  # the rules changed, so read the email again
    db.commit()
    status, data = email_items.analyse(db, case_no, subject, text, call=ai_call)
    if status == "wait":
        return f"not-sent: AI busy or limit reached ({data}); try again later"
    out, _, _ = case_reply.compose(case_no, subject, json.loads(files), folder, status, data,
                                heading=f"Case {case_no} - CORRECTED reply (same case, no new case opened)")
    approval.to_broker(client, db, owner, case_no, "corrected summary of the first check.", out)
    log("resend-corrected", True, case=case_no)
    return "sent"
