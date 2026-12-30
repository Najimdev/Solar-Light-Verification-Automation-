"""Repeat mistakes, learning ("sure problems"), workload, the daily status export and the contact directory.

Ported from the card app's mistakes.py, sure.py, workload.py, status_export.py and contact directory, for lamps.
"""
import csv
import io
import json
import random
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from .work import TAMPER

SCHEMA = """
create table if not exists assign(project text, grp text, username text, at text, by text, primary key(project, grp));
create table if not exists contacts(email text primary key, name text, role text, groups text, program text, phone text,
    active integer default 1, at text);
"""


def init(S):
    with S.lock:
        S.db.executescript(SCHEMA)
        S.db.commit()


def now():
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


# ------------------------------------------------------------------ repeat mistakes by field assistant
MISTAKES = [
    ("Lamp number wrong or missing", ("lamp_number_mismatch", "lamp_blank", "lamp_range", "lamp_number_used_twice", "lamp_twice")),
    ("Photos missing or reused", ("photo_missing", "photo_same_file", "photo_same_picture", "photo_same_as_other_slot", "photo_no_pole")),
    ("Poor photos", ("photo_blurred", "photo_dark", "lamp_number_unreadable")),
    ("Pin far away or missing", ("pin_far", "pin_missing", "pin_same_spot", "place_not_near")),
    ("Weak GPS", ("pin_weak", "pin_few_satellites", "pin_no_fix")),
    ("Rushed captures", ("capture_too_quick", "travel_impossible")),
    ("Community or group typed wrong", ("community_blank", "community_unknown", "group_mismatch", "community_spelling")),
    ("Photo edited or out of time", TAMPER),
]
KIND = {c: name for name, codes in MISTAKES for c in codes}
RETRAIN = {
    "Lamp number wrong or missing": "Type the number exactly as painted on the pole; check it twice before saving.",
    "Photos missing or reused": "Take both photos at every lamp, new each time, with the pole and lamp in the Full picture.",
    "Poor photos": "Hold steady, step close for the Up close photo, and keep the sun behind you.",
    "Pin far away or missing": "Capture at the lamp itself, not at the road or the community centre.",
    "Weak GPS": "Wait for the GPS to settle (accuracy under 10 m) before saving the point.",
    "Rushed captures": "Do one lamp at a time, at the lamp; no captures from memory later.",
    "Community or group typed wrong": "Pick the community and group from the list; never type them freely.",
    "Photo edited or out of time": "Take the photos in SW Maps at the lamp; never edit or add photos from the gallery.",
}


def findings(L, confirmed_only=False):
    """The mistake kinds on one lamp, each counted once."""
    out = set()
    for a in L["alerts"]:
        k = KIND.get(a["code"])
        if not k or a["dec"] == "cleared":
            continue
        if a["dec"] == "confirmed" or (not confirmed_only and L["stage"] not in ("submitted", "approved")):
            out.add(k)
    return out


