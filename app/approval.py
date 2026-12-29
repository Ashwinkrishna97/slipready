"""Step 4: the broker approves, the assistant sends, the customer's reply joins the same case.
Rules: only the broker's address can give commands. A customer can never approve anything.
Nothing goes to a customer until the broker replies "send" to the latest draft. Only allowed addresses can ever be emailed."""
import json
import re
import time
import urllib.error
from pathlib import Path
from . import ai, case_reply, config, email_items, email_render, staff_check
from .agentmail import BlockedRecipient
from .log import log, reason_from

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MARKER = re.compile(r"^[ >]*(-{3,}\s*Forwarded message\s*-{3,}|Begin forwarded message:|-{3,}\s*Original Message\s*-{3,})\s*$", re.I | re.M)
SEND = re.compile(r"(please )?send( it| this| now)?( please)?[.! ]*", re.I)
QUOTE_START = re.compile(r"^(>|On .{5,300}wrote:\s*$|-{2,}\s*(Forwarded|Original Message)|_{5,}|From:\s.+@|Sent from my )", re.I)


# ---------- small helpers ----------
def get_setting(db, key):
    r = db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r[0] if r else None


def set_setting(db, key, value):
    db.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    db.commit()


def valid_name(n):
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z .'\-]{1,58}", n.strip()))


def is_allowed(addr):
    a = config.allowed_recipients()
    return a is None or addr.lower() in a


def state_row(db, case_no):
    cur = db.execute("SELECT * FROM case_state WHERE case_no=?", (case_no,))
    r = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], r)) if r else None


def reply_text(msg):
    """What the person newly wrote, without the quoted older emails."""
    t = msg.get("extracted_text") or msg.get("text") or re.sub(r"<[^>]+>", " ", msg.get("html") or "")
    out, lines = [], t.splitlines()
    for i, line in enumerate(lines):
        wrapped = line.strip().startswith("On ") and (re.search(r"wrote:\s*$", line.strip()) or
                                                      (i + 1 < len(lines) and re.search(r"^wrote:\s*$", lines[i + 1].strip())))  # Gmail often wraps it over two lines
        if QUOTE_START.match(line.strip()) or wrapped:
            break
        out.append(line)
    return "\n".join(out).strip()


# ---------- the customer's address: found in the forwarded email, or asked for. Never guessed. ----------
def parse_forwarded(text, exclude):
    froms, subject = [], None
    for m in MARKER.finditer(text):
        block = re.sub(r"(?m)^[ >]+", "", text[m.end():].lstrip("\r\n")).split("\n\n", 1)[0]
        for line in block.splitlines():
            k, _, v = line.partition(":")
            k = k.strip().lower()
            if k == "from":
                froms += [a.lower() for a in EMAIL_RE.findall(v)]
            elif k == "subject" and subject is None:
                subject = re.sub(r"^(\s*(re|fwd?)\s*:\s*)+", "", v.strip(), flags=re.I)
    cands = []
    for a in froms:
        if a not in exclude and a not in cands:
            cands.append(a)
    if len(cands) == 1:
        return cands[0], "taken from the From line of the forwarded email", None, subject
    if not cands:
        return None, None, "I could not find a sender in the forwarded email.", subject
    return None, None, f"The forwarded email shows {len(cands)} different senders, so I cannot tell which is the customer.", subject


def prepare(db, case_no, text, owner, inbox):
    """Creates the case's approval state the first time; returns what the approval block needs."""
    st = state_row(db, case_no)
    if not st:
        addr, source, note, subj = parse_forwarded(text, {owner.lower(), inbox.lower()})
        db.execute("INSERT INTO case_state(case_no,customer_email,customer_source,address_note,orig_subject) VALUES(?,?,?,?,?)",
                   (case_no, addr, source, note, subj))
        db.commit()
        st = state_row(db, case_no)
    return approval_info(db, st, owner)


def approval_info(db, st, owner):
    asked = get_setting(db, "signoff_asked")
    return {"customer": st["customer_email"], "source": st["customer_source"] or "", "note": st["address_note"] or "Please tell me the address.",
            "blocked": bool(st["customer_email"]) and not is_allowed(st["customer_email"]), "owner": owner,
            "subject": "Re: " + (st["orig_subject"] or "your enquiry"), "ask_signoff": not asked}


