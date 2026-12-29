"""What one page load shows: every screen's numbers and lists, for all projects."""
import json
from collections import Counter, defaultdict
from datetime import date, datetime

from markupsafe import escape

from solar import ocr

from . import db as dbm
from . import mapsvg
from . import monitor as mon_mod
from .work import CHECKS, EXTRA_CHECKS, at_home, fmt_day, lamps, once

FEATS = [dict(id="F1", name="Zoomable number cut-out", what="See the exact part of the photo the reader used, zoom in, and read it again.", go="lamp"),
         dict(id="F2", name="Side-by-side photos", what="Put this lamp's photos next to the nearest lamp's, to spot a reused photo by eye.", go="lamp"),
         dict(id="F3", name="Photo timeline", what="When each photo was taken, saved and changed, in the tamper check.", go="lamp"),
         dict(id="F4", name="Pins for lamps not captured yet", what="Faint pins at the community for allocated lamps with no capture.", go="map"),
         dict(id="F5", name="Route replay", what="Play a field assistant's day pin by pin, to see impossible jumps.", go="map"),
         dict(id="F6", name="Lamps per day", what="A small chart of captures per day on the dashboard.", go="dash"),
         dict(id="F7", name="A switch for every check, and a no-pole check", what="Turn any check on or off in Settings; flags a photo with no pole in it (R17 and R24).", go="settings"),
         dict(id="F8", name="Sealed proof archive", what="Each approved lamp sealed with its photos and history, with an integrity check (R29).", go="archive")]

PAGES = {"dash": ["dash", "Dashboard", None], "queue": ["review", "Review queue", "Review"], "final": ["review", "Final approval", "Review"],
         "just": ["review", "Justifications", "Review"], "lamp": ["review", "Lamp", "Review"],
         "uploads": ["uploads", "Uploaded files", "SW Maps uploads"], "ucheck": ["uploads", "Upload check", "SW Maps uploads"],
         "sendback": ["uploads", "Send back for correction", "SW Maps uploads"], "alloc": ["alloc", "Lamp allocation", "Field"],
         "map": ["map", "Lamp map", "Field"], "lprof": ["lprof", "Lamp profile", "Field"], "packs": ["packs", "Group packs & email", "Reports and proof"],
         "emails": ["emails", "Emails", "Reports and proof"], "vpack": ["vpack", "Community proof packs", "Reports and proof"],
         "archive": ["archive", "Proof archive", "Reports and proof"], "audit": ["audit", "Audit trail", "Reports and proof"],
         "settings": ["settings", "Settings", "Setup"], "users": ["users", "Users", "Setup"], "engines": ["engines", "Engines", "Setup"],
         "golive": ["golive", "Before going live", "Setup"], "team": ["team", "Team sharing", "Setup"], "backups": ["backups", "Backups", "Setup"],
         "trouble": ["trouble", "Troubleshooting", "Setup"], "workload": ["workload", "Workload", "Review"],
         "mistakes": ["mistakes", "Repeat mistakes", "Reports and proof"], "scorecard": ["scorecard", "Enumerator scorecard", "Reports and proof"],
         "teams": ["teams", "Trainers and groups", "Installation report"], "learning": ["learning", "Learning", "Reports and proof"],
         "contacts": ["contacts", "Contact directory", "Reports and proof"], "feedback": ["feedback", "Farmer feedback", "Project monitoring"], "project": ["project", "Project overview", "Project monitoring"],
         "rounds": ["rounds", "Monitoring rounds", "Project monitoring"], "survey": ["rounds", "Monitoring survey", "Project monitoring"],
         "follow": ["follow", "Follow-up visits", "Project monitoring"], "missues": ["missues", "Monitoring issues", "Project monitoring"],
         "reports": ["reports", "Reports", "Project monitoring"], "projects": ["projects", "All projects", "Projects"],
         "addproj": ["addproj", "Add project", "Projects"], "template": ["template", "Templates and fields", "Projects"],
         "arch": ["arch", "How the app works", "Setup"], "issues": ["issues", "Issue box", "Reports and proof"], "whatsnew": ["dash", "What's new", None]}


