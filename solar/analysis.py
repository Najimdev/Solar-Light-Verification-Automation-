"""The checks. Turns accepted SW Maps exports + the allocation into captures, alerts and progress.

Every finding is an ALERT with a severity, the lamp, who captured it, the farmer group that owns the
answer, and what that group's field coordinator must do. Alerts have stable ids (a hash of the check
and the capture), so decisions made on them survive a re-run.
"""
import hashlib
import re
from collections import defaultdict
from datetime import datetime
from statistics import median

from . import allocation as alloc_mod
from . import ocr as ocr_mod
from . import photos as ph
from . import tamper
from . import template as tpl_mod
from .places import haversine_km, name_similarity

DEFAULTS = {
    "pin_far_m": 500,            # a lamp further than this from its community's other lamps
    "pin_same_m": 5,             # two different lamps closer than this
    "weak_accuracy_m": 10,       # GPS accuracy worse than this
    "min_satellites": 4,
    "min_gap_s": 60,             # next capture by the same person sooner than this
    "max_speed_kmh": 40,         # travel between two captures faster than this
    "late_export_days": 2,
    "lamp_min": 1, "lamp_max": 322,
    "name_match": 0.82,          # typed community vs allocated name
    "run_ocr": True,
    "places_km": 25,
}
SEV = {"High": 3, "Medium": 2, "Low": 1, "Info": 0}
TIME_RE = re.compile(r"(\d{2})/(\d{2})/(\d{4}) (\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?\s*(?:GMT([+-]\d{2}):?(\d{2}))?")


def parse_time(s):
    m = TIME_RE.search(s or "")
    if not m:
        return None
    from datetime import timedelta, timezone
    mo, d, y, hh, mi, ss = (int(m.group(i)) for i in range(1, 7))
    tz = None
    if m.group(8):
        sign = 1 if m.group(8)[0] == "+" else -1
        tz = timezone(sign * timedelta(hours=int(m.group(8)[1:]), minutes=int(m.group(9))))
    try:
        return datetime(y, mo, d, hh, mi, ss, tzinfo=tz)
    except ValueError:
        return None


