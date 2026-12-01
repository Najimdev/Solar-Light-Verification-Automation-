"""Tamper evidence: what each photo and each export says about itself, compared with the capture.

THE RULE: metadata can show that a photo or file is INCONSISTENT with a live SW Maps capture. It can
never prove a photo is genuine (EXIF is easy to strip or forge; SW Maps strips it itself) and a flag is
never proof of fraud (a gallery photo may be a real photo of the real lamp). So every result is a
reason to ask the field coordinator, and the report always says what was NOT checked.

Photo verdicts:  suspect (a strong inconsistency)  >  check (worth asking)  >  consistent (no sign found).
"""
import re
from collections import Counter
from datetime import timedelta
from statistics import median

from . import photos as ph

LATE_EXPORT_DAYS = 2            # an export shared later than this after capture is a higher-risk window
PHOTO_BEFORE_MIN = 5            # photo older than its point by more than this: taken before the capture
PHOTO_AFTER_MIN = 30            # photo more than this after its point
EXIF_NAME_SECONDS = 90          # EXIF time and the SW Maps file-name time may differ by this much
GPS_FAR_M = 150                 # EXIF position further than this from the pin
ENTRY_SPREAD_SECONDS = 10       # SW Maps writes every file of an export within this many seconds
TIME_FORMAT = re.compile(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}:\d{2}\.\d{3} GMT[+-]\d{2}:\d{2}$")

SEV_ORDER = {"suspect": 3, "check": 2, "consistent": 1}


def _flag(sev, code, text, **ev):
    return {"sev": sev, "code": code, "text": text, "evidence": ev}


