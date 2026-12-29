"""Builds the email to the broker: case opened + staff list check + a DRAFT follow-up (never sent)."""
import re
from pathlib import Path
from . import email_items, staff_check
from .log import log, reason_from


def rows_text(rows, labels):
    return ", ".join(f"{r} ({labels.get(r, '?')})" for r in rows)


def describe(rep):
    out = []
    if not rep["file_ok"]:
        out += ["  " + n for n in rep["notes"]]
        return out
    out.append(f"  Read {rep['people']} people from sheet \"{rep['sheet']}\" (column titles on row {rep['header_row']}; blank rows skipped).")
    out.append(f"  {rep['clean']} of {rep['people']} people have nothing to flag.")
    dup = f" ({rep['employees_unique']} if the possible duplicate is the same person)" if rep["employees_unique"] != rep["employees"] else ""
    out.append(f"  Employees: {rep['employees']} rows{dup}. Spouses: {rep['spouses']}. Children: {rep['children']}." + (f" Relationship unclear: {rep['relationship_unclear']}." if rep["relationship_unclear"] else ""))
    labels, fn = rep["labels"], rep["field_names"]
    if rep.get("answered"):
        out.append("")
        out.append("ANSWERED BY THE CUSTOMER'S EMAIL REPLIES (code found these next to the person's full name; the Excel file itself is not updated):")
        for row, what, val, quote, i in rep["answered"]:
            out.append(f'  - {labels[row]} (row {row}): {what} {val}  - from: "{quote}"')
    out.append("")
    out.append("MISSING (needs to come from the customer):")
    if rep["missing"]:
        for f, rows in rep["missing"].items():
            out.append(f"  - {fn[f]}: rows {rows_text(rows, labels)}")
    else:
        out.append("  - nothing missing")
    out.append("DUPLICATE PEOPLE:")
    if rep["duplicates"]:
        for rows, lab, why in rep["duplicates"]:
            out.append(f"  - rows {', '.join(map(str, rows))} ({lab}): {' and '.join(why)}")
    else:
        out.append("  - none found")
    out.append("IMPOSSIBLE DATES:")
    if rep["impossible"]:
        for r, msg in rep["impossible"]:
            out.append(f"  - row {r} ({labels.get(r, '?')}): {msg}")
    else:
        out.append("  - none found")
    out.append("NEEDS CHECKING (I am not sure, so I did not guess):")
    if rep["needs_checking"]:
        for r, msg in rep["needs_checking"]:
            out.append(f"  - {msg}" + (f" ({labels[r]})" if r in labels else ""))
    else:
        out.append("  - nothing")
    for n in rep["notes"]:
        out.append("NOTE: " + n)
    return out


def nm(labels, r):
    n = labels.get(r, "(no name)")
    return "an entry with no name" if n == "(no name)" else n


SIGNOFF_MISSING = "[your name - not set yet]"


