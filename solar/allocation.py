"""The allocation workbook: how many lamps each community should get.

The program's workbook ("Mondelez LBA Premium and Project.xlsb") has one row per community on the
sheet "Mondelez premium", with the LBA, farmer group, state, old / new / proxy community names, status
and two allocation columns. The decision (1 Dec 2026) is that "Lamps Allocated Based on Total Assigned
Premium" is the target. Nothing here depends on the sheet name or the column order: the header row is
found by its words, and .xlsb, .xlsx and .csv all work.
"""
import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from .template import norm

# column role -> label tests (all words of one alternative must be in the header)
COLUMNS = {
    "lamps": [["lamps", "allocated", "premium"]],
    "lamps_farmer": [["lamps", "allocated", "farmer"]],
    "community": [["new", "assigned", "community"], ["community", "name"], ["community"]],
    "old_community": [["old", "assigned", "community"], ["old", "community"]],
    "proxy_community": [["proxy", "community"]],
    "group": [["farmer", "group"], ["group"]],
    "lba": [["lba", "name", "database"], ["lba", "name"], ["lba"]],
    "vendor": [["vendor", "code"]],
    "state": [["state", "lga"], ["state"]],
    "area": [["state", "area"], ["area"], ["unit"]],
    "status": [["status"]],
    "farmers": [["total", "farmers"], ["registered"]],
    "project": [["proposed", "project"], ["project"]],
    "visit_by": [["visited", "by"], ["visit", "date"]],
    "hours": [["hours", "required"]],
}
REQUIRED = ("community", "lamps")


@dataclass
class Community:
    key: str                 # normalised name, the id used everywhere
    name: str                # as written in the workbook (new assigned community)
    group: str = ""
    lamps: int = 0           # target (premium-based)
    lamps_farmer: int = 0
    lba: str = ""
    vendor: str = ""
    state: str = ""
    area: str = ""
    status: str = ""
    farmers: int = 0
    project: str = ""
    aliases: list = field(default_factory=list)   # old and proxy names
    row: int = 0


def ckey(name):
    return norm(name)


def _num(v):
    try:
        return int(round(float(str(v).replace(",", ""))))
    except (TypeError, ValueError):
        return 0


def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return re.sub(r"\s+", " ", str(v)).strip()


def _sheets(name, data):
    """{sheet name: rows as lists} from .xlsb, .xlsx/.xlsm or .csv bytes."""
    low = name.lower()
    if low.endswith(".xlsb"):
        from pyxlsb import open_workbook
        out = {}
        with open_workbook(io.BytesIO(data)) as wb:
            for s in wb.sheets:
                with wb.get_sheet(s) as sh:
                    out[s] = [[c.v for c in r] for r in sh.rows()]
        return out
    if low.endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    if low.endswith(".csv"):
        from .ingest import decode
        return {Path(name).stem: list(csv.reader(io.StringIO(decode(data))))}
    raise ValueError("the allocation file must be .xlsb, .xlsx or .csv")


def _header_map(row):
    found = {}
    cells = [(i, set(norm(c).split())) for i, c in enumerate(row) if c not in (None, "")]
    for role, alts in COLUMNS.items():
        for words in alts:
            hit = next((i for i, ws in cells if all(w in ws for w in words) and i not in found.values()), None)
            if hit is not None:
                found[role] = hit
                break
    return found


def load(name, data):
    """Returns (communities, info). Picks the sheet and header row that carry a community and a lamps column."""
    best = None
    for sheet, rows in _sheets(name, data).items():
        for r_i, row in enumerate(rows[:30]):
            hm = _header_map(row)
            if all(k in hm for k in REQUIRED):
                score = len(hm)
                if best is None or score > best[0]:
                    best = (score, sheet, r_i, hm, rows)
    if not best:
        raise ValueError("no sheet has both a community column and a \"Lamps Allocated Based on Total Assigned Premium\" column")
    _, sheet, r_i, hm, rows = best
    comms, seen, dupes = [], {}, []
    for n, row in enumerate(rows[r_i + 1:], r_i + 2):
        row = list(row) + [None] * 40
        get = lambda k: row[hm[k]] if k in hm else None      # noqa: E731
        cname = _text(get("community"))
        if not cname or cname in ("-",) or not re.search(r"[A-Za-z]", cname):
            continue
        lamps = _num(get("lamps"))
        c = Community(key=ckey(cname), name=cname, group=_text(get("group")).title(), lamps=lamps,
                      lamps_farmer=_num(get("lamps_farmer")), lba=_text(get("lba")), vendor=_text(get("vendor")),
                      state=_text(get("state")), area=_text(get("area")), status=_text(get("status")),
                      farmers=_num(get("farmers")), project=_text(get("project")), row=n)
        for k in ("old_community", "proxy_community"):
            v = _text(get(k))
            if v and v != "-" and ckey(v) != c.key:
                c.aliases.append(v)
        if c.key in seen:
            dupes.append(cname)
            continue
        seen[c.key] = c
        comms.append(c)
    info = {"file": name, "sheet": sheet, "header_row": r_i + 1, "columns": {k: _text(rows[r_i][v]) for k, v in hm.items()},
            "communities": len(comms), "lamps": sum(c.lamps for c in comms),
            "groups": sorted({c.group for c in comms if c.group}), "duplicates": dupes}
    return comms, info