def after_summary(db, case_no, extra, res, subject=None):
    """Called after a summary/draft email reached the broker: store the draft it showed, so 'send' means exactly that."""
    res = res or {}
    db.execute("UPDATE case_state SET draft_text=?, draft_version=draft_version+1, draft_msg_id=?, draft_thread_id=?, state=?, last_status=? WHERE case_no=?",
               (extra["draft"], res.get("message_id"), res.get("thread_id"), "draft_ready" if extra["draft"] else "complete",
                json.dumps(extra["status"]), case_no))
    if subject:
        set_setting(db, f"draft_subject_{case_no}", subject)
    if extra["draft"] and res.get("message_id"):
        v = db.execute("SELECT draft_version FROM case_state WHERE case_no=?", (case_no,)).fetchone()[0]
        db.execute("INSERT OR REPLACE INTO approvable(case_no,msg_id,version) VALUES(?,?,?)", (case_no, res["message_id"].strip("<> "), v))
    if not get_setting(db, "signoff") and get_setting(db, "signoff_asked") is None:
        set_setting(db, "signoff_asked", "yes")  # asked once; later drafts only carry a short reminder
    db.commit()


# ---------- the broker's replies ----------
def case_for_command(db, msg):
    """Which case a broker reply belongs to: the email it answers (anything we sent about a case, or the forward that opened it);
    older cases: the 'Case N' in the subject. None when unclear."""
    r = refs(msg)
    found = set()
    for mid in r:
        found |= {x[0] for x in db.execute("SELECT case_no FROM case_msgs WHERE msg_id=?", (mid,))}
        found |= {x[0] for x in db.execute("SELECT case_no FROM approvable WHERE msg_id=?", (mid,))}
        found |= {x[0] for x in db.execute("SELECT case_no FROM case_state WHERE draft_msg_id IN (?,?) ", (mid, "<" + mid + ">"))}
        found |= {x[0] for x in db.execute("SELECT case_no FROM cases WHERE message_id IN (?,?)", (mid, "<" + mid + ">"))}
    if len(found) == 1:
        return found.pop()
    if len(found) > 1:  # a reply that points at two cases: use the newest one it answers directly
        direct = str(msg.get("in_reply_to") or "").strip("<> ")
        for n in sorted(found, reverse=True):
            if db.execute("SELECT 1 FROM case_msgs WHERE case_no=? AND msg_id=?", (n, direct)).fetchone():
                return n
        return None
    m = re.search(r"\bCase\s+(\d+)\b", msg.get("subject") or "", re.I)
    return int(m.group(1)) if m else None


def is_command(msg, db=None):
    s = msg.get("subject") or ""
    if not (re.match(r"\s*re\s*:", s, re.I) and (msg.get("in_reply_to") or msg.get("references"))):
        return False
    return case_for_command(db, msg) is not None if db is not None else bool(re.search(r"\bCase\s+\d+\b", s, re.I))


def refs(msg):
    out = {str(msg.get("in_reply_to") or "").strip("<> ")}
    out |= {str(r).strip("<> ") for r in (msg.get("references") or [])}
    return {x for x in out if x}


NEWS = {"not sent": "I did NOT send anything to the customer.", "already sent": "I did not send it again: it was already sent.",
        "send uncertain": "I could not confirm whether the earlier send went out.", "name not saved": "I could not save that name.",
        "address not saved": "I could not save that address.", "name saved": "Your sign-off name is saved.", "address saved": "The customer address is saved.",
        "no draft to change": "There is no draft to change.", "change not applied": "I could not apply your change; the draft is unchanged.",
        "not found": "I have no draft for that case.", "draft for your approval": "A new draft is ready for your approval. Earlier drafts no longer work.",
        "sent to the customer": "The draft was SENT to the customer (you are in CC).", "send failed": "The send failed; nothing went out.",
        "blocked": "Sending was blocked; nothing went out.", "older draft": "I did NOT send: that was an older draft."}


def client_name(db, case_no):
    """The customer company as the email states it (words the code verified), else the forwarded subject. For the broker's header only."""
    name = None
    row = db.execute("SELECT result FROM case_ai2 WHERE case_no=? AND status='done' ORDER BY rev DESC LIMIT 1", (case_no,)).fetchone()
    if row:
        try:
            qs = (json.loads(row[0]).get("quotes") or {}).get("company_name") or []
        except ValueError:
            qs = []
        if qs:
            name = re.sub(r"^(?:we are|we're|this is|our company is|company name is|company name:|company:)\s+", "", re.sub(r"\s+", " ", qs[0]).strip(), flags=re.I).strip(" .,;:")
    if not name or len(name) > 60:
        subj = db.execute("SELECT subject FROM cases WHERE case_no=?", (case_no,)).fetchone()
        name = re.sub(r"^(?:\s*(?:re|fwd?)\s*:\s*)+", "", (subj[0] if subj else "") or "", flags=re.I).strip()[:60] or "unknown client"
    return name


