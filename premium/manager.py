"""The manager's report pages: Dashboard, Installation, Errors, Monitoring and Repairs.

figures() runs once, when the admin publishes: it writes down every lamp, error, visit and repair with its date, farmer
group and community, from the same W and D the working pages use. No pins and no photos are in it.

Everything a manager sees is then counted from that file. Every number on a page is len() or a sum of the rows that
rows() gives, and opening the number shows those same rows, so a number and its list can never differ.

Dates: a lamp counts in the month it was captured, reviewed (last decision) or approved; an error in the month its lamp
was captured; a visit in the month of the visit; a repair in the month of the visit that found it. A record with no date
counts "To date" only and the page says so. A month is never guessed.
"""
from collections import Counter
from urllib.parse import urlencode

from .db import parse_day
from .monitor import SLABEL, STATES
from .work import at_home

PROBLEM = ("dim", "faulty", "damaged")
GONE = ("stolen", "removed", "missing")
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
PAGES = [("dashboard", "Dashboard", "home"), ("installation", "Installation", "lamp"), ("errors", "Errors", "alert"),
         ("monitoring", "Monitoring", "chart"), ("repairs", "Repairs", "flag")]
OLD_DAYS = 14
FAR = ("none", "draft", "returned", "submitted", "approved")


# ------------------------------------------------------------------ written down when the admin publishes
def figures(W, D, info, project="solar"):
    items, _ = W.items(project)
    w = W.workspace(project)
    mon = W.monitoring(project, items, w["comms"])
    stages = D.stages()
    today = W.today()

    def day(v):
        d = parse_day(str(v or "")[:10])
        return d.isoformat() if d else ""
    homed = sorted(at_home(items), key=lambda L: (L["stage"] != "approved", not L["released"], L["dt"] or "9", L["id"]))
    lamps_, by_key, key_of = [], {}, {}
    for L in homed:
        k = str(L["n"]) if L["n"] is not None else "?" + L["id"]
        if k in by_key:
            x = by_key[k]
            if L["day"] and (not x["cap"] or L["day"] < x["cap"]):
                x["cap"] = L["day"]
        else:
            r = stages.get(L["id"]) or {}
            x = by_key[k] = dict(key=L["id"], num=L["num"], known=L["n"] is not None, farmer=L.get("farmer") or "", comm=L["comm"], group=L["group"], fa=L["fa"] or "",
                                 cap=L["day"], stage=L["stage"], at=day(r.get("at")) if L["stage"] != "none" else "", held=not L["released"])
            lamps_.append(x)
        key_of[L["id"]] = x["key"]
    for L in items:                         # a number typed in two communities: its other record belongs to the same lamp
        if L["id"] not in key_of and L["n"] is not None and str(L["n"]) in by_key:
            key_of[L["id"]] = by_key[str(L["n"])]["key"]
        x = by_key.get(str(L["n"])) if L["n"] is not None else None
        if x and FAR.index(L["stage"]) > FAR.index(x["stage"]):     # captured twice: the lamp is as far as its furthest record
            x.update(stage=L["stage"], at=day((stages.get(L["id"]) or {}).get("at")))
    errors, seen = [], set()
    for L in items:
        if not L["released"] or L["id"] not in key_of:
            continue
        for a in L["alerts"]:
            e = dict(lamp=key_of[L["id"]], title=a["title"], sev=a["sev"], text=a["text"], open=a["dec"] != "cleared" and L["stage"] != "approved")
            sig = (e["lamp"], e["title"], e["text"])
            if sig not in seen:
                seen.add(sig)
                errors.append(e)
    inst = {k: L for k, L in mon["by_num"].items()}
    visits = []
    for k, h in mon["hist"].items():
        for rk, v in h["visits"].items():
            if rk in mon["rkeys"]:
                visits.append(dict(lamp=by_key[k]["key"], round=rk, state=v["state"] or "", day=day(v["at"]), fa=v["fa"] or "",
                                   why=" · ".join(x for x in (v["damage"], v["feedback"]) if x)))
    vday = {v["id"]: day(v["at"]) for v in D.visits(project)}
    repairs = []
    for i in mon["issues"]:
        L = by_key.get(str(i["lamp"]))
        d = vday.get(i["visit"]) or day(i["opened"])
        repairs.append(dict(lamp=L["key"] if L else "", num=i["lamp"], comm=L["comm"] if L else "", group=L["group"] if L else "", problem=i["problem"] or "Repair",
                            state=i["state"] or "", stage=i["stage"], owner=i["owner"] or "", day=d, closed=day(i["updated"]) if i["stage"] == "Closed" else "",
                            age=(today - parse_day(d)).days if d else None))
    got = Counter(x["comm"] for x in lamps_ if x["known"])
    alloc = [dict(comm=c.name, group=c.group or "Unassigned", state=c.state_name or "", lamps=c.lamps, got=min(c.lamps, got[c.name]),
                  left=max(0, c.lamps - got[c.name])) for c in w["comms"]]
    late = {f["comm"]: f["due"] for f in mon["fus"] if f["late"]}
    return dict(info={k: info[k] for k in ("id", "at", "by", "day")}, project=(D.project(project) or {}).get("name", "Solar Light"), lamps=lamps_, errors=errors,
                alloc=alloc, visits=visits, repairs=repairs, late=late, installed=[by_key[k]["key"] for k in inst],
                rounds=[dict(key=r["key"], short=r["short"], status=r["status"], when=r["when"]) for r in mon["rounds"] if r["key"] != "inst"],
                current=mon["cur"]["key"] if mon["cur"]["key"] != "inst" else (mon["rkeys"][0] if mon["rkeys"] else ""))


