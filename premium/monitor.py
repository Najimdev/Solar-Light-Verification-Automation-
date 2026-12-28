"""First-year monitoring: reading monitoring survey exports, and the photo checks on each visit.

A monitoring survey is an SW Maps export like the installation one, captured again at 3, 6 and 12 months
(the round months are set in Settings). Each record becomes a visit to a lamp. Which column holds which
answer is found from the field labels, and can be set by hand on the Templates and fields page.

The photo checks never decide on their own. They only flag a visit for a person to look at:
  * photo present and readable (not too dark or blurred);
  * same spot: the survey pin against the installation pin;
  * reused photo: the monitoring photo is the installation photo again (same file or near-identical picture);
  * a bright spot in the picture (a lit lamp), as a hint only, because most visits are in daylight.
"""
import io
import re
from datetime import datetime

from solar import analysis, ingest, photos as ph
from solar.places import haversine_km
from solar.template import norm

STATES = [("working", "Working", "good"), ("dim", "Dim", "warn"), ("faulty", "Faulty", "warn"),
          ("damaged", "Damaged", "bad"), ("removed", "Removed", "bad"), ("stolen", "Stolen", "bad")]
SLABEL = {k: lbl for k, lbl, _ in STATES}
FAULT = {"dim": "Battery weak", "faulty": "Not working or on and off", "damaged": "Broken panel or pole",
         "removed": "Lamp taken down by the household", "stolen": "Lamp reported stolen"}
USES = ["Home lighting", "Children studying", "Shop or trade", "Farm work or processing", "Security outside"]

# app field name (as on the Templates and fields page) -> role
APPFIELDS = ["Item number", "Item photo", "Number photo", "GPS latitude", "GPS longitude", "GPS accuracy", "Date and time",
             "Field assistant", "Farmer", "Farmer group", "Community", "Still in place", "Item state", "Hours of use", "Battery",
             "Damage or theft", "Use case", "Farmer feedback", "Monitoring photo", "Note only", "Not used"]
ROLE_OF_APP = {"Item number": "lamp_number", "Field assistant": "captured_by", "Farmer": "farmer", "Farmer group": "farmer_group",
               "Community": "community", "Still in place": "still", "Item state": "state", "Hours of use": "hours",
               "Battery": "battery", "Damage or theft": "damage", "Use case": "uses", "Farmer feedback": "feedback",
               "Monitoring photo": "photo", "Item photo": "photo", "Number photo": "photo"}

RULES = [("lamp_number", [["lamp", "number"], ["batch", "number"], ["pole", "number"], ["item", "number"], ["card", "number"]]),
         ("captured_by", [["trainer", "name"], ["enumerator"], ["field", "assistant"], ["fa", "name"]]),
         ("farmer_group", [["farmer", "group"]]),
         ("farmer", [["farmer", "name"], ["farmer"]]),
         ("community", [["community"]]),
         ("still", [["still"], ["in", "place"], ["there"]]),
         ("hours", [["hours"], ["hour"]]),
         ("battery", [["battery"]]),
         ("damage", [["damage"], ["theft"], ["stolen"]]),
         ("uses", [["use"], ["used"], ["purpose"]]),
         ("state", [["state"], ["condition"], ["working"]]),
         ("feedback", [["feedback"], ["comment"], ["remark"]])]


def app_field_of(label, data_type="TEXT"):
    """The app field a template field is used as, guessed from its label (Templates and fields can change it)."""
    if (data_type or "").upper() == "PHOTO":
        n = norm(label)
        return "Number photo" if ("close" in n or "number" in n) else "Item photo"
    words = set(norm(label).split())
    for role, alts in RULES:
        if any(all(w in words for w in alt) for alt in alts):
            for app, r in ROLE_OF_APP.items():
                if r == role:
                    return app
    if "latitude" in words:
        return "GPS latitude"
    if "longitude" in words:
        return "GPS longitude"
    return "Note only"


# A word counts only when it stands on its own and nothing just before it turns it round: "not broken" is not broken,
# "not working" is not working, "no theft" is not a theft.
_NEG = re.compile(r"(?:\b(?:no|not|never|without|cannot)|n't)\s+(?:\w+\s+)?(?:\w+\s+(?:or|and|nor)\s+)?$")
STATE_WORDS = [("stolen", r"\b(?:stolen|theft|thieves|thief)\b"), ("removed", r"\b(?:removed|taken down)\b"),
               ("damaged", r"\b(?:damag\w*|broken|broke)\b"), ("dim", r"\b(?:dim|dimmer|dimming|weak)\b"),
               ("faulty", r"\b(?:poor|bad|fault\w*|on and off|one day on|off|stopped|spoil\w*)\b")]