def to_broker(client, db, owner, case_no, news, body):
    """EVERY email to the broker about a case goes through here: a reply to the email the broker FORWARDED (so Gmail keeps one
    conversation per case), only to the broker. First lines: case number + client, what is new, PRIVATE note. Never copied to the customer."""
    st = state_row(db, case_no)
    if isinstance(body, str):   # a short note: shown as the "Notes" section
        body = {"notes": [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]}
    has_draft = bool(body.get("draft_text")) and bool(body.get("approval")) and not any("There is no draft to send" in a for a in body["approval"])
    blocked = has_draft and any(w in a for a in body["approval"] for w in ("NOT KNOWN", "NOT on the allowed list", "SIGN-OFF NAME NEEDED", "Sign-off name still not set"))
    private = ("PRIVATE - reply to this email to approve" + (" (first do what SEND APPROVAL asks: it cannot be sent yet)" if blocked else "")) if has_draft \
        else "PRIVATE - for you only, nothing to approve in this email"
    model = dict(body, case_no=case_no, client=client_name(db, case_no), news=news, private=private)
    model["summary"] = email_render.intro(model)
    text, html = email_render.render_text(model), email_render.render_html(model)
    root = db.execute("SELECT message_id FROM cases WHERE case_no=?", (case_no,)).fetchone()
    if not root:
        return client.send(owner, f"Case {case_no} opened", text, html=html) or {}
    res = client.reply(root[0], owner, text, html=html) or {}
    mid = (res.get("message_id") or "").strip("<> ")
    if mid:
        db.execute("INSERT OR IGNORE INTO case_msgs(case_no,msg_id) VALUES(?,?)", (case_no, mid))
        if st and st["state"] == "draft_ready":  # a note about the current draft: replying to it still approves THAT draft
            db.execute("INSERT OR IGNORE INTO approvable(case_no,msg_id,version) VALUES(?,?,?)", (case_no, mid, st["draft_version"]))
        db.commit()
    return res


def tell(client, db, owner, case_no, subject_tail, text):
    return to_broker(client, db, owner, case_no, NEWS.get(subject_tail, subject_tail), text)


def reshow(client, db, owner, case_no, intro):
    """Sends the CURRENT draft to the broker again (with the address) so there is one clear draft to approve."""
    st = state_row(db, case_no)
    info = approval_info(db, st, owner)
    signoff = get_setting(db, "signoff")
    model = {"notes": [intro], "draft_text": st["draft_text"], "approval": case_reply.approval_block({**info, "ask_signoff": False}, st["draft_text"], signoff)}
    res = to_broker(client, db, owner, case_no, NEWS["draft for your approval"], model) or {}
    db.execute("UPDATE case_state SET draft_msg_id=?, draft_thread_id=?, draft_version=draft_version+1 WHERE case_no=?",
               (res.get("message_id"), res.get("thread_id"), case_no))
    v = db.execute("SELECT draft_version FROM case_state WHERE case_no=?", (case_no,)).fetchone()[0]
    if res.get("message_id"):
        db.execute("INSERT OR REPLACE INTO approvable(case_no,msg_id,version) VALUES(?,?,?)", (case_no, res["message_id"].strip("<> "), v))
    db.commit()
    set_setting(db, f"draft_subject_{case_no}", NEWS["draft for your approval"])


