"""Makes the invented restaurant enquiry text and a 28-person staff list. All details are made up."""
from pathlib import Path
from openpyxl import Workbook

here = Path(__file__).parent
first = ["Ava","Ben","Chloe","Dev","Elena","Finn","Grace","Hugo","Isla","Jon","Kira","Leo","Mia","Noah",
         "Orla","Pablo","Quinn","Rosa","Sam","Tara","Uma","Vic","Wren","Xavi","Yara","Zane","Bea","Cal"]
last = ["Alder","Brook","Cole","Dunn","Ellis","Frost","Gray","Hale","Irwin","Joyce","Kemp","Lowe","Marsh",
        "Nash","Oaks","Pike","Reed","Shaw","Tate","Vale","West","Yates","Zorn","Moss","Hart","Penn","Ross","Wood"]
roles = ["Head Chef","Sous Chef","Line Cook","Kitchen Porter","Waiter","Waitress","Host","Bar Staff","Manager","Cleaner"]
wb = Workbook(); ws = wb.active; ws.title = "Staff"
ws.append(["Staff ID", "Full name", "Job title", "Hours per week", "Annual wage (GBP)", "Start date"])
for i in range(28):
    ws.append([f"S{i+1:03d}", f"{first[i]} {last[i]}", roles[i % len(roles)], 20 + (i * 3) % 21,
               18000 + (i * 1370) % 22000, f"20{15 + i % 10}-0{1 + i % 9}-1{i % 9}"])
wb.save(here / "staff_list_greenfork_bistro.xlsx")

(here / "restaurant_enquiry.txt").write_text("""Subject: Insurance enquiry - The Green Fork Bistro

(Invented example. Forward this as an email with staff_list_greenfork_bistro.xlsx attached.)

Hi,

We run a small restaurant, The Green Fork Bistro, at 12 Example Lane, Testville. We would like a quote for
employer's liability and public liability cover. We have 28 staff (list attached). Our annual turnover is about
GBP 850,000 and we would like cover to start on 1 March.

Thanks,
Pat Example
""")
print("samples written")
