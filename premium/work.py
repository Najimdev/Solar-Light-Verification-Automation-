"""Everything the pages show, worked out from the uploads, the checks and the decisions.

The checks themselves are the ones in solar/ (ingest, analysis, tamper, photos, ocr). This module runs
them once per project, keeps the result until an upload or a setting changes, and turns it into the
lists, counts and charts the pages show: lamps, flags, review stages, the upload check, monitoring
rounds, follow-ups, issues, lamp profiles and proof packs.
"""
import calendar
import json
import re
import threading
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from solar import allocation, analysis, ingest, ocr
from solar import template as tpl_mod
from solar.places import haversine_km

from . import db as dbm
from . import monitor as mon_mod
from . import nopole

# ------------------------------------------------------------------ checks, their titles and switches
TITLE = {
    "community_blank": "Community not typed", "community_unknown": "Community not in the allocation",
    "group_mismatch": "Farmer group differs", "lamp_blank": "Lamp number not typed",
    "lamp_number_mismatch": "Lamp number mismatch", "lamp_range": "Lamp number out of range", "photo_missing": "Missing photo",
    "pin_far": "Pin far from community", "pin_missing": "No pin", "pin_same_spot": "Same pin twice",
    "travel_impossible": "Impossible travel", "community_old_name": "Old community name", "community_spelling": "Community spelling",
    "lamp_number_unreadable": "Number not readable", "place_not_near": "Not near a listed place",
    "capture_too_quick": "Captured too quickly", "pin_few_satellites": "Few satellites", "pin_no_fix": "No GPS fix",
    "pin_weak": "Weak GPS", "photo_same_file": "Same photo on two lamps", "photo_same_picture": "Same photo on two lamps",
    "photo_same_as_other_slot": "Both photos the same", "photo_blurred": "Blurred photo", "photo_dark": "Dark photo",
    "photo_editing_software": "Photo edited", "photo_modified_after_taken": "Photo changed after it was taken",
    "photo_no_pole": "No pole in the photo", "lamp_number_used_twice": "Same lamp number twice",
    "lamp_condition_bad": "Lamp not working at installation", "lamp_condition_poor": "Lamp in poor condition at installation",
}
SECTION = {"lamp": "num", "community": "comm", "group": "comm", "pin": "pin", "travel": "pin", "capture": "pin", "place": "comm",
           "photo": "photo", "export": "tamper"}
TAMPER = ("photo_editing_software", "photo_modified_after_taken", "photo_exif_vs_name_time", "photo_exif_gps_far", "photo_camera_details",
          "photo_different_style", "photo_photo_after_point", "photo_photo_before_point", "photo_no_time_in_name",
          "photo_unreadable_file", "photo_files_saved_apart")
CHECKS = [  # name on the Settings page, setting key, alert codes it raises
    # core checks (1.9): the lamp itself, where it is, its photos and its condition
    ("Lamp number reader", "chk_ocr", ("lamp_number_mismatch", "lamp_number_unreadable")),
    ("Lamp condition at installation", "chk_condition", ("lamp_condition_bad", "lamp_condition_poor")),
    ("Pin far from community", "chk_far", ("pin_far",)),
    ("Same pin twice", "chk_same_pin", ("pin_same_spot",)),
    ("Same photo on two lamps", "chk_same_photo", ("photo_same_file", "photo_same_picture", "photo_same_as_other_slot")),
    # extra checks from the card app: off unless switched on in Settings
    ("Weak GPS", "chk_gps", ("pin_weak", "pin_few_satellites", "pin_no_fix")),
    ("Too quick / impossible travel between an enumerator's lamps", "chk_travel", ("capture_too_quick", "travel_impossible")),
    ("Photo tamper check", "chk_tamper", TAMPER + ("photo_blurred", "photo_dark")),
    ("Place list check", "chk_places", ("place_not_near",)),
    ("No pole in the photo (R17)", "chk_nopole", ("photo_no_pole",)),
]
EXTRA_CHECKS = ("chk_gps", "chk_travel", "chk_tamper", "chk_places", "chk_nopole")   # off by default since 1.9
ACTION_NOPOLE = "Retake the Full picture so the pole and lamp are in it."


