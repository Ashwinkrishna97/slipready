"""Makes an INVENTED 28-person group medical staff list plus an answer key. No real people."""
import datetime as dt, json
from pathlib import Path
from openpyxl import Workbook

here = Path(__file__).parent
REL = ['Employee','Employee','Spouse','Child','Employee','Employee','Child','Employee','Spouse','Employee','Employee','Child',
       'Employee','Spouse','Employee','Employee','Child','Employee','Spouse','Employee','Employee','Child','Spouse','Employee',
       'Employee','Employee','Employee','Employee']
first_m = ["Omar","Karim","Rashid","Tariq","Yusuf","Imran","Zayed","Hamza","Idris","Nabil","Samir","Farid","Walid","Bilal"]
first_f = ["Layla","Noor","Amira","Salma","Huda","Mariam","Dana","Rania","Yasmin","Lina","Farah","Reem","Hana","Sana"]
last = ["Haddad","Nasser","Qureshi","Mansoor","Khalil","Sabri","Darwish","Farouk","Jaber","Rahman","Saleh","Tamimi","Zaidi","Bakr",
        "Hamdan","Idris","Najjar","Sulaiman","Abbasi","Fakhry","Ghanem","Hadi","Kazmi","Lutfi","Mirza","Nawaz","Obaid","Pasha"]
nat = ["Jordanian","Pakistani","Indian","Egyptian","Lebanese","Filipino","Emirati","Syrian","Sudanese","Bangladeshi"]
bands = ["AED 4,000-5,999","AED 6,000-9,999","AED 10,000-14,999","AED 15,000+"]
visa = ["Dubai"]*5 + ["Abu Dhabi"]*2 + ["Sharjah"]
today = dt.date(2026, 12, 27)

def dob_for(i, rel):
    age = {"Employee": 24 + (i * 7) % 30, "Spouse": 25 + (i * 5) % 22, "Child": 1 + (i * 3) % 16}[rel]
    return today.replace(year=today.year - age) - dt.timedelta(days=17 + i * 23)

people = []
for i, rel in enumerate(REL):
    female = (i % 2 == 1) if rel != "Spouse" else True
    if rel == "Spouse": female = i % 4 == 0 or True
    fn = (first_f if female else first_m)[i // 2 % 14]
    d = dob_for(i, rel)
    eid = f"784-{d.year}-{1000000 + i * 91317:07d}-{(i * 3) % 10}"
    people.append(dict(name=f"{fn} {last[i]}", dob=d, gender="Female" if female else "Male", nat=nat[i % len(nat)],
        marital={"Employee": "Married" if i % 3 else "Single", "Spouse": "Married", "Child": "Single"}[rel], rel=rel, eid=eid,
        visa=visa[i % len(visa)], salary=bands[(i * 3) % 4] if rel == "Employee" else None, ref=f"R{i+1:03d}"))

MISSING_DOB = [5, 8, 14]; IMPOSSIBLE = 12; NO_EID = 17; DUP_OF, DUP_AT = 4, 27
for i in MISSING_DOB: people[i]["dob"] = None
people[IMPOSSIBLE]["dob"] = dt.date(2041, 3, 9)                   # typo for 1991 (EID says 1991)
people[IMPOSSIBLE]["eid"] = people[IMPOSSIBLE]["eid"].replace(f"784-{dob_for(IMPOSSIBLE,'Employee').year}", "784-1991")
people[NO_EID]["eid"] = None                                       # new employee, no Emirates ID yet
people[DUP_AT] = dict(people[DUP_OF], ref="R028")                 # same person listed twice
for i in (2, 20):                                                  # two dates typed as text, day > 12 so not ambiguous
    d = people[i]["dob"]; people[i]["dob"] = d.strftime("%d/%m/%Y") if d.day > 12 else people[i]["dob"]

def xrow(i): return 4 + i + (1 if i >= 10 else 0)               # title row 1, blank row 2, header row 3, blank spacer after 10th person
wb = Workbook(); ws = wb.active; ws.title = "Staff"
ws["A1"] = "Green Fork Bistro - staff for group medical (invented)"
ws.append([]); ws.append(["Staff Ref","Employee / Member Name","DOB","Sex","Nationality","Marital Status","Relationship",
                          "Emirates ID No.","Visa Emirate","Salary Band (AED/month)"])
for i, p in enumerate(people):
    if i == 10: ws.append([])
    ws.append([p["ref"], p["name"], p["dob"], p["gender"], p["nat"], p["marital"], p["rel"], p["eid"], p["visa"], p["salary"]])
ws.append([]); ws.cell(row=ws.max_row + 1, column=3, value="   ")      # trailing blank row with only spaces
for r in ws.iter_rows(min_row=4, min_col=3, max_col=3):
    for c in r:
        if isinstance(c.value, dt.date): c.number_format = "yyyy-mm-dd"
wb.save(here / "staff_list_28_check.xlsx")

key = {"people_rows": 28,
 "missing_date_of_birth_rows": [xrow(i) for i in MISSING_DOB],
 "duplicate_rows": [xrow(DUP_OF), xrow(DUP_AT)],
 "impossible_date_rows": [xrow(IMPOSSIBLE)],
 "needs_checking_no_emirates_id_rows": [xrow(NO_EID)],
 "must_NOT_be_flagged": "spouses and children with no salary; the two dates typed as text (dd/mm/yyyy); blank rows; the 'Staff Ref' column",
 "flagged_rows_total": 7}
key["flagged_rows"] = sorted(set(key["missing_date_of_birth_rows"] + key["duplicate_rows"] + key["impossible_date_rows"] + key["needs_checking_no_emirates_id_rows"]))
(here / "staff_list_28_answer_key.json").write_text(json.dumps(key, indent=2))
print(json.dumps(key, indent=1)); print({r: sum(p["rel"] == r for p in people) for r in ("Employee","Spouse","Child")}, "dependents without salary:", sum(p["salary"] is None for p in people))
