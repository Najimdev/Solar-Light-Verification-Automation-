"""The Premium Project tables, kept in the same local SQLite file as the checks (solar.db).

Projects, review stages, flag decisions, send-back lines, email drafts, install dates, monitoring visits,
monitoring issues, follow-up plans, seals and field matching. Every change also goes in the audit trail
(see solar/store.py), whose entries are chained so a later edit shows.
"""
import json
from datetime import date, datetime

SCHEMA = """
create table if not exists projects(key text primary key, name text, item text, area text, created text, note text, sample integer default 0);
create table if not exists review(cap text primary key, stage text, by text, at text, comment text, sb_kind text, sb_text text);
create table if not exists flagdec(alert text primary key, cap text, code text, state text, by text, at text);
create table if not exists sendback(id integer primary key, project text, export text, cap text, lamp text, comm text, alert text,
    tone text, what text, detail text, at text, by text, email integer, state text default 'ready');
create table if not exists emails(id integer primary key, project text, kind text, key text, recipient text, cc text, subject text,
    plain text, rich text, file text, attach text, at text, by text, status text default 'Draft');
create table if not exists install(project text, lamp text, day text, by text, at text, how text, primary key(project, lamp));
create table if not exists visits(id integer primary key, project text, round text, lamp text, upload integer, at text, fa text,
    lat real, lon real, acc real, still text, state text, hours real, battery text, damage text, uses text, feedback text,
    farmer text, photo text, pr text, accepted integer default 0, by text, edited text);
create table if not exists missues(id integer primary key, project text, lamp text, round text, state text, problem text,
    stage text, owner text, opened text, updated text, visit integer);
create table if not exists followplan(project text, round text, comm text, day text, primary key(project, round, comm));
create table if not exists seals(cap text primary key, project text, lamp text, at text, sha text, manifest text);
create table if not exists fieldmap(project text, template text, field text, appfield text, primary key(project, template, field));
create table if not exists templates(id integer primary key, project text, purpose text, name text, version text, path text, at text);
create table if not exists dbfiles(id integer primary key, project text, upload integer, kind text);
create table if not exists uploadx(upload integer primary key, project text, purpose text, round text, released integer default 0,
    released_at text, note text);
create table if not exists packs(id integer primary key, project text, comm text, who text, file text, sha text, at text, by text);
create table if not exists seen(key text primary key, at text);
create table if not exists just(cap text primary key, project text, lamp text, grp text, comm text, kind text, what text, state text,
    email integer, asked text, answer text, answered text, reminders integer default 0, last_reminder text, by text);
create table if not exists corrections(cap text, field text, value text, by text, at text, primary key(cap, field));
create table if not exists farmers(project text, lamp text, farmer text, household text, primary key(project, lamp));
"""

STAGES = ("none", "draft", "submitted", "approved", "returned")
STAGE_LABEL = {"none": "Not reviewed", "draft": "Reviewed", "submitted": "Awaiting final approval",
               "approved": "Final approved", "returned": "Returned"}
BOARD = ["Open", "Repair booked", "Fixed", "Closed"]


def stamp():
    """Now, to the second. Team sharing keeps the later change, so a date alone would lose two changes on one day."""
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def today():
    return date.today()


def iso(d):
    return d.isoformat() if hasattr(d, "isoformat") else str(d or "")


def parse_day(v):
    """'2027-06-18', '18/06/2027', '18 Jun 2027', an Excel date or a datetime -> date (or None)."""
    if v is None or v == "":
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, (int, float)):           # Excel serial date
        from datetime import timedelta
        return date(1899, 12, 30) + timedelta(days=int(v))
    s = str(v).strip()[:20]
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d %b %Y", "%d %B %Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:len(datetime.now().strftime(fmt)) + 4].strip(), fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s).date()
    except ValueError:
        return None


FIRST_DAY = date(2020, 1, 1)               # no lamp of these projects was installed before this


def impossible_install(d):
    """A date installed that can't be right: before the projects began, or still to come."""
    return bool(d) and not (FIRST_DAY <= d <= today())


def visit_key(v):
    """What makes two rows the same visit: the lamp, the time and who went. With no time, the round and every answer."""
    if v["at"]:
        return v["lamp"], v["at"], v["fa"]
    uses = v["uses"] if isinstance(v["uses"], str) else json.dumps(v["uses"] or [])
    return tuple(str(v[k]) for k in ("round", "lamp", "fa", "still", "state", "hours", "battery", "damage", "feedback")) + (uses or "[]",)