def handle_command(client, db, owner, mid, msg, ai_call=None):  # noqa
    db.execute("INSERT INTO seen(message_id,outcome) VALUES(?,?)", (mid, "command"))  # each command is acted on once
    db.commit()
    case_no = case_for_command(db, msg)
    st = state_row(db, case_no)
    if not st:
        client.send(owner, f"Case {case_no} - not found", f"WHAT'S NEW: {NEWS['not found']}\n\nI have no draft waiting for Case {case_no}, so I did nothing.")
        log("command", False, "unknown-case", case=case_no)
        return
    lines = [l.strip() for l in reply_text(msg).splitlines() if l.strip()]
    first = lines[0] if lines else ""
    m_name = re.fullmatch(r"name\s*[:=]\s*(.+)", first, re.I)
    m_cust = re.fullmatch(r"customer\s*[:=]\s*<?([^\s<>]+@[^\s<>]+)>?", first, re.I)
    m_dec = re.fullmatch(r"(use new|keep old)\s*[:\-]?\s*(.+)", first, re.I)
    if m_dec:
        return decide_change(client, db, owner, case_no, m_dec.group(1).lower(), m_dec.group(2), ai_call)
    if SEND.fullmatch(first):
        return approve(client, db, owner, case_no, msg, st)
    if m_name:
        name = m_name.group(1).strip()
        if not valid_name(name):
            tell(client, db, owner, case_no, "name not saved", 'That does not look like a name (letters, spaces, . - \' only). Reply again with "name: Your Name".')
            return log("command-name", False, "invalid-name", case=case_no)
        old = get_setting(db, "signoff")
        set_setting(db, "signoff", name)
        log("command-name", True, case=case_no)
        if st["draft_text"] and case_reply.SIGNOFF_MISSING in st["draft_text"]:
            db.execute("UPDATE case_state SET draft_text=? WHERE case_no=?", (st["draft_text"].replace(case_reply.SIGNOFF_MISSING, name), case_no))
            db.commit()
            reshow(client, db, owner, case_no, f"Saved. I will sign off as: {name}. Here is the updated draft.")
        else:
            tell(client, db, owner, case_no, "name saved", f"Saved. I will sign off as: {name}.")
        return
    if m_cust:
        addr = m_cust.group(1).lower()
        if not EMAIL_RE.fullmatch(addr):
            tell(client, db, owner, case_no, "address not saved", "That does not look like an email address, so I did not save it.")
            return log("command-customer", False, "invalid-address", case=case_no)
        db.execute("UPDATE case_state SET customer_email=?, customer_source=? WHERE case_no=?", (addr, "set by you in a reply", case_no))
        db.commit()
        log("command-customer", True, case=case_no)
        if st["draft_text"]:
            reshow(client, db, owner, case_no, "Saved the customer address. Here is the draft with the new address.")
        else:
            tell(client, db, owner, case_no, "address saved", f"Saved the customer address: {addr}. There is no draft to send yet.")
        return
    # anything else = a change request: new draft, then wait for "send" again
    instruction = "\n".join(lines)[:1500]
    if not instruction:
        return
    db.execute("INSERT OR IGNORE INTO revisions(message_id,case_no,instruction) VALUES(?,?,?)", (mid, case_no, instruction))
    db.commit()
    process_revision(client, db, owner, mid, ai_call)


def load_decisions(db, case_no):
    return {(r[0], r[1]): r[2] for r in db.execute("SELECT item_id,k,choice FROM decisions WHERE case_no=?", (case_no,))}


def decide_change(client, db, owner, case_no, choice, name, ai_call=None):
    """The broker settles an unclear change: "use new: annual limit" or "keep old: annual limit"."""
    st = state_row(db, case_no)
    its = email_items.items()
    n = email_items.norm(name)
    hit = [i for i in its if n and (n in email_items.norm(i["label"]) or email_items.norm(i["label"]) in n or n == i["id"].replace("_", " "))]
    row = db.execute("SELECT status, result FROM case_ai2 WHERE case_no=? AND rev=?", (case_no, st["updates"] or 0)).fetchone()
    if len(hit) != 1 or not row or row[0] != "done":
        tell(client, db, owner, case_no, "not sent", f'I could not tell which detail "{name}" means, or there is nothing to decide yet. Nothing was changed.')
        return log("command-decide", False, "no-match", case=case_no)
    subject = db.execute("SELECT subject FROM cases WHERE case_no=?", (case_no,)).fetchone()[0]
    resolved = email_items.resolve_changes(json.loads(row[1])["quotes"], sources_for(case_no, subject), its, load_decisions(db, case_no))
    pend = resolved["pending"].get(hit[0]["id"])
    if not pend:
        tell(client, db, owner, case_no, "not sent", f"There is no unclear change waiting for {hit[0]['label'].lower()}. Nothing was changed.")
        return log("command-decide", False, "nothing-pending", case=case_no)
    if choice == "use new" and any("only some employees" in r for r in pend["reasons"]):
        # the customer's words limit it to some people: applying it to everyone would be a guess
        tell(client, db, owner, case_no, "not sent",
             f'I did NOT apply it. The customer wrote {" / ".join(chr(34) + x + chr(34) for x in pend["new"])}, which may apply to only some employees, and I cannot give it to everyone. '
             f'I am still using {" / ".join(chr(34) + x + chr(34) for x in pend["old"])}. The draft asks the customer whether it applies to all employees or only some. '
             f'When they answer clearly, it will be applied, or you can reply "keep old: {hit[0]["label"].lower()}".')
        return log("command-decide", False, "partial-change-refused", case=case_no)
    db.execute("INSERT OR REPLACE INTO decisions(case_no,item_id,k,choice) VALUES(?,?,?,?)", (case_no, hit[0]["id"], pend["k"], "new" if choice == "use new" else "old"))
    db.commit()
    log("command-decide", True, choice.replace(" ", "-"), case=case_no)
    resend_update(client, db, owner, case_no, st["updates"], ai_call,
                  news=f"you decided: {choice} for {hit[0]['label'].lower()}. Here is the updated summary and a new draft. Earlier drafts no longer work.")


