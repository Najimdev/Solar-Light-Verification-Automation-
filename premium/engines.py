"""The engines the checks use, what state each is in, and how to put Tesseract on this laptop.

Like the card app's engines.py, the app can keep its own copy of Tesseract in the data folder
(data/engines/Tesseract-OCR), so it works without an installer or admin rights. A copy gets there in one of
three ways, all from the Engines page:
  * the official Windows installer (UB Mannheim build), then Re-check: the app finds the usual install folders;
  * a zip of a Tesseract-OCR folder (for example one copied from a colleague's laptop), uploaded on the page;
  * a folder path, for example a shared OneDrive folder the team keeps a copy in.
The photo checks (no pole, same photo twice, tamper) are written in the app itself and need no download.
"""
import importlib
import io
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from solar import ocr

INSTALLER_PAGE = "https://github.com/UB-Mannheim/tesseract/wiki"
EXE = "tesseract.exe" if sys.platform.startswith("win") else "tesseract"
PACKAGES = (("pytesseract", "pytesseract", "talks to Tesseract"), ("PIL", "Pillow", "opens the photos"),
            ("openpyxl", "openpyxl", "reads and writes Excel"), ("reportlab", "reportlab", "makes the PDF checklists"),
            ("pyzipper", "pyzipper", "password-protected proof packs"), ("waitress", "waitress", "serves the app"))


def local_dir(data):
    return Path(data) / "engines" / "Tesseract-OCR"


_STATUS = {}


def find(data):
    """Look for Tesseract again, including the app's own copy. Returns the path or None."""
    d = local_dir(data)
    _STATUS.clear()
    return ocr.find_tesseract([str(d / "tesseract.exe"), str(d / "tesseract")])


def _run(exe, *args):
    try:
        r = subprocess.run([exe, *args], capture_output=True, text=True, timeout=8)
        return (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""


def tesseract_status(data):
    """Where Tesseract is, its version and languages (worked out once per find, as it runs the program)."""
    if ocr.TESSERACT in _STATUS:
        return dict(_STATUS[ocr.TESSERACT])
    _STATUS[ocr.TESSERACT] = s = _tesseract_status(data)
    return dict(s)


def _tesseract_status(data):
    exe = ocr.TESSERACT
    s = dict(ok=bool(exe), path=exe or "", version="", langs=[], own=False, package=ocr.pytesseract is not None)
    if not exe:
        return s
    s["own"] = Path(exe).resolve().is_relative_to(local_dir(data).resolve()) if local_dir(data).exists() else False
    out = _run(exe, "--version")
    first = out.strip().splitlines()[0] if out.strip() else ""
    s["version"] = first.replace("tesseract", "").strip() or "unknown"
    langs = _run(exe, "--list-langs").split()
    s["langs"] = [x for x in langs if x.isalpha() and len(x) <= 8 and x not in ("List", "of", "available", "languages")]
    s["eng"] = "eng" in s["langs"]
    return s


def packages():
    out = []
    for mod, pip_name, what in PACKAGES:
        try:
            importlib.import_module(mod)
            from importlib.metadata import version
            try:
                v = version(pip_name)
            except Exception:              # noqa: BLE001
                v = ""
            out.append(dict(name=pip_name, what=what, ok=True, version=v))
        except Exception:                  # noqa: BLE001
            out.append(dict(name=pip_name, what=what, ok=False, version=""))
    return out


def _tesseract_root(names):
    """The folder (inside a zip or a folder listing) that holds the Tesseract program, or None."""
    best = None
    for n in names:
        p = n.replace("\\", "/")
        if p.lower().endswith("/tesseract.exe") or p.lower() == "tesseract.exe" or p.endswith("/tesseract") or p == "tesseract":
            root = p.rsplit("/", 1)[0] if "/" in p else ""
            if best is None or len(root) < len(best):
                best = root
    return best


def _swap_in(src, data):
    """Put the folder src in place of the app's own Tesseract copy."""
    dest = local_dir(data)
    dest.parent.mkdir(parents=True, exist_ok=True)
    old = dest.with_name("Tesseract-OCR.old")
    if old.exists():
        shutil.rmtree(old, ignore_errors=True)
    if dest.exists():
        dest.rename(old)
    shutil.copytree(src, dest)
    shutil.rmtree(old, ignore_errors=True)
    return dest


def install_zip(data, blob):
    """Unpack a zip of a Tesseract-OCR folder into the app's own copy. Returns (ok, message)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile:
        return False, "That file is not a zip. Zip the whole Tesseract-OCR folder and upload the zip."
    names = [i.filename for i in z.infolist() if not i.is_dir()]
    root = _tesseract_root(names)
    if root is None:
        return False, "The zip has no tesseract.exe in it. Zip the whole Tesseract-OCR folder (the one with tesseract.exe)."
    pre = (root + "/") if root else ""
    if not any(n.replace("\\", "/").startswith(pre + "tessdata/") and n.endswith(".traineddata") for n in names):
        return False, "The zip has tesseract.exe but no tessdata folder with languages. Zip the whole Tesseract-OCR folder."
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "Tesseract-OCR"
        out.mkdir()
        base = out.resolve()
        for i in z.infolist():
            n = i.filename.replace("\\", "/")
            if i.is_dir() or not n.startswith(pre):
                continue
            target = (out / n[len(pre):]).resolve()
            if not target.is_relative_to(base):          # a name that tries to leave the folder
                return False, "The zip has a file that points outside its folder, so it was not used."
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)
        if not sys.platform.startswith("win"):
            for f in out.glob("tesseract*"):
                f.chmod(0o755)
        _swap_in(out, data)
    return True, "Tesseract copied into the app's engines folder."


def install_folder(data, folder):
    """Copy a Tesseract-OCR folder (local or a shared OneDrive folder) into the app's own copy."""
    f = Path((folder or "").strip().strip('"'))
    if not str(f) or not f.is_dir():
        return False, "That folder can't be found on this laptop."
    if not (f / EXE).is_file() and not (f / "tesseract.exe").is_file():
        sub = f / "Tesseract-OCR"
        if (sub / EXE).is_file() or (sub / "tesseract.exe").is_file():
            f = sub
        else:
            return False, "That folder has no tesseract.exe in it. Pick the Tesseract-OCR folder itself."
    if not (f / "tessdata").is_dir():
        return False, "That folder has no tessdata folder with languages."
    _swap_in(f, data)
    return True, f"Tesseract copied from {f}."


def remove_own(data):
    d = local_dir(data)
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)
    return not d.exists()