def totals(fig):
    """The few totals shown in Settings, in the list of published copies."""
    f = Filter(fig, {"year": "", "month": ""})
    return dict(captured=count(fig, f, "cap", True), approved=count(fig, f, "app", True), errors=count(fig, f, "err:open", True), visited=count(fig, f, "seen", True))


# ------------------------------------------------------------------ the filters at the top of every page
def _num(s):
    return s.isascii() and s.isdecimal() and len(s) <= 4


class Filter:
    """Year, month, farmer group and community, from the page's address. They go along with every link."""
    def __init__(self, fig, args):
        pub = parse_day(fig["info"]["day"])
        self.year = args.get("year", str(pub.year))
        self.month = args.get("month", str(pub.month))
        if not (_num(self.year) and 2000 <= int(self.year) <= 2100):
            self.year = ""
        if not (_num(self.month) and 1 <= int(self.month) <= 12) or not self.year:
            self.month = ""
        groups = {x["group"] for x in fig["alloc"]} | {x["group"] for x in fig["lamps"]}
        comms = {x["comm"]: x["group"] for x in fig["lamps"]}
        comms.update({x["comm"]: x["group"] for x in fig["alloc"]})
        self.group = args.get("group", "") if args.get("group", "") in groups else ""
        self.copy = args.get("copy", "")                 # an older copy, opened from a question: it goes along with every link
        self.comm = args.get("comm", "") if args.get("comm", "") in comms else ""
        if self.group and self.comm and comms[self.comm] != self.group:
            self.comm = ""
        self.groups = sorted(groups)
        self.comms = sorted(c for c, g in comms.items() if not self.group or g == self.group)
        days = [x["cap"] for x in fig["lamps"]] + [x["at"] for x in fig["lamps"]] + [x["day"] for x in fig["visits"]] + [x["day"] for x in fig["repairs"]]
        self.years = sorted({d[:4] for d in days if d} | {str(pub.year)}, reverse=True)
        self.default = (str(pub.year), str(pub.month))

    def args(self, **more):
        out = dict(year=self.year, month=self.month, group=self.group, comm=self.comm, copy=self.copy)
        out = {k: v for k, v in out.items() if v or k in ("year", "month")}
        out.update({k: v for k, v in more.items() if v not in (None, "", False)})
        return out

    def url(self, page, **more):
        return f"/m/{page}?" + urlencode(self.args(**more))

    def period(self):
        if not self.year:
            return "All years"
        return f"{MONTHS[int(self.month) - 1]} {self.year}" if self.month else self.year

    def words(self):
        return ", ".join([self.period(), self.group or "all groups"] + ([self.comm] if self.comm else []))

    def when(self, day, todate):
        if todate or not self.year:
            return True
        return bool(day) and day[:4] == self.year and (not self.month or int(day[5:7]) == int(self.month))

    def where(self, x):
        return (not self.group or x["group"] == self.group) and (not self.comm or x["comm"] == self.comm)


