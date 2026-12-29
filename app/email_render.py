"""Turns the broker's case summary into a HTML email (small tables, phone friendly) and a plain-text twin.
NOT connected to the app yet: preview only, until the broker says OK. Everything inserted is escaped (customer words are data)."""
import re
from html import escape as e

# A table is left out when it has no rows. At most 3 columns, so nothing scrolls sideways on a phone.
TABLES = [("changes", "What changed", ("Detail", "Before", "Now"), (30, 35, 35)),
          ("needed", "Still needed", ("Item", "Who or what"), (38, 62)),
          ("confirmed", "Confirmed details", ("Detail", "Value"), (38, 62))]

BASE = "font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1f2933;line-height:1.5;"


GREY = "font-size:12px;color:#6b7280;margin-top:2px;"


def _cell(c):
    return f"{e(str(c))}"


def _row(r, cols):
    """A 3-part row (detail, clean value, customer's exact words) in a 2-column table: value first, exact words small and grey under it."""
    if len(r) == 3 and cols == 2:
        return (f'<td valign="top" style="padding:6px 8px;border:1px solid #d5dbe3;font-size:14px;word-break:break-word;overflow-wrap:anywhere;">{e(str(r[0]))}</td>'
                f'<td valign="top" style="padding:6px 8px;border:1px solid #d5dbe3;font-size:14px;word-break:break-word;overflow-wrap:anywhere;">{e(str(r[1]))}'
                f'<div style="{GREY}">Customer\'s words: {e(str(r[2]))}</div></td>')
    return "".join(f'<td valign="top" style="padding:6px 8px;border:1px solid #d5dbe3;font-size:14px;word-break:break-word;overflow-wrap:anywhere;">{e(str(c))}</td>' for c in r)


def short_needed(r):
    """A few words naming one STILL NEEDED row (for the opening paragraph)."""
    item, who = str(r[0]), str(r[1])
    if item.startswith(("Possible duplicate", "Impossible date")):
        return f"{item} ({who.split(' (')[0]})"
    if item == "Needs checking":
        m = re.search(r"\(([^()]+)\)\s*$", who)
        return f"Needs checking ({m.group(1)})" if m else item
    return item


def intro(m):
    """ONE short paragraph, worded from this update's own facts: what is new, how many items are still needed and what they are,
    what the broker has to do now. (That it is private is added by the caller.) Plain code, no AI."""
    needed = list(m.get("needed") or [])
    parts = [str(m.get("news", "")).strip().rstrip(".")]
    if m.get("changes"):
        parts.append(f"{len(m['changes'])} detail(s) changed")
    if needed:
        names = [short_needed(r) for r in needed]
        shown = "; ".join(names[:6]) + (f"; and {len(names) - 6} more" if len(names) > 6 else "")
        parts.append(f"{len(needed)} item(s) still needed: {shown}")
    else:
        parts.append("nothing is still needed")
    p = ". ".join(x[:1].upper() + x[1:] if i else x for i, x in enumerate(parts)) + "."
    decision = any("YOUR DECISION" in str(r[1]) for r in needed)
    appr = m.get("approval") or []
    has_draft = bool(m.get("draft_text")) and bool(appr) and not any("There is no draft to send" in a for a in appr)
    if has_draft:
        todo = "What you need to do: read the draft below and, if it is right, reply \"send\" to this email."
        if "cannot be sent yet" in str(m.get("private", "")):
            todo = "What you need to do: first do what SEND APPROVAL below asks, then reply \"send\" to this email."
        if decision:
            todo += " Before that, settle the unclear change shown under STILL NEEDED."
    else:
        todo = "What you need to do: nothing, this email is for your information."
    return p + " " + todo


def _table(title, cols, widths, rows):
    head = "".join(f'<th align="left" style="width:{w}%;padding:6px 8px;background:#eef1f5;border:1px solid #d5dbe3;font-size:13px;">{e(c)}</th>' for c, w in zip(cols, widths))
    body = "".join("<tr>" + _row(r, len(cols)) + "</tr>" for r in rows)
    return (f'<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;{BASE}">{e(title)}</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="width:100%;table-layout:fixed;border-collapse:collapse;{BASE}">'
            f"<tr>{head}</tr>{body}</table>")


