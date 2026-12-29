"""Checks the public site folder before it is published. Run:  python3 site/build_site.py
The page itself is the hand-made file site/index.html (a single static page). This script builds nothing:
it only confirms every image and font the page uses exists, and that nothing private is inside the site folder."""
import re, sys
from pathlib import Path

SITE = Path(__file__).resolve().parent
page = (SITE / "index.html").read_text(encoding="utf8")
problems = []

for ref in sorted(set(re.findall(r'(?:src|srcset|href)="((?:img|fonts)/[^"\s,]+)', page) + re.findall(r'url\(((?:img|fonts)/[^)\s]+)\)', page))):
    if not (SITE / ref).is_file():
        problems.append(f"missing file used by the page: {ref}")

for pattern, what in ((r"/Users/\w+", "a path on this laptop"), (r"gsk_[A-Za-z0-9]{10,}|\bam_[A-Za-z0-9_]{16,}", "an API key")):
    if re.search(pattern, page):
        problems.append(f"the page contains {what}")

allowed = {"index.html", "build_site.py"}
for p in SITE.iterdir():
    if p.name not in allowed and p.name not in ("img", "fonts") and not p.name.startswith("."):
        problems.append(f"unexpected file in the site folder: {p.name}")

print("\n".join(problems) if problems else "site folder OK: page, images and fonts present, nothing private found")
sys.exit(1 if problems else 0)
