"""Make a review pack: the app's code, the reviewer guide, and a copy of the published figures with every name, number and
place replaced by a made-up code. Double-click make_review_pack.bat, or:  python tools/review_pack.py [folder for the zip]

It uses the last "Publish to managers" copy on this laptop and changes nothing. The same person, lamp or place gets the same
code everywhere, so totals and duplicates can still be checked. The list that links codes to names is never written down.
Before the zip is written, every cell must be a code, a date, a count or one of the app's own words; else there is no zip. Of
the code, only the files this version came with go in, unchanged.
"""
import csv
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402
from premium import db, manager, publish  # noqa: E402
from premium.monitor import FAULT, STATES  # noqa: E402
from premium.work import title  # noqa: E402
from reset_password import data_dir  # noqa: E402
from solar import store  # noqa: E402

LEFT_OUT = ("solar/templates_swmt/",)          # the real SW Maps template lists the real farmer groups
READ_ME = """Premium Project: review pack, made {at}

code/   the app. Start with code/docs/START-HERE-for-reviewers.md
data/   the figures managers see, as published on {pub}. Names, lamp numbers, places and people are codes.

captures.csv     one line per SW Maps record: also a lamp recorded twice (same lamp code)
lamps.csv        one line per lamp, as the managers' pages count them
allocation.csv   lamps allocated per community
errors.csv, visits.csv, repairs.csv
totals.csv       what the app shows. Count the other files yourself and compare.

Left out: photos, pins, remarks, the SW Maps files, the SW Maps template, logins, the history.
The code is there to read. Without the template the app does not start from this pack, and some tests can't run.{gone}
"""

TOTALS = (("alloc", "Allocated"), ("cap", "Captured"), ("covered", "Captured, of the allocated lamps"), ("app", "Final approved"), ("sub", "Submitted, waiting for final approval"),
          ("nocap", "Not captured yet"), ("err", "Errors"), ("err:open", "Errors still open"), ("inst", "Installed"), ("seen", "Visited, current round"), ("rep", "Repairs"), ("rep:open", "Repairs still open"))


class Codes:
    """Made-up codes, given in a shuffled order, so a code says nothing about the alphabet or the lamp number."""
    def __init__(self):
        self.maps = {}

    def fill(self, kind, values):
        have = self.maps.setdefault(kind, {})
        new = sorted({str(v).strip() for v in values if str(v or "").strip() and str(v).strip() not in ("—", "Unassigned", "(no community)", "(not typed)")} - set(have))
        random.SystemRandom().shuffle(new)
        for v in new:
            have[v] = f"{kind}{len(have) + 1:04d}"

    def __call__(self, kind, v):
        v = str(v or "").strip()
        return self.maps.get(kind, {}).get(v, "" if not v or v == "—" else "none")


def sheet(head, lines):
    b = io.StringIO()
    w = csv.writer(b, lineterminator="\r\n")
    w.writerow(head)
    w.writerows(lines)
    return b.getvalue()


def data_files(items, fig):
    """{file name: text}, every name, number and place as a code."""
    c = Codes()
    c.fill("Lamp", [L["num"] for L in items] + [x["num"] for x in fig["lamps"]] + [r["num"] for r in fig["repairs"]])
    c.fill("Farmer", [L["farmer"] for L in items] + [x["farmer"] for x in fig["lamps"]])
    c.fill("Community", [L["comm"] for L in items] + [x["comm"] for x in fig["lamps"] + fig["alloc"]])
    c.fill("Group", [L["group"] for L in items] + [x["group"] for x in fig["lamps"] + fig["alloc"]])
    c.fill("State", [x["state"] for x in fig["alloc"]])
    c.fill("Person", [L["fa"] for L in items] + [x["fa"] for x in fig["lamps"] + fig["visits"]] + [r["owner"] for r in fig["repairs"]])
    c.fill("Record", [L["id"] for L in items] + [x["key"] for x in fig["lamps"]])
    known = set(FAULT.values())
    out = {
        "captures.csv": sheet(["record", "lamp", "farmer", "community", "group", "captured_by", "date", "sent_to_review", "stage", "flags"],
                              [[c("Record", L["id"]), c("Lamp", L["num"]), c("Farmer", L["farmer"]), c("Community", L["comm"]), c("Group", L["group"]), c("Person", L["fa"]), L["day"],
                                "yes" if L["released"] else "no", L["stage"], " ".join(sorted(a["code"] for a in L["alerts"]))] for L in items]),
        "lamps.csv": sheet(["record", "lamp", "farmer", "community", "group", "captured_by", "captured", "stage", "last_decision", "sent_to_review"],
                           [[c("Record", x["key"]), c("Lamp", x["num"]), c("Farmer", x["farmer"]), c("Community", x["comm"]), c("Group", x["group"]), c("Person", x["fa"]), x["cap"], x["stage"], x["at"],
                             "no" if x["held"] else "yes"] for x in fig["lamps"]]),
        "allocation.csv": sheet(["community", "group", "state", "allocated", "captured", "not_captured"],
                                [[c("Community", x["comm"]), c("Group", x["group"]), c("State", x["state"]), x["lamps"], x["got"], x["left"]] for x in fig["alloc"]]),
        "errors.csv": sheet(["record", "error", "how_serious", "open"], [[c("Record", e["lamp"]), e["title"], e["sev"], "yes" if e["open"] else "no"] for e in fig["errors"]]),
        "visits.csv": sheet(["record", "round", "state", "date", "visited_by"], [[c("Record", v["lamp"]), v["round"], v["state"], v["day"], c("Person", v["fa"])] for v in fig["visits"]]),
        "repairs.csv": sheet(["record", "lamp", "problem", "stage", "found_on", "closed_on", "with"],
                             [[c("Record", r["lamp"]), c("Lamp", r["num"]), r["problem"] if r["problem"] in known else "Other", r["stage"], r["day"], r["closed"], c("Person", r["owner"])] for r in fig["repairs"]]),
    }
    f = manager.Filter(fig, {"year": "", "month": ""})
    out["totals.csv"] = sheet(["total", "to_date"], [[t, manager.count(fig, f, k, True)] for k, t in TOTALS])
    return out