class DB:
    def __init__(self, store):
        self.s = store
        self.db = store.db
        self.db.executescript(SCHEMA)
        for t in ("just", "missues"):         # when a row last changed, to the second. The other dates stay plain days, as 1.9 reads and writes them
            if "changed" not in [r[1] for r in self.db.execute(f"pragma table_info({t})")]:
                self.db.execute(f"alter table {t} add column changed text")
        if not self.db.execute("select 1 from projects where key='solar'").fetchone():
            self.db.execute("insert into projects(key,name,item,area,created) values('solar','Solar Light','lamp','Osun',?)", (iso(today()),))
        self.db.commit()

    # ---- helpers
    def q(self, sql, *a):
        with self.s.lock:                     # one database connection is shared by the web server's threads
            return [dict(r) for r in self.db.execute(sql, a)]

    def one(self, sql, *a):
        with self.s.lock:
            r = self.db.execute(sql, a).fetchone()
        return dict(r) if r else None

    def run(self, sql, *a):
        with self.s.lock:
            cur = self.db.execute(sql, a)
            self.db.commit()
            return cur.lastrowid

    def audit(self, by, action, detail=""):
        self.s.audit(by, action, detail)

    # ---- projects
    def projects(self):
        return self.q("select * from projects order by key='solar' desc, created, name")

    def project(self, key):
        return self.one("select * from projects where key=?", key)

    def add_project(self, key, name, item, area, by, sample=0, note=""):
        self.run("insert or replace into projects(key,name,item,area,created,note,sample) values(?,?,?,?,?,?,?)",
                 key, name, item, area, iso(today()), note, sample)
        self.audit(by, "project created", f"{name} ({item})")

    # ---- uploads (extra facts on top of solar/store.py's table)
    def upx(self, upload_id):
        # an upload from before this version has no row here: it was already in the checks, so it counts as released
        return self.one("select * from uploadx where upload=?", upload_id) or {"upload": upload_id, "project": "solar", "purpose": "",
                                                                                "round": "", "released": 1}

    def set_upx(self, upload_id, **kw):
        cur = self.upx(upload_id)
        cur.update(kw)
        self.run("insert or replace into uploadx(upload,project,purpose,round,released,released_at,note) values(?,?,?,?,?,?,?)",
                 upload_id, cur.get("project") or "solar", cur.get("purpose") or "", cur.get("round") or "",
                 int(cur.get("released") or 0), cur.get("released_at"), cur.get("note"))

    # ---- review stages
    def stages(self):
        return {r["cap"]: r for r in self.q("select * from review")}

    def set_stage(self, cap, stage, by, comment=None, lamp="", sb_kind=None, sb_text=None):
        assert stage in STAGES
        old = self.one("select * from review where cap=?", cap) or {}
        self.run("insert or replace into review(cap,stage,by,at,comment,sb_kind,sb_text) values(?,?,?,?,?,?,?)", cap, stage, by,
                 datetime.now().isoformat(timespec="seconds"), comment if comment is not None else old.get("comment"),
                 sb_kind if sb_kind is not None else old.get("sb_kind"), sb_text if sb_text is not None else old.get("sb_text"))
        self.audit(by, STAGE_LABEL[stage].lower() if stage != "none" else "review undone", f"lamp {lamp} ({cap}) {comment or ''}".strip())

    # ---- flag decisions (confirm = the issue stands; clear = not a problem)
    def flagdecs(self):
        return {r["alert"]: r for r in self.q("select * from flagdec where state!='undone'")}

    def decide_flag(self, alert, cap, code, state, by, lamp=""):
        if state == "undo":
            # kept as "undone", not deleted: otherwise the next round would bring the old decision back from a teammate
            self.run("update flagdec set state='undone', by=?, at=? where alert=?", by, datetime.now().isoformat(timespec="seconds"), alert)
        else:
            assert state in ("confirmed", "cleared")
            self.run("insert or replace into flagdec(alert,cap,code,state,by,at) values(?,?,?,?,?,?)", alert, cap, code, state, by,
                     datetime.now().isoformat(timespec="seconds"))
        self.audit(by, f"flag {state}", f"lamp {lamp} {code} {alert}")

    def learned(self):
        """Per check: (confirmed, cleared) counts from past decisions, used to weigh the risk score."""
        out = {}
        for r in self.q("select code, state, count(*) n from flagdec where state!='undone' group by code, state"):
            c = out.setdefault(r["code"], [0, 0])
            c[0 if r["state"] == "confirmed" else 1] += r["n"]
        return out

    # ---- install dates
    def install_dates(self, project="solar"):
        """Dates installed by lamp. One that can't be right (saved before the app refused them) counts as not set."""
        return {r["lamp"]: r for r in self.q("select * from install where project=? and coalesce(day,'')!=''", project) if not impossible_install(parse_day(r["day"]))}

    def set_install(self, project, lamp, day, by, how="typed"):
        if day:
            self.run("insert or replace into install(project,lamp,day,by,at,how) values(?,?,?,?,?,?)", project, lamp, iso(day), by,
                     datetime.now().isoformat(timespec="seconds"), how)
        else:
            # an empty date, not a deleted row: otherwise the next round would bring the old date back from a teammate
            self.run("update install set day='', by=?, at=?, how=? where project=? and lamp=?", by, datetime.now().isoformat(timespec="seconds"), how, project, lamp)
        self.audit(by, "date installed set" if day else "date installed removed", f"lamp {lamp} {iso(day) if day else ''} ({how})")

    # ---- monitoring
    def visits(self, project="solar"):
        """Visits from the files still in the checks (not set aside). The same visit in two files counts once: the copy
        a reviewer accepted or changed is kept, else the first, in the round of the newest file (a file sent again under
        another round corrects the round)."""
        rows = self.q("select v.* from visits v left join uploads u on u.id=v.upload where v.project=? and coalesce(u.active,1)=1 "
                      "order by v.at, v.id", project)
        kept = {}
        for v in rows:
            k = visit_key(v)
            newest = max(v, kept.get(k, v), key=lambda x: x.get("_from", x["id"]))
            rnd, at = newest["round"], newest.get("_from", newest["id"])
            if k not in kept or ((v["accepted"] or v["edited"]) and not (kept[k]["accepted"] or kept[k]["edited"])):
                kept[k] = v
            kept[k]["round"], kept[k]["_from"] = rnd, at
        out = list(kept.values())
        for v in out:
            v.pop("_from", None)
            v["uses"] = json.loads(v["uses"] or "[]")
            v["pr"] = json.loads(v["pr"] or "{}")
        return out

    def visit(self, vid):
        v = self.one("select * from visits where id=?", vid)
        if v:
            v["uses"] = json.loads(v["uses"] or "[]")
            v["pr"] = json.loads(v["pr"] or "{}")
        return v

    def add_visit(self, **v):
        v = dict(v)
        v["uses"] = json.dumps(v.get("uses") or [])
        v["pr"] = json.dumps(v.get("pr") or {})
        keys = list(v)
        return self.run(f"insert into visits({','.join(keys)}) values({','.join('?' * len(keys))})", *[v[k] for k in keys])

    def update_visit(self, vid, by, **kw):
        if "uses" in kw:
            kw["uses"] = json.dumps(kw["uses"])
        if "pr" in kw:
            kw["pr"] = json.dumps(kw["pr"])
        sets = ",".join(f"{k}=?" for k in kw)
        self.run(f"update visits set {sets}, edited=? where id=?", *kw.values(), datetime.now().isoformat(timespec="seconds"), vid)

    def missues(self, project="solar"):
        """Repairs, without those whose survey file was set aside (unless another file holds the same visit)."""
        live = {visit_key(v) for v in self.visits(project)}
        seen = {v["id"]: visit_key(v) for v in self.q("select * from visits where project=?", project)}
        return [i for i in self.q("select * from missues where project=? order by id", project)
                if i["visit"] not in seen or seen[i["visit"]] in live]

    def repair_known(self, project, vid):
        """Has this visit already opened a repair, open or closed, from this or an earlier copy of its file?"""
        k = visit_key(self.one("select * from visits where id=?", vid))
        return any(visit_key(v) == k for v in self.q("select v.* from visits v join missues i on i.visit=v.id where v.project=?", project))

    def add_missue(self, project, lamp, rnd, state, problem, owner, by, visit=None, stage="Open"):
        i = self.run("insert into missues(project,lamp,round,state,problem,stage,owner,opened,updated,visit,changed) values(?,?,?,?,?,?,?,?,?,?,?)",
                     project, lamp, rnd, state, problem, stage, owner, iso(today()), iso(today()), visit, stamp())
        self.audit(by, "monitoring issue opened", f"#{i} lamp {lamp}: {problem}")
        return i

    def move_missue(self, iid, stage, by):
        assert stage in BOARD
        self.run("update missues set stage=?, updated=?, changed=? where id=?", stage, iso(today()), stamp(), iid)
        self.audit(by, "monitoring issue moved", f"#{iid} to {stage}")

    def followplan(self, project="solar"):
        return {(r["round"], r["comm"]): r["day"] for r in self.q("select * from followplan where project=?", project)}

    def set_followplan(self, project, rnd, comm, day, by):
        self.run("insert or replace into followplan(project,round,comm,day) values(?,?,?,?)", project, rnd, comm, iso(day))
        self.audit(by, "follow-up visit planned", f"{comm} round {rnd} on {iso(day)}")

    # ---- send back and emails
    def sendback(self, project=None, state=None):
        sql, a = "select * from sendback where 1=1", []
        if project:
            sql += " and project=?"
            a.append(project)
        if state:
            sql += " and state=?"
            a.append(state)
        return self.q(sql + " order by id", *a)

    def add_sendback(self, by, **row):
        if row.get("alert") and self.one("select id from sendback where alert=? and state='ready'", row["alert"]):
            return None
        row.setdefault("at", datetime.now().isoformat(timespec="seconds"))
        row["by"] = by
        keys = list(row)
        i = self.run(f"insert into sendback({','.join(keys)}) values({','.join('?' * len(keys))})", *[row[k] for k in keys])
        self.audit(by, "added to send back", f"{row.get('export')} lamp {row.get('lamp')}: {row.get('what')}")
        return i

    def emails(self, project=None):
        if project:
            return self.q("select * from emails where project=? order by id desc", project)
        return self.q("select * from emails order by id desc")

    def email(self, eid):
        return self.one("select * from emails where id=?", eid)

    def add_email(self, by, **e):
        e.setdefault("at", datetime.now().isoformat(timespec="seconds"))
        e["by"] = by
        keys = list(e)
        i = self.run(f"insert into emails({','.join(keys)}) values({','.join('?' * len(keys))})", *[e[k] for k in keys])
        self.audit(by, "email draft made", f"#{i} {e.get('kind')}: {e.get('subject')} to {e.get('recipient')}")
        return i

    # ---- seals
    def seals(self, project=None):
        if project:
            return {r["cap"]: r for r in self.q("select * from seals where project=?", project)}
        return {r["cap"]: r for r in self.q("select * from seals")}

    # ---- field matching
    def fieldmap(self, project, tname):
        return {r["field"]: r["appfield"] for r in self.q("select * from fieldmap where project=? and template=?", project, tname)}

    def set_fieldmap(self, project, tname, mapping, by):
        with self.s.lock:
            for f, a in mapping.items():
                self.db.execute("insert or replace into fieldmap(project,template,field,appfield) values(?,?,?,?)", (project, tname, f, a))
            self.db.commit()
        self.audit(by, "fields matched", f"{project} · {tname}: {len(mapping)} fields")

    def templates(self, project=None):
        if project:
            return self.q("select * from templates where project=? order by id", project)
        return self.q("select * from templates order by id")

    # ---- corrections typed in the app (the SW Maps file itself is never changed)
    def corrections(self):
        out = {}
        for r in self.q("select * from corrections"):
            out.setdefault(r["cap"], {})[r["field"]] = r["value"]
        return out

    def correct(self, cap, field, value, by, lamp=""):
        self.run("insert or replace into corrections(cap,field,value,by,at) values(?,?,?,?,?)", cap, field, value, by,
                 datetime.now().isoformat(timespec="seconds"))
        self.audit(by, "corrected in the app", f"lamp {lamp} ({cap}) {field} -> {value}; the SW Maps file is not changed")

    # ---- justifications
    def justs(self, project=None):
        if project:
            return {r["cap"]: r for r in self.q("select * from just where project=?", project)}
        return {r["cap"]: r for r in self.q("select * from just")}

    def set_just(self, cap, by, **kw):
        old = self.one("select * from just where cap=?", cap) or {"cap": cap}
        old.update(kw)
        old["by"] = by
        old["changed"] = stamp()
        keys = [k for k in old if k != "cap"]
        self.run(f"insert or replace into just(cap,{','.join(keys)}) values(?{',?' * len(keys)})", cap, *[old[k] for k in keys])

    # ---- farmers per lamp (from a farmer list file)
    def farmers(self, project="solar"):
        return {r["lamp"]: r for r in self.q("select * from farmers where project=?", project)}

    def set_farmers(self, project, rows, by, source):
        with self.s.lock:
            for lamp, farmer, hh in rows:
                self.db.execute("insert or replace into farmers(project,lamp,farmer,household) values(?,?,?,?)", (project, lamp, farmer, hh))
            self.db.commit()
        self.audit(by, "farmer list read", f"{source}: {len(rows)} lamps")
