"""Checks a staff list against the saved checklist. Plain code, no AI, never guesses:
anything unclear goes under 'needs checking'. Row numbers are the Excel row numbers."""
import datetime as dt
import difflib
import json
import re
from . import config, xlsx_reader

BLANKS = {"", "-", "--", "n/a", "na", "nil", "null", "none", "tbc", "unknown"}
RELATIONS = {"employee": "employee", "staff": "employee", "self": "employee", "principal": "employee",
             "member": "employee", "main member": "employee", "primary": "employee",
             "spouse": "spouse", "wife": "spouse", "husband": "spouse", "partner": "spouse",
             "child": "child", "son": "child", "daughter": "child", "kid": "child"}
MONTH_FORMATS = ["%d %B %Y", "%d %b %Y", "%d-%b-%Y", "%d-%B-%Y", "%d/%b/%Y", "%B %d, %Y", "%b %d, %Y"]


def load_checklist():
    p = config.ROOT / "checklists" / "group_medical_uae.json"
    return json.loads(p.read_text()) if p.exists() else None


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def match_field(header):
    h = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", str(header)).lower()
    n = _norm(h)
    if "birth" in n or n in ("dob", "bday"):
        return "dob"
    if "emirates" in n and "id" in n or n.startswith("eid") or n in ("emiratesid", "eidno", "eidnumber"):
        return "eid"
    if "visa" in n or "residence" in n and "emirate" in n:
        return "visa"
    if "national" in n or "citizen" in n:
        return "nationality"
    if "marital" in n or "civilstatus" in n:
        return "marital"
    if "gender" in n or n == "sex":
        return "gender"
    if "relation" in n or "dependent" in n or n in ("membertype", "category"):
        return "relationship"
    if "salary" in n or "wage" in n:
        return "salary"
    if "name" in n and "company" not in n:
        return "name"
    return None


def blank(v):
    return v is None or (isinstance(v, str) and v.strip().lower() in BLANKS)


def text(v):
    if isinstance(v, float) and v == int(v):
        v = int(v)
    if isinstance(v, dt.datetime):
        return v.strftime("%Y-%m-%d")
    return re.sub(r"\s+", " ", str(v)).strip()


def parse_dob(v):
    """-> (date|None, problem|None). problem: 'impossible-date' or 'unclear'."""
    if isinstance(v, dt.datetime):
        return v.date(), None
    if not isinstance(v, str):
        return None, "unclear"
    s = v.strip()
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?", s)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})", s)
        if m:
            a, b, y = map(int, m.groups())
            if a > 12:
                d, mo = a, b
            elif b > 12:
                mo, d = a, b
            elif a == b:
                d = mo = a
            else:
                return None, "unclear"  # 05/06/1988 could be 5 June or 6 May: don't guess
        else:
            for f in MONTH_FORMATS:
                try:
                    return dt.datetime.strptime(s, f).date(), None
                except ValueError:
                    pass
            return None, "unclear"
    try:
        return dt.date(y, mo, d), None
    except ValueError:
        return None, "impossible-date"