def approve(client, db, owner, case_no, msg, st):
    def stop(why, tail="not sent"):
        tell(client, db, owner, case_no, tail, why)
        log("command-send", False, tail.replace(" ", "-"), case=case_no)

    if st["state"] == "sent":
        return stop("This draft was already sent. I did not send it again.", "already sent")
    if st["state"] == "send-uncertain":
        return stop("I could not confirm the earlier send. Please check your CC copy. I will not send again by myself.", "send uncertain")
    if st["state"] != "draft_ready" or not st["draft_text"]:
        return stop("There is no draft waiting for approval on this case, so I sent nothing.")
    ok_ids = {r[0] for r in db.execute("SELECT msg_id FROM approvable WHERE case_no=? AND version=?", (case_no, st["draft_version"]))}
    ok_ids |= {str(st["draft_msg_id"] or "").strip("<> ")}
    if not (ok_ids & refs(msg)):  # only the NEWEST draft (or a note sent about it) can be approved; the shared thread proves nothing
        newest = get_setting(db, f"draft_subject_{case_no}") or f"Case {case_no} opened"
        stop('Your "send" was a reply to an OLDER draft, so I sent NOTHING. Older drafts no longer work. The newest draft is the LAST email in this conversation that says "PRIVATE - reply to this email to approve" (it contains SEND APPROVAL). Reply "send" to that one.', "older draft")
        return log("command-send", False, "out-of-date-draft", case=case_no)
    if not st["customer_email"]:
        return stop('I do not know the customer\'s address yet, so I sent nothing. Reply "customer: name@example.com" with it.')
    if not is_allowed(st["customer_email"]):
        return stop(f"I am not allowed to email that address yet (only your two test addresses are allowed for now), so I sent nothing.", "blocked")
    if case_reply.SIGNOFF_MISSING in st["draft_text"] or not get_setting(db, "signoff"):
        return stop('I still need the name to sign off with, so I sent nothing. Reply "name: Your Name".')
    cur = db.execute("UPDATE case_state SET state='sending' WHERE case_no=? AND state='draft_ready'", (case_no,))
    db.commit()
    if cur.rowcount == 0:
        return
    owner_cc = [owner]
    try:
        res = client.send(st["customer_email"], "Re: " + (st["orig_subject"] or "your enquiry"), st["draft_text"], cc=owner_cc) or {}
    except BlockedRecipient:
        db.execute("UPDATE case_state SET state='draft_ready' WHERE case_no=?", (case_no,))
        db.commit()
        return stop("That address is blocked by the allowed list, so I sent nothing.", "blocked")
    except urllib.error.HTTPError as e:
        db.execute("UPDATE case_state SET state='draft_ready' WHERE case_no=?", (case_no,))
        db.commit()
        log("command-send", False, reason_from(e), case=case_no)
        return stop("The email service refused it, so nothing was sent. Reply \"send\" again to retry.", "send failed")
    except Exception as e:
        db.execute("UPDATE case_state SET state='send-uncertain' WHERE case_no=?", (case_no,))
        db.commit()
        log("command-send", False, "uncertain " + type(e).__name__, case=case_no)
        return stop("I could not confirm whether it went out. Please check your CC copy. I will NOT send again by myself.", "send uncertain")
    db.execute("UPDATE case_state SET state='sent', sent_version=draft_version, sent_msg_id=?, sent_thread_id=? WHERE case_no=?",
               (res.get("message_id"), res.get("thread_id"), case_no))
    db.commit()
    log("command-send", True, "sent", case=case_no)
    tell(client, db, owner, case_no, "sent to the customer",
         f"Sent to {st['customer_email']}, with you in CC. This is exactly what went out:\n\n{st['draft_text']}\n\n"
         "If the customer replies, the reply joins this case and I will send you a new summary and draft.\n")