def mistakes(items, confirmed_only=False, min_repeat=3, weeks=6, today=None):
    """Per field assistant: lamps, mistakes by kind, repeat mistakes, a weekly trend and a status."""
    by_fa = defaultdict(list)
    for L in items:
        by_fa[L["fa"] or "(no name)"].append(L)
    today = today or date.today()
    starts = [today - timedelta(days=today.weekday() + 7 * k) for k in range(weeks - 1, -1, -1)]
    people = []
    for fa, ls in sorted(by_fa.items()):
        per = Counter()
        lamps = defaultdict(list)
        weekly = [[0, 0] for _ in starts]
        for L in ls:
            f = findings(L, confirmed_only)
            for k in f:
                per[k] += 1
                lamps[k].append(L)
            if L.get("day"):
                d = date.fromisoformat(L["day"])
                for i, s in enumerate(starts):
                    if s <= d < s + timedelta(days=7):
                        weekly[i][0] += 1
                        weekly[i][1] += 1 if f else 0
        n = len(ls)
        rates = [round(100 * b / a) if a else None for a, b in weekly]
        known = [r for r in rates[:-1] if r is not None]
        trend = ""
        if rates[-1] is not None and known:
            avg = sum(known) / len(known)
            trend = "worse" if rates[-1] >= avg + 10 else "better" if rates[-1] <= avg - 10 else ""
        repeat = [k for k, c in per.most_common() if c >= min_repeat]
        share = {k: round(100 * c / n) for k, c in per.items()} if n else {}
        status = ("Retrain now" if len(repeat) >= 2 or any(share.get(k, 0) >= 50 for k in repeat) else
                  "Coach" if repeat else "Watch" if per else "On track")
        people.append(dict(fa=fa, lamps=n, per=dict(per), share=share, repeat=repeat, status=status, weekly=rates, trend=trend,
                           retrain=[RETRAIN[k] for k in repeat], links={k: [x["id"] for x in v][:12] for k, v in lamps.items()},
                           with_mistakes=sum(1 for L in ls if findings(L, confirmed_only))))
    for p in people:          # a colleague who gets each repeat mistake right, for a field visit
        p["buddy"] = {}
        for k in p["repeat"]:
            good = [q for q in people if q["fa"] != p["fa"] and q["lamps"] >= 5 and q["share"].get(k, 0) <= 5]
            if good:
                p["buddy"][k] = max(good, key=lambda q: q["lamps"])["fa"]
    team = [k for k, _ in MISTAKES if people and sum(1 for p in people if k in p["repeat"]) * 2 >= len(people) and
            any(k in p["repeat"] for p in people)]
    return dict(people=people, kinds=[k for k, _ in MISTAKES], team=team, weeks=[s.strftime("%d %b") for s in starts],
                confirmed_only=confirmed_only, min_repeat=min_repeat)


def mistakes_xlsx(m, items, confirmed_only=False):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Field assistant", "Lamps", "Lamps with a mistake", "Status", "Repeat mistakes", "What to retrain"])
    for p in m["people"]:
        ws.append([p["fa"], p["lamps"], p["with_mistakes"], p["status"], "; ".join(p["repeat"]), " ".join(p["retrain"])])
    ws2 = wb.create_sheet("Repeat mistakes")
    ws2.append(["Field assistant"] + m["kinds"])
    for p in m["people"]:
        ws2.append([p["fa"]] + [p["per"].get(k, 0) for k in m["kinds"]])
    ws3 = wb.create_sheet("Weekly trend")
    ws3.append(["Field assistant"] + [f"Week of {w} (% lamps with a mistake)" for w in m["weeks"]])
    for p in m["people"]:
        ws3.append([p["fa"]] + [r if r is not None else "" for r in p["weekly"]])
    ws4 = wb.create_sheet("Lamp detail")
    ws4.append(["Lamp", "Community", "Farmer group", "Field assistant", "Date", "Mistakes"])
    for L in items:
        f = findings(L, confirmed_only)
        if f:
            ws4.append([L["num"], L["comm"], L["group"], L["fa"], L.get("day") or "", "; ".join(sorted(f))])
    for s in wb.worksheets:
        for c in s[1]:
            c.font = Font(bold=True)
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = 22
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


# ------------------------------------------------------------------ learning: sure problems
SURE_MIN, SURE_SHARE = 30, 0.95
ALWAYS_SURE = {"photo_missing", "lamp_blank", "pin_missing"}


def sure_codes(learned):
    """Checks reviewers confirm 95% of the time over 30 decisions, plus a missing photo, number or pin."""
    out = set(ALWAYS_SURE)
    for code, (cf, cl) in learned.items():
        if cf + cl >= SURE_MIN and cf / (cf + cl) >= SURE_SHARE:
            out.add(code)
    return out


def learning_rows(learned, titles):
    rows = []
    for code, (cf, cl) in sorted(learned.items(), key=lambda kv: -(kv[1][0] + kv[1][1])):
        n = cf + cl
        rows.append(dict(code=code, title=titles(code), confirmed=cf, cleared=cl, n=n, share=round(100 * cf / n) if n else 0,
                         weight=round(2 * (cf + 1) / (cf + cl + 2), 2), sure=code in sure_codes(learned)))
    return rows


def is_sure(L, codes):
    return L["stage"] in ("none", "draft") and any(a["code"] in codes and a["dec"] != "cleared" for a in L["alerts"])


