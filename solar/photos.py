"""Per-photo facts: fingerprint for duplicates, quality, and everything the tamper report reads.

Nothing here decides fraud. It gathers what the file says about itself so tamper.py can compare it
with the capture it belongs to and with the other photos of the same export.
"""
import hashlib
import io
import re
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import ExifTags, Image, ImageOps

BLUR_LIMIT = 40.0         # variance of the Laplacian below this looks blurred
DARK_LIMIT = 45.0         # mean brightness (0-255) below this looks too dark
SAME_PHOTO_BITS = 6       # dHash difference (of 64) at or below this: the same photo
SIMILAR_BITS = 12         # at or below this: the same scene from almost the same spot

EDITORS = re.compile(r"photoshop|lightroom|snapseed|picsart|gimp|canva|facetune|vsco|meitu|pixlr|airbrush|"
                     r"remini|photo ?editor|polarr|picmonkey|befunky|fotor|whatsapp|instagram|telegram|"
                     r"capcut|inshot|ps express|adobe", re.I)

GPS = 0x8825
EXIF_IFD = 0x8769


def photo_time(fname):
    """SW Maps names each photo <project>_YYYYMMDD_HHMMSSmmm.jpg with the phone's clock when it was taken."""
    m = re.search(r"_(\d{8})_(\d{6})(\d{0,3})\.\w+$", fname or "")
    if not m:
        return None
    try:
        t = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return t + timedelta(milliseconds=int(m.group(3) or 0))


def _ratio(v):
    try:
        return float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        try:
            return v[0] / v[1]
        except Exception:
            return None


def _gps(ifd):
    try:
        lat = ifd.get(2)
        lon = ifd.get(4)
        if not lat or not lon:
            return None
        to = lambda d: _ratio(d[0]) + _ratio(d[1]) / 60 + _ratio(d[2]) / 3600     # noqa: E731
        la, lo = to(lat), to(lon)
        if str(ifd.get(1, "N")).upper().startswith("S"):
            la = -la
        if str(ifd.get(3, "E")).upper().startswith("W"):
            lo = -lo
        if la == 0 and lo == 0:
            return None
        return round(la, 7), round(lo, 7)
    except Exception:
        return None


def _exif_time(v, offset=None):
    try:
        t = datetime.strptime(str(v).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    if offset:
        m = re.match(r"([+-])(\d{2}):?(\d{2})", str(offset))
        if m:
            sign = 1 if m.group(1) == "+" else -1
            t = t.replace(tzinfo=timezone(sign * timedelta(hours=int(m.group(2)), minutes=int(m.group(3)))))
    return t


def measure(data, fname=""):
    """Everything the checks need from one photo file (bytes)."""
    out = {"file": fname, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
           "name_time": photo_time(fname)}
    try:
        im = Image.open(io.BytesIO(data))
        im.load()
    except Exception as e:     # noqa: BLE001  a broken file is a finding, not a crash
        out["error"] = f"cannot be opened ({e.__class__.__name__})"
        return out
    out["format"] = im.format
    out["width"], out["height"] = im.size
    q = getattr(im, "quantization", None) or {}
    out["quality_sig"] = hashlib.md5(repr(sorted((k, tuple(v)) for k, v in q.items())).encode()).hexdigest()[:10] if q else ""
    out["q0"] = int(q[0][0]) if q and 0 in q else None
    icc = im.info.get("icc_profile") or b""
    out["icc_sig"] = hashlib.md5(icc).hexdigest()[:10] if icc else ""
    out["progressive"] = bool(im.info.get("progressive") or im.info.get("progression"))
    apps = [a[0] for a in getattr(im, "applist", [])]
    out["app_segments"] = apps
    # EXIF
    ex = im.getexif()
    tags = {ExifTags.TAGS.get(k, k): v for k, v in ex.items()}
    try:
        sub = ex.get_ifd(EXIF_IFD)
        tags.update({ExifTags.TAGS.get(k, k): v for k, v in sub.items()})
    except Exception:          # noqa: BLE001
        pass
    gps = None
    try:
        gps = _gps(ex.get_ifd(GPS))
    except Exception:          # noqa: BLE001
        pass
    out["exif"] = bool(tags)
    out["make"] = str(tags.get("Make", "") or "").strip("\x00 ")
    out["model"] = str(tags.get("Model", "") or "").strip("\x00 ")
    out["software"] = str(tags.get("Software", "") or "").strip("\x00 ")
    out["taken"] = _exif_time(tags.get("DateTimeOriginal"), tags.get("OffsetTimeOriginal"))
    out["modified"] = _exif_time(tags.get("DateTime"), tags.get("OffsetTime"))
    out["gps"] = gps
    xmp = im.info.get("xmp") or b""
    if isinstance(xmp, bytes):
        xmp = xmp.decode("utf-8", "replace")
    m = re.search(r"CreatorTool[\"'>=\s]+([^<\"']+)", xmp or "")
    out["xmp_tool"] = m.group(1).strip() if m else ""
    out["editor"] = next((s for s in (out["software"], out["xmp_tool"]) if s and EDITORS.search(s)), "")
    # pixels: fingerprint and quality
    g = ImageOps.exif_transpose(im).convert("L")
    w, h = g.size
    a = np.asarray(g.resize((9, 8), Image.LANCZOS), dtype=np.int16)
    out["dhash"] = "".join("1" if b else "0" for b in (a[:, 1:] > a[:, :-1]).flatten())
    g2 = np.asarray(g.resize((480, max(1, int(480 * h / max(1, w))))), dtype=np.float32)
    lap = (-4 * g2[1:-1, 1:-1] + g2[:-2, 1:-1] + g2[2:, 1:-1] + g2[1:-1, :-2] + g2[1:-1, 2:])
    out["blur"] = round(float(lap.var()), 1)
    out["brightness"] = round(float(g2.mean()), 1)
    return out


def hamming(a, b):
    if not a or not b:
        return 64
    return sum(x != y for x, y in zip(a, b))


def style(m):
    """The 'house style' of a photo: how the phone and SW Maps saved it. Photos taken in SW Maps on one
    phone share it; a photo picked from the gallery or sent from another phone usually does not."""
    if not m or m.get("error"):
        return None
    return (tuple(sorted((m.get("width"), m.get("height")))), m.get("quality_sig"), m.get("icc_sig"), m.get("exif"))


def style_text(s):
    if not s:
        return ""
    (a, b), q, icc, exif = s
    return f"{b} x {a} px, encoder {q or 'unknown'}, colour profile {icc or 'none'}, {'with' if exif else 'no'} camera details"