def _f(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def aid(code, key):
    return hashlib.sha1(f"{code}|{key}".encode()).hexdigest()[:12]


def lamp_int(v):
    m = re.search(r"\d+", str(v or ""))
    return int(m.group(0)) if m else None


# ------------------------------------------------------------------ captures
def build_captures(exports, templates):
    tpl = templates[0]
    caps = []
    for ex in exports:
        if not ex.accepted:
            continue
        t = next((x for x in templates if f"{x.name} {x.version}".strip() == ex.template), tpl)
        hdr = {tpl_mod.norm(h): h for h in ex.headers}
        col = lambda f: hdr.get(tpl_mod.norm(f.name)) if f else None     # noqa: E731
        c_comm, c_grp, c_lamp = col(t.role("community")), col(t.role("farmer_group")), col(t.role("lamp_number"))
        c_who, c_tid = col(t.role("captured_by")), col(t.role("trainer_id"))
        c_cond, c_comment = col(t.role("condition")), col(t.role("comment"))
        slots = [(t.photo_slot(f), col(f)) for f in t.photo_fields]
        for i, r in enumerate(ex.rows, 1):
            when = parse_time(r.get("Time") or r.get("Start Time"))
            cap = {
                "export": ex.id, "export_label": ex.label, "row": i, "id": f"{ex.id}-{i}",
                "feature": r.get("ID", str(i)), "time": when,
                "lat": _f(r.get("Latitude")), "lon": _f(r.get("Longitude")),
                "accuracy": _f(r.get("Horizontal Accuracy")), "fix": _f(r.get("Fix ID")),
                "sats": _f(r.get("Satellites in Use")),
                "community_typed": r.get(c_comm, "") if c_comm else "",
                "group_typed": r.get(c_grp, "") if c_grp else "",
                "lamp_typed": r.get(c_lamp, "") if c_lamp else "",
                "capturer": (r.get(c_who, "") if c_who else "").strip() or "(not typed)",
                "trainer_id": r.get(c_tid, "") if c_tid else "",
                "condition": r.get(c_cond, "") if c_cond else "", "comment": r.get(c_comment, "") if c_comment else "",
                "photos": {}, "remarks": r.get("Remarks", ""),
            }
            cap["lamp"] = lamp_int(cap["lamp_typed"])
            for slot, h in slots:
                fname = (r.get(h, "") if h else "").strip()
                cap["photos"][slot] = {"file": fname, "present": bool(fname) and fname.lower() in ex.photos}
            caps.append(cap)
    return caps


def match_community(typed, comms, threshold):
    """(community or None, how, score): exact, alias, then the closest spelling."""
    if not typed.strip():
        return None, "blank", 0
    key = alloc_mod.ckey(typed)
    for c in comms:
        if c.key == key:
            return c, "exact", 1.0
    for c in comms:
        if any(alloc_mod.ckey(a) == key for a in c.aliases):
            return c, "old name", 1.0
    best = (None, 0.0)
    for c in comms:
        for n in [c.name] + c.aliases:
            s = name_similarity(typed, n)
            if s > best[1]:
                best = (c, s)
    if best[0] and best[1] >= threshold:
        return best[0], "similar spelling", round(best[1], 2)
    return None, "none", round(best[1], 2)


# ------------------------------------------------------------------ the run
def analyse(exports, comms, templates, places=None, settings=None, ocr_cache=None, progress=None):
    """progress(done, total, label) is called as the slow photo and number checks go, lamp by lamp."""
    cfg = dict(DEFAULTS, **(settings or {}))
    tick = progress or (lambda *a: None)
    ex_by = {e.id: e for e in exports}
    caps = build_captures(exports, templates)
    by_comm = {c.key: c for c in comms}
    alerts = []

    def add(sev, code, cap, text, action, comm=None, **ev):
        grp = (comm.group if comm else "") or (cap or {}).get("group_typed", "").title() or "Unassigned"
        key = (cap["id"] if cap else (comm.key if comm else "program")) + "|" + ev.get("key", "")
        alerts.append({"id": aid(code, key), "sev": sev, "code": code, "group": grp,
                       "community": (comm.name if comm else (cap or {}).get("community_typed", "")),
                       "lamp": (cap or {}).get("lamp_typed", ""), "capture": (cap or {}).get("id", ""),
                       "capturer": (cap or {}).get("capturer", ""), "export": (cap or {}).get("export_label", ""),
                       "text": text, "action": action, "evidence": {k: v for k, v in ev.items() if k != "key"}})

    # ---- community match
    for c in caps:
        comm, how, score = match_community(c["community_typed"], comms, cfg["name_match"])
        c["community"], c["match"], c["match_score"] = (comm.name if comm else ""), how, score
        c["comm_obj"] = comm
        c["group"] = (comm.group if comm else c["group_typed"].title())
        if not c["community_typed"].strip():
            add("High", "community_blank", c, "No community was typed for this lamp.", "Say which community this lamp is in.")
        elif not comm and comms:            # with no allocation list loaded there is nothing to compare with
            add("High", "community_unknown", c, f"The community \"{c['community_typed']}\" is not an allocated community (closest spelling match {score:.0%}).",
                "Say where the lamp is, or correct the community name; if the community should be added, tell M&E.", typed=c["community_typed"])
        elif how == "similar spelling":
            add("Low", "community_spelling", c, f"Community typed as \"{c['community_typed']}\", read as \"{comm.name}\".", "Confirm this is the same community.", comm, typed=c["community_typed"])
        elif how == "old name":
            add("Info", "community_old_name", c, f"Community typed as \"{c['community_typed']}\", the old name of \"{comm.name}\".", "No action unless the community is wrong.", comm)
        if comm and c["group_typed"].strip() and comm.group and c["group_typed"].strip().lower() != comm.group.lower():
            add("High", "group_mismatch", c, f"Farmer group \"{c['group_typed']}\" does not match the allocation, which gives {comm.name} to {comm.group}.",
                "Confirm the right farmer group; if the lamp is in another group's community, say so.", comm, typed=c["group_typed"])

    # ---- lamp numbers
    seen = defaultdict(list)
    for c in caps:
        if c["lamp"] is None:
            add("High", "lamp_blank", c, "No lamp number was typed.", "Give the lamp number written on the pole.", c["comm_obj"])
        else:
            seen[c["lamp"]].append(c)
            if not (cfg["lamp_min"] <= c["lamp"] <= cfg["lamp_max"]):
                add("High", "lamp_range", c, f"Lamp number {c['lamp_typed']} is outside {cfg['lamp_min']} to {cfg['lamp_max']}.", "Check the number on the pole.", c["comm_obj"])
    dup_caps = set()
    for n, cs in seen.items():
        if len(cs) > 1:
            d = [haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) * 1000 for a in cs for b in cs if a is not b and a["lat"] is not None and b["lat"] is not None]
            far = max(d) if d else 0
            for c in cs:
                dup_caps.add(c["id"])
                others = [o for o in cs if o is not c]
                where = f", {far:.0f} m apart" if far else ""
                add("High" if far > 25 else "Medium", "lamp_twice", c,
                    f"Lamp {c['lamp_typed']} was captured {len(cs)} times{where} (at {', '.join(format(o['time'], '%d %b %H:%M') for o in cs if o['time'])}).",
                    "Say which record is right and delete or correct the other; if two poles carry the same number, say so.", c["comm_obj"], key=str(n))

    # ---- lamp condition at installation (the template's condition field, e.g. "Good - Lights up at night")
    for c in caps:
        cond = str(c.get("condition") or "").strip()
        low = cond.lower()
        if not cond:
            continue
        if low.startswith("bad") or "not working" in low:
            add("High", "lamp_condition_bad", c, f"Condition at installation: \"{cond}\".",
                "Say whether the lamp was repaired or replaced; if not, log a repair.", c["comm_obj"], typed=cond)
        elif low.startswith("poor") or "one day" in low or low.startswith("dim"):
            add("Medium", "lamp_condition_poor", c, f"Condition at installation: \"{cond}\".",
                "Ask whether the lamp needs a repair visit.", c["comm_obj"], typed=cond)

    # ---- pins
    cluster = defaultdict(list)
    for c in caps:
        if c["comm_obj"] and c["lat"] is not None:
            cluster[c["comm_obj"].key].append(c)
    centre = {}
    for k, cs in cluster.items():
        if len(cs) >= 3:
            centre[k] = (median(x["lat"] for x in cs), median(x["lon"] for x in cs))
    for c in caps:
        if c["lat"] is None:
            add("High", "pin_missing", c, "This record has no pin.", "Capture the lamp again at the pole.", c["comm_obj"])
            continue
        if c["comm_obj"] and c["comm_obj"].key in centre:
            la, lo = centre[c["comm_obj"].key]
            m = haversine_km(c["lat"], c["lon"], la, lo) * 1000
            c["from_centre_m"] = round(m)
            if m > cfg["pin_far_m"]:
                nearer = [(k, haversine_km(c["lat"], c["lon"], *p) * 1000) for k, p in centre.items() if k != c["comm_obj"].key]
                nearer = min(nearer, key=lambda x: x[1]) if nearer else None
                extra = f" It is nearer {by_comm[nearer[0]].name} ({nearer[1]:.0f} m)." if nearer and nearer[1] < m else ""
                add("High", "pin_far", c, f"The pin is {m:.0f} m from the other {c['comm_obj'].name} lamps.{extra}",
                    "Say where the lamp is and why the pin is there; recapture if the pin is wrong.", c["comm_obj"], metres=round(m))
        if c["accuracy"] is not None and c["accuracy"] > cfg["weak_accuracy_m"]:
            add("Medium", "pin_weak", c, f"GPS accuracy was {c['accuracy']:g} m (limit {cfg['weak_accuracy_m']} m): the pin may be well off the pole.",
                "Recapture the pin with a better fix, in the open and after the accuracy settles.", c["comm_obj"], accuracy=c["accuracy"])
        if c["sats"] is not None and c["sats"] < cfg["min_satellites"]:
            add("Medium", "pin_few_satellites", c, f"Only {c['sats']:g} satellites were used.", "Recapture the pin.", c["comm_obj"])
        if c["fix"] is not None and c["fix"] == 0:
            add("Medium", "pin_no_fix", c, "There was no GPS fix: the pin may have been placed by hand.", "Recapture the pin at the pole.", c["comm_obj"])
        # the place list
        if places is not None and places.ready and c["community_typed"].strip():
            hit = places.find_near(c["community_typed"] if not c["comm_obj"] else c["comm_obj"].name, c["lat"], c["lon"], cfg["places_km"])
            near = places.nearest(c["lat"], c["lon"], 3)
            c["places_near"] = near
            if c["comm_obj"] and not hit:
                add("Low", "place_not_near", c, f"No place called \"{c['comm_obj'].name}\" is listed within {cfg['places_km']} km of the pin (nearest: {', '.join(str(n['name']) + ' ' + str(n['km']) + ' km' for n in near[:2])}).",
                    "Confirm the lamp is in this community; local names are often missing from the place list.", c["comm_obj"])
            elif hit:
                c["place_hit"] = hit
    # same-spot pins of different lamps
    pts = [c for c in caps if c["lat"] is not None]
    for i, a in enumerate(pts):
        for b in pts[i + 1:]:
            if a["lamp"] != b["lamp"] and abs(a["lat"] - b["lat"]) < 0.0003 and abs(a["lon"] - b["lon"]) < 0.0003:
                m = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) * 1000
                if m < cfg["pin_same_m"]:
                    for x, y in ((a, b), (b, a)):
                        add("High", "pin_same_spot", x, f"Lamp {x['lamp_typed']} and lamp {y['lamp_typed']} have the same pin ({m:.1f} m apart).",
                            "Two lamps cannot stand on the same spot: recapture one of them.", x["comm_obj"], key=y["id"])
    # who was where, when
    by_who = defaultdict(list)
    for c in caps:
        if c["time"]:
            by_who[(c["export"], c["capturer"])].append(c)
    for k, cs in by_who.items():
        cs.sort(key=lambda x: x["time"])
        for prev, c in zip(cs, cs[1:]):
            gap = (c["time"] - prev["time"]).total_seconds()
            c["gap_s"] = int(gap)
            if 0 <= gap < cfg["min_gap_s"]:
                add("Medium", "capture_too_quick", c, f"Captured {gap:.0f} s after the previous lamp: too quick to have walked to and photographed a new pole.", "Explain, or recapture.", c["comm_obj"])
            if gap > 0 and c["lat"] is not None and prev["lat"] is not None:
                kmh = haversine_km(prev["lat"], prev["lon"], c["lat"], c["lon"]) / (gap / 3600)
                if kmh > cfg["max_speed_kmh"]:
                    add("High", "travel_impossible", c, f"The pin is {kmh:.0f} km/h away from the previous lamp's, faster than walking or riding between poles.", "Explain the pin, or recapture.", c["comm_obj"])
            if gap < 0:
                pass

    # ---- photos
    metas, fp_index = {}, []
    for i, c in enumerate(caps):
        tick(i, len(caps) * 2, "Checking photos")
        ex = ex_by[c["export"]]
        for slot, p in c["photos"].items():
            if p["present"]:
                m = ph.measure(ex.photos[p["file"].lower()], p["file"])
                metas[(c["id"], slot)] = m
                fp_index.append((c, slot, m))
    major = {}
    for eid in {c["export"] for c in caps}:
        major[eid] = tamper.export_style_majority([m for (cid, s), m in metas.items() if cid.rsplit("-", 1)[0] == eid])[0]
    for i, c in enumerate(caps):
        tick(len(caps) + i, len(caps) * 2, "Reading lamp numbers")
        got = [s for s, p in c["photos"].items() if p["present"]]
        miss = [s for s, p in c["photos"].items() if not p["present"]]
        c["photo_count"], c["photo_need"] = len(got), len(c["photos"])
        if miss:
            add("High", "photo_missing", c, f"Missing photo: {', '.join(miss)}.", "Take the missing photo(s) at the pole and send them with the lamp number.", c["comm_obj"], missing=miss)
        # per photo tamper
        c["photo_report"] = {}
        for slot in c["photos"]:
            m = metas.get((c["id"], slot))
            if not m:
                continue
            hits = []
            for c2, s2, m2 in fp_index:
                if (c2["id"], s2) == (c["id"], slot) or not m2 or m2.get("error") or not m.get("dhash"):
                    continue
                same_lamp = c2["id"] == c["id"]
                if m["sha256"] == m2["sha256"]:
                    bits = 0
                else:
                    bits = ph.hamming(m["dhash"], m2.get("dhash", ""))
                if bits <= (ph.SIMILAR_BITS if same_lamp else ph.SAME_PHOTO_BITS):
                    hits.append((f"lamp {c2['lamp_typed'] or c2['feature']} ({s2})" if not same_lamp else f"its {s2} photo", bits, same_lamp))
            flags = tamper.check_photo(m, c, major.get(c["export"]), hits)
            c["photo_report"][slot] = {"file": c["photos"][slot]["file"], "verdict": tamper.verdict(flags), "flags": flags,
                                       "facts": {k: (f"{v:%Y-%m-%d %H:%M:%S}" if hasattr(v, "year") else v) for k, v in m.items()
                                                 if k in ("width", "height", "bytes", "make", "model", "software", "taken", "modified", "gps", "exif", "name_time", "blur", "brightness", "sha256")}}
            for fl in flags:
                sev = {"suspect": "High", "check": "Medium"}[fl["sev"]]
                if fl["code"] in ("blurred", "dark"):
                    sev = "Low"
                add(sev, "photo_" + fl["code"], c, f"{slot} photo {fl['text']}.", _photo_action(fl["code"]), c["comm_obj"], key=slot + fl["code"], **fl["evidence"])
        # ---- OCR of the number on the pole
        kept_only = bool(cfg.get("ocr_kept"))         # a published copy: only what the reader read before, never a new reading
        if cfg["run_ocr"] and (kept_only or ocr_mod.available()) and c["lamp"] is not None:
            imgs = [(s, ex_by[c["export"]].photos[p["file"].lower()]) for s, p in sorted(c["photos"].items(), key=lambda kv: "close" not in kv[0].lower()) if p["present"]]
            ck = (c["id"], c["lamp"], tuple(metas[(c["id"], s)]["sha256"] for s, _ in imgs if (c["id"], s) in metas))
            res = (ocr_cache or {}).get(ck)
            if res is None and kept_only:
                res = {"status": "not_run"}
            elif res is None:
                res = ocr_mod.read_number(imgs, c["lamp"])
                if ocr_cache is not None:
                    ocr_cache[ck] = res
            c["ocr"] = {k: v for k, v in res.items() if k != "crop"}
            c["ocr_crop"] = res.get("crop")
            if res["status"] == "mismatch":
                add("High", "lamp_number_mismatch", c, f"The number on the pole reads {res['read']} ({res['conf']}% sure), but {c['lamp_typed']} was typed.", "Check the number on the pole and correct the record.", c["comm_obj"], read=res["read"])
            elif res["status"] == "unreadable":
                add("Low", "lamp_number_unreadable", c, "The lamp number cannot be read in either photo.", "Retake the Up close photo so the number on the pole fills the picture.", c["comm_obj"])
        else:
            c["ocr"] = {"status": "not_run"}
    # ---- export level
    for ex in exports:
        if not ex.accepted:
            continue
        ecaps = [c for c in caps if c["export"] == ex.id]
        for fl in tamper.check_export(ex, ecaps):
            sev = {"suspect": "High", "check": "Medium"}[fl["sev"]]
            grp = max({c["group"] for c in ecaps} or {""}, key=lambda g: sum(1 for c in ecaps if c["group"] == g))
            key = ex.id + fl["code"]
            alerts.append({"id": aid("export_" + fl["code"], key), "sev": sev, "code": "export_" + fl["code"], "group": grp or "Unassigned", "community": ", ".join(sorted({c["community"] or c["community_typed"] for c in ecaps}))[:80],
                           "lamp": "", "capture": "", "capturer": ", ".join(sorted({c["capturer"] for c in ecaps})), "export": ex.label,
                           "text": f"Export \"{ex.label}\": {fl['text']}.", "action": "Send the original SW Maps export straight from the phone (do not open or save it on a computer), and the SW Maps project file if possible.", "evidence": fl["evidence"]})
    progress = build_progress(comms, caps, alerts)
    alerts.sort(key=lambda a: (-SEV[a["sev"]], a["group"], a["community"], a["lamp"]))
    return {"captures": caps, "alerts": alerts, "progress": progress, "settings": cfg}