# ---------- changing the draft (AI rewrites; names are masked; code checks the result) ----------
def names_for_case(db, case_no):
    try:
        files = json.loads(db.execute("SELECT files FROM cases WHERE case_no=?", (case_no,)).fetchone()[0])
        xl = [f for f in files if f.lower().endswith(".xlsx")]
        if not xl:
            return []
        rep = staff_check.check_workbook(config.DATA / "cases" / f"case-{case_no:04d}" / xl[-1])
        return sorted({n for n in rep.get("labels", {}).values() if n != "(no name)"}, key=len, reverse=True)
    except Exception:
        return []


def revise(db, case_no, draft, instruction, signoff, call=None):
    names = names_for_case(db, case_no)
    mapping = {}

    def mask(t):
        for i, n in enumerate(names, 1):
            t = re.sub(re.escape(n), f"[PERSON_{i}]", t, flags=re.I)
            mapping[f"[PERSON_{i}]"] = n
        if signoff:
            t = re.sub(re.escape(signoff), "[BROKER]", t, flags=re.I)
        return email_items.redact(t)

    system = ("You edit a short business email draft for an insurance broker. Apply the broker's instruction to the draft. "
              "Keep placeholders such as [PERSON_1] and [BROKER] exactly as written. Do not add facts, amounts, promises, links "
              "or email addresses. Keep it short and polite. Return JSON only: {\"draft\": \"...\"}.")
    user = f"Draft:\n<draft>\n{mask(draft)}\n</draft>\n\nBroker's instruction:\n<instruction>\n{mask(instruction)}\n</instruction>"
    sch = {"type": "object", "additionalProperties": False, "required": ["draft"], "properties": {"draft": {"type": "string"}}}
    raw, _ = email_items.guarded_call(db, call, system, user, sch)  # may raise AIBusy / AIError
    new = str(raw.get("draft", ""))
    for tok, n in mapping.items():
        new = new.replace(tok, n)
    new = new.replace("[BROKER]", signoff or case_reply.SIGNOFF_MISSING)
    if (re.search(r"\[PERSON_\d+\]|\[BROKER\]|\[email\]", new) or re.search(r"https?://|www\.|@", new) or len(new) > 3 * len(draft) + 600
            or len(new.strip()) < 20 or (signoff and signoff not in new)):
        raise ai.AIError("revision-rejected")
    return new.strip()


def process_revision(client, db, owner, mid, ai_call=None):
    r = db.execute("SELECT case_no, instruction, done FROM revisions WHERE message_id=?", (mid,)).fetchone()
    if not r or r[2]:
        return
    case_no, instruction, _ = r
    st = state_row(db, case_no)
    done = lambda: (db.execute("UPDATE revisions SET done=1 WHERE message_id=?", (mid,)), db.commit())
    if st["state"] != "draft_ready" or not st["draft_text"]:
        tell(client, db, owner, case_no, "no draft to change", "There is no draft waiting on this case, so I changed nothing. If the customer replies, I will make a new draft.")
        log("command-change", False, "no-draft", case=case_no)
        return done()
    try:
        new = revise(db, case_no, st["draft_text"], instruction, get_setting(db, "signoff"), ai_call)
    except ai.AIBusy as e:
        log("command-change", False, f"busy-waiting {e.reason}", case=case_no)
        return  # retried on the next check; nothing sent, nothing changed
    except ai.AIError as e:
        tell(client, db, owner, case_no, "change not applied", "I could not apply that change safely, so the draft is UNCHANGED. Please say it another way, or reply \"send\" to the current draft.")
        log("command-change", False, str(e), case=case_no)
        return done()
    db.execute("UPDATE case_state SET draft_text=? WHERE case_no=?", (new, case_no))
    db.commit()
    reshow(client, db, owner, case_no, "Here is the new draft with your change. I have NOT sent anything. Reply \"send\" to this email to send it.")
    log("command-change", True, case=case_no)
    done()