# The side menu, as in the prepaid card app: a slim rail of icons that opens when the mouse is over it, in sections
# that follow the work (installation report, first-year monitoring, field team, reports and proof, setup). Each
# entry is one task; its tabs are only the steps of that task (never more than four), so what opens what is clear.
GROUPS = [
    dict(key="home", go="dash", label="Home", icon="home", tabs=[]),
    dict(key="alloc", go="alloc", label="Allocation", icon="lamp", section="Installation report", tabs=[("alloc", "Lamp allocation", "lamp", None)]),
    dict(key="uploads", go="uploads", label="SW Maps uploads", icon="upload",
         tabs=[("uploads", "Upload exports", "upload", None), ("ucheck", "Upload check", "flag", "held"), ("sendback", "Send back for correction", "left", None)]),
    dict(key="review", go="queue", label="Review", icon="list",
         tabs=[("queue", "Review queue", "list", "review"), ("just", "Justifications", "refresh", None), ("final", "Final approval", "check", None)]),
    dict(key="lamps", go="map", label="Lamp map", icon="map", tabs=[("map", "Lamp map", "map", None), ("lprof", "Lamp profiles", "lamp", None)]),
    dict(key="monitor", go="project", label="Monitoring", icon="chart", section="First-year monitoring",
         tabs=[("project", "Overview", "chart", None), ("rounds", "Rounds and surveys", "refresh", None)]),
    dict(key="follow", go="follow", label="Follow-up visits", icon="calendar", tabs=[("follow", "Follow-up visits", "calendar", "follow")]),
    dict(key="repairs", go="missues", label="Repairs", icon="flag", tabs=[("missues", "Repairs", "flag", "missues")]),
    dict(key="feedback", go="feedback", label="Farmer feedback", icon="doc", tabs=[("feedback", "Farmer feedback", "doc", None)]),
    dict(key="workload", go="workload", label="Reviewer workload", icon="users", section="Field team", tabs=[("workload", "Reviewer workload", "users", None)]),
    dict(key="trainers", go="teams", label="Trainers and groups", icon="route", tabs=[("teams", "Trainers and groups", "route", None)]),
    dict(key="quality", go="scorecard", label="Enumerator quality", icon="alert",
         tabs=[("scorecard", "Scorecards", "chart", None), ("mistakes", "Repeat mistakes", "alert", None)]),
    dict(key="contacts", go="contacts", label="Contacts", icon="book", tabs=[("contacts", "Contact directory", "book", None)]),
    dict(key="reports", go="reports", label="Reports", icon="doc", section="Reports and proof", tabs=[("reports", "Reports", "doc", None)]),
    dict(key="packs", go="vpack", label="Proof packs", icon="download",
         tabs=[("vpack", "Community proof packs", "download", None), ("packs", "Group packs", "mail", None)]),
    dict(key="emails", go="emails", label="Emails", icon="mail", tabs=[("emails", "Emails", "mail", "emails")]),
    dict(key="archive", go="archive", label="Proof archive", icon="archive", tabs=[("archive", "Proof archive", "archive", None), ("audit", "Audit trail", "shield", None)]),
    dict(key="issues", go="issues", label="Issue box", icon="chat", tabs=[("issues", "Issue box", "chat", "issues")]),      # admin, and super admin as "My questions"
    dict(key="projects", go="projects", label="Projects", icon="layers", section="Setup",
         tabs=[("projects", "All projects", "layers", None), ("addproj", "Add project", "plus", None), ("template", "Templates and fields", "upload", None)]),
    dict(key="users", go="users", label="Users", icon="users", tabs=[("users", "Users", "users", None)]),
    dict(key="settings", go="settings", label="Settings", icon="gear",
         tabs=[("settings", "Settings", "gear", None), ("learning", "Learning", "brain", None), ("engines", "Engines", "hash", "engines"), ("team", "Team sharing", "layers", None)]),
    dict(key="backups", go="backups", label="Backups", icon="save", tabs=[("backups", "Backups", "save", None), ("golive", "Before going live", "alert", None)]),
    dict(key="help", go="whatsnew", label="Help", icon="info",
         tabs=[("whatsnew", "What's new", "info", None), ("arch", "How the app works", "doc", None), ("trouble", "Troubleshooting", "info", None)]),
]
# the section each page belongs to, for the breadcrumbs: Solar Light > section > task > page
_sect = None
for _g in GROUPS:
    _sect = _g.get("section") or _sect if _g["key"] != "home" else None
    _g["sect"] = _sect
    for _t in _g["tabs"]:
        if _t[0] in PAGES and _g["key"] != "projects":      # project pages keep "Projects", the project switch reads it
            PAGES[_t[0]][2] = _sect