WORKING = r"\b(?:good|fine|ok|okay|work|works|working|lights? up)\b"


def said(pattern, text):
    """(said, denied): the words are there as they stand, or only with a "no" or "not" before them."""
    yes = no = False
    for m in re.finditer(pattern, text):
        if _NEG.search(text[:m.start()]):
            no = True
        else:
            yes = True
    return yes, no


def state_of(text):
    t = (text or "").lower()
    for k, words in STATE_WORDS[:4]:
        if said(words, t)[0]:
            return k
    works, denied = said(WORKING, t)
    if said(STATE_WORDS[4][1], t)[0] or denied:
        return "faulty"
    return "working" if works else ""


def still_of(text):
    t = (text or "").lower().strip()
    if not t:
        return ""
    gone, still_here = said(r"\b(?:gone|missing|stolen)\b", re.sub(r"^no\b", "", t))
    moved, not_moved = said(r"\bmoved\b", t)
    if gone:
        return "gone"
    if moved:
        return "moved"
    if still_here or not_moved or re.match(r"y(es)?\b|still\b", t):
        return "yes"
    if re.match(r"(no|not|n)\b", t):
        return "gone"
    return t


USE_WORDS = {"Home lighting": r"\bhomes?\b", "Children studying": r"\b(?:child\w*|stud(?:y|ies|ying)|read(?:s|ing)?)\b",
             "Shop or trade": r"\b(?:shops?|trad\w*|business)\b", "Farm work or processing": r"\b(?:farm|farming|process\w*)\b",
             "Security outside": r"\b(?:security|outside)\b"}


def uses_of(text):
    t = (text or "").lower()
    return [u for u in USES if said(USE_WORDS[u], t)[0]]


def hours_of(text):
    """Hours of light a night. A clock time ("6pm to 6am"), a minus or more than 24 is not a number of hours: left blank."""
    t = str(text or "").strip().lower()
    m = re.search(r"\d+(?:\.\d+)?", t)
    if not m or t.startswith("-") or re.search(r"\d\s*[ap]\.?m\b", t) or float(m.group(0)) > 24:
        return None
    return float(m.group(0))


# Columns SW Maps adds to every export by itself; they are never survey questions.
SWMAPS_COLUMNS = {norm(h) for h in ("ID", "Remarks", "Time", "Start Time", "End Time", "Geometry", "Latitude", "Longitude", "X", "Y", "Elevation",
                                    "Ortho Height", "Instrument Ht", "Fix ID", "Speed", "Bearing", "Horizontal Accuracy", "Vertical Accuracy",
                                    "PDOP", "HDOP", "VDOP", "Satellites in View", "Satellites in Use", "Length", "Area", "Photos")}


def columns(ex, fieldmap):
    """{role: header} for one export, from the field matching where set, else from the labels."""
    out = {}
    for h in ex.headers:
        if norm(h) in SWMAPS_COLUMNS and not fieldmap.get(h):
            continue
        app = fieldmap.get(h) or app_field_of(h, "PHOTO" if _looks_photo(ex, h) else "TEXT")
        role = ROLE_OF_APP.get(app)
        if role == "photo":
            out.setdefault("photos", []).append(h)
        elif role and role not in out:
            out[role] = h
    return out


def _looks_photo(ex, h):
    vals = [str(r.get(h, "")).lower() for r in ex.rows[:10]]
    return any(v.endswith((".jpg", ".jpeg", ".png")) for v in vals)