def _photo_action(code):
    return {"same_file": "Explain why the same photo appears for another lamp; take a new photo at this pole.",
            "same_picture": "Take a new photo at this pole; each lamp needs its own pictures.",
            "same_as_other_slot": "Take a real close-up of the pole at its number; do not reuse the full picture.",
            "blurred": "Retake the photo steadily.", "dark": "Retake the photo in better light."}.get(code, "Say how and where this photo was taken, or retake it at the pole with the SW Maps camera.")


# ------------------------------------------------------------------ progress
def build_progress(comms, caps, alerts):
    """Allocated vs captured vs pending per community, with dates and time in the field."""
    by_comm = defaultdict(list)
    for c in caps:
        by_comm[c["comm_obj"].key if c["comm_obj"] else "?"].append(c)
    alert_by_cap = defaultdict(list)
    for a in alerts:
        if a["capture"] and a["sev"] in ("High", "Medium"):
            alert_by_cap[a["capture"]].append(a)
    rows = []
    for k, c in {x.key: x for x in comms}.items():
        cs = by_comm.get(k, [])
        lamps = {x["lamp"] for x in cs if x["lamp"] is not None}
        clean = {x["lamp"] for x in cs if x["lamp"] is not None and not alert_by_cap.get(x["id"])}
        times = sorted(x["time"] for x in cs if x["time"])
        field_min = None
        if len(times) >= 2:
            field_min = round((times[-1] - times[0]).total_seconds() / 60)
        rows.append({"key": k, "community": c.name, "group": c.group, "state": c.state, "lba": c.lba, "allocated": c.lamps, "captured": len(lamps),
                     "records": len(cs), "clean": len(clean), "pending": max(0, c.lamps - len(lamps)), "extra": max(0, len(lamps) - c.lamps),
                     "first": times[0] if times else None, "last": times[-1] if times else None, "field_minutes": field_min,
                     "capturers": sorted({x["capturer"] for x in cs}), "status_in_plan": c.status,
                     "state_of": "complete" if len(lamps) >= c.lamps and c.lamps else ("not started" if not lamps else "in progress")})
    return rows