for _detail, _of in (("lamp", "queue"), ("survey", "rounds")):
    PAGES[_detail][2] = PAGES[_of][2]
SI = {"lamp", "layers", "plus", "eye", "play", "seal", "hash", "chart", "route", "camera", "chat"}     # icons drawn by sicons.html, the rest by _icons.html


def nav(counts, projects=None):
    out = []
    for g in GROUPS:
        if g["key"] == "issues":
            if "issues_label" not in counts:           # reviewers and viewers have no Issue box
                continue
            g = dict(g, label=counts["issues_label"], tabs=[("issues", counts["issues_label"], "chat", "issues")])
        tabs = [dict(go=t[0], label=t[1], icon=t[2], si=t[2] in SI, n=counts.get(t[3]) if t[3] else None) for t in g["tabs"]]
        out.append(dict(g, si=g["icon"] in SI, tabs=tabs, n=sum(t["n"] or 0 for t in tabs) or None))
    return out


def nav_js(counts):
    """The same menu for the page script: [key, label, icon, [[page, label, icon, count]]]."""
    return [[g["key"], g["label"], g["icon"], [[t["go"], t["label"], t["icon"], t["n"]] for t in g["tabs"]], g.get("sect") or "", g["go"]] for g in nav(counts)]


def greet(user):
    h = datetime.now().hour
    return ("Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening") + (f", {user}" if user else "")