def followup(rep, decisions, signoff=None, resolved=None, k=None, staff_file=None):
    """ONE draft covering the email and the staff list. Names, never row numbers. Nothing here sends anything."""
    asks = []
    if staff_file == "none":
        asks.append("- Please send the staff list as an Excel (.xlsx) file.")
    elif staff_file == "other":
        asks.append("- Please send the staff list as an Excel (.xlsx) file. We can only check the list in that format.")
    elif staff_file == "unreadable":
        asks.append("- We could not open the staff list file. Please send it again as an Excel (.xlsx) file.")
    if rep and rep["file_ok"]:
        labels, fn = rep["labels"], rep["field_names"]
        for f, rows in rep["missing"].items():
            asks.append(f"- {fn[f]} for: " + ", ".join(nm(labels, r) for r in rows))
        for rows, lab, why in rep["duplicates"]:
            asks.append(f"- Please confirm whether {nm(labels, rows[0])} is listed more than once, or if these are different people.")
        for r, msg in rep["impossible"]:
            asks.append(f"- Please check the date of birth for {nm(labels, r)}: {msg.replace('date of birth ', '', 1)}.")
        for rows, tmpl in rep["asks"]:
            asks.append("- " + tmpl.format(n0=nm(labels, rows[0]) if rows else "", n1=nm(labels, rows[1]) if len(rows) > 1 else ""))
    noted = []
    unclear_ids = set()
    for ch in (resolved or {}).get("changes", []):
        if ch["k"] != k:
            continue
        if ch["status"] == "clear":
            noted.append(f'- {ch["label"]}: "{"; ".join(ch["new"])}" (earlier: "{"; ".join(ch["old"])}")')
    for iid, ch in (resolved or {}).get("pending", {}).items():
        unclear_ids.add(iid)
        if ch.get("needs_broker"):
            continue  # the broker decides this one; the customer is not asked
        asks.append(f'- You wrote "{"; ".join(ch["new"])}" about the {ch["label"].lower()}, and earlier we had "{"; ".join(ch["old"])}". '
                    + ("Is this a change, and does it apply to all employees or only some?" if any("only some employees" in r for r in ch["reasons"])
                       else "Is this a change? If it is, which one should we use?"))
    for d in decisions or []:
        if d["id"] in unclear_ids:
            continue
        if d["status"] == "missing":
            asks.append("- " + d["ask"])
        elif d["status"] in ("conflict", "check"):
            if d["id"] == "employee_count" and d["note"].startswith("the email says"):
                note = re.sub(r"\s*\([^()]*possible duplicate[^()]*\)", "", d["note"].replace("the email says", "your email says", 1).split("; spouses")[0])
                asks.append("- Please confirm the number of employees: " + note + ". Which number is correct?")
            else:
                asks.append(f"- Please clarify: {d['label'].lower()} ({d['note']}).")
    if not asks and not noted:
        return None
    numbered = lambda xs: "\n".join(f"{i}. {x[2:] if x.startswith('- ') else x}" for i, x in enumerate(xs, 1))
    head = ("Thank you for your enquiry. So that we can ask insurers for quotes, please could you help with the following:\n\n" + numbered(asks)) if asks else "Thank you for your reply."
    if noted:
        head = "Thank you for your update. We have noted these changes:\n\n" + numbered(noted) + ("\n\nSo that we can ask insurers for quotes, please could you also help with the following:\n\n" + numbered(asks) if asks else "")
    return ("Hello,\n\n" + head + "\n\nThank you,\n" + (signoff or SIGNOFF_MISSING))


MARK = {"found": "FOUND", "missing": "MISSING", "conflict": "CONFLICTING", "check": "NEEDS CHECKING"}


def describe_email(status, data, decisions):
    if status != "done":
        return [f"The email text was NOT checked ({data}). Every email item is still NOT CHECKED YET."]
    out = ["(Quoted words were confirmed by code to be really in the email.)"]
    if data.get("empty"):
        out.append("The email has almost no text, so nothing could be found in it.")
    for key in ("found", "missing", "conflict", "check"):
        rows = [d for d in decisions if d["status"] == key]
        if not rows:
            continue
        out.append(f"{MARK[key]}:")
        for d in rows:
            q = "; ".join(f'"{x}"' for x in d["quotes"])
            out.append(f"  - {d['label']}: " + " ".join(x for x in [q, ("(" + d["note"] + ")") if d["note"] else ""] if x))
    if data.get("dropped"):
        out.append(f"NOTE: the AI pointed at {data['dropped']} piece(s) of text that are not in the email. They were thrown away.")
    if data.get("injection"):
        out.append("NOTE: the email contains wording that tries to give instructions to the assistant. It was ignored and changed nothing.")
    return out


INFO_WORDS = re.compile(r"\d|insur|policy|renew|claim|network|hospital|co-?pay|limit|cover|start|employ|staff|spouse|child|dependent|licen|born|birth|emirates|salary|visa|\bdob\b", re.I)


def unread_words(reply_text, rep, quotes):
    """The sentences of ONE customer reply that carry information (numbers, names of listed people, insurance words) but that no
    code or quote used. Greetings and 'I will get back to you' are not information. -> list of the customer's exact sentences."""
    norm = lambda x: re.sub(r"\s+", " ", x).strip().lower().strip(" .,;:!")
    names = [n for n in (rep or {}).get("labels", {}).values() if n != "(no name)"]
    used = [norm(u) for u in (rep or {}).get("used_segs", [])]
    qs = [norm(q) for v in (quotes or {}).values() for q in v]
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", staff_check.unwrap(reply_text, names)):
        s_ = norm(sentence)
        if len(s_) < 4:
            continue
        if not (INFO_WORDS.search(s_) or any(n.lower() in s_ for n in names)):
            continue                                     # a greeting or "I will get back to you": nothing to read
        if any(u and (u in s_ or s_ in u) for u in used) or any(q and (q in s_ or s_ in q) for q in qs):
            continue                                     # read and used
        out.append(re.sub(r"\s+", " ", sentence).strip())
    return out