def _draft_html(text):
    """The customer draft as normal text: paragraphs and numbered lists (no tables). Same words as the plain draft."""
    out, para, items = [], [], []
    def flush():
        if para:
            out.append('<p style="margin:0 0 8px;">' + "<br>".join(e(x) for x in para) + "</p>"); para.clear()
        if items:
            out.append('<ol style="margin:0 0 8px 20px;padding:0;">' + "".join(f'<li style="margin:3px 0;">{e(i)}</li>' for i in items) + "</ol>"); items.clear()
    for line in text.splitlines():
        if not line.strip():
            flush()
        elif re.match(r"\d+\. ", line):
            if para: flush()
            items.append(re.sub(r"^\d+\. ", "", line))
        else:
            if items: flush()
            para.append(line)
    flush()
    return "".join(out)


def render_html(m):
    out = [f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Case {m["case_no"]}</title></head>'
           f'<body style="margin:0;padding:12px;background:#f4f5f7;{BASE}"><div style="max-width:640px;margin:0 auto;background:#fff;border:1px solid #d5dbe3;border-radius:6px;padding:16px;">']
    out.append(f'<div style="font-size:20px;font-weight:700;">CASE {m["case_no"]} - {e(m["client"])}</div>'
               f'<div style="margin-top:6px;"><b>WHAT\'S NEW:</b> {e(m.get("summary") or m["news"])} <b>{e(m["private"])}</b></div>')
    for key, title, cols, widths in TABLES:
        if m.get(key):
            out.append(_table(title, cols, widths, m[key]))
    if m.get("notes"):
        out.append('<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">Notes</h2>' + "".join(f'<p style="margin:4px 0;font-size:14px;">{e(n)}</p>' for n in m["notes"]))
    if m.get("history"):
        out.append('<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">Case history</h2>' + "".join(f'<p style="margin:4px 0;font-size:14px;">{e(h)}</p>' for h in m["history"]))
    if m.get("draft_text"):
        out.append('<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">Draft follow-up to the customer (not sent yet)</h2>'
                   '<div style="padding:10px 12px;background:#f8f9fb;border-left:4px solid #9aa5b1;font-size:14px;">' + _draft_html(m["draft_text"]) + "</div>")
    if m.get("approval"):
        out.append('<h2 style="margin:28px 0 8px;font-size:17px;font-weight:700;">Send approval</h2>' + "".join(f'<p style="margin:4px 0;font-size:14px;">{e(a)}</p>' for a in m["approval"]))
    out.append("</div></body></html>")
    return "".join(out)


def render_text(m):
    L = [f'CASE {m["case_no"]} - {m["client"]}', f'WHAT\'S NEW: {m.get("summary") or m["news"]}', m["private"], ""]
    lines = {"changes": lambda r: f"{r[0]}: was {r[1]}, now {r[2]}", "needed": lambda r: f"{r[0]}: {r[1]}",
             "confirmed": lambda r: f"{r[0]}: {r[1]}" + (f" (customer's words: {r[2]})" if len(r) == 3 else "")}
    for key, title, _c, _w in TABLES:
        if m.get(key):
            L += ["", title.upper(), ""] + [lines[key](r) for r in m[key]]
    if m.get("notes"):
        L += ["", "NOTES", ""] + list(m["notes"])
    if m.get("history"):
        L += ["", "CASE HISTORY", ""] + list(m["history"])
    if m.get("draft_text"):
        L += ["", "DRAFT FOLLOW-UP TO THE CUSTOMER (NOT SENT YET)", "", m["draft_text"]]
    if m.get("approval"):
        L += ["", "SEND APPROVAL", ""] + list(m["approval"])
    return "\n".join(L) + "\n"