class KeptCache:
    """A dict of check results kept in the database (table kept): the number reader's answers and its cut-out, and
    the no-pole answers. Keys are tuples; they hold the photos' fingerprints, so a changed photo is read again."""

    def __init__(self, store, kind):
        self.S, self.kind = store, kind
        with store.lock:
            store.db.execute("create table if not exists kept(kind text, key text, value text, blob blob, primary key(kind, key))")
            store.db.commit()
        self.mem = {}

    @staticmethod
    def _k(key):
        return json.dumps(list(key) if isinstance(key, tuple) else key, default=str)

    def __contains__(self, key):
        return self.get(key) is not None

    def __bool__(self):
        return True

    def get(self, key, default=None):
        k = self._k(key)
        if k in self.mem:
            return self.mem[k]
        with self.S.lock:
            r = self.S.db.execute("select value, blob from kept where kind=? and key=?", (self.kind, k)).fetchone()
        if not r:
            return default
        v = json.loads(r[0])
        if isinstance(v, dict) and r[1] is not None:
            v["crop"] = bytes(r[1])
        self.mem[k] = v
        return v

    def __getitem__(self, key):
        v = self.get(key)
        if v is None:
            raise KeyError(key)
        return v

    def __setitem__(self, key, value):
        k = self._k(key)
        self.mem[k] = value
        blob = value.get("crop") if isinstance(value, dict) else None
        plain = {a: b for a, b in value.items() if a != "crop"} if isinstance(value, dict) else value
        if getattr(self.S, "frozen", False):       # a published copy is read, never written
            return
        with self.S.lock:
            self.S.db.execute("insert or replace into kept(kind,key,value,blob) values(?,?,?,?)", (self.kind, k, json.dumps(plain, default=str), blob))
            self.S.db.commit()

    def keys(self):
        with self.S.lock:
            rows = self.S.db.execute("select key from kept where kind=?", (self.kind,)).fetchall()
        return [tuple(json.loads(r[0])) if json.loads(r[0]).__class__ is list else json.loads(r[0]) for r in rows]

    def __iter__(self):
        return iter(self.keys())

    def __len__(self):
        with self.S.lock:
            return self.S.db.execute("select count(*) from kept where kind=?", (self.kind,)).fetchone()[0]

    def pop(self, key, default=None):
        k = self._k(key)
        v = self.get(key, default)
        self.mem.pop(k, None)
        with self.S.lock:
            self.S.db.execute("delete from kept where kind=? and key=?", (self.kind, k))
            self.S.db.commit()
        return v

    def clear(self):
        self.mem.clear()
        with self.S.lock:
            self.S.db.execute("delete from kept where kind=?", (self.kind,))
            self.S.db.commit()


def title(code):
    if code in TITLE:
        return TITLE[code]
    return code.replace("export_", "Export: ").replace("photo_", "Photo: ").replace("_", " ").capitalize()


def section(code):
    if code in TAMPER or code.startswith("export_"):
        return "tamper"
    if code.startswith("lamp_condition"):
        return "cond"
    if code == "lamp_range":
        return "num"
    for k, v in SECTION.items():
        if code.startswith(k):
            return v
    return "photo"


def sev_rank(s):
    return {"High": 3, "Medium": 2, "Low": 1}.get(s, 0)


def add_months(d, m):
    y, mo = divmod(d.month - 1 + m, 12)
    y += d.year
    mo += 1
    return date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def fmt_day(d, year=False):
    if not d:
        return ""
    if isinstance(d, str):
        d = dbm.parse_day(d)
    return f"{d.day} {d:%b}" + (f" {d.year}" if year else "")


def fmt_range(a, b):
    if not a:
        return ""
    if a == b:
        return fmt_day(a, True)
    if a.year == b.year and a.month == b.month:
        return f"{a.day} to {b.day} {b:%b %Y}"
    return f"{fmt_day(a)} to {fmt_day(b, True)}"