def check_workbook(path, today=None):
    today = today or dt.date.today()
    cl = load_checklist()
    rep = {"file_ok": False, "notes": [], "missing": {}, "duplicates": [], "impossible": [],
           "needs_checking": [], "people": 0, "clean": 0, "flagged_rows": set(), "sheet": None,
           "checklist": cl["name"] if cl else None, "asks": [],
           "eid_blank": [], "rels": {}, "dobs": {}, "answered": [], "person_rows": set()}
    if cl is None:
        rep["notes"].append("No saved checklist was found, so nothing was checked.")
        return rep
    fields = cl["staff_list_fields"]
    sheets = xlsx_reader.read_workbook(path)
    if not sheets or not sheets[0][1]:
        rep["notes"].append("The first sheet is empty, so nothing was checked.")
        return rep
    name, rows = sheets[0]
    rep["sheet"] = name
    if len(sheets) > 1:
        rep["notes"].append("The file has %d sheets. Only the first (\"%s\") was read." % (len(sheets), name))

    # find the header row: the one in the top 15 rows that matches the most known fields
    best = None
    for rn in sorted(rows)[:15]:
        found = {}
        for c, v in rows[rn].items():
            f = match_field(v) if isinstance(v, str) else None
            if f:
                found.setdefault(f, []).append(c)
        if best is None or len(found) > len(best[1]):
            best = (rn, found)
    if best is None or len(best[1]) < 4:
        rep["notes"].append("I could not find a row of column titles I recognise, so the list was not checked.")
        return rep
    hrow, found = best
    rep["header_row"] = hrow
    colmap = {}
    for f, label in fields.items():
        cols = found.get(f, [])
        if len(cols) == 1:
            colmap[f] = cols[0]
        elif len(cols) > 1:
            rep["needs_checking"].append((None, "Two columns could be '%s'. I did not guess which one to use, so it was not checked." % label))
        else:
            rep["needs_checking"].append((None, "No column for '%s' was found, so it was not checked." % label))
    used = set(colmap.values())
    unused = [text(v) for c, v in sorted(rows[hrow].items()) if c not in used and not blank(v)]
    if unused:
        rep["notes"].append("Columns not used: " + ", ".join(unused) + ".")

    people = []
    for rn in sorted(r for r in rows if r > hrow):
        cells = rows[rn]
        vals = {f: cells.get(c) for f, c in colmap.items()}
        filled = [f for f, v in vals.items() if not blank(v)]
        if not filled:
            continue  # blank (or whitespace-only) row
        if blank(vals.get("name")) and len(filled) < 3:
            rep["needs_checking"].append((rn, "Row %d has only a little text and no name, so it looks like a note or a total. It was not counted as a person." % rn))
            rep["asks"].append(([], "An entry in the staff list looks like a note or a total, not a person. Please confirm it is not meant to be a person."))
            rep["flagged_rows"].add(rn)
            continue
        people.append((rn, vals))
    rep["people"] = len(people)

    flagged = rep["flagged_rows"]
    missing = rep["missing"]
    info = []
    for rn, v in people:
        rel_raw = v.get("relationship")
        rel = None if blank(rel_raw) else RELATIONS.get(str(rel_raw).strip().lower())
        dob, dprob = (None, None)
        dob_trusted = True
        if "dob" in colmap:
            if blank(v.get("dob")):
                missing.setdefault("dob", []).append(rn)
                flagged.add(rn)
            else:
                dob, dprob = parse_dob(v["dob"])
                if dprob == "impossible-date":
                    rep["impossible"].append((rn, "date of birth \"%s\" is not a real calendar date" % text(v["dob"])))
                    flagged.add(rn)
                elif dprob == "unclear":
                    rep["needs_checking"].append((rn, "Row %d: date of birth \"%s\" can be read two ways or not at all. I did not guess." % (rn, text(v["dob"]))))
                    rep["asks"].append(([rn], "Please confirm the date of birth for {n0}: the way it is written can be read in two ways."))
                    flagged.add(rn)
                else:
                    if dob > today or (today - dob).days / 365.25 > 100:
                        dob_trusted = False  # already reported as impossible; don't pile on a second note
                    if dob > today:
                        rep["impossible"].append((rn, "date of birth %s is in the future" % dob.strftime("%d %b %Y")))
                        flagged.add(rn)
                    elif (today - dob).days / 365.25 > 100:
                        rep["impossible"].append((rn, "date of birth %s would make the person over 100" % dob.strftime("%d %b %Y")))
                        flagged.add(rn)
                    elif rel == "employee" and (today - dob).days / 365.25 < 18:
                        rep["impossible"].append((rn, "employee born %s would be under 18" % dob.strftime("%d %b %Y")))
                        flagged.add(rn)
        for f in ("name", "gender", "nationality", "marital", "visa"):
            if f in colmap and blank(v.get(f)):
                missing.setdefault(f, []).append(rn)
                flagged.add(rn)
        if "relationship" in colmap:
            if blank(rel_raw):
                missing.setdefault("relationship", []).append(rn)
                flagged.add(rn)
            elif rel is None:
                rep["needs_checking"].append((rn, "Row %d: relationship \"%s\" is not one I recognise (employee, spouse or child)." % (rn, text(rel_raw))))
                rep["asks"].append(([rn], "Please confirm whether {n0} is an employee, a spouse or a child."))
                flagged.add(rn)
        if "salary" in colmap and blank(v.get("salary")):
            if rel in cl["salary_required_only_for"]:
                missing.setdefault("salary", []).append(rn)
                flagged.add(rn)
            elif rel is None:
                rep["needs_checking"].append((rn, "Row %d: no salary band, and I can't tell if this person is an employee, so I can't say if it is needed." % rn))
                rep["asks"].append(([rn], "Please confirm whether {n0} is an employee, and their salary band if so."))
                flagged.add(rn)
        eid_digits = None
        if "eid" in colmap:
            if blank(v.get("eid")):
                rep["needs_checking"].append((rn, "Row %d: no Emirates ID (the person may be new and still waiting for one)." % rn))
                rep["asks"].append(([rn], "Emirates ID for {n0}, if available. If they are new and still waiting for it, please tell us."))
                rep["eid_blank"].append(rn)
                flagged.add(rn)
            else:
                eid_digits = re.sub(r"\D", "", text(v["eid"]))
                if not (len(eid_digits) == 15 and eid_digits.startswith("784")):
                    rep["needs_checking"].append((rn, "Row %d: the Emirates ID does not look like 784-YYYY-NNNNNNN-C." % rn))
                    rep["asks"].append(([rn], "Please check the Emirates ID for {n0}: it does not look complete."))
                    flagged.add(rn)
                    eid_digits = None
                elif dob and dob_trusted and int(eid_digits[3:7]) != dob.year:
                    rep["needs_checking"].append((rn, "Row %d: the birth year inside the Emirates ID does not match the date of birth." % rn))
                    rep["asks"].append(([rn], "Please check the Emirates ID and date of birth for {n0}: the birth year inside the ID does not match."))
                    flagged.add(rn)
        nm = _norm(v["name"]) if not blank(v.get("name")) else None
        rep["rels"][rn], rep["dobs"][rn] = rel, dob
        rep["person_rows"].add(rn)
        info.append({"row": rn, "rel": rel, "eid": eid_digits, "name": nm, "dob": dob, "label": text(v["name"]) if nm else "(no name)"})

    # duplicates: same Emirates ID, or same name + same date of birth
    parent = {i["row"]: i["row"] for i in info}
    why = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for key_name, keyf in (("same Emirates ID", lambda i: i["eid"]),
                           ("same name and date of birth", lambda i: (i["name"], i["dob"]) if i["name"] and i["dob"] else None)):
        seen = {}
        for i in info:
            k = keyf(i)
            if k:
                if k in seen:
                    parent[find(i["row"])] = find(seen[k])
                    why.setdefault(find(seen[k]), set()).add(key_name)
                else:
                    seen[k] = i["row"]
    groups = {}
    for i in info:
        groups.setdefault(find(i["row"]), []).append(i)
    in_dup = set()
    for g in groups.values():
        if len(g) > 1:
            rws = [i["row"] for i in g]
            reasons = set()
            for r in rws:
                reasons |= why.get(find(r), set())
            rep["duplicates"].append((rws, g[0]["label"], sorted(reasons)))
            in_dup |= set(rws)
            flagged |= set(rws)
    # near-identical names with the same birth date (not already duplicates)
    bydob = {}
    for i in info:
        if i["dob"] and i["name"] and i["row"] not in in_dup:
            bydob.setdefault(i["dob"], []).append(i)
    for lst in bydob.values():
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                if difflib.SequenceMatcher(None, lst[a]["name"], lst[b]["name"]).ratio() >= 0.85:
                    rep["needs_checking"].append((lst[a]["row"], "Rows %d and %d have very similar names and the same date of birth. They may be the same person." % (lst[a]["row"], lst[b]["row"])))
                    rep["asks"].append(([lst[a]["row"], lst[b]["row"]], "Please confirm whether {n0} and {n1} are the same person."))
                    flagged |= {lst[a]["row"], lst[b]["row"]}
    emp = [i for i in info if i["rel"] == "employee"]
    extras = sum(max(0, sum(1 for i in g if i["rel"] == "employee") - 1) for g in groups.values() if len(g) > 1)
    rep["employees"], rep["employees_unique"] = len(emp), len(emp) - extras
    rep["spouses"] = sum(1 for i in info if i["rel"] == "spouse")
    rep["children"] = sum(1 for i in info if i["rel"] == "child")
    rep["relationship_unclear"] = sum(1 for i in info if i["rel"] is None)
    rep["clean"] = rep["people"] - len(flagged & {r for r, _ in people})
    rep["labels"] = {i["row"]: i["label"] for i in info}
    rep["file_ok"] = True
    rep["field_names"] = fields
    return rep