def spot_check(ids, every=20, seed=None):
    """Keep one in twenty back for a reviewer to open by hand. Returns (to send, kept)."""
    ids = list(ids)
    if len(ids) < every:
        return ids, []
    rnd = random.Random(seed)
    kept = set(rnd.sample(ids, max(1, len(ids) // every)))
    return [i for i in ids if i not in kept], sorted(kept)


# ------------------------------------------------------------------ workload
def assignments(D, project=None):
    rows = D.q("select * from assign" + (" where project=?" if project else ""), *([project] if project else []))
    return {(r["project"], r["grp"]): r["username"] for r in rows}


def workload(items, assign, reviewers):
    groups = defaultdict(lambda: dict(lamps=0, todo=0, submitted=0))
    for L in items:
        g = groups[(L["proj"], L["group"])]
        g["lamps"] += 1
        g["todo"] += L["stage"] in ("none", "draft", "returned")
        g["submitted"] += L["stage"] == "submitted"
    rows = [dict(project=p, group=g, who=assign.get((p, g), ""), **v) for (p, g), v in sorted(groups.items())]
    load = Counter()
    for r in rows:
        if r["who"]:
            load[r["who"]] += r["todo"]
    people = [dict(username=u["username"], name=u["display_name"], todo=load.get(u["username"], 0)) for u in reviewers]
    return rows, people


def even_out(rows, reviewers):
    """Give each unassigned group to the reviewer with the least to review. Returns [(project, group, username)]."""
    if not reviewers:
        return []
    load = Counter({u: 0 for u in reviewers})
    for r in rows:
        if r["who"] in load:
            load[r["who"]] += r["todo"]
    out = []
    for r in sorted([r for r in rows if not r["who"] and r["todo"]], key=lambda r: -r["todo"]):
        u = min(load, key=lambda k: (load[k], k))
        load[u] += r["todo"]
        out.append((r["project"], r["group"], u))
    return out


# ------------------------------------------------------------------ daily status export
STATUS_DEFAULT = {"approved": "Verified", "submitted": "Awaiting final approval", "returned": "Returned for correction",
                  "hold": "On hold: problem found", "pending": "Not reviewed yet", "inactive": "Inactive"}
COLUMNS = ["Lamp number", "Farmer", "Household", "Community", "Farmer group", "Field assistant", "Date captured", "Date installed",
           "Status", "Reason", "Project"]


def one_each(ls):
    """One record per lamp, in the order given: the furthest on of a lamp captured twice. A record with no number stays."""
    rank = {"approved": 0, "submitted": 1, "returned": 2}
    best = {}
    for L in ls:
        k = (L["proj"], L["n"]) if L.get("n") is not None else L["id"]
        r = (bool(L.get("_inactive")), rank.get(L["stage"], 3))
        if k not in best or r < best[k][0]:
            best[k] = (r, L)
    keep = {id(L) for _, L in best.values()}
    return [L for L in ls if id(L) in keep]


def status_rows(items, inactive, names, installed):
    names = dict(STATUS_DEFAULT, **(names or {}))
    out = []
    for L in one_each(items + [dict(x, _inactive=True) for x in inactive]):
        if L.get("_inactive"):
            k, why = "inactive", L.get("inactive_why", "")
        elif L["stage"] == "approved":
            k, why = "approved", ""
        elif L["stage"] == "submitted":
            k, why = "submitted", ""
        elif L["stage"] == "returned":
            k, why = "returned", L.get("comment") or ""
        elif L["st"] == "flag":
            k, why = "hold", L["issue"][1] if L.get("issue") else ""
        else:
            k, why = "pending", ""
        inst = installed.get((L["proj"], str(L.get("n")))) or ""
        out.append([L["num"], L.get("farmer", ""), L.get("household", ""), L["comm"], L["group"], L["fa"], L.get("day") or "",
                    inst, names[k], why, L.get("pname") or L["proj"]])
    return out


def status_file(rows, ext, verified=STATUS_DEFAULT["approved"]):
    if ext == "csv":
        bio = io.StringIO()
        w = csv.writer(bio)
        w.writerow(COLUMNS)
        w.writerows(rows)
        return bio.getvalue().encode("utf-8-sig"), "text/csv"
    if ext == "json":
        summary = Counter(r[8] for r in rows)
        doc = dict(made=now(), lamps=len(rows), by_status=dict(summary), rows=[dict(zip(COLUMNS, r)) for r in rows])
        return json.dumps(doc, indent=1).encode("utf-8"), "application/json"
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Lamp status"
    ws.append(COLUMNS)
    for r in rows:
        ws.append(r)
    s = wb.create_sheet("Summary")
    s.append(["By status", "Lamps"])
    for k, n in Counter(r[8] for r in rows).most_common():
        s.append([k, n])
    s.append([])
    s.append(["Farmer group", "Lamps", "Verified"])
    by_g = defaultdict(lambda: [0, 0])
    for r in rows:
        by_g[r[4]][0] += 1
        by_g[r[4]][1] += 1 if r[8] == verified else 0
    for g, (n, v) in sorted(by_g.items()):
        s.append([g, n, v])
    s.append([])
    s.append(["Field assistant", "Lamps"])
    for fa, n in Counter(r[5] for r in rows).most_common():
        s.append([fa, n])
    for sh in wb.worksheets:
        for c in sh[1]:
            c.font = Font(bold=True)
        for col in sh.columns:
            sh.column_dimensions[col[0].column_letter].width = 20
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ------------------------------------------------------------------ contact directory
ROLES = ("Field coordinator", "Field assistant", "Program coordinator", "Manager", "Supplier", "Funder")
CONTACT_COLS = ["Name", "Email", "Role", "Farmer groups covered", "Program", "Phone"]


def contacts(D):
    return D.q("select * from contacts order by role, name")


def add_contact(D, name, email, role, groups, program="", phone=""):
    email = (email or "").strip().lower()
    if "@" not in email or " " in email:
        raise ValueError("Give a full email address.")
    if role not in ROLES:
        raise ValueError("Pick a role.")
    gl = "; ".join(g.strip() for g in str(groups or "").replace(",", ";").split(";") if g.strip())
    D.run("insert or replace into contacts(email,name,role,groups,program,phone,active,at) values(?,?,?,?,?,?,1,?)",
          email, (name or "").strip() or email, role, gl, (program or "").strip(), str(phone or "").strip(), now())
    return email


def read_contacts(D, data):
    """Load the Excel template. Returns (added, problems)."""
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return 0, ["The sheet is empty."]
    head = [str(h or "").strip().lower() for h in rows[0]]

    def col(*names):
        for n in names:
            if n in head:
                return head.index(n)
        return None
    ix = {k: col(*v) for k, v in dict(name=("name",), email=("email", "e-mail"), role=("role",),
                                     groups=("farmer groups covered", "farmer group", "groups"), program=("program",), phone=("phone",)).items()}
    if ix["email"] is None:
        return 0, ["No Email column. Use the template."]
    n, problems = 0, []
    for i, r in enumerate(rows[1:], start=2):
        def g(k):
            return r[ix[k]] if ix[k] is not None and ix[k] < len(r) and r[ix[k]] is not None else ""
        if not g("email"):
            continue
        role = str(g("role")).strip() or "Field coordinator"
        role = next((x for x in ROLES if x.lower() == role.lower()), role)
        try:
            add_contact(D, g("name"), g("email"), role, g("groups"), g("program"), g("phone"))
            n += 1
        except ValueError as e:
            problems.append(f"Row {i}: {e}")
    return n, problems


def template_xlsx():
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Contacts"
    ws.append(CONTACT_COLS)
    ws.append(["Example Name", "name@example.com", "Field coordinator", "Group A; Group B", "", ""])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 26
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def recipients(D, group):
    """(to, cc) for an email about one farmer group: its field coordinators, copied to its program coordinators
    and the managers. Empty when the directory has nobody for it."""
    to, cc = [], []
    for c in D.q("select * from contacts where active=1"):
        gs = [g.strip().lower() for g in (c["groups"] or "").split(";") if g.strip()]
        covers = (group or "").lower() in gs or (not gs and c["role"] == "Manager")
        if not covers:
            continue
        if c["role"] == "Field coordinator":
            to.append(c["email"])
        elif c["role"] in ("Program coordinator", "Manager"):
            cc.append(c["email"])
    return ", ".join(to), ", ".join(cc)
