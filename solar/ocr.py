"""Reading the lamp number painted or stuck on the pole (Tesseract, on this computer).

The number is looked for in the Up close photo first, then the Full picture, upright and turned a
quarter both ways (numbers are often written down the pole). The answer is one of:
  match       the number typed in SW Maps was read in the photo
  mismatch    a different number was read clearly (confidence >= 80) and the typed one was not
  unreadable  no number could be read: never a guess
The cut-out the number was read from is kept so a reviewer can confirm it by eye.
"""
import io
import os
import shutil
from pathlib import Path

from PIL import Image, ImageFilter, ImageOps

try:
    import pytesseract
except ImportError:          # the app still runs; OCR shows as "not installed"
    pytesseract = None

TESSERACT = None
MISMATCH_CONF = 80
READ_CONF = 30          # lowest confidence kept; MATCH_CONF / MISMATCH_CONF decide what it may mean
MATCH_CONF = 40
MIN_HEIGHT = 14         # px in the enlarged picture: smaller marks are specks, not digits


EXTRA = []              # more places to look, e.g. the app's own copy in the data folder (set by the Engines page)


def find_tesseract(extra=None):
    """Tesseract from SOLAR_TESSERACT, the app's own copy, PATH, the usual Windows installs or a 'tesseract' folder next to the app."""
    global TESSERACT
    if extra is not None:
        EXTRA[:] = list(extra)
    if pytesseract is None:
        TESSERACT = None
        return None
    here = Path(__file__).resolve().parent.parent
    cands = [os.environ.get("SOLAR_TESSERACT"), *EXTRA, shutil.which("tesseract"),
             r"C:\Program Files\Tesseract-OCR\tesseract.exe", r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"]
    for env in ("LOCALAPPDATA", "USERPROFILE"):
        if os.environ.get(env):
            cands += [str(Path(os.environ[env]) / "Programs" / "Tesseract-OCR" / "tesseract.exe"),
                      str(Path(os.environ[env]) / "Tesseract-OCR" / "tesseract.exe")]
    cands += [str(here / "tesseract" / "tesseract.exe"), str(here / "tesseract" / "tesseract"), "/opt/homebrew/bin/tesseract"]
    TESSERACT = next((c for c in cands if c and Path(c).is_file()), None)
    if TESSERACT:
        pytesseract.pytesseract.tesseract_cmd = TESSERACT
    return TESSERACT


find_tesseract()


def available():
    return bool(TESSERACT)


def _variants(im):
    """(name, image, how to map a box back to the original) for each way the number may sit."""
    g = ImageOps.autocontrast(ImageOps.exif_transpose(im).convert("L"), cutoff=1)
    w, h = g.size
    scale = 1600 / max(w, h) if max(w, h) < 1600 else 1.0
    if scale != 1.0:
        g = g.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    g = g.filter(ImageFilter.SHARPEN)
    W, H = g.size
    out = [("upright", g, lambda x, y: (x / scale, y / scale))]
    out.append(("turned left", g.rotate(90, expand=True), lambda x, y: ((W - y) / scale, x / scale)))
    out.append(("turned right", g.rotate(-90, expand=True), lambda x, y: (y / scale, (H - x) / scale)))
    return out


def _tokens(img):
    seen = set()
    for psm in (12,):                    # sparse text: numbers sitting alone on a pole, not a page of text
        cfg = f"--psm {psm} -c tessedit_char_whitelist=0123456789"
        d = pytesseract.image_to_data(img, config=cfg, output_type=pytesseract.Output.DICT, timeout=12)
        for i, txt in enumerate(d["text"]):
            t = (txt or "").strip()
            try:
                conf = float(d["conf"][i])
            except (TypeError, ValueError):
                conf = -1
            box = (d["left"][i], d["top"][i], d["width"][i], d["height"][i])
            if t.isdigit() and 2 <= len(t) <= 4 and conf >= READ_CONF and box[3] >= MIN_HEIGHT and (t, box) not in seen:
                seen.add((t, box))
                yield t, conf, box


def read_number(images, expected=None):
    """images: list of (slot, bytes). Returns {status, read, conf, slot, box, crop (jpeg bytes), tried}."""
    res = {"status": "unreadable", "read": "", "conf": 0, "slot": "", "box": None, "crop": None, "tried": []}
    if not available():
        res["status"] = "no_ocr"
        return res
    exp = None
    try:
        exp = int(str(expected).strip()) if expected not in (None, "") else None
    except ValueError:
        exp = None
    best = None
    for slot, data in images:
        if not data:
            continue
        try:
            im = Image.open(io.BytesIO(data))
            im.load()
        except Exception:      # noqa: BLE001
            continue
        res["tried"].append(slot)
        for how, img, back in _variants(im)[: 3 if "close" in slot.lower() else 1]:   # turned views only for the close-up
            try:
                toks = list(_tokens(img))
            except Exception:  # noqa: BLE001  tesseract timeout or crash: try the next view
                continue
            for t, conf, (x, y, w, h) in toks:
                is_exp = exp is not None and int(t) == exp and conf >= MATCH_CONF
                key = (is_exp, conf >= MISMATCH_CONF, conf)
                if best is None or key > best[0]:
                    (x0, y0), (x1, y1) = back(x, y), back(x + w, y + h)
                    box = (int(min(x0, x1)), int(min(y0, y1)), int(max(x0, x1)), int(max(y0, y1)))
                    best = (key, t, conf, slot, box, im, how)
            if best and best[0][0] and best[2] >= 85:
                break
        if best and best[0][0]:
            break
    if not best:
        return res
    (is_exp, _hi, _), t, conf, slot, box, im, how = best
    res.update(conf=round(conf), slot=slot, box=box, how=how)
    if is_exp:
        res["status"] = "match"
    elif conf >= MISMATCH_CONF and exp is not None:
        res["status"] = "mismatch"
    else:
        res["status"] = "unreadable"
    if res["status"] != "unreadable":
        res["read"] = t
    if res["status"] != "unreadable" and box:
        pad = max(20, (box[3] - box[1]))
        crop = ImageOps.exif_transpose(im).convert("RGB").crop(
            (max(0, box[0] - pad), max(0, box[1] - pad), box[2] + pad, box[3] + pad))
        buf = io.BytesIO()
        crop.save(buf, "JPEG", quality=85)
        res["crop"] = buf.getvalue()
    return res
