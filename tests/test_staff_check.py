"""Checks the staff list checker: the answer key, and messy files (other column names, blank rows, unclear dates)."""
import json, sys, tempfile, datetime as dt
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from openpyxl import Workbook
from app import staff_check, case_reply

def ok(c, label):
    print(("PASS " if c else "FAIL ") + label)
    if not c: sys.exit(1)

root = Path(__file__).resolve().parent.parent
key = json.loads((root / "samples/staff_list_28_answer_key.json").read_text())
rep = staff_check.check_workbook(root / "samples/staff_list_28_check.xlsx", today=dt.date(2026, 12, 27))
ok(rep["people"] == 28, "reads all 28 people, skips blank and spaces-only rows")
ok(sorted(rep["flagged_rows"]) == key["flagged_rows"], "flags exactly the rows in the answer key, no others")
ok(rep["missing"] == {"dob": key["missing_date_of_birth_rows"]}, "missing: only the 3 birth dates (spouses/children without salary not flagged)")
ok([r for r, *_ in rep["duplicates"]] == [key["duplicate_rows"]], "one duplicate pair")
ok([r for r, _ in rep["impossible"]] == key["impossible_date_rows"], "one impossible date")
ok([r for r, _ in rep["needs_checking"]] == key["needs_checking_no_emirates_id_rows"], "only the new employee's blank Emirates ID needs checking")

ok((rep["employees"], rep["employees_unique"], rep["spouses"], rep["children"]) == (18, 17, 5, 5), "counts: 18 employee rows (17 if the duplicate is one person), 5 spouses, 5 children")

# customer answers written in reply emails (code only, never guessed)
import copy
def fresh(): return staff_check.check_workbook(root / "samples/staff_list_28_check.xlsx", today=dt.date(2026, 12, 27))
T = dt.date(2026, 12, 27)
r = staff_check.apply_answers(fresh(), ["Amira Sabri's date of birth is 14 May 1990. I'll send the rest soon."], today=T)
ok(r["answered"] and r["answered"][0][:3] == (9, "date of birth", "14 May 1990") and r["missing"]["dob"] == [12, 19], "a date of birth next to the full name is read (row 9) and the other two stay missing")
ok(len(r["flagged_rows"]) == 6 and r["clean"] == 22, "flagged rows drop from 7 to 6")
r = staff_check.apply_answers(fresh(), ["Amira is 14 May 1990."], today=T)
ok(not r["answered"] and 9 in r["missing"]["dob"], "first name only: NOT matched (no guessing)")
r = staff_check.apply_answers(fresh(), ["Amira Sabri was born on 14 May 1990 and Huda Jaber was born on 05/06/1990."], today=T)
ok([a[0] for a in r["answered"]] == [9] and 12 not in r["missing"]["dob"] and any(x[0] == 12 for x in r["needs_checking"]), "two people in one sentence: each gets their own answer; an unclear date goes to needs checking")
r = staff_check.apply_answers(fresh(), ["Amira Sabri and Huda Jaber were both born on 14 May 1990."], today=T)
ok(not r["answered"] and r["missing"]["dob"] == [9, 12, 19], "one date for two people: not used, cannot tell who it belongs to")
r = staff_check.apply_answers(fresh(), ["Amira Sabri born 14 May 1990.", "Sorry, Amira Sabri born 15 May 1990."], today=T)
ok(not r["answered"] and any(x[0] == 9 for x in r["needs_checking"]), "different dates in two replies: not used, needs checking")
r = staff_check.apply_answers(fresh(), ["Hamza Hamdan was born on 3 June 2031."], today=T)
ok(not r["answered"] and any(x[0] == 19 and "not possible" in x[1] for x in r["needs_checking"]), "a future date from the customer is not used")
y = fresh()["dobs"][22].year
r = staff_check.apply_answers(fresh(), [f"Yasmin Sulaiman's Emirates ID is 784-{y}-1234567-1."], today=T)
ok([a[:2] for a in r["answered"]] == [(22, "Emirates ID")] and not r["eid_blank"] == [] and not any(x[0] == 22 for x in r["needs_checking"]), "an Emirates ID that fits the birth year is accepted")
r = staff_check.apply_answers(fresh(), ["Yasmin Sulaiman's Emirates ID is 784-1950-1234567-1."], today=T)
ok(not r["answered"] and any(x[0] == 22 and "does not fit" in x[1] for x in r["needs_checking"]), "an Emirates ID with the wrong birth year is not used")

# messy variants
tmp = Path(tempfile.mkdtemp())
def make(headers, rows, name="m.xlsx", title_rows=0):
    wb = Workbook(); ws = wb.active
    for _ in range(title_rows): ws.append(["Some title"])
    ws.append(headers)
    for r in rows: ws.append(r)
    wb.save(tmp / name); return tmp / name