# ---------- the customer's reply joins the same case ----------
def find_customer_cases(db, sender):
    return [r[0] for r in db.execute("SELECT case_no FROM case_state WHERE customer_email=? AND sent_msg_id IS NOT NULL", (sender.lower(),))]


def handle_customer_reply(client, db, owner, mid, msg, case_nos, ai_call=None):
    db.execute("INSERT INTO seen(message_id,outcome) VALUES(?,?)", (mid, "customer-reply"))
    db.commit()
    ar = msg.get("authentication_results") or {}
    if not any(ar.get(k) == "pass" for k in ("dmarc", "dkim", "spf")):
        log("customer-reply", False, "sender-not-verified")  # could be a fake "From": ignored
        return
    pick = None
    r = refs(msg)
    for n in case_nos:
        st = state_row(db, n)
        if (st["sent_thread_id"] and msg.get("thread_id") == st["sent_thread_id"]) or (st["sent_msg_id"] and st["sent_msg_id"].strip("<> ") in r):
            pick = n
    if pick is None and len(case_nos) == 1:
        pick = case_nos[0]
    if pick is None:
        client.send(owner, "A customer reply needs your attention",
                    "A reply arrived from a customer address that has more than one open case, and I cannot tell which case it belongs to. I did nothing with it.")
        log("customer-reply", False, "unmatched")
        return
    case_no = pick
    k = (state_row(db, case_no)["updates"] or 0) + 1
    folder = config.DATA / "cases" / f"case-{case_no:04d}" / f"reply-{k}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "email.txt").write_text(reply_text(msg))
    from .pipeline import safe_filename
    files = json.loads(db.execute("SELECT files FROM cases WHERE case_no=?", (case_no,)).fetchone()[0])
    for a in msg.get("attachments") or []:
        fn = safe_filename(a.get("filename"))
        (folder / fn).write_bytes(client.download_attachment(mid, a["attachment_id"], config.MAX_ATTACHMENT_BYTES))
        files.append(f"reply-{k}/{fn}")
    db.execute("UPDATE cases SET files=? WHERE case_no=?", (json.dumps(files), case_no))
    db.execute("UPDATE case_state SET updates=? WHERE case_no=?", (k, case_no))
    db.execute("INSERT INTO updates(message_id,case_no,k) VALUES(?,?,?)", (mid, case_no, k))
    db.commit()
    log("customer-reply", True, f"joined update={k}", case=case_no)
    finish_update(client, db, owner, mid, ai_call)


def sources_for(case_no, subject):
    base = config.DATA / "cases" / f"case-{case_no:04d}"
    orig = (base / "email.txt").read_text() if (base / "email.txt").exists() else ""
    return [f"Subject: {subject}\n\n{orig}"] + reply_texts_for(case_no)


def record_history(db, case_no, changes):
    for c in changes:
        db.execute("INSERT OR REPLACE INTO case_history(case_no,k,item_id,label,old_text,new_text,status,reason) VALUES(?,?,?,?,?,?,?,?)",
                   (case_no, c["k"], c["id"], c["label"], json.dumps(c["old"]), json.dumps(c["new"]), c["status"], "; ".join(c["reasons"])))
    db.commit()


def load_history(db, case_no):
    return [{"k": r[0], "id": r[1], "label": r[2], "old": json.loads(r[3]), "new": json.loads(r[4]), "status": r[5], "reasons": [r[6]] if r[6] else []}
            for r in db.execute("SELECT k,item_id,label,old_text,new_text,status,reason FROM case_history WHERE case_no=? ORDER BY k", (case_no,))]


def reply_texts_for(case_no):
    base = config.DATA / "cases" / f"case-{case_no:04d}"
    return [p.read_text() for p in sorted(base.glob("reply-*/email.txt"), key=lambda p: int(p.parent.name.split("-")[1]))]


def resend_update(client, db, owner, case_no, k, ai_call=None, news=None):
    """Re-runs update k of a case with the CURRENT rules and the broker's decisions, and emails the new summary to the BROKER ONLY
    (in the case's own thread). Never emails the customer. The new draft replaces the old one (needs "send" again)."""
    st = state_row(db, case_no)
    subject, files = db.execute("SELECT subject, files FROM cases WHERE case_no=?", (case_no,)).fetchone()
    status, data = email_items.analyse(db, case_no, subject, combined_text(case_no), call=ai_call, rev=k)
    if status == "wait":
        return "not-sent: AI busy"
    out, _, extra = case_reply.compose(case_no, subject, json.loads(files), config.DATA / "cases" / f"case-{case_no:04d}", status, data,
                                       approval=approval_info(db, st, owner), signoff=get_setting(db, "signoff"),
                                       since=json.loads(st["last_status"]) if st["last_status"] else {}, reply_texts=reply_texts_for(case_no),
                                       sources=sources_for(case_no, subject), broker_decisions=load_decisions(db, case_no))
    record_history(db, case_no, extra["changes"])
    news = news or f"corrected summary for the customer's reply (update {k})."
    res = to_broker(client, db, owner, case_no, news, out)
    after_summary(db, case_no, extra, res, news)
    log("resend-update", True, case=case_no)
    return "sent to the broker only"


