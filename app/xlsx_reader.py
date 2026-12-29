"""Reads .xlsx files with the standard library only. Returns plain text/number/date values per cell."""
import datetime as dt
import re
import zipfile
import xml.etree.ElementTree as ET

MAX_XML_BYTES = 50 * 1024 * 1024
MAX_ROWS = 5000
BUILTIN_DATE_IDS = set(range(14, 23)) | {45, 46, 47}


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n


def _read(z, name):
    info = z.getinfo(name)
    if info.file_size > MAX_XML_BYTES:
        raise ValueError("file part too large")
    return ET.fromstring(z.read(name))


def _is_date_format(code):
    code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.|_.', "", code.lower())
    return bool(re.search(r"[dmy]", code)) and not re.search(r"[#0]", code)


def read_workbook(path):
    """-> list of (sheet_name, {row_number: {col_index: value}})"""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in _read(z, "xl/sharedStrings.xml").findall("{*}si"):
                shared.append("".join(t.text or "" for t in si.findall(".//{*}t")))
        date_xf = []
        if "xl/styles.xml" in z.namelist():
            st = _read(z, "xl/styles.xml")
            codes = {int(n.get("numFmtId")): n.get("formatCode", "") for n in st.findall(".//{*}numFmt")}
            for xf in st.find("{*}cellXfs").findall("{*}xf") if st.find("{*}cellXfs") is not None else []:
                i = int(xf.get("numFmtId", 0))
                date_xf.append(i in BUILTIN_DATE_IDS or (i in codes and _is_date_format(codes[i])))
        wb = _read(z, "xl/workbook.xml")
        rels = {r.get("Id"): r.get("Target") for r in _read(z, "xl/_rels/workbook.xml.rels")}
        out = []
        for sh in wb.find("{*}sheets").findall("{*}sheet"):
            rid = sh.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = rels[rid].lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            rows = {}
            for row in _read(z, target).findall(".//{*}row"):
                rn = int(row.get("r"))
                if rn > MAX_ROWS:
                    break
                cells = {}
                for c in row.findall("{*}c"):
                    t, v = c.get("t"), c.find("{*}v")
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.findall(".//{*}t"))
                    elif v is None or v.text is None:
                        continue
                    elif t == "s":
                        val = shared[int(v.text)]
                    elif t in ("str", "e"):
                        val = v.text
                    elif t == "b":
                        val = bool(int(v.text))
                    else:
                        val = float(v.text)
                        s = int(c.get("s", 0))
                        if s < len(date_xf) and date_xf[s]:
                            val = dt.datetime(1899, 12, 30) + dt.timedelta(days=val)
                        elif val == int(val):
                            val = int(val)
                    cells[_col(c.get("r"))] = val
                if cells:
                    rows[rn] = cells
            out.append((sh.get("name"), rows))
        return out