# ------------------------------------------------------------------ the work, per project
class Work:
    def __init__(self, store, db, places, data_dir, user):
        self.S, self.D, self.places, self.dir, self.user = store, db, places, Path(data_dir), user
        self.lock = threading.RLock()
        self.locks = defaultdict(threading.RLock)   # one per project, so one project's checks never hold up another's pages
        self.cache = {}
        self.jobs = {}                       # project -> background checks in progress
        self._tl = threading.local()
        self.ocr_cache = KeptCache(store, "ocr")
        self.nopole_cache = KeptCache(store, "nopole")
        self.nopole_scores = KeptCache(store, "nopole_score")   # capture id -> score, for learning from reviewers
        self.inactive_cache = {}
        self._core_checks_once()

    def _core_checks_once(self):
        """1.9: checks focus on the lamp, where it is, its photos and its condition. The extra card-app checks are
        switched off once on laptops that already had them on; anyone can switch them back on in Settings."""
        try:
            if self.S.get("checks_v19"):
                return
            keys = ["settings"] + [f"settings:{p['key']}" for p in self.D.projects() if p["key"] != "solar"]
            for k in keys:
                cur = self.S.get(k, {})
                if cur:
                    cur.update({x: False for x in EXTRA_CHECKS})
                    self.S.put(k, cur)
            self.S.put("checks_v19", True)
        except Exception:                      # noqa: BLE001  (a fresh laptop has nothing to change)
            pass

    def today(self):
        """The day the pages count from. A published copy keeps the day it was made (premium/publish.py)."""
        return date.today()

    # ---- settings (per project; Solar Light's keep the names the first version used)
    def settings(self, project="solar"):
        base = dict(analysis.DEFAULTS)
        if project == "solar":
            base.update(self.S.get("settings", {}))
        else:
            base.update(self.S.get(f"settings:{project}", {}))
        for _, key, _ in CHECKS:
            base.setdefault(key, key not in EXTRA_CHECKS)
        base.setdefault("round_months", [3, 6, 12])
        base.setdefault("window_days", 21)
        base.setdefault("ocr_conf", 70)
        base.setdefault("ocr_digits", 4)
        base["run_ocr"] = bool(base.get("run_ocr", True)) and bool(base.get("chk_ocr", True))
        return base

    def save_settings(self, project, values):
        key = "settings" if project == "solar" else f"settings:{project}"
        cur = self.S.get(key, {})
        cur.update(values)
        self.S.put(key, cur)
        self.invalidate()

    def invalidate(self):
        """Run every check again; until they finish, pages keep showing the last result."""
        for c in self.cache.values():
            c["sig"] = None

    # ---- templates
    def template_dir(self, project):
        d = self.dir / "templates" / project
        d.mkdir(parents=True, exist_ok=True)
        return d

    def templates(self, project="solar", purpose="installation"):
        out = []
        if project == "solar" and purpose == "installation":
            out += tpl_mod.available()
        for t in self.D.templates(project):
            if t["purpose"] != purpose:
                continue
            try:
                out.append(tpl_mod.load(t["path"]))
            except Exception:          # noqa: BLE001
                continue
        for t in out:
            fm = self.D.fieldmap(project, t.name)
            for f in t.fields:
                app = fm.get(f.name)
                if app:
                    role = {"Item number": "lamp_number", "Community": "community", "Farmer group": "farmer_group",
                            "Field assistant": "captured_by", "Item state": "condition", "Farmer feedback": "comment"}.get(app, "")
                    if f.data_type != "PHOTO":
                        f.role = role
        return out

    # ---- uploads of a project
    def uploads(self, project="solar", active=True):
        out = []
        for u in self.S.uploads(active=active):
            x = self.D.upx(u["id"])
            if (x.get("project") or "solar") == project:
                out.append(dict(u, **{k: x.get(k) for k in ("purpose", "round", "released", "released_at", "note")}))
        return out

    # ---- the checks (cached until an upload, a setting or a template changes)
    def _sig(self, project):
        ups = self.uploads(project)
        st = self.settings(project)
        tpls = self.templates(project)
        line = self.nopole_line() if st.get("chk_nopole") else nopole.MIN_RUN
        sig = (line, tuple((u["id"], u["sha256"], u.get("purpose")) for u in ups), json.dumps(st, sort_keys=True, default=str),
               self.places.ready, ocr.available(), tuple(f"{t.name}{t.version}{[f.role for f in t.fields]}" for t in tpls))
        return sig, ups, st, tpls, line

    # ---- background checks: an upload saves at once; photo and number checks run here, and pages show the last
    # finished result with a progress line until the new one is ready (as the card app does).
    def no_wait(self, on=True):
        """While on (for this request), a page never waits for the checks: it gets the last finished result."""
        self._tl.nowait = on

    def job(self, project=None):
        jobs = [j for k, j in self.jobs.items() if j.get("running") and (project is None or k == project)]
        if not jobs:
            return {"running": False, "done": 0, "total": 0, "label": ""}
        j = jobs[0]
        return {"running": True, "done": j["done"], "total": max(j["total"], 1), "label": j["label"], "project": j["project"]}

    def start_checks(self, project):
        j = self.jobs.get(project)
        if j and j.get("running"):
            return
        j = {"running": True, "done": 0, "total": 1, "label": "Starting the checks", "project": project}
        self.jobs[project] = j

        def run():
            try:
                self.workspace(project, progress=lambda d, t, lab: j.update(done=d, total=t, label=lab))
            except Exception as e:     # noqa: BLE001  (the page shows the last result; the log has the reason)
                j["error"] = str(e)
                import logging
                logging.getLogger("premium").exception("background checks failed for %s", project)
            finally:
                j["running"] = False
        threading.Thread(target=run, name=f"checks-{project}", daemon=True).start()

    def _blank(self, project, st, tpls):
        return {"sig": None, "exports": [], "ex_up": {}, "comms": [], "info": None, "problems": [], "templates": tpls, "settings": st,
                "res": {"captures": [], "alerts": [], "progress": [], "settings": st}, "pending_checks": True}

    def workspace(self, project="solar", progress=None):
        j = self.jobs.get(project)
        if getattr(self._tl, "nowait", False) and progress is None and j and j.get("running"):
            # an upload's checks are running: the page shows the last finished result and the progress line
            sig, ups, st, tpls, line = self._sig(project)
            c = self.cache.get(project)
            return c if c and c["sig"] is not None else (c or self._blank(project, st, tpls))
        with self.lock:
            plock = self.locks[project]
        with plock:
            sig, ups, st, tpls, self.pole_line = self._sig(project)
            c = self.cache.get(project)
            if c and c["sig"] == sig:
                return c
            comms, info, exports, problems, ex_up = [], None, [], [], {}
            for u in ups:
                kind = u["kind"]
                if kind not in ("allocation", "swmaps"):
                    continue
                if u.get("purpose") == "monitoring":
                    continue
                data = Path(u["path"]).read_bytes()
                if kind == "allocation":
                    try:
                        comms, info = allocation.load(u["name"], data)
                        info["upload"] = u
                        problems += [f"{u['name']}: {n}" for n in info["notes"]]
                    except Exception as e:     # noqa: BLE001
                        problems.append(f"{u['name']}: {e}")
                elif tpls:
                    ex, pr = ingest.read_upload(u["name"], data, tpls)
                    for e in ex:
                        ex_up.setdefault(e.id, u["id"])
                    exports += [(e, u["id"]) for e in ex]
                    problems += pr
            seen, uniq = set(), []
            for e, uid in exports:
                key = (e.sha256, e.layer_file)
                if key not in seen:
                    seen.add(key)
                    uniq.append(e)
            res = analysis.analyse(uniq, comms, tpls, self.places, st, self.ocr_cache, progress) if tpls else \
                {"captures": [], "alerts": [], "progress": [], "settings": st}
            if tpls and st.get("chk_nopole"):
                self._nopole(uniq, res)
            c = {"sig": sig, "exports": uniq, "ex_up": ex_up, "comms": comms, "info": info, "res": res, "problems": problems,
                 "templates": tpls, "settings": st}
            self.cache[project] = c
            return c

    def _nopole(self, exports, res):
        by = {e.id: e for e in exports}
        for cap in res["captures"]:
            ex = by.get(cap["export"])
            if not ex:
                continue
            slots = sorted(cap["photos"].items(), key=lambda kv: "full" not in kv[0].lower())
            for slot, p in slots[:1]:
                if not p["present"]:
                    continue
                data = ex.photos.get(p["file"].lower())
                if not data:
                    continue
                k = (nopole.VERSION, cap["id"], slot, len(data))
                score = self.nopole_cache.get(k)
                if score is None:
                    score = nopole.longest_upright_edge(data)
                    if score is None:
                        continue
                    self.nopole_cache[k] = score
                    self.nopole_scores[cap["id"]] = score
                if score < self.pole_line:
                    res["alerts"].append({"id": analysis.aid("photo_no_pole", cap["id"] + slot), "sev": "Medium", "code": "photo_no_pole",
                                          "group": cap.get("group") or "Unassigned", "community": cap.get("community") or cap["community_typed"],
                                          "lamp": cap["lamp_typed"], "capture": cap["id"], "capturer": cap["capturer"],
                                          "export": cap["export_label"], "text": f"The {slot} photo shows no upright pole.",
                                          "action": ACTION_NOPOLE, "evidence": {"slot": slot}})

    def nopole_line(self):
        """The no-pole line learned from reviewers: a cleared flag means there was a pole, a confirmed one that there wasn't."""
        rows = self.D.q("select cap, state from flagdec where code='photo_no_pole' and state!='undone'")
        return nopole.learned_threshold([(self.nopole_scores.get(r["cap"]), r["state"] == "cleared") for r in rows])

    def photo(self, project, cap_id, slot):
        w = self.workspace(project)
        cap = next((c for c in w["res"]["captures"] if c["id"] == cap_id), None)
        if not cap:
            return None
        p = cap["photos"].get(slot)
        ex = next((e for e in w["exports"] if e.id == cap["export"]), None)
        if not p or not ex:
            return None
        return ex.photos.get(p["file"].lower())

    # ---- lamps (items) with status, risk and review stage
    def items(self, project="solar"):
        w = self.workspace(project)
        res, st = w["res"], w["settings"]
        off = {code for name, key, codes in CHECKS if not st.get(key, True) for code in codes}
        decs, stages, corr = self.D.flagdecs(), self.D.stages(), self.D.corrections()
        learned = self.D.learned()
        up_info = {u["id"]: u for u in self.uploads(project)}
        farmers = self.D.farmers(project)
        by_cap = defaultdict(list)
        exp_alerts = defaultdict(list)
        for a in res["alerts"]:
            if a["code"] in off or a["sev"] == "Info":
                continue
            a = dict(a, title=title(a["code"]), sec=section(a["code"]), dec=(decs.get(a["id"]) or {}).get("state", ""))
            if a["capture"]:
                by_cap[a["capture"]].append(a)
            else:
                exp_alerts[a["export"]].append(a)
        items = []
        for c in res["captures"]:
            als = sorted(by_cap.get(c["id"], []), key=lambda a: -sev_rank(a["sev"]))
            open_ = [a for a in als if a["dec"] != "cleared"]
            if any(a["sev"] == "High" for a in open_):
                stt = "flag"
            elif open_:
                stt = "check"
            else:
                stt = "ok"
            risk = 0.0
            for a in open_:
                cf, cl = learned.get(a["code"], (0, 0))
                weight = 2 * (cf + 1) / (cf + cl + 2)
                risk += {"High": 38, "Medium": 16, "Low": 6}.get(a["sev"], 0) * weight
            risk = int(min(99, round(risk))) if open_ else int(min(25, round((c["accuracy"] or 4) * 2)))
            top = open_[0] if open_ else None
            r = stages.get(c["id"]) or {}
            cc = corr.get(c["id"], {})
            uid = w["ex_up"].get(c["export"])
            up = up_info.get(uid, {})
            num = (cc.get("lamp") or c["lamp_typed"] or "").strip()
            n = analysis.lamp_int(num)
            t = c["time"]
            items.append({
                "id": c["id"], "num": num or "—", "n": n, "comm": c["community"] or c["community_typed"].strip() or "(no community)",
                "group": c["group"] or "Unassigned", "fa": cc.get("fa") or c["capturer"], "fa_typed": c["capturer"],
                "inactive": cc.get("inactive") or "", "lat": c["lat"], "lon": c["lon"], "acc": c["accuracy"],
                "time": f"{t:%H:%M}" if t else "", "date": fmt_day(t.date()) if t else "", "dt": t.isoformat() if t else "",
                "day": t.date().isoformat() if t else "", "st": stt, "risk": risk,
                "issue": (top["sev"], top["title"], top["text"]) if top else None, "action": top["action"] if top else "",
                "stage": r.get("stage") or "none", "rev": r.get("by"), "comment": r.get("comment"),
                "proj": project, "released": bool(up.get("released")), "upload": uid, "export": c["export_label"],
                "alerts": als, "nopen": len(open_), "photos": c["photos"], "ocr": c.get("ocr") or {}, "far_m": c.get("from_centre_m"),
                "typed_comm": c["community_typed"], "typed_group": c["group_typed"], "match": c.get("match"),
                "condition": c.get("condition"), "note": c.get("comment"), "row": c["row"], "feature": c["feature"],
                "farmer": (farmers.get(str(n)) or {}).get("farmer", ""), "household": (farmers.get(str(n)) or {}).get("household", ""),
                "photo_report": c.get("photo_report") or {}, "sats": c.get("sats"), "trainer_id": c.get("trainer_id") or "",
            })
        # a lamp marked inactive (a test capture, a lamp taken back) leaves every list and count; it waits on its own list
        self.inactive_cache[project] = [dict(L, inactive_why=L["inactive"]) for L in items if L["inactive"]]
        return [L for L in items if not L["inactive"]], exp_alerts

    def inactive(self, project="solar"):
        self.items(project)
        return self.inactive_cache.get(project, [])

    def pending(self, project, items, comms):
        out = []
        got = Counter(comm for comm, _ in {(L["comm"], L["n"]) for L in at_home(items) if L["n"] is not None})   # each lamp once
        for c in comms:
            for k in range(max(0, c.lamps - got.get(c.name, 0))):
                out.append({"id": f"p-{c.key}-{k}", "num": "", "comm": c.name, "group": c.group or "Unassigned", "st": "pending",
                            "k": k + 1, "of": max(0, c.lamps - got.get(c.name, 0))})
        return out

    # ---- monitoring
    def rounds(self, project, inst_dates):
        st = self.settings(project)
        months = [int(m) for m in st.get("round_months") or [3, 6, 12]]
        win = int(st.get("window_days") or 21)
        today = self.today()
        ds = [d for d in inst_dates.values() if d]
        out = []
        if ds:
            a, b = min(ds), max(ds)
            out.append({"key": "inst", "short": "Installation", "name": "Installation report", "when": fmt_range(a, b), "month": 0,
                        "status": "done", "start": a, "end": b})
        else:
            out.append({"key": "inst", "short": "Installation", "name": "Installation report", "when": "No lamps yet", "month": 0,
                        "status": "planned", "start": None, "end": None})
        for i, m in enumerate(months, 1):
            if ds:
                s = add_months(min(ds), m) - timedelta(days=win)
                e = add_months(max(ds), m) + timedelta(days=win)
                status = "planned" if today < s else ("live" if today <= e else "done")
                when = fmt_range(s, e)
            else:
                s = e = None
                status, when = "planned", f"{m} months after installation"
            out.append({"key": f"r{i}", "short": f"{m} months", "name": f"Round {i}: {m} months after", "when": when, "month": m,
                        "status": status, "start": s, "end": e})
        return out

    def round_for(self, project, inst_day, visit_day):
        """Which round a visit belongs to: the round whose due date is nearest the visit."""
        if not inst_day or not visit_day:
            return "r1"
        months = [int(m) for m in self.settings(project).get("round_months") or [3, 6, 12]]
        best = min(range(len(months)), key=lambda i: abs((add_months(inst_day, months[i]) - visit_day).days))
        return f"r{best + 1}"

    def monitoring(self, project, items, comms):
        inst = [L for L in items if L["n"] is not None and L["released"]]
        by_num = {}
        # a number typed in two communities counts in one, the same one as on every other page
        for L in sorted(at_home(inst), key=lambda L: (L["stage"] != "approved", L["dt"] or "9", L["id"])):
            by_num.setdefault(str(L["n"]), L)
        caps, inst = inst, list(by_num.values())   # a lamp captured twice counts once
        idates = self.D.install_dates(project)
        inst_day = {}
        for k, L in by_num.items():
            d = dbm.parse_day((idates.get(k) or {}).get("day"))
            L["inst_day"] = d.isoformat() if d else ""
            L["inst_assumed"] = not d
            inst_day[k] = d or (dbm.parse_day(L["day"]) if L["day"] else None)
        rounds = self.rounds(project, inst_day)
        rkeys = [r["key"] for r in rounds if r["key"] != "inst"]
        visits = self.D.visits(project)
        held = {str(L["n"]) for L in items if not L["released"]}
        waiting = [v for v in visits if v["lamp"] not in by_num and v["lamp"] in held]     # its installation is still at the upload check
        unknown = [v for v in visits if v["lamp"] not in by_num and v["lamp"] not in held]    # no installation record at all
        hist = {k: {"visits": {}} for k in by_num}
        for v in visits:
            h = hist.get(v["lamp"])
            if h is None:
                continue
            h["visits"][v["round"]] = v          # latest visit of the round wins (ordered by time)
        for k, h in hist.items():
            for rk in rkeys:
                v = h["visits"].get(rk)
                h[rk] = (v["state"] or "") if v else None
                h["h" + rk[1:]] = v["hours"] if v else None
            last = next((h["visits"][rk] for rk in reversed(rkeys) if rk in h["visits"]), None)
            h["uses"] = last["uses"] if last else []
            h["last"] = last
        today = self.today()
        live = next((r for r in rounds if r["status"] == "live"), None)
        done = [r for r in rounds if r["status"] == "done" and r["key"] != "inst"]
        cur = live or (done[-1] if done else next((r for r in rounds if r["key"] != "inst"), rounds[0]))
        prev_idx = [r["key"] for r in rounds].index(cur["key"]) - 1
        prev = rounds[prev_idx] if prev_idx >= 1 else None
        n = len(inst)
        counts = {"installed": n}
        for rk in rkeys:
            cnt = Counter(hist[k][rk] for k in hist if hist[k][rk])
            seen = sum(1 for k in hist if hist[k][rk] is not None)
            c = {"seen": seen, **{s: cnt.get(s, 0) for s, *_ in mon_mod.STATES}}
            c["unknown"] = seen - sum(cnt.get(s, 0) for s, *_ in mon_mod.STATES)
            c["inplace"] = seen - sum(c[s] for s in mon_mod.GONE_STATES)
            c["pct"] = round(100 * c["working"] / seen) if seen else 0
            counts[rk] = c
        empty = {"seen": 0, "pct": 0, "inplace": 0, "unknown": 0, **{s: 0 for s, *_ in mon_mod.STATES}}
        cc = counts.get(cur["key"], empty) if cur["key"] != "inst" else empty
        pc = counts.get(prev["key"], empty) if prev else empty
        # communities
        cinfo = {c.name: c for c in comms}
        comm = []
        for name in sorted({L["comm"] for L in inst}):
            ls = [k for k, L in by_num.items() if L["comm"] == name]
            L0 = by_num[ls[0]]
            a = cinfo.get(name)
            sc = [hist[k][cur["key"]] for k in ls if cur["key"] in hist[k] and hist[k][cur["key"]] is not None]
            sp = [hist[k][prev["key"]] for k in ls if prev and hist[k].get(prev["key"]) is not None]
            fa = Counter(by_num[k]["fa"] for k in ls).most_common(1)[0][0]
            comm.append({"comm": name, "lga": a.lga if a else "", "state": a.state_name if a else "", "group": L0["group"], "fa": fa,
                         "inst": len(ls), "wp": sum(s == "working" for s in sp), "seen": len(sc), "w": sum(s == "working" for s in sc),
                         "gone": sum(s in mon_mod.GONE_STATES for s in sc), "prob": sum(s in ("dim", "faulty", "damaged") for s in sc),
                         "due": len(ls) - len(sc)})
        uses = Counter(u for h in hist.values() for u in h["uses"])
        hrs = {}
        for rk in rkeys:
            hs = [hist[k]["h" + rk[1:]] for k in hist if hist[k].get("h" + rk[1:])]
            hrs[rk] = round(sum(hs) / len(hs), 1) if hs else None
        prs = [v for v in visits if v["pr"]]
        dis = [(by_num.get(v["lamp"]), v) for v in prs if not v["pr"].get("agree") and by_num.get(v["lamp"])]
        prsum = {"read": len(prs), "agree": sum(1 for v in prs if v["pr"].get("agree")), "dis": dis}
        # follow-ups for the round in progress (or the next one)
        fr = live or next((r for r in rounds if r["status"] == "planned" and r["key"] != "inst"), None)
        fus = []
        if fr:
            plan = self.D.followplan(project)
            for c in comm:
                ls = [k for k, L in by_num.items() if L["comm"] == c["comm"]]
                seen = [k for k in ls if hist[k].get(fr["key"]) is not None]
                dues = [add_months(inst_day[k], fr["month"]) for k in ls if inst_day.get(k)]
                planned = dbm.parse_day(plan.get((fr["key"], c["comm"]))) or (min(dues) if dues else None)
                left = len(ls) - len(seen)
                late = (today - planned).days if planned and left and today > planned else 0
                fus.append({"fa": c["fa"], "comm": c["comm"], "group": c["group"], "due": left, "visited": len(seen), "inst": len(ls),
                            "date": fmt_day(planned, True) if planned else "", "iso": planned.isoformat() if planned else "", "late": late,
                            "round": fr["key"], "lamps": [by_num[k] for k in ls if hist[k].get(fr["key"]) is None]})
        # monitoring issues
        iss = []
        for i in self.D.missues(project):
            L = by_num.get(i["lamp"])
            age = (today - (dbm.parse_day(i["opened"]) or today)).days
            iss.append(dict(i, lampobj=L or {"num": i["lamp"], "comm": "", "fa": ""}, age=age,
                            rshort=next((r["short"] for r in rounds if r["key"] == i["round"]), i["round"])))
        board = {s: [i for i in iss if i["stage"] == s] for s in dbm.BOARD}
        for k, L in by_num.items():
            L["m"] = {rk: hist[k].get(rk) for rk in rkeys}
            L["m"].update({"h" + rk[1:]: hist[k].get("h" + rk[1:]) for rk in rkeys})
            L["m"]["uses"] = hist[k]["uses"]
            L["visits"] = {rk: v["id"] for rk, v in hist[k]["visits"].items()}
        for L in caps:                          # a lamp captured twice: both records share its dates and history
            first = by_num[str(L["n"])]
            if first is not L:
                for key in ("inst_day", "inst_assumed", "m", "visits"):
                    L[key] = first.get(key)
        return {"rounds": rounds, "rkeys": rkeys, "cur": cur, "prev": prev, "counts": counts, "cc": cc, "pc": pc, "comm": comm,
                "uses": uses.most_common(), "hrs": hrs, "prsum": prsum, "fus": fus, "fround": fr, "issues": iss, "board": board,
                "stages": dbm.BOARD, "hist": hist, "inst": sorted(inst, key=lambda L: (L["comm"], L["n"] or 0)), "by_num": by_num,
                "visits": visits, "unknown": unknown, "waiting": waiting, "inst_day": inst_day, "today": today}

    # ---- monitoring uploads
    def missing_once(self):
        """Once, for visits read before 2.0: a lamp "not in place" with no reason was called stolen. Its file is read again,
        and where nobody wrote stolen the visit and its open repair now say missing. Answers a person changed are left alone."""
        if self.S.get("missing_v20") or getattr(self.S, "frozen", False):
            return 0
        n, left = 0, False
        rows = self.D.q("select * from visits where state='stolen' and still='gone' and coalesce(edited,'')=''")
        for uid in sorted({r["upload"] for r in rows}):
            u = self.D.one("select * from uploads where id=?", uid)
            project = self.D.upx(uid).get("project") or "solar"
            try:
                tpls = self.templates(project, "monitoring") + self.templates(project, "installation")
                fm = self.D.fieldmap(project, tpls[0].name if tpls else "")
                now_ = {(v["lamp"], v["at"]): v["state"] for v in mon_mod.read_visits(u["name"], Path(u["path"]).read_bytes(), tpls, fm)[0]}
            except Exception:                  # noqa: BLE001  (the file has not arrived yet: tried again at the next start)
                left = True
                continue
            for r in rows:
                if r["upload"] == uid and now_.get((r["lamp"], r["at"])) == "missing":
                    self.D.run("update visits set state='missing' where id=?", r["id"])
                    self.D.run("update missues set state='missing', problem=? where project=? and lamp=? and round=? and problem=? and stage!='Closed'",
                               mon_mod.FAULT["missing"], project, r["lamp"], r["round"], mon_mod.FAULT["stolen"])
                    n += 1
        if not left:
            self.S.put("missing_v20", 1)
        if n:
            self.D.audit("Premium Project", "stolen changed to missing", f"{n} visits said not in place, with no reason")
        return n

    def ingest_monitoring(self, project, upload, rnd, by):
        """Reads a monitoring export into visits. Returns (added, problems)."""
        data = Path(upload["path"]).read_bytes()
        tpls = self.templates(project, "monitoring") + self.templates(project, "installation")
        tname = tpls[0].name if tpls else ""
        fm = self.D.fieldmap(project, tname)
        visits, problems = mon_mod.read_visits(upload["name"], data, tpls, fm)
        items, _ = self.items(project)
        by_num = {}
        for L in items:
            if L["n"] is not None:
                by_num.setdefault(str(L["n"]), L)
        idates = self.D.install_dates(project)
        added = 0
        for v in visits:
            L = by_num.get(v["lamp"])
            inst_day = dbm.parse_day((idates.get(v["lamp"]) or {}).get("day")) or (dbm.parse_day(L["day"]) if L and L["day"] else None)
            vday = dbm.parse_day(v["at"][:10]) if v["at"] else None
            r = rnd or self.round_for(project, inst_day, vday)
            inst_photos = []
            if L:
                for slot, p in L["photos"].items():
                    b = self.photo(project, L["id"], slot) if p["present"] else None
                    if b:
                        inst_photos.append((slot, b))
            pr = mon_mod.photo_checks(v, v.get("photo_bytes"), L, inst_photos)
            photo_path = ""
            if v.get("photo_bytes"):
                pdir = self.dir / "monitoring" / project
                pdir.mkdir(parents=True, exist_ok=True)
                pp = pdir / f"{upload['sha256'][:10]}_{Path(v['photo_name']).name}"
                pp.write_bytes(v["photo_bytes"])
                photo_path = str(pp)
            vid = self.D.add_visit(project=project, round=r, lamp=v["lamp"], upload=upload["id"], at=v["at"], fa=v["fa"], lat=v["lat"],
                                   lon=v["lon"], acc=v["acc"], still=v["still"], state=v["state"], hours=v["hours"], battery=v["battery"],
                                   damage=v["damage"], uses=v["uses"], feedback=v["feedback"], farmer=v["farmer"], photo=photo_path,
                                   pr=dict(pr, has=v["has"], export=v["export"]), by=by)
            added += 1
            if v["state"] and v["state"] != "working":
                same = [i for i in self.D.missues(project) if i["lamp"] == v["lamp"] and i["stage"] != "Closed"]
                if not same and not self.D.repair_known(project, vid):
                    self.D.add_missue(project, v["lamp"], r, v["state"], mon_mod.FAULT.get(v["state"], "Problem found"), v["fa"] or "Field team",
                                      by, visit=vid)
        self.D.audit(by, "monitoring export read", f"{upload['name']}: {added} visits, round {rnd or 'by date'}")
        return added, problems

    # ---- the upload check: exports waiting to go to the review queue
    def held(self, project, items, exp_alerts, w):
        out = []
        groups = {(c.group or "").lower() for c in w["comms"]}
        comms = {c.name.lower(): c for c in w["comms"]}
        for u in self.uploads(project):
            if u["kind"] != "swmaps" or u.get("purpose") == "monitoring" or u.get("released"):
                continue
            ls = [L for L in items if L["upload"] == u["id"]]
            exs = [e for e in w["exports"] if w["ex_up"].get(e.id) == u["id"]]
            label = exs[0].label if exs else Path(u["name"]).stem
            parts = label.split("_")
            chips = []
            if len(parts) >= 4:
                g, cm, who, day = parts[0], parts[1], parts[2], parts[3]
                gok = any(g.lower() in x for x in groups)
                c = comms.get(cm.lower())
                fas = {L["fa"] for L in ls}
                wok = any(who.lower()[:3] in f.lower().replace(" ", "") for f in fas)
                dok = any(L["day"] == day[:10] for L in ls)
                chips = [("green" if gok else "amber", "Farmer group", g, "✓ in the allocation" if gok else "not in the allocation"),
                         ("green" if c else "amber", "Community", cm, f"✓ allocated to {c.group}" if c else "not in the allocation"),
                         ("green" if wok else "amber", "Field assistant", who, f"✓ {sorted(fas)[0]}" if wok and fas else "differs from the records"),
                         ("green" if dok else "amber", "Date", day, "✓ same day as the pins" if dok else "differs from the pins")]
            else:
                chips = [("amber", "File name", label, "not GROUP_Community_Field assistant_date")]
            acc = [e for e in exs if e.accepted]
            if acc:
                chips.append(("green" if acc[0].score >= 0.999 else "amber", "Template", acc[0].template,
                              "✓ matches" if acc[0].score >= 0.999 else f"{round(acc[0].score * 100)}% match"))
            rej = [e for e in exs if not e.accepted]
            whole = [a for e in exs for a in exp_alerts.get(e.label, []) if a["dec"] != "cleared"]
            probs = [(L, [a for a in L["alerts"] if a["dec"] != "cleared" and a["sev"] in ("High", "Medium")]) for L in ls]
            probs = [(L, a) for L, a in probs if a]
            red = sum(1 for _, al in probs for a in al if a["sev"] == "High") + sum(1 for a in whole if a["sev"] == "High")
            amber = sum(1 for _, al in probs for a in al if a["sev"] == "Medium") + sum(1 for a in whole if a["sev"] == "Medium")
            out.append({"upload": u, "label": label, "lamps": ls, "chips": chips, "whole": whole, "probs": probs, "red": red,
                        "amber": amber, "rejected": rej, "fa": ", ".join(sorted({L["fa"] for L in ls})) or "—",
                        "ok": len(ls) - len(probs)})
        return out