def export_style_majority(metas):
    """The most common 'house style' among the export's photos, and how many share it."""
    styles = [ph.style(m) for m in metas if m]
    styles = [s for s in styles if s]
    if len(styles) < 3:
        return None, 0
    s, n = Counter(styles).most_common(1)[0]
    return (s, n) if n >= max(2, len(styles) // 2 + 1) else (None, 0)


def check_photo(meta, cap, majority, other_hits):
    """Flags for one photo. meta: photos.measure(); cap: the capture it belongs to;
    majority: the export's house style; other_hits: [(other photo label, bits)] of identical/similar photos."""
    flags = []
    if not meta:
        return flags
    if meta.get("error"):
        return [_flag("suspect", "unreadable_file", f"the file {meta['error']}: it may be corrupt or not a photo")]
    when = cap.get("time")
    nt, taken, mod = meta.get("name_time"), meta.get("taken"), meta.get("modified")
    # --- 1. does it look like it was saved by the SW Maps camera, like the rest of this export?
    st = ph.style(meta)
    if majority and st and st != majority:
        flags.append(_flag("check", "different_style",
                           "saved differently from the other photos in this export "
                           f"({ph.style_text(st)} instead of {ph.style_text(majority)}): it may not have been taken inside SW Maps",
                           this=ph.style_text(st), usual=ph.style_text(majority)))
    if meta.get("exif") and (meta.get("make") or meta.get("model")):
        flags.append(_flag("check", "camera_details",
                           f"carries full camera details ({(meta.get('make') + ' ' + meta.get('model')).strip()}), which SW Maps' own "
                           "camera does not keep: it was probably taken with the phone camera app or picked from the gallery",
                           camera=(meta.get("make") + " " + meta.get("model")).strip()))
    # --- 2. editing traces
    if meta.get("editor"):
        flags.append(_flag("suspect", "editing_software", f"was saved by editing or sharing software: {meta['editor']}", software=meta["editor"]))
    if taken and mod and abs((mod - taken).total_seconds()) > 60:
        flags.append(_flag("check", "modified_after_taken",
                           f"changed after it was taken (taken {taken:%d %b %H:%M:%S}, saved {mod:%d %b %H:%M:%S})"))
    # --- 3. times
    if taken and nt and abs((taken.replace(tzinfo=None) - nt).total_seconds()) > EXIF_NAME_SECONDS:
        flags.append(_flag("suspect", "exif_vs_name_time",
                           f"the camera says it was taken at {taken:%d %b %H:%M:%S} but its SW Maps file name says {nt:%d %b %H:%M:%S}: the file was renamed or re-saved",
                           exif=f"{taken:%Y-%m-%d %H:%M:%S}", name=f"{nt:%Y-%m-%d %H:%M:%S}"))
    ref = nt or (taken.replace(tzinfo=None) if taken else None)
    if ref and when:
        w = when.replace(tzinfo=None)
        d = (ref - w).total_seconds() / 60
        if d < -PHOTO_BEFORE_MIN:
            flags.append(_flag("check", "photo_before_point",
                               f"was taken {abs(d):.0f} min before this point was recorded ({ref:%d %b %H:%M} against {w:%d %b %H:%M}): an earlier photo may have been reused",
                               minutes=round(d)))
        elif d > PHOTO_AFTER_MIN:
            flags.append(_flag("check", "photo_after_point",
                               f"was taken {d:.0f} min after this point was recorded ({ref:%d %b %H:%M} against {w:%d %b %H:%M}): captured later than the pin",
                               minutes=round(d)))
    elif not ref and when:
        flags.append(_flag("check", "no_time_in_name",
                           "its file name does not carry the SW Maps time, so the file was renamed or did not come from SW Maps"))
    # --- 4. position
    g = meta.get("gps")
    if g and cap.get("lat") is not None:
        from .places import haversine_km
        m = haversine_km(g[0], g[1], cap["lat"], cap["lon"]) * 1000
        if m > GPS_FAR_M:
            flags.append(_flag("suspect", "exif_gps_far", f"its own GPS position is {m:.0f} m from the lamp's pin: taken somewhere else", metres=round(m)))
    # --- 5. same picture elsewhere
    for label, bits, same_lamp in other_hits:
        if bits == 0 and not same_lamp:
            flags.append(_flag("suspect", "same_file", f"is the identical file used for {label}", other=label))
        elif bits <= ph.SAME_PHOTO_BITS and not same_lamp:
            flags.append(_flag("suspect", "same_picture", f"is the same picture as {label} (only {bits} of 64 fingerprint bits differ)", other=label, bits=bits))
        elif same_lamp:
            flags.append(_flag("check", "same_as_other_slot", f"is almost the same picture as {label} (only {bits} of 64 fingerprint bits differ): it does not show anything new", other=label, bits=bits))
    if meta.get("blur", 99) < ph.BLUR_LIMIT:
        flags.append(_flag("check", "blurred", "looks blurred"))
    if meta.get("brightness", 99) < ph.DARK_LIMIT:
        flags.append(_flag("check", "dark", "looks too dark"))
    return flags


def verdict(flags):
    if any(f["sev"] == "suspect" for f in flags):
        return "suspect"
    if any(f["sev"] == "check" for f in flags):
        return "check"
    return "consistent"


# ------------------------------------------------------------------ export-level
def check_export(ex, captures):
    """Signs that the export itself was changed after SW Maps wrote it, or shared late."""
    out = []
    times = {k: v for k, v in ex.entry_times.items() if v}
    if len(times) >= 3:
        secs = sorted(v.timestamp() for v in times.values())
        mid = median(secs)
        csv_t = times.get(next((k for k in times if k.lower().endswith(ex.layer_file.lower())), ""))
        if csv_t and abs(csv_t.timestamp() - mid) > ENTRY_SPREAD_SECONDS:
            out.append(_flag("suspect", "csv_changed_after_export",
                             f"the data file {ex.layer_file} was saved {abs(csv_t.timestamp() - mid) / 60:.0f} min "
                             f"{'after' if csv_t.timestamp() > mid else 'before'} the other files in the export: it may have been edited",
                             csv_time=f"{csv_t:%Y-%m-%d %H:%M:%S}"))
        odd = [k for k, v in times.items() if abs(v.timestamp() - mid) > ENTRY_SPREAD_SECONDS and not k.lower().endswith(ex.layer_file.lower())]
        if odd:
            out.append(_flag("check", "files_saved_apart", f"{len(odd)} file(s) in the export were saved at a different time from the rest, e.g. {odd[0]}",
                             files=odd[:5]))
    # Excel traces
    raw = ex.csv_raw or b""
    if raw:
        crlf, lf = raw.count(b"\r\n"), raw.count(b"\n") - raw.count(b"\r\n")
        if ex.kind == "csv" and crlf and lf:
            out.append(_flag("check", "mixed_line_endings", f"the data file mixes line endings ({crlf} Windows, {lf} other) while SW Maps writes one kind throughout: lines were added or changed in an editor"))
        bad = [r.get("Time") for r in ex.rows if r.get("Time") is not None and not TIME_FORMAT.match(r["Time"])]
        if bad:
            out.append(_flag("suspect", "time_format_changed", f"{len(bad)} time value(s) are not in the form SW Maps writes (e.g. \"{bad[0]}\"): the file was edited in a spreadsheet", examples=bad[:3]))
        ids = [r.get("ID") for r in ex.rows if r.get("ID") is not None]
        if ids and any(i and re.fullmatch(r"\d+", i) for i in ids) and not any(re.fullmatch(r"\d+\.\d", i or "") for i in ids):
            out.append(_flag("check", "number_format_changed", "feature numbers are written 1, 2, 3 instead of 1.0, 2.0, 3.0 as SW Maps writes them: the file was re-saved in a spreadsheet"))
    # layer vs FEATURE_POINTS
    if ex.points and ex.rows:
        if len(ex.points) != len(ex.rows):
            out.append(_flag("suspect", "points_count", f"the data file has {len(ex.rows)} points but the export's FEATURE_POINTS file has {len(ex.points)}: points were added or deleted", layer=len(ex.rows), points=len(ex.points)))
        else:
            diff = []
            for i, (a, b) in enumerate(zip(ex.rows, ex.points), 1):
                try:
                    dl = max(abs(float(a["Latitude"]) - float(b.get("Lat", b.get("Latitude")))), abs(float(a["Longitude"]) - float(b.get("Lon", b.get("Longitude")))))
                except (KeyError, TypeError, ValueError):
                    dl = 0
                if a.get("Time") != b.get("Time") or dl > 1e-6:
                    diff.append(i)
            if diff:
                out.append(_flag("suspect", "points_differ", f"point(s) {', '.join(map(str, diff[:8]))} differ between the data file and FEATURE_POINTS (time or position): one of them was edited", rows=diff))
    # late sharing
    if times and captures:
        last = max(c["time"] for c in captures if c.get("time"))
        stamp = max(times.values())
        lag = (stamp - last.replace(tzinfo=None)).total_seconds() / 86400
        if lag > LATE_EXPORT_DAYS:
            out.append(_flag("check", "late_export", f"the export was written {lag:.0f} days after the last capture ({last:%d %b}): the longer the gap, the more time the data could be changed before sharing",
                             days=round(lag, 1)))
    return out