# ------------------------------------------------------------------ the records behind a number
LAMP_COLS = [("num", "Lamp"), ("farmer", "Farmer"), ("comm", "Community"), ("group", "Farmer group"), ("fa", "Captured by")]
STAGE = {"none": "Not reviewed", "draft": "Reviewed", "submitted": "Waiting for final approval", "approved": "Final approved", "returned": "Returned"}


def rows(fig, f, what, todate=False, comm="", group=""):
    """The records of one number: (title, [(key, heading)], [row]). A row's "w" is how many lamps it stands for (1 unless
    the row is a community). comm and group narrow it to one line of a table."""
    kind, _, arg = what.partition(":")
    L = {x["key"]: x for x in fig["lamps"]}

    def ok(x):
        return f.where(x) and (not comm or x["comm"] == comm) and (not group or x["group"] == group)
    lamps_ = [x for x in fig["lamps"] if ok(x)]
    out = []
    if kind in ("alloc", "covered", "nocap"):
        col, name = {"alloc": ("lamps", "Allocated"), "covered": ("got", "Allocated and captured"), "nocap": ("left", "Not captured yet")}[kind]
        return name, [("comm", "Community"), ("group", "Farmer group"), ("lamps", "Allocated"), ("got", "Captured"), ("left", "Not captured yet")], \
            [dict(a, w=a[col]) for a in fig["alloc"] if ok(a) and a[col]]
    if kind in ("cap", "rev", "app", "wait", "sub", "look", "nodate"):
        title, pick, day = {
            "cap": ("Captured", lambda x: x["known"], "cap"),
            "rev": ("Reviewed", lambda x: x["stage"] != "none", "at"),
            "app": ("Final approved", lambda x: x["stage"] == "approved", "at"),
            "wait": ("Waiting for a decision", lambda x: x["stage"] != "approved", "cap"),
            "sub": ("Waiting for final approval", lambda x: x["stage"] == "submitted", "cap"),
            "look": ("Still in review", lambda x: x["stage"] not in ("approved", "submitted"), "cap"),
            "nodate": ("No capture date", lambda x: not x["cap"], "cap")}[kind]
        out = [dict(x, w=1, stage=STAGE.get(x["stage"], x["stage"])) for x in lamps_ if pick(x) and f.when(x[day], todate)]
        return title, LAMP_COLS + [("cap", "Captured on"), ("stage", "Stage"), ("at", "Last decision")], out
    if kind == "err":
        part, _, title = arg.partition(":")
        for e in fig["errors"]:
            x = L.get(e["lamp"])
            if not x or not ok(x) or (title and e["title"] != title) or not f.when(x["cap"], todate):
                continue
            if (part in ("open", "held") and not e["open"]) or (part == "settled" and e["open"]):
                continue
            out.append(dict(x, w=1, title=e["title"], sev=e["sev"], text=e["text"], state="Open" if e["open"] else "Settled"))
        if part in ("lamps", "held"):                             # lamps, not errors: each lamp once
            once_ = {}
            for r in out:
                once_.setdefault(r["key"], r)
            out = list(once_.values())
        name = (title or "All errors") + {"open": ", still open", "settled": ", settled", "held": ", lamps held up", "lamps": ", lamps affected"}.get(part, "")
        return name, LAMP_COLS + [("cap", "Captured on")] + ([] if title else [("title", "Error")]) + [("text", "What was found"), ("state", "State")], out
    if kind in ("inst", "seen", "st", "left", "late"):
        rk, _, state = arg.partition(":")
        rk = rk or fig["current"]
        last = {v["lamp"]: v for v in fig["visits"] if v["round"] == rk}
        inst = [L[k] for k in fig["installed"] if k in L and ok(L[k])]
        cols = LAMP_COLS[:4]
        rn = next((r["short"] for r in fig["rounds"] if r["key"] == rk), "")
        if kind == "inst":
            return "Installed", LAMP_COLS + [("cap", "Captured on")], [dict(x, w=1) for x in inst]
        if kind in ("left", "late"):
            pick = [x for x in inst if x["key"] not in last and (kind == "left" or x["comm"] in fig["late"])]
            return ("Still to visit" if kind == "left" else "Follow-up visits late") + (f", {rn}" if rn else ""), LAMP_COLS + [("cap", "Captured on")], [dict(x, w=1) for x in pick]
        want = {"problem": PROBLEM, "gone": GONE}.get(state, (state,))
        for x in inst:
            v = last.get(x["key"])
            if v and f.when(v["day"], todate) and (kind == "seen" or v["state"] in want):
                out.append(dict(x, w=1, day=v["day"], state=SLABEL.get(v["state"], "Not said"), by=v["fa"], why=v["why"]))
        name = {"problem": "With a problem", "gone": "Gone"}.get(state) or SLABEL.get(state) or "Lamps visited"
        return f"{name}, {rn}" if rn else name, cols + [("day", "Visited on"), ("by", "Visited by"), ("state", "State"), ("why", "What was said")], out
    if kind == "rep":
        part, _, title = arg.partition(":")
        for r in fig["repairs"]:
            if not ok(r) or (title and r["problem"] != title) or not f.when(r["day"], todate):
                continue
            if (part == "closed" and r["stage"] != "Closed") or (part in ("open", "old") and r["stage"] == "Closed") or (part == "old" and (r["age"] or 0) <= OLD_DAYS):
                continue
            out.append(dict(r, w=1, key=r["lamp"]))
        if part == "lamps":
            once_ = {}
            for r in out:
                once_.setdefault(r["num"], r)
            out = list(once_.values())
        name = (title or "Repairs") + {"closed": ", closed", "open": ", still open", "old": f", open more than {OLD_DAYS} days", "lamps": ", lamps affected"}.get(part, "")
        return name, [("num", "Lamp"), ("comm", "Community"), ("group", "Farmer group"), ("problem", "Problem"), ("day", "Found on"), ("owner", "With"), ("stage", "State")], out
    return None, [], []