def build(W, user, more=None):
    """more: the Issue box entry for the menu, which only the admin and the super admin have (app.py)."""
    D = W.D
    projects = D.projects()
    pdata = {}
    allq = []
    for p in projects:
        items, exp_alerts = W.items(p["key"])
        w = W.workspace(p["key"])
        rel = [L for L in items if L["released"]]
        for L in items:
            L["pname"] = p["name"]
            L["pitem"] = p["item"]
        pdata[p["key"]] = {"p": p, "items": items, "rel": rel, "exp_alerts": exp_alerts, "w": w}
        allq += rel
    S = pdata["solar"]
    items, rel, w = S["items"], S["rel"], S["w"]
    comms_alloc = w["comms"]
    pending = W.pending("solar", items, comms_alloc)       # also counts lamps still at the upload check as captured
    mon = W.monitoring("solar", items, comms_alloc)
    cap = rel
    alloc_total = sum(c.lamps for c in comms_alloc)
    kp = dict(alloc=alloc_total, cap=len(cap), flag=sum(L["st"] == "flag" for L in cap), check=sum(L["st"] == "check" for L in cap),
              ok=sum(L["st"] == "ok" for L in cap))
    kp["lamps"] = lamps(items)               # every captured lamp, once, also at the upload check
    kp["sent"] = once(cap)                   # lamps sent to review, once
    kp["all"] = len(items)
    kp["held"] = sum(1 for L in items if not L["released"])
    kp["torev"] = sum(L["stage"] == "none" for L in cap)
    by_comm = defaultdict(list)
    homed = at_home(items)                   # a number typed in two communities counts in one
    for L in homed:
        by_comm[L["comm"]].append(L)
    kp["covered"] = sum(min(c.lamps, lamps(by_comm[c.name])) for c in comms_alloc)       # allocated lamps that are captured
    kp["extra"] = max(0, kp["lamps"] - kp["covered"]) if comms_alloc else 0               # captured, but not in the allocation
    kp["cov"] = round(100 * kp["covered"] / kp["alloc"]) if kp["alloc"] else 0
    kp["rv"] = sum(L["stage"] != "none" for L in cap)
    kp["ap"] = once(L for L in cap if L["stage"] == "approved")
    kp["sub"] = once(L for L in cap if L["stage"] == "submitted")
    kp["ret"] = sum(L["stage"] == "returned" for L in cap)
    kp["hi"] = sum(L["risk"] >= 60 for L in cap)
    kp["md"] = sum(30 <= L["risk"] < 60 for L in cap)
    kp["lo"] = sum(L["risk"] < 30 for L in cap)
    qrows = sorted(allq, key=lambda L: (-(L["stage"] == "submitted"), -L["risk"]))
    flagged = sorted([L for L in cap if L["st"] == "flag"], key=lambda L: -L["risk"])
    # communities and groups
    alloc_by = {c.name: c for c in comms_alloc}
    comm_names = sorted({L["comm"] for L in items} | set(alloc_by))
    comms = []
    for cn in comm_names:
        ls = [L for L in items if L["comm"] == cn]
        a = alloc_by.get(cn)
        times = sorted(L["dt"] for L in ls if L["dt"])
        tif = ""
        if len(times) >= 2:
            m = int((datetime.fromisoformat(times[-1]) - datetime.fromisoformat(times[0])).total_seconds() // 60)
            tif = f"{m // 60} h {m % 60:02d} min"
        comms.append(dict(comm=cn, group=(a.group if a else "") or (ls[0]["group"] if ls else ""), fa=", ".join(sorted({L["fa"] for L in ls})) or "—",
                          alloc=(a.lamps if a else 0) if comms_alloc else lamps(ls), cap=lamps(by_comm[cn]), n=len(ls), out=bool(comms_alloc and not a),
                          bar={k: sum(L["st"] == k for L in ls) for k in ("ok", "check", "flag")}, flag=sum(L["st"] == "flag" for L in ls if L["released"]),
                          check=sum(L["st"] == "check" for L in ls if L["released"]), ok=sum(L["st"] == "ok" for L in ls if L["released"]),
                          first=times[0][11:16] if times else "", last=times[-1][11:16] if times else "",
                          date=fmt_day(datetime.fromisoformat(times[0]).date()) if times else "", tif=tif, state=(a.state_name if a else "") or "",
                          lga=a.lga if a else "", pend=[P for P in pending if P["comm"] == cn]))
    groups = []
    for g in sorted({c["group"] for c in comms if c["group"]} | {L["group"] for L in items}):
        ls = [L for L in homed if L["group"] == g]
        sent = [L for L in cap if L["group"] == g]             # flags are counted once a file is sent to review, as on the cards
        al = sum(c["alloc"] for c in comms if c["group"] == g)
        groups.append(dict(group=g, alloc=al, cap=lamps(ls), n=len(ls), ap=once(L for L in ls if L["stage"] == "approved"), rv=once(L for L in ls if L["stage"] != "none"),
                           flag=sum(L["st"] == "flag" for L in sent), check=sum(L["st"] == "check" for L in sent), ok=sum(L["st"] == "ok" for L in sent)))
    ic = Counter(L["issue"][1] for L in cap if L["issue"])
    sevof = {L["issue"][1]: L["issue"][0] for L in cap if L["issue"]}
    issues = [(k, n, sevof[k]) for k, n in ic.most_common(8)]
    funnel = [("Allocated", kp["alloc"] or kp["lamps"], "alloc"), ("Captured in SW Maps", kp["lamps"], "uploads"), ("Sent to review", kp["sent"], "queue"),
              ("Reviewed", once(L for L in cap if L["stage"] != "none"), "queue"), ("Final approved", kp["ap"], "final")]
    prio = flagged[:6]
    dc = Counter(L["day"] for L in items if L["day"])
    fc = Counter(L["day"] for L in items if L["day"] and L["st"] == "flag")
    days = [(fmt_day(date.fromisoformat(d)), n, fc.get(d, 0)) for d, n in sorted(dc.items())][-14:]
    # exports
    exports, aside = [], []
    up_rows = {u["id"]: u for u in W.uploads("solar", active=False)}
    for e in w["exports"]:
        uid = w["ex_up"].get(e.id)
        u = up_rows.get(uid, {})
        ls = [L for L in items if L["upload"] == uid and L["export"] == e.label]
        exports.append(dict(file=e.label, where=" › ".join(e.chain) if e.chain else e.label, score=round(e.score * 100), ok=e.accepted, reason=e.reason,
                            n=len(e.rows), ph=len(e.photos), flag=sum(L["st"] == "flag" for L in ls), sha=e.sha256, upload=uid,
                            fa=", ".join(sorted({L["fa"] for L in ls})) or "—", comm=", ".join(sorted({L["comm"] for L in ls})) or "—",
                            released=bool(u.get("released"))))
    for u in W.uploads("solar", active=False):
        if not u["active"]:
            aside.append(u)
    # seals
    seals = D.seals()
    by_cap = {L["id"]: L for L in allq}
    sealed = [dict(by_cap[c], seal=s) for c, s in seals.items() if c in by_cap]
    to_seal = [L for L in allq if L["stage"] == "approved" and L["id"] not in seals]
    ok_chain, bad = W.S.audit_check()
    audit = W.S.audit_rows(300)
    # send back, emails, justifications
    sb = D.sendback()
    sb_by_export = defaultdict(list)
    for r in sb:
        sb_by_export[r["export"]].append(r)
    emails = D.emails()
    justs = D.justs()
    J = defaultdict(list)
    today = W.today()
    for L in cap:
        j = justs.get(L["id"])
        if j:
            j = dict(j)
            j["days"] = (today - (dbm.parse_day(j["asked"]) or today)).days if j.get("asked") else 0
            j["L"] = L
            J[j["state"]].append(j)
        elif L["st"] == "flag" and L["stage"] in ("none", "returned"):
            J["toemail"].append({"L": L, "state": "toemail", "kind": "Justification required", "what": L["issue"][2] if L["issue"] else ""})
    jgroups = []
    for g in groups:
        def cnt(state):
            xs = [j for j in J[state] if j["L"]["group"] == g["group"]]
            return len(xs), max([j.get("days", 0) for j in xs] or [0])
        done = [j for j in J["approved"] if j["L"]["group"] == g["group"] and j.get("answered") and j.get("asked")]
        turn = [((dbm.parse_day(j["answered"]) or today) - (dbm.parse_day(j["asked"]) or today)).days for j in done]
        jgroups.append(dict(group=g["group"], toemail=cnt("toemail"), waiting=cnt("waiting"), responded=cnt("responded"),
                            approved=cnt("approved")[0], recapture=cnt("recapture"), recaptured=cnt("recaptured")[0],
                            turn=(f"{sum(turn) / len(turn):.1f} d" if turn else "—")))
    jemails = []
    for e in emails:
        if e["kind"] != "Justification":
            continue
        caps = [j for st in J for j in J[st] if j.get("email") == e["id"]]
        waiting = [j for j in caps if j["state"] == "waiting"]
        jemails.append(dict(e=e, n=len(caps), responded=sum(1 for j in caps if j["state"] in ("responded", "approved", "recaptured")),
                            waiting=len(waiting), days=max([j["days"] for j in waiting] or [0]),
                            reminders=max([j.get("reminders") or 0 for j in caps] or [0]),
                            last=max([str(j.get("last_reminder") or "")[:10] for j in caps] or [""]), group=caps[0]["L"]["group"] if caps else ""))
    # upload check
    held = W.held("solar", items, S["exp_alerts"], w)
    # maps
    map_full, routes = mapsvg.full(items, pending)       # the map and the routes show every captured lamp
    map_mini = mapsvg.mini(items)
    route_keys = sorted(routes, key=lambda k: -len(routes[k]))
    # projects page numbers
    plist = []
    for p in projects:
        d = pdata[p["key"]]
        tp = D.templates(p["key"])
        plist.append(dict(p=p, items=once(d["rel"]), flagged=sum(L["st"] == "flag" for L in d["rel"]),
                          held=sum(1 for L in d["items"] if not L["released"]), templates=len(tp) + (1 if p["key"] == "solar" else 0),
                          files=len(D.q("select id from dbfiles where project=?", p["key"])) + (1 if d["w"]["info"] else 0),
                          comms=len({L["comm"] for L in d["rel"]}), groups=len({L["group"] for L in d["rel"]}),
                          approved=once(L for L in d["rel"] if L["stage"] == "approved")))
    # templates and fields
    tpages = []
    for p in projects:
        for purpose in ("installation", "monitoring"):
            for t in W.templates(p["key"], purpose):
                fm = D.fieldmap(p["key"], t.name)
                rows = []
                for f in t.fields:
                    guess = mon_mod.app_field_of(f.name, f.data_type)
                    if purpose == "installation" and f.role:
                        guess = {"lamp_number": "Item number", "community": "Community", "farmer_group": "Farmer group", "captured_by": "Field assistant",
                                 "trainer_id": "Note only", "condition": "Item state", "comment": "Farmer feedback"}.get(f.role, guess)
                    rows.append((f.name, f.data_type, ", ".join(f.choices[:3]), fm.get(f.name) or guess))
                tpages.append(dict(key=f"{p['key']}-{purpose}-{len(tpages)}", project=p["key"], pname=p["name"], name=t.name, version=t.version,
                                   purpose=purpose, file=t.source, fields=rows))
    dbfiles = []
    for r in D.q("select d.*, u.name, u.at, u.sha256 from dbfiles d join uploads u on u.id=d.upload order by d.id"):
        dbfiles.append(r)
    st = W.settings("solar")
    counts = dict(review=sum(1 for L in allq if L["stage"] in ("none", "returned", "submitted")) or None,
                  held=len(held) or None, follow=sum(f["due"] for f in mon["fus"]) or None,
                  missues=sum(1 for i in mon["issues"] if i["stage"] != "Closed") or None,
                  emails=sum(1 for e in emails if e["status"] == "Draft") or None, engines=None if ocr.available() else 1, **(more or {}))
    bell = []
    if counts.get("issues"):
        n = counts["issues"]
        bell.append(("issues", "chat", f"<b>{n} question{'s' if n != 1 else ''}</b> from managers to answer" if counts["issues_label"] == "Issue box" else f"<b>{n} answer{'s' if n != 1 else ''}</b> to your questions"))
    if kp["sub"]:
        bell.append(("final", "check", f"<b>{kp['sub']} lamps</b> waiting for your final approval"))
    for h in held[:2]:
        bell.append(("ucheck", "flag", f"<b>{escape(h['label'])}</b> held: {h['red']} to fix"))
    if J["responded"]:
        bell.append(("just", "refresh", f"<b>{len(J['responded'])} justifications</b> answered, to decide"))
    if flagged:
        L = flagged[0]
        bell.append((f"lamp/{L['id']}", "alert", f"<b>Lamp {escape(L['num'])}</b> {escape(L['issue'][1].lower())}"))
    if to_seal:
        bell.append(("archive", "archive", f"<b>{len(to_seal)} approved lamps</b> ready to seal"))
    lj = []
    for p in projects:
        for L in pdata[p["key"]]["items"]:      # every captured lamp, also those still at the upload check
            lj.append({k: L.get(k) for k in ("id", "num", "comm", "group", "fa", "st", "time", "date", "acc", "risk", "issue", "stage", "farmer",
                                             "lat", "lon", "proj", "dt", "inst_day", "inst_assumed", "household", "far_m")})
            lj[-1]["m"] = L.get("m")
            lj[-1]["visits"] = L.get("visits")
            lj[-1]["photos"] = [s for s, ph_ in L["photos"].items() if ph_["present"]]
            lj[-1]["pname"] = p["name"]
            lj[-1]["held"] = not L["released"]
    for p in projects:
        if p["key"] != "solar":                 # Solar Light's own page is the dashboard
            PAGES["p-" + p["key"]] = ["p-" + p["key"], p["name"], "Projects"]
    reports = []
    for r in mon["rounds"]:
        if r["key"] == "inst":
            state = "Ready" if kp["ap"] else ("Draft" if kp["cap"] else "Planned")
            reports.append(dict(key="inst", name="Installation report", what=f"{kp['sent']} lamps: numbers, pins, photos, checks, approvals",
                                state=state, n=f"{kp['ap']} of {kp['sent']} approved", when=r["when"]))
        else:
            c = mon["counts"].get(r["key"], {})
            state = {"done": "Ready", "live": "Draft", "planned": "Planned"}[r["status"]]
            if state == "Draft" and not c.get("seen"):
                state = "Planned" if r["status"] == "planned" else "Draft"
            reports.append(dict(key=r["key"], name=f"Round {r['key'][1:]} report: {r['short']}", what=f"{c.get('seen', 0)} visits: state, light hours, use, photo checks, repairs",
                                state=state, n=f"{c.get('seen', 0)} of {mon['counts']['installed']}", when=r["when"]))
    last = mon["rounds"][-1]
    reports.append(dict(key="year", name="Year-one summary", what="Installation and every round: counts, state over time, use, repairs, lamps lost",
                        state="Ready" if last["status"] == "done" else "Planned", n="", when="After the last round"))
    ctx = dict(user=user, greet=greet(user), projects=projects, plist=plist, pdata=pdata, kp=kp, qrows=qrows, flagged=flagged, comms=comms, groups=groups,
               issues=issues, funnel=funnel, prio=prio, days=days, pending=pending, exports=exports, aside=aside, sealed=sealed, to_seal=to_seal,
               audit=audit, audit_ok=ok_chain, audit_bad=bad, feats=FEATS, mon=mon, states=mon_mod.STATES, slabel=mon_mod.SLABEL, uses_all=mon_mod.USES,
               reports=reports, held=held, sendback=sb, sb_by_export=dict(sb_by_export), emails=emails, J=J, jgroups=jgroups, jemails=jemails,
               map_full=map_full, map_mini=map_mini, routes=routes, route_keys=route_keys, tpages=tpages, dbfiles=dbfiles, settings=st, checks=CHECKS, extra_checks=EXTRA_CHECKS,
               ocr_ok=ocr.available(), places_ok=W.places.ready, alloc_info=w["info"], problems=w["problems"], counts=counts, bell=bell,
               navgroups=nav(counts), groups_js=nav_js(counts), today=today, stage_label=dbm.STAGE_LABEL, appfields=mon_mod.APPFIELDS,
               nopole=[L for L in cap if any(a["code"] == "photo_no_pole" and a["dec"] != "cleared" for a in L["alerts"])][:8])
    ctx["lamps_json"] = json.dumps(lj, default=str).replace("</", "<\\/")
    ctx["route_json"] = json.dumps({"keys": route_keys, "routes": routes}, default=str).replace("</", "<\\/")
    ctx["pending_json"] = json.dumps([{"comm": P.get("comm"), "k": P.get("k")} for P in pending], default=str).replace("</", "<\\/")
    ctx["pages"] = dict(PAGES, issues=["issues", counts.get("issues_label", "Issue box"), "Reports and proof"])
    if "issues_label" not in counts:
        del ctx["pages"]["issues"]
    return ctx