DATE_TEXT = re.compile(r"\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?[A-Za-z]{3,9}\.?,?\s+\d{4}|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{4}")
EID_TEXT = re.compile(r"784[- ]?\d{4}[- ]?\d{7}[- ]?\d")


LIST_MARK = re.compile(r"\s*(?:[-*\u2022]|\d+[.)])\s")


def unwrap(text, names):
    """Email apps break long lines in the middle of a sentence. Join a line to the next one when the first has no full stop and the
    next does not start a new statement (a blank line, a list mark or a listed person's name). Separate statements stay separate."""
    out = []
    for line in text.split("\n"):
        if out and out[-1].strip() and line.strip() and not re.search(r"[.!?:;]\s*$", out[-1]) and not LIST_MARK.match(line) \
                and not any(re.match(re.escape(n) + r"\b", line.strip(), re.I) for n in names):
            out[-1] = out[-1].rstrip() + " " + line.strip()
        else:
            out.append(line)
    return "\n".join(out)


def apply_answers(rep, texts, today=None):
    """Reads what the customer wrote in reply emails (texts = newest last). For people whose date of birth or
    Emirates ID is still missing, looks in the SAME sentence as their full name. All plain code, no AI.
    Unclear, conflicting or impossible answers are NOT used: they go to 'needs checking'."""
    from .email_items import find_date
    today = today or dt.date.today()
    if not rep.get("file_ok") or not texts:
        return rep
    labels = rep["labels"]
    named = {r: n for r, n in labels.items() if n != "(no name)"}
    segs = []
    rep["used_segs"] = []          # the pieces of the replies that were read (answered or flagged): case_reply uses this to spot what was NOT read
    for i, t in enumerate(texts, 1):
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", unwrap(t, list(named.values()))):
            who = [n for n in named.values() if re.search(r"\b" + re.escape(n) + r"\b", sentence, re.I)]
            if len(who) <= 1:
                pieces = [sentence]
            elif len(DATE_TEXT.findall(sentence)) + len(EID_TEXT.findall(sentence)) >= len(who):
                pieces = re.split(r";| and (?=[A-Z])|, (?=[A-Z])", sentence)   # one answer per person
            else:
                continue  # several people but fewer answers: cannot tell who it belongs to, so it is not used
            segs += [(i, p.strip()) for p in pieces if p.strip()]

    def about(row):
        """segments that mention this person's full name and no other listed person's name"""
        pat = re.compile(r"\b" + re.escape(named[row]) + r"\b", re.I)
        out = []
        for i, seg in segs:
            if pat.search(seg) and not any(o != row and re.search(r"\b" + re.escape(named[o]) + r"\b", seg, re.I) and named[o].lower() not in named[row].lower() for o in named):
                out.append((i, seg))
        return out

    def flag(row, msg, ask):
        rep["needs_checking"].append((row, msg))
        rep["asks"].append(([row], ask))

    for row in list(rep["missing"].get("dob", [])):
        if row not in named:
            continue
        found = []
        unclear = False
        for i, seg in about(row):
            for m in DATE_TEXT.finditer(seg):
                d = find_date(m.group())
                if d is None:
                    unclear = True
                else:
                    found.append((d, seg, i))
        if not found and not unclear:
            continue
        rep["used_segs"] += [seg for _, seg in about(row)]
        rep["missing"]["dob"].remove(row)
        if not rep["missing"]["dob"]:
            del rep["missing"]["dob"]
        dates = {d for d, _, _ in found}
        age = lambda d: (today - d).days / 365.25
        if unclear or len(dates) > 1:
            flag(row, f"Row {row}: the customer's reply gives a date of birth for {labels[row]} that can be read two ways, or gives different dates. I did not guess.",
                 "Please confirm the date of birth for {n0}: your replies give it in a way that can be read two ways, or give different dates.")
        else:
            d, quote, i = found[0]
            if d > today or age(d) > 100 or (rep["rels"].get(row) == "employee" and age(d) < 18):
                flag(row, f"Row {row}: the customer's reply gives {d.strftime('%d %b %Y')} as the date of birth, which is not possible. Not used.",
                     "Please check the date of birth you gave for {n0}: " + d.strftime("%d %b %Y") + " does not look possible.")
            else:
                rep["answered"].append((row, "date of birth", d.strftime("%d %b %Y"), quote, i))
                rep["dobs"][row] = d
    for row in list(rep.get("eid_blank", [])):
        if row not in named:
            continue
        ids = {re.sub(r"\D", "", m.group()) for _, seg in about(row) for m in EID_TEXT.finditer(seg)}
        if not ids:
            continue
        quote = next(seg for _, seg in about(row) if EID_TEXT.search(seg))
        rep["used_segs"] += [seg for _, seg in about(row) if EID_TEXT.search(seg)]
        eid = ids.pop() if len(ids) == 1 else None
        rep["needs_checking"] = [x for x in rep["needs_checking"] if not (x[0] == row and "no Emirates ID" in x[1])]
        rep["asks"] = [x for x in rep["asks"] if not (x[0] == [row] and x[1].startswith("Emirates ID for"))]
        d = rep["dobs"].get(row)
        if eid is None or (d and int(eid[3:7]) != d.year):
            flag(row, f"Row {row}: the customer's reply gives an Emirates ID for {labels[row]} that does not fit (different numbers, or the birth year does not match). Not used.",
                 "Please check the Emirates ID you gave for {n0}: it does not fit the date of birth or the other details.")
        else:
            rep["answered"].append((row, "Emirates ID", "784-" + eid[3:7] + "-" + eid[7:14] + "-" + eid[14], quote, 0))
    rows_in_lists = set().union(*(set(v) for v in rep["missing"].values())) if rep["missing"] else set()
    rows_in_lists |= {r for rws, _, _ in rep["duplicates"] for r in rws} | {r for r, _ in rep["impossible"]} | {r for r, _ in rep["needs_checking"] if r is not None}
    rep["flagged_rows"] -= {a[0] for a in rep["answered"] if a[0] not in rows_in_lists}
    rep["clean"] = rep["people"] - len(rep["flagged_rows"] & rep["person_rows"])
    return rep