FREE = re.compile(r"(?:(?:Lamp|Farmer|Community|Group|State|Person|Record)\d{4,}|none|yes|no|\d{4}-\d\d-\d\d|r\d{1,2}|)")
_SAID = {w for n in ("solar/analysis.py", "solar/tamper.py", "premium/work.py") for w in re.findall(r'"([a-z]+(?:_[a-z]+)*)"', (ROOT / n).read_text(encoding="utf-8"))}
FLAGS = _SAID | {f"{p}_{w}" for p in ("photo", "export") for w in _SAID}                   # every flag the checks can give, from their own code
WORDS = {*db.STAGES, *db.BOARD, *FAULT.values(), *(k for k, *_ in STATES), *(title(c) for c in FLAGS), "Other", "High", "Medium", "Low"}
COUNTS = ("allocated", "captured", "not_captured", "to_date")


def strays(files):
    """Cells that are neither a code, a date, a count nor one of the app's own words. There must be none."""
    out = []
    for name, text in files.items():
        head, *lines = csv.reader(io.StringIO(text))
        for r in lines:
            for h, v in zip(head, r + ["?"] * (len(head) - len(r))):
                if name == "totals.csv" and h == "total" and v in dict(TOTALS).values():
                    continue
                if h == "flags":
                    good = set(v.split()) <= FLAGS
                elif h in COUNTS and name in ("allocation.csv", "totals.csv"):
                    good = v.isascii() and v.isdigit()
                else:
                    good = bool(FREE.fullmatch(v)) or v in WORDS
                if not good:
                    out.append(f"{name}, column {h}")
    return sorted(set(out))


def app_code():
    """({path: bytes}, [left out]). Only the files this version came with, and unchanged: anything else beside them stays out."""
    want = {**json.loads((ROOT / "FILES.json").read_text(encoding="utf-8")), **json.loads((ROOT / "tools" / "review_files.json").read_text(encoding="utf-8"))}
    code, out = {}, []
    for n in sorted(want):
        if n.startswith(LEFT_OUT):
            continue
        p = ROOT / n
        data = p.read_bytes() if p.is_file() else None
        if data is not None and launch.fingerprint(p, data) == want[n]:
            code[n] = data
        else:
            out.append(n)
    return code, out


def make(data, out_dir):
    """Writes the zip and returns its path. Raises ValueError, in words for the window, when there can't be one."""
    S = store.Store(Path(data))
    P = publish.Published(S, data)
    info, fig = P.figures()
    if not fig or not info.get("full"):
        raise ValueError("Nothing is published on this laptop yet. Press Publish to managers in Settings first.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:          # a copy of the copy: the app may have the other one open
        d = Path(tmp) / info["id"]
        shutil.copytree(P.dir / info["id"], d, ignore=shutil.ignore_patterns("work"))
        cp = P._open(d, info)
        items, _ = cp.W.items("solar")
        cp.S.db.close()
    files = data_files(items, fig)
    bad = strays(files)
    if bad:
        raise ValueError("No pack was made. Something other than a code is in " + "; ".join(bad[:6]) + ".")
    code, gone = app_code()
    if "app.py" not in code or len(gone) > 10:
        raise ValueError("No pack was made. The app's files here are not the ones this version came with. Run it from the shared folder.")
    at = datetime.now()
    path = Path(out_dir) / f"Premium Project review pack {at:%Y-%m-%d %H%M}.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("READ-ME.txt", READ_ME.format(at=f"{at:%Y-%m-%d %H:%M}", pub=info["at"], gone="".join(f"\nLeft out, changed on this laptop: {n}" for n in gone)))
        for n, t in files.items():
            z.writestr("data/" + n, "\ufeff" + t)
        for n, b in code.items():
            z.writestr("code/" + n, b)
    tmp.replace(path)
    return path


def main(argv):
    d = data_dir()
    if not (d / "solar.db").exists():
        print("The app has no data on this laptop yet.")
        return 1
    try:
        path = make(d, argv[0] if argv else Path.home() / "Documents")
    except ValueError as e:
        print(e)
        return 1
    except FileNotFoundError as e:
        print(f"The published copy can't be opened: {e}.")
        return 1
    print(f"Ready: {path}\nEvery name, lamp number and place in it is a code. It was not sent to anyone.")
    if os.name == "nt":
        os.startfile(path.parent)            # noqa: S606  (shows the folder with the zip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