def staff_rows(rep):
    """Staff list findings as table rows. -> (needed, confirmed, notes). Row numbers stay (the broker needs them)."""
    needed, confirmed, notes = [], [], []
    if not rep["file_ok"]:
        return needed, confirmed, list(rep["notes"])
    dup = f" ({rep['employees_unique']} if the possible duplicate is the same person)" if rep["employees_unique"] != rep["employees"] else ""
    notes.append(f"Staff list: read {rep['people']} people from sheet \"{rep['sheet']}\" (column titles on row {rep['header_row']}; blank rows skipped). "
                 f"{rep['clean']} of {rep['people']} people have nothing to flag. Employees: {rep['employees']} rows{dup}. Spouses: {rep['spouses']}. Children: {rep['children']}."
                 + (f" Relationship unclear: {rep['relationship_unclear']}." if rep["relationship_unclear"] else ""))
    labels, fn = rep["labels"], rep["field_names"]
    for row, what, val, quote, i in rep.get("answered") or []:
        confirmed.append((f"{what.capitalize()}: {labels[row]} (row {row})", val, f'"{quote}"'))
    for f, rows in rep["missing"].items():
        needed.append((fn[f], ", ".join(f"{labels.get(r, '?')} (row {r})" for r in rows)))
    for rows, lab, why in rep["duplicates"]:
        needed.append(("Possible duplicate", f"{lab} (rows {', '.join(map(str, rows))}): {' and '.join(why)}"))
    for r, msg in rep["impossible"]:
        needed.append(("Impossible date", f"{labels.get(r, '?')} (row {r}): {msg}"))
    for r, msg in rep["needs_checking"]:
        needed.append(("Needs checking", msg + (f" ({labels[r]})" if r in labels else "")))
    for n in rep["notes"]:
        notes.append(n)
    return needed, confirmed, notes