H = ["Name", "Date of Birth", "Gender", "Nationality", "Marital Status", "Relation", "EID", "Emirate of Visa", "Salary"]
good = ["Ali Test", dt.datetime(1990, 5, 20), "Male", "Indian", "Single", "Staff", "784-1990-1234567-1", "Dubai", "5000"]
r = staff_check.check_workbook(make(H, [good], title_rows=2), today=dt.date(2026, 12, 27))
ok(r["file_ok"] and r["people"] == 1 and not r["flagged_rows"], "other column names (DOB/EID/Relation/Salary/Emirate of Visa) are understood")
amb = list(good); amb[1] = "05/06/1990"
r = staff_check.check_workbook(make(H, [amb]), today=dt.date(2026, 12, 27))
ok(len(r["needs_checking"]) == 1 and not r["missing"], "05/06/1990 is unclear, so it goes to 'needs checking' (not guessed)")
fe = list(good); fe[1] = "31/02/1990"
r = staff_check.check_workbook(make(H, [fe]), today=dt.date(2026, 12, 27))
ok(len(r["impossible"]) == 1, "31/02/1990 is an impossible date")
r = staff_check.check_workbook(make(["Name", "DOB", "Sex"], [["A", dt.datetime(1990, 1, 1), "M"]]), today=dt.date(2026, 12, 27))
ok(not r["file_ok"], "a file with too few recognisable columns is not checked (and says so)")
twice = list(good); twice[0] = "Ali Tesst"; twice[6] = "784-1990-7654321-3"
r = staff_check.check_workbook(make(H, [good, twice]), today=dt.date(2026, 12, 27))
ok(any("similar names" in m for _, m in r["needs_checking"]), "near-identical names with the same birth date -> needs checking")
emp_no_salary = list(good); emp_no_salary[8] = None
r = staff_check.check_workbook(make(H, [emp_no_salary]), today=dt.date(2026, 12, 27))
ok(r["missing"] == {"salary": [2]}, "an employee with no salary band is MISSING (row 2)")

# ---- Noor's real replies (a line broken in the middle of a sentence, a numeric date), and what could NOT be read
rt = staff_check.apply_answers(fresh(), ["Huda Jaber was born on 18 March 1994 and Hamza Hamdan was born on 21\nDecember 1996."], today=T)
ok(sorted((a[0], a[2]) for a in rt["answered"]) == [(12, "18 Mar 1994"), (19, "21 Dec 1996")], "Noor's reply 2: a sentence broken after '21' is read; both dates found")
rt = staff_check.apply_answers(fresh(), ["Huda Jaber was born on 18 March 1994\nHamza Hamdan was born on 21 December 1996"], today=T)
ok(sorted(a[0] for a in rt["answered"]) == [12, 19], "two statements on two lines stay two statements")
rt = staff_check.apply_answers(fresh(), ["Amira Sabri was born on 12-02-1996\n\nRest I will gather all the details and get back to you ASAP."], today=T)
ok(not rt["answered"] and any("can be read two ways" in m for _, m in rt["needs_checking"]), "Noor's reply 1: 12-02-1996 could be 12 Feb or 2 Dec: not used, goes to needs checking")
rt = staff_check.apply_answers(fresh(), ["Amira Sabri was born on 31-12-1988"], today=T)
ok([(a[0], a[2]) for a in rt["answered"]] == [(9, "31 Dec 1988")], "31-12-1988 has only one reading: used")
rt = staff_check.apply_answers(fresh(), ["1. Huda Jaber was born on 18 March 1994\n2. Hamza Hamdan was born on 21 December 1996"], today=T)
ok(sorted(a[0] for a in rt["answered"]) == [12, 19], "a numbered list in the reply is read line by line")
rt = staff_check.apply_answers(fresh(), ["Amira Sabri was born on 12-02-1996\n\nThanks and regards"], today=T)
reply1 = "Amira Sabri was born on 12-02-1996\n\nRest I will gather all the details and get back to you ASAP."
reply2 = "Huda Jaber was born on 18 March 1994 and Hamza Hamdan was born on 21\nDecember 1996."
r1 = staff_check.apply_answers(fresh(), [reply1], today=T); r2 = staff_check.apply_answers(fresh(), [reply2], today=T)
ok(case_reply.unread_words(reply1, r1, {}) == [] and case_reply.unread_words(reply2, r2, {}) == [], "Noor's two real replies: everything informative was read; 'I will get back to you' is not flagged")
murky = "The kitchen manager was born sometime in spring 1991 I think, and the new chef has a card ending 4471.\n\nThanks!"
rm = staff_check.apply_answers(fresh(), [murky], today=T)
ok(case_reply.unread_words(murky, rm, {}) == ["The kitchen manager was born sometime in spring 1991 I think, and the new chef has a card ending 4471."], "a reply that cannot be matched to anyone: returned in the customer's EXACT words ('Thanks!' is not)")
ok(case_reply.unread_words("Our limit is AED 150,000.", rm, {"annual_limit": ["Our limit is AED 150,000"]}) == [], "a sentence an AI quote covers counts as read")
print("all checks passed")