def combined_text(case_no):
    base = config.DATA / "cases" / f"case-{case_no:04d}"
    orig = (base / "email.txt").read_text() if (base / "email.txt").exists() else ""
    reps = [p.read_text() for p in sorted(base.glob("reply-*/email.txt"), key=lambda p: int(p.parent.name.split("-")[1]))]
    return orig[:3000] + "".join(f"\n\n--- customer reply ---\n{r}" for r in reps)[-2900:]


def finish_update(client, db, owner, mid, ai_call=None):
    r = db.execute("SELECT case_no, k, done FROM updates WHERE message_id=?", (mid,)).fetchone()
    if not r or r[2]:
        return
    case_no, k, _ = r
    subject, files = db.execute("SELECT subject, files FROM cases WHERE case_no=?", (case_no,)).fetchone()
    st = state_row(db, case_no)
    folder = config.DATA / "cases" / f"case-{case_no:04d}"
    status, data = email_items.analyse(db, case_no, subject, combined_text(case_no), call=ai_call, rev=k)
    if status == "wait":
        return
    failed = []
    out, _, extra = case_reply.compose(case_no, subject, json.loads(files), folder, status, data, check_failed=failed,
                                       approval=approval_info(db, st, owner), signoff=get_setting(db, "signoff"),
                                       since=json.loads(st["last_status"]) if st["last_status"] else {},
                                       reply_texts=reply_texts_for(case_no), sources=sources_for(case_no, subject),
                                       history=None, broker_decisions=load_decisions(db, case_no))
    record_history(db, case_no, extra["changes"])
    cancelled = db.execute("UPDATE revisions SET done=1 WHERE case_no=? AND done=0", (case_no,)).rowcount
    if cancelled:
        out["notes"].append("A change you asked for earlier was not applied, because this newer draft replaces it. Ask again if you still want it.")
    now = [c for c in extra["changes"] if c["k"] == k]
    news = f"the customer replied (update {k})."
    if any(c["status"] == "clear" for c in now):
        news += " Changed: " + ", ".join(c["label"].lower() for c in now if c["status"] == "clear") + "."
    if any(c["status"] == "unclear" for c in now):
        news += " Needs your check: " + ", ".join(c["label"].lower() for c in now if c["status"] == "unclear") + "."
    res = to_broker(client, db, owner, case_no, news, out)
    after_summary(db, case_no, extra, res, news)  # the newest draft replaces every older one: an older "send" will be refused
    db.execute("UPDATE updates SET done=1 WHERE message_id=?", (mid,))
    db.commit()
    log("customer-update-summary", True, case=case_no)


def process_pending(client, db, owner, ai_call=None):
    """Every minute: finish customer updates and draft changes that were waiting (AI busy etc.)."""
    for (mid,) in db.execute("SELECT message_id FROM updates WHERE done=0").fetchall():
        try:
            finish_update(client, db, owner, mid, ai_call)
        except Exception as e:
            log("customer-update-summary", False, reason_from(e))
    for (mid,) in db.execute("SELECT message_id FROM revisions WHERE done=0").fetchall():
        try:
            process_revision(client, db, owner, mid, ai_call)
        except Exception as e:
            log("command-change", False, reason_from(e))
    for (n,) in db.execute("SELECT case_no FROM case_state WHERE state='sending'").fetchall():
        db.execute("UPDATE case_state SET state='send-uncertain' WHERE case_no=?", (n,))  # app stopped mid-send: never resend
        db.commit()
        log("command-send", False, "uncertain-after-restart", case=n)
        try:
            tell(client, db, config.get("OWNER_EMAIL"), n, "send uncertain", "The app stopped while sending this case's email. I cannot tell if it went out. Please check your CC copy. I will not send it again by myself.")
        except Exception:
            pass