def lamps(ls):
    """How many different lamps these records are: a lamp captured twice counts once, a record with no number is not a lamp yet."""
    return len({(L.get("proj"), L["n"]) for L in ls if L.get("n") is not None})


def once(ls):
    """As lamps(), but a record with no number still counts as one piece of work."""
    ls = list(ls)
    return lamps(ls) + sum(1 for L in ls if L.get("n") is None)


def at_home(ls):
    """The records in the community their lamp belongs to. A number typed in two communities is one lamp: it counts where it
    was approved, else where it was captured first, and the other community still shows a lamp to capture."""
    ls = list(ls)
    home = {}
    for L in sorted(ls, key=lambda L: (L["stage"] != "approved", not L["released"], L["dt"] or "9", L["id"])):
        if L["n"] is not None:
            home.setdefault((L.get("proj"), L["n"]), L["comm"])
    return [L for L in ls if L["n"] is None or home[(L.get("proj"), L["n"])] == L["comm"]]


def lamp_neighbour(L, items):
    """The nearest other lamp of the same community (for side-by-side photos)."""
    best = None
    for o in items:
        if o is L or o["comm"] != L["comm"] or o["lat"] is None or L["lat"] is None:
            continue
        d = haversine_km(L["lat"], L["lon"], o["lat"], o["lon"])
        if best is None or d < best[0]:
            best = (d, o)
    return best[1] if best else None


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(s or "")).strip("_")[:80] or "file"