def count(fig, f, what, todate=False, comm="", group=""):
    return sum(r["w"] for r in rows(fig, f, what, todate, comm, group)[2])


# ------------------------------------------------------------------ the pages
def _pct(a, b):
    return f"{round(100 * a / b)}%" if b else ""


def _s(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


class Page:
    """What one page shows: cards, tables and notes. n() makes a number that opens its records."""
    def __init__(self, fig, f, name):
        self.fig, self.f, self.name = fig, f, name
        self.cards, self.tables, self.notes, self.chart = [], [], [], None

    def n(self, what, todate=False, comm="", group=""):
        k = count(self.fig, self.f, what, todate, comm, group)
        return dict(n=k, url=self.f.url(self.name, open=what, todate="1" if todate else "", oc=comm, og=group) + "#records")

    def card(self, label, big, *small, tone="", row=0):
        self.cards.append(dict(label=label, big=big, small=small, tone=tone, row=row))

    def table(self, title, icon, head, lines, note="", foot=""):
        self.tables.append(dict(title=title, icon=icon, head=head, lines=lines, note=note, foot=foot))


def _undated(p, what="cap"):
    n = count(p.fig, p.f, "nodate", True)
    if n:
        p.notes.append(f"{_s(n, 'lamp')} {'has' if n == 1 else 'have'} no capture date. {'It counts' if n == 1 else 'They count'} in \"To date\" only, never in a month.")


def _errors(p):
    sevs = {}
    for e in p.fig["errors"]:
        if p.f.where(next((x for x in p.fig["lamps"] if x["key"] == e["lamp"]), dict(group=None, comm=None))):
            sevs.setdefault(e["title"], e["sev"])
            if ["Low", "Medium", "High"].index(e["sev"]) > ["Low", "Medium", "High"].index(sevs[e["title"]]):
                sevs[e["title"]] = e["sev"]
    return sorted(sevs.items(), key=lambda kv: -count(p.fig, p.f, "err::" + kv[0], True))


def build(fig, f, name):
    p = Page(fig, f, name)
    n = p.n
    cur = fig["current"]
    rn = next((r["short"] for r in fig["rounds"] if r["key"] == cur), "")
    groups = [g for g in f.groups if not f.group or g == f.group]
    if f.comm:
        groups = [g for g in groups if any(x["comm"] == f.comm and x["group"] == g for x in fig["lamps"] + fig["alloc"])]
    comms = [f.comm] if f.comm else f.comms
    gof = {x["comm"]: x["group"] for x in fig["lamps"]}
    gof.update({x["comm"]: x["group"] for x in fig["alloc"]})
    if name == "dashboard":
        al, cov, cap = n("alloc", True), n("covered", True), n("cap", True)
        extra = cap["n"] - cov["n"]
        p.card("Captured", n("cap"), "To date", cov, f"of {al['n']} allocated" + (f", {extra} more not in the allocation" if extra and al["n"] else ""), row="Installation")
        p.card("Final approved", n("app"), "To date", n("app", True), f"of {cap['n']} captured")
        p.card("Waiting for a decision", n("wait", True), "To date.", n("sub", True), "to approve,", n("look", True), "in review")
        p.card("Not captured yet", n("nocap", True), "To date. It has no month")
        seen, all_, work = n("seen"), n("seen", True), n("st::working")
        p.card("Lamps visited", seen, f"{rn} round:" if rn else "To date", all_, f"of {count(fig, f, 'inst')}", row="After installation")
        p.card("Working at last visit", work, f"{_pct(work['n'], seen['n'])} of the lamps visited" if seen["n"] else "No visits in this period", tone="good")
        p.card("Repairs reported", n("rep"), "To date", n("rep", True), ", of which", n("rep:open", True), "open")
        p.card("Follow-up visits late", n("late", True), n("left", True), "lamps still to visit")
        lines = [[g, n("alloc", True, group=g), n("cap", group=g), n("cap", True, group=g), n("app", group=g), n("app", True, group=g), n("err:lamps", True, group=g)] for g in groups]
        if len(lines) > 1:
            lines.append(["All groups", n("alloc", True), n("cap"), n("cap", True), n("app"), n("app", True), n("err:lamps", True)])
        p.table("By farmer group", "users", ["Farmer group", "Allocated", "Captured", "To date", "Approved", "To date", "With errors"], lines, f"{f.period()}, and to date")
        p.table("Errors by type", "alert", ["Error", "How serious", "To date"], [[t, dict(sev=s), n("err::" + t, True)] for t, s in _errors(p)[:6]], "To date", foot="errors")
        _undated(p)
    elif name == "installation":
        al, cap = n("alloc", True), n("cap", True)
        p.card("Allocated", al, f"{_s(len([a for a in fig['alloc'] if f.where(a)]), 'community').replace('communitys', 'communities')}. No month")
        p.card("Captured", n("cap"), "To date", cap, f"({_pct(count(fig, f, 'covered', True), al['n'])} of allocated)" if al["n"] else "")
        p.card("Reviewed", n("rev"), "To date", n("rev", True))
        p.card("Final approved", n("app"), "To date", n("app", True))
        p.card("Not captured yet", n("nocap", True), "To date")
        lines = [[c, gof.get(c, ""), n("alloc", True, comm=c), n("cap", comm=c), n("cap", True, comm=c), n("app", comm=c), n("app", True, comm=c), n("nocap", True, comm=c)] for c in comms]
        if len(lines) > 1:
            lines.append(["All communities", "", al, n("cap"), cap, n("app"), n("app", True), n("nocap", True)])
        p.table("By community", "map", ["Community", "Farmer group", "Allocated", "Captured", "To date", "Approved", "To date", "Not captured"], lines, "Press any number to see its lamps")
        p.chart = _chart(p)
        _undated(p)
        p.notes.append("Reviewed and approved lamps count in the month of the last decision.")
    elif name == "errors":
        lines = [[t, dict(sev=s), n("err::" + t), n("err::" + t, True), n("err:lamps:" + t, True), n("err:held:" + t, True), n("err:open:" + t, True), n("err:settled:" + t, True)]
                 for t, s in _errors(p)]
        if lines:
            lines.append(["All types", "", n("err"), n("err", True), n("err:lamps", True), n("err:held", True), n("err:open", True), n("err:settled", True)])
        p.table("Errors by type", "alert", ["Error", "How serious", f.period(), "To date", "Lamps affected", "Lamps held up", "Still open", "Settled"], lines, f"{f.period()}, and to date",
                foot="A lamp with two errors counts once under lamps in \"All types\"." if len(lines) > 2 else "")
        _undated(p)
    elif name == "monitoring":
        seen, work = n("seen"), n("st::working")
        inst = count(fig, f, "inst")
        p.card("Lamps visited", seen, "To date", n("seen", True), f"of {inst} installed")
        p.card("Working", work, f"{_pct(work['n'], seen['n'])} of the lamps visited" if seen["n"] else "No visits in this period", tone="good")
        c = {s: count(fig, f, "st::" + s) for s, *_ in STATES}
        p.card("With a problem", n("st::problem"), ", ".join(f"{c[s]} {SLABEL[s].lower()}" for s in PROBLEM))
        p.card("Gone", n("st::gone"), ", ".join(f"{c[s]} {SLABEL[s].lower()}" for s in GONE))
        p.card("Still to visit", n("left", True), n("late", True), "late")
        names = {"live": ("In progress", "warn"), "done": ("Done", "ok"), "planned": ("Not started", "")}
        p.table("By round", "calendar", ["Round", "Visited"] + [lbl for _, lbl, _ in STATES] + ["Not visited", "State"],
                [[r["short"], n("seen:" + r["key"], True)] + [n(f"st:{r['key']}:{s}", True) for s, *_ in STATES]
                 + [n("left:" + r["key"], True), dict(chip=names["live"] if r["status"] == "planned" and count(fig, f, "seen:" + r["key"], True) else names.get(r["status"], ("", "")))] for r in fig["rounds"]], "To date")
        lines = [[cm, gof.get(cm, ""), n("inst", True, comm=cm), n("seen", comm=cm), n("st::working", comm=cm), n("st::problem", comm=cm), n("st::gone", comm=cm), n("left", True, comm=cm)]
                 for cm in comms if count(fig, f, "inst", True, comm=cm)]
        p.table("By community", "map", ["Community", "Farmer group", "Installed", "Visited", "Working", "With a problem", "Gone", "Still to visit"], lines, f"{f.period()}, {rn} round" if rn else f.period())
        nd = sum(1 for v in fig["visits"] if not v["day"])
        if nd:
            p.notes.append(f"{_s(nd, 'visit')} {'has' if nd == 1 else 'have'} no date. {'It counts' if nd == 1 else 'They count'} in \"To date\" only, never in a month.")
    elif name == "repairs":
        p.card("Reported", n("rep"), "To date", n("rep", True))
        p.card("Closed", n("rep:closed"), "To date", n("rep:closed", True))
        p.card("Still open", n("rep:open"), "To date", n("rep:open", True))
        p.card(f"Open more than {OLD_DAYS} days", n("rep:old"), "To date", n("rep:old", True))
        kinds = sorted({r["problem"] for r in fig["repairs"] if f.where(r)}, key=lambda t: -count(fig, f, "rep::" + t, True))
        lines = [[t, n("rep::" + t), n("rep::" + t, True), n("rep:closed:" + t, True), n("rep:open:" + t, True), n("rep:lamps:" + t, True)] for t in kinds]
        if len(lines) > 1:
            lines.append(["All problems", n("rep"), n("rep", True), n("rep:closed", True), n("rep:open", True), n("rep:lamps", True)])
        p.table("By problem", "flag", ["Problem", "Reported", "To date", "Closed", "Still open", "Lamps affected"], lines, f"{f.period()}, and to date")
        p.notes.append("A repair counts in the month of the visit that found it.")
    return p


def _chart(p):
    """Captured and approved, the last six months up to the month chosen, and what has no date."""
    f, fig = p.f, p.fig
    y, m = int(f.year or f.default[0]), int(f.month or (f.default[1] if (f.year or f.default[0]) == f.default[0] else 12))
    bars = []
    for k in range(5, -1, -1):
        yy, mm = (y, m - k) if m - k > 0 else (y - 1, m - k + 12)
        g = Filter(fig, dict(year=str(yy), month=str(mm), group=f.group, comm=f.comm))
        bars.append(dict(label=f"{MONTHS[mm - 1][:3]}", year=yy, cap=count(fig, g, "cap"), app=count(fig, g, "app"),
                         cap_url=g.url(p.name, open="cap") + "#records", app_url=g.url(p.name, open="app") + "#records"))
    nd = count(fig, f, "nodate", True)
    bars.append(dict(label="No date", year="", cap=nd, app=0, cap_url=f.url(p.name, open="nodate", todate="1") + "#records", app_url=""))
    top = max([b["cap"] for b in bars] + [b["app"] for b in bars] + [1])
    return dict(bars=bars, top=top)


def opened(fig, f, what, todate, comm="", group=""):
    """The records card under a page when a number was pressed."""
    title, cols, rs = rows(fig, f, what, todate, comm, group)
    if title is None:
        return None
    n = sum(r["w"] for r in rs)
    unit = "repair" if what.startswith("rep") and ":lamps" not in what else "error" if what.startswith("err") and not any(x in what for x in (":lamps", ":held")) else "lamp"
    place = "".join(f", {x}" for x in (group, comm) if x)
    return dict(title=title + place, when="to date" if todate else f.period(), n=n, unit=_s(n, unit), cols=cols, rows=rs)


def lamp(fig, key):
    """Everything the copy holds about one lamp."""
    x = next((x for x in fig["lamps"] if x["key"] == key), None)
    if not x:
        return None
    rounds = {r["key"]: r["short"] for r in fig["rounds"]}
    return dict(x, stage=STAGE.get(x["stage"], x["stage"]), errors=[dict(e, state="Open" if e["open"] else "Settled") for e in fig["errors"] if e["lamp"] == key],
                visits=[dict(v, round=rounds.get(v["round"], ""), state=SLABEL.get(v["state"], "Not said")) for v in fig["visits"] if v["lamp"] == key],
                repairs=[r for r in fig["repairs"] if r["lamp"] == key])


def find(fig, q):
    """Lamps by number, farmer, community, farmer group or who captured them; and pages by name."""
    q = q.strip().lower()
    if not q:
        return [], []
    num = q.lstrip("0")
    hit = [dict(x, w=1, stage=STAGE.get(x["stage"], x["stage"])) for x in fig["lamps"]
           if q in " ".join((x["num"], x["farmer"], x["comm"], x["group"], x["fa"])).lower() or (num and x["num"].lstrip("0") == num)]
    return hit, [(k, t) for k, t, _ in PAGES if q in t.lower()]


def plain(v):
    """A cell for Excel. Text that would run as a formula is kept as text."""
    if isinstance(v, dict):
        return v.get("n", v.get("sev", (v.get("chip") or [""])[0]))
    return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v


def excel(p, op=None):
    """The page (or the opened records alone) as a workbook."""
    import io

    import openpyxl
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    head, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="851C66")
    i = p.fig["info"]

    def sheet(title, cols, lines, sub):
        ws = wb.create_sheet("".join(c for c in title if c not in "[]:*?/\\")[:30] or "Sheet")
        ws.append([f"{p.fig['project']}: {title}"])
        ws["A1"].font = Font(bold=True, size=14, color="851C66")
        ws.append([sub])
        ws.append([f"Figures as of {i['at']}, published by {i['by']}"])
        ws.append([])
        ws.append(cols)
        for c in ws[5]:
            c.font, c.fill = head, fill
        for ln in lines:
            ws.append([plain(v) for v in ln])
        for k in range(1, len(cols) + 1):
            ws.column_dimensions[get_column_letter(k)].width = min(60, max([12] + [len(str(r[k - 1].value or "")) + 2 for r in ws.iter_rows(min_row=5) if len(r) >= k]))
        ws.freeze_panes = "A6"
    if op:
        sheet("Records", [h for _, h in op["cols"]], [[r.get(k, "") for k, _ in op["cols"]] for r in op["rows"]], f"{op['title']}, {op['when']}: {op['unit']}. {p.f.words()}")
    else:
        cards = [[c["label"], c["big"]["n"], " ".join(str(s["n"]) if isinstance(s, dict) else str(s) for s in c["small"])] for c in p.cards]
        if cards:
            sheet("Totals", ["Figure", p.f.period(), "More"], cards, p.f.words())
        for t in p.tables:
            sheet(t["title"], t["head"], t["lines"], p.f.words())
        if p.notes:
            sheet("Notes", ["Note"], [[x] for x in p.notes], p.f.words())
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