def read_visits(name, data, templates, fieldmap):
    """Visits in a monitoring export: (visits, problems). Each visit is a dict for db.add_visit, plus the photo bytes."""
    exports, problems = ingest.read_upload(name, data, templates)
    out = []
    for ex in exports:
        if not ex.accepted:
            continue
        col = columns(ex, fieldmap)
        for r in ex.rows:
            g = lambda k: (r.get(col[k], "") if col.get(k) else "")     # noqa: E731
            num = analysis.lamp_int(g("lamp_number"))
            if num is None:
                problems.append(f"{ex.label}: a record has no lamp number, so it was left out.")
                continue
            when = analysis.parse_time(r.get("Time") or r.get("Start Time"))
            photo = None
            for h in col.get("photos", []):
                f = str(r.get(h, "")).strip()
                if f and f.lower() in ex.photos:
                    photo = (f, ex.photos[f.lower()])
                    break
            state = state_of(g("state")) or state_of(g("damage"))
            still = still_of(g("still"))
            if not state and still == "gone":
                state = "stolen"
            out.append({"lamp": str(num), "at": when.isoformat(timespec="minutes") if when else "", "fa": g("captured_by").strip(),
                        "lat": analysis._f(r.get("Latitude")), "lon": analysis._f(r.get("Longitude")),
                        "acc": analysis._f(r.get("Horizontal Accuracy")), "still": still, "state": state,
                        "hours": hours_of(g("hours")), "battery": g("battery").strip(), "damage": g("damage").strip(),
                        "uses": uses_of(g("uses")), "feedback": (g("feedback") or "").strip(), "farmer": g("farmer").strip(),
                        "photo_name": photo[0] if photo else "", "photo_bytes": photo[1] if photo else None,
                        "export": ex.label, "has": sorted(k for k in col if k != "photos") + (["photo"] if col.get("photos") else [])})
    return out, problems


def bright_spot(data):
    """Share of near-white pixels in a small copy of the picture: a lit lamp shows as a bright spot."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(data)).convert("L")
        im.thumbnail((240, 240))
        px = im.tobytes()
        return sum(1 for p in px if p >= 245) / max(1, len(px))
    except Exception:          # noqa: BLE001
        return None


def photo_checks(visit, photo_bytes, inst_cap, inst_photos):
    """The checks shown under Picture recognition. inst_photos: [(slot, bytes)] from the installation capture."""
    checks, disagree = [], []
    m = None
    if photo_bytes:
        try:
            m = ph.measure(photo_bytes, visit.get("photo_name", ""))
        except Exception:      # noqa: BLE001
            m = None
    if not photo_bytes:
        checks.append({"tone": "warn", "text": "No monitoring photo", "val": "Missing"})
        if visit.get("state") == "working":
            disagree.append("No photo to confirm the lamp is there and working.")
    elif not m:
        checks.append({"tone": "warn", "text": "The photo cannot be opened", "val": "Unreadable"})
    else:
        sharp = (m.get("blur") or 0) >= ph.BLUR_LIMIT
        bright = m.get("brightness")
        checks.append({"tone": "ok" if sharp else "warn", "text": "Photo is clear" if sharp else "Photo is blurred",
                       "val": f"{m.get('width')}×{m.get('height')}"})
        if bright is not None and bright < ph.DARK_LIMIT:
            checks.append({"tone": "warn", "text": "Photo is too dark to see the lamp", "val": f"{round(bright)}/255"})
        spot = bright_spot(photo_bytes)
        if spot is not None:
            checks.append({"tone": "ok" if spot > 0.002 else "info", "text": "A bright spot is seen (lamp may be lit)" if spot > 0.002
                           else "No bright spot (normal for a daylight photo)", "val": f"{spot * 100:.1f}%"})
        for slot, data in inst_photos or []:
            try:
                mi = ph.measure(data, slot)
            except Exception:  # noqa: BLE001
                continue
            if m.get("sha256") and m.get("sha256") == mi.get("sha256"):
                disagree.append(f"The monitoring photo is the installation {slot} photo again (same file).")
            elif m.get("dhash") and mi.get("dhash") and ph.hamming(m["dhash"], mi["dhash"]) <= ph.SAME_PHOTO_BITS:
                disagree.append(f"The monitoring photo looks the same as the installation {slot} photo.")
    if inst_cap and inst_cap.get("lat") is not None and visit.get("lat") is not None:
        d = round(haversine_km(visit["lat"], visit["lon"], inst_cap["lat"], inst_cap["lon"]) * 1000)
        ok = d <= 100
        checks.append({"tone": "ok" if ok else "warn", "text": f"Same spot: {d} m from the installation pin" if ok
                       else f"{d} m from the installation pin", "val": "GPS"})
        if not ok and visit.get("still") in ("yes", "") and visit.get("state") not in ("stolen", "removed"):
            disagree.append(f"The survey says the lamp is in place, but the survey pin is {d} m from the installation pin.")
        visit["dist_m"] = d
    elif inst_cap is None:
        checks.append({"tone": "warn", "text": "No installation record for this lamp number", "val": "—"})
    return {"checks": checks, "agree": not disagree, "note": " ".join(disagree), "read_at": datetime.now().isoformat(timespec="minutes")}