def compose(case_no, subject, files, folder, ai_status="failed", ai_data="not-run", check_failed=None, heading=None,
            approval=None, signoff=None, since=None, reply_texts=None, sources=None, history=None, broker_decisions=None):
    """-> (model, flagged_rows, extra). The model is what email_render turns into the broker's HTML + plain-text email (the case header
    is added when it is sent). A failed check is reported in the email and logged, never hidden."""
    q = lambda xs: "; ".join(f'"{x}"' for x in xs)
    needed, confirmed, notes, changes = [], [], ["Files saved: " + (", ".join(files) or "(no files attached)")], []
    flagged, rep_used = 0, None
    xl = [f for f in files if f.lower().endswith(".xlsx")]
    if len(xl) > 1:
        notes.append(f"Several Excel files are saved for this case. The newest one ({xl[-1]}) is checked; older ones are ignored.")
        xl = xl[-1:]
    if not xl:
        notes.append("No Excel (.xlsx) staff list was attached, so no staff list check was done.")
    for f in xl:
        try:
            rep = staff_check.check_workbook(Path(folder) / f)
            if reply_texts:
                staff_check.apply_answers(rep, reply_texts)
            n_, c_, no_ = staff_rows(rep)
            needed += n_; confirmed += c_; notes += no_
            flagged += len(rep["flagged_rows"])
            log("check-staff-list", True, f"people={rep['people']} flagged={len(rep['flagged_rows'])}", case=case_no)
            if rep["file_ok"] and rep_used is None:
                rep_used = rep
        except Exception as e:
            log("check-staff-list", False, reason_from(e), case=case_no)
            notes.append("The staff list could not be read, so it was NOT checked.")
            if check_failed is not None:
                check_failed.append("check-staff-list")
    for f in files:
        if not f.lower().endswith(".xlsx"):
            notes.append(f"Not checked: {f} (only Excel staff lists are checked).")
    decisions, resolved = None, None
    k = len(sources) - 1 if sources else None
    if ai_status == "done":
        staff = {"employees": rep_used["employees"], "employees_unique": rep_used["employees_unique"],
                 "unclear": rep_used["relationship_unclear"]} if rep_used else None
        its = email_items.items()
        quotes = ai_data["quotes"]
        if sources and len(sources) > 1:
            resolved = email_items.resolve_changes(quotes, sources, its, broker_decisions)
            quotes = resolved["effective"]
        decisions = email_items.decide(quotes, its, staff)
        for d in decisions:  # an unclear change: keep the old value, but it needs checking
            ch = (resolved or {}).get("pending", {}).get(d["id"])
            if ch:
                d.update(status="check", quotes=ch["old"] + ch["new"],
                         note="the customer may have changed this (" + "; ".join(ch["reasons"]) + "). I kept the old value until you confirm")
    status_now = {d["id"]: d["status"] for d in decisions or []}
    # --- what changed in THIS reply (or was settled by the broker), and what is unclear
    if resolved:
        decided = {key for key, ch in (broker_decisions or {}).items() if ch == "new"}
        for c in resolved["changes"]:
            if c["status"] == "clear" and (c["k"] == k or (c["id"], c["k"]) in decided):
                changes.append((c["label"], f'{q(c["old"])} ({email_items.where(c["old_src"])})', f'{q(c["new"])} ({email_items.where(c["k"])})'))
        for iid, ch in resolved["pending"].items():
            who = ('YOUR DECISION: the draft does not ask the customer. Reply "use new: ' + ch["label"].lower() + '" or "keep old: ' + ch["label"].lower() + '"') if ch.get("needs_broker") \
                else "asked in the draft"
            needed.append((f'{ch["label"]} (unclear change)',
                           f'customer wrote {q(ch["new"])} ({email_items.where(ch["k"])}); still using {q(ch["old"])}. Why unclear: {"; ".join(ch["reasons"])}. {who}'))
        if any(c["k"] == k for c in resolved["changes"]):
            notes.append("QUOTES: any quote that was requested or received using the OLD details must be requested again with the new details. "
                         "I have not asked any insurer for a quote and I never invent a price.")
        if resolved["pending"]:
            notes.append('You can settle an unclear change yourself by replying "use new: <detail>" (use the customer\'s new value) or "keep old: <detail>", for example "use new: annual limit".')
    # --- the email's own items
    if ai_status != "done":
        notes.append(f"The email text was NOT checked ({ai_data}). Every email item is still NOT CHECKED YET.")
    else:
        notes.append("Quoted words were confirmed by code to be really in the email.")
        if ai_data.get("empty"):
            notes.append("The email has almost no text, so nothing could be found in it.")
        skip = set((resolved or {}).get("pending", {}))
        for d in decisions:
            qs = q(d["quotes"])
            note = f" ({d['note']})" if d["note"] else ""
            if d["status"] == "found":
                it = next(i for i in its if i["id"] == d["id"])
                extra_note = "" if d["note"].startswith("read as") else note
                confirmed.append((d["label"], email_items.clean_value(it, d["quotes"]), q(d["quotes"]) + extra_note))
            elif d["status"] == "missing":
                needed.append((d["label"], "not stated in the email"))
            elif d["id"] not in skip:
                needed.append((d["label"] + (" (conflict)" if d["status"] == "conflict" else " (needs checking)"), (qs + note).strip()))
        if ai_data.get("dropped"):
            notes.append(f"NOTE: the AI pointed at {ai_data['dropped']} piece(s) of text that are not in the email. They were thrown away.")
        if ai_data.get("injection"):
            notes.append("NOTE: the email contains wording that tries to give instructions to the assistant. It was ignored and changed nothing.")
    unread = []
    if ai_status == "done" and reply_texts and sources and len(sources) > 1:
        unread = unread_words(reply_texts[-1], rep_used, ai_data["quotes"])
        for w in unread:
            needed.append(("Needs checking: the customer's exact words", f'"{w}" - I could not read or match this to any detail, so I did not use it.'))
    if since is not None:
        answered_now = [f"{a[1]} for {rep_used['labels'][a[0]]}" for a in (rep_used or {}).get("answered", []) if a[4] == k]
        notes += [x.strip() for x in describe_change(since, status_now, decisions, flagged, rep_used, bool(unread), answered_now)]
    staff_file = None if rep_used else ("unreadable" if xl else ("other" if files else "none"))
    draft = followup(rep_used, decisions, signoff, resolved, k, staff_file)
    if draft is None:
        notes.append("Nothing left to ask from what could be checked, so there is no draft.")
    if ai_status != "done":
        notes.append("Email questions are not in the draft because the email was not checked.")
    hist = []
    if resolved and resolved["changes"]:
        hist = [x.strip().lstrip("- ") for x in describe_history(history if history is not None else resolved["changes"])]
    model = dict(changes=changes, needed=needed, confirmed=confirmed, history=hist, notes=notes, draft_text=draft,
                 approval=approval_block(approval, draft, signoff) if approval else [])
    extra = {"draft": draft, "status": {"items": status_now, "flagged": flagged, "people": rep_used["people"] if rep_used else None},
             "names": list((rep_used or {}).get("labels", {}).values()), "changes": (resolved or {}).get("changes", [])}
    return model, flagged, extra


def describe_change(prev, now, decisions, flagged, rep, unread=False, answered=None):
    out, labels = [], {d["id"]: d["label"] for d in decisions or []}
    resolved = [labels[i] for i, st in now.items() if st in ("found",) and prev.get("items", {}).get(i) in ("missing", "conflict", "check")]
    still = [labels[i] for i, st in now.items() if st in ("missing", "conflict", "check")]
    newly_bad = [labels[i] for i, st in now.items() if st in ("conflict", "check") and prev.get("items", {}).get(i) == "found"]
    resolved = resolved + list(answered or [])
    out.append("Now resolved: " + (", ".join(resolved) if resolved else ("nothing, BUT the customer wrote something I could not read (see STILL NEEDED)" if unread else "nothing new")))
    out.append("Still open from the email: " + (", ".join(still) if still else "nothing"))
    if newly_bad:
        out.append("Newly needs a look: " + ", ".join(newly_bad))
    if prev.get("flagged") is not None:
        out.append(f"Staff list rows flagged: {prev['flagged']} before, {flagged} now.")
    return ["  " + x for x in out]


def approval_block(a, draft, signoff):
    out = []
    if a.get("customer"):
        out.append(f"Customer address: {a['customer']}  ({a['source']})")
    else:
        out.append(f"Customer address: NOT KNOWN. {a['note']}")
        out.append('Reply "customer: name@example.com" to set it. I will never guess it.')
    if a.get("blocked"):
        out.append("This address is NOT on the allowed list, so sending is blocked until you say otherwise.")
    if draft is None:
        out.append("There is no draft to send.")
        return out
    out.append(f"If approved I will email the draft above to: {a.get('customer') or '(address needed)'}, with you ({a['owner']}) in CC.")
    out.append(f"Subject it will go out with: {a['subject']}")
    if not signoff and a.get("ask_signoff", True):
        out.append('SIGN-OFF NAME NEEDED: reply "name: Your Name" with the name to sign off with (I only ask once). I will not send "[your name - not set yet]".')
    elif not signoff:
        out.append('(Sign-off name still not set: reply "name: Your Name". I will not send until it is.)')
    out.append('Reply "send" to this email to send EXACTLY this draft, once. Nothing is sent until you do.')
    out.append("To change it, reply with what to change in plain words. I will show a new draft and wait for \"send\" again.")
    out.append("A customer reply can never approve anything: only you can, from your own address.")
    return out


def describe_changes(resolved, k):
    now = [c for c in resolved["changes"] if c["k"] == k]
    if not now:
        return []
    q = lambda xs: "; ".join(f'"{x}"' for x in xs)
    out = [f"=== CHANGES IN THIS REPLY (reply {k}) ==="]
    clear = [c for c in now if c["status"] == "clear"]
    unclear = [c for c in now if c["status"] == "unclear"]
    if clear:
        out.append("CLEAR CHANGES (I now use the new value; the old one is kept in the case history):")
        out += [f"  - {c['label']}: was {q(c['old'])} ({email_items.where(c['old_src'])}), now {q(c['new'])} (the customer's exact words, {email_items.where(c['k'])})." for c in clear]
    if unclear:
        out.append("UNCLEAR, NOT APPLIED (I kept the OLD value until you confirm; also under NEEDS CHECKING, and the draft asks):")
        for c in unclear:
            who = "NEEDS YOUR DECISION (the draft does not ask the customer about this)" if c.get("needs_broker") else "I asked the customer in the draft"
            out.append(f"  - {c['label']}: the customer wrote {q(c['new'])} ({email_items.where(c['k'])}). Still using {q(c['old'])}. Why unclear: {'; '.join(c['reasons'])}. {who}.")
        out.append('  You can settle any of these yourself by replying "use new: <detail>" (use the customer\'s new value) or "keep old: <detail>", for example "use new: annual limit".')
    out.append("QUOTES: any quote that was requested or received using the OLD details must be requested again with the new details.")
    out.append("I have not asked any insurer for a quote and I never invent a price.")
    return out + [""]


def describe_history(changes):
    if not changes:
        return ["  (none)"]
    out = []
    for c in sorted(changes, key=lambda c: (c["k"], c["label"])):
        old = c["old"] if isinstance(c["old"], list) else [c["old"]]
        new = c["new"] if isinstance(c["new"], list) else [c["new"]]
        out.append(f"  - {email_items.where(c['k'])}: {c['label']}: was " + "; ".join(f'"{x}"' for x in old) + ", " +
                   ("now " if c["status"] == "clear" else "customer wrote ") + "; ".join(f'"{x}"' for x in new) +
                   {"clear": "", "kept": " (you decided to keep the old value)"}.get(c["status"], " (not applied: unclear)"))
    return out
