"""Starts Premium Project from the shared folder, the way every laptop does it.

The shared OneDrive folder holds one copy of the app. Nobody runs that copy: this script makes the laptop's own copy
in %LOCALAPPDATA%\\SolarLampVerification\\versions\\<id> and starts that one, so OneDrive never holds a file the running
app needs, and the app also starts with no internet or when the folder is gone.

At every start:
  1. look at the version in the shared folder (newer or older: whatever is there is the one to use);
  2. when it differs from the laptop's own copy, copy it beside it, install what it needs, and check that it loads;
  3. only then make it the laptop's copy. When a file is still on its way, or it does not load, keep the one it has.

Only Python's own library is used here, because it runs before anything is installed. Run it by hand with:
    python launch.py            (start.bat does this)
    python launch.py --check    (get everything ready but don't start; prints what it did)
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDED = ("app.py", "VERSION", "requirements.txt", "launch.py", "start.bat", "Premium Project.vbs", "premium/users.py", "solar/store.py",
          "templates/premium/index.html", "static/premium/premium.js")
APP_DIRS = ("premium", "solar", "static", "templates", "tools")      # what belongs to the app. Anything else people keep in the folder is left alone.
ROOT_FILES = {"VERSION", "requirements.txt", "README.md", "ACCEPTANCE.md", "Premium Project.vbs", "start.bat", "start.sh", "start_demo.bat", "start_demo.sh", "reset_password.bat", "make_review_pack.bat"}
KINDS = {".py", ".html", ".css", ".js", ".json", ".png", ".jpg", ".svg", ".ico", ".woff", ".woff2", ".ttf", ".swmt"}
SKIP_DIRS = {".git", ".github", "__pycache__", ".pytest_cache", "venv", ".venv", "data", "demo_files", "ui_shots", "tesseract", "tests", "docs", "Premium Project team"}
ENTRY = ("start.bat", "Premium Project.vbs", "launch.py", "reset_password.bat")      # kept at a fixed place, so the desktop icon never breaks
KEEP = 3                       # how many of the laptop's own copies stay
TEXT = {".py", ".html", ".css", ".js", ".txt", ".md", ".bat", ".sh", ".vbs", ".yml", ".json", ".svg", ""}
SETTLE = 600                   # a folder that does not match its file list is used once it has stopped changing for this long


def root():
    base = os.environ.get("SOLAR_ROOT") or os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) if os.environ.get("SOLAR_ROOT") else Path(base) / "SolarLampVerification"


def file_list(folder):
    """The app's own list of files (FILES.json), or {} when it is not there or not whole."""
    try:
        want = json.loads((Path(folder) / "FILES.json").read_text(encoding="utf-8"))
        return want if isinstance(want, dict) else {}
    except (OSError, ValueError):
        return {}


def app_files(folder, listed=None):
    """{path: SHA-256} of the app's own files in a folder: never a spreadsheet or an export someone keeps beside them.
    Windows and Linux line ends count as the same."""
    folder, out = Path(folder), {}
    listed = file_list(folder) if listed is None else listed
    for d, dirs, names in os.walk(folder):
        dirs[:] = sorted(x for x in dirs if x not in SKIP_DIRS)
        for n in sorted(names):
            p = Path(d) / n
            rel = p.relative_to(folder).as_posix()
            if n.endswith((".pyc", ".db", ".part", ".tmp", ".log")) or n in ("desktop.ini", "FILES.json"):
                continue
            if rel not in listed and not (rel in ROOT_FILES or (p.suffix.lower() in KINDS and rel.split("/")[0] in APP_DIRS) or ("/" not in rel and p.suffix == ".py")):
                continue
            out[rel] = fingerprint(p, p.read_bytes())
    return out


def fingerprint(path, data):
    if Path(path).suffix.lower() in TEXT:
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


def build_id(folder, files):
    v = (Path(folder) / "VERSION").read_text(encoding="utf-8").strip()
    return "".join(c for c in v if c.isalnum() or c in ".-")[:20] + "-" + hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:10]


def whole(folder, files):
    """"" when the folder is complete, else what is missing or different from the app's own file list (FILES.json)."""
    miss = [n for n in NEEDED if n not in files]
    if miss:
        return f"{miss[0]} is missing"
    want = file_list(folder)
    miss = [n for n in want if n not in files]
    if miss:
        return f"{miss[0]} is missing"
    diff = [n for n in want if files[n] != want[n]]
    return f"{diff[0]} is not the version it should be" if diff else ""


def write(path, text, encoding="utf-8"):
    """Whole or not at all: a laptop switched off in the middle keeps the old file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding=encoding)
    os.replace(tmp, path)


def read(path):
    try:
        data = Path(path).read_bytes()
        return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8").strip()
    except (OSError, ValueError):
        return ""


def move(src, dst, tries=10, wait=0.5):
    """Rename a folder. On Windows a virus scanner can hold a new file for a moment, so it is tried a few times."""
    for i in range(tries):
        try:
            return os.replace(src, dst)
        except OSError:
            if i == tries - 1:
                raise
            time.sleep(wait)


def looks_like_app(folder):
    return all((Path(folder) / n).is_file() for n in ("app.py", "VERSION", "launch.py"))


def shared_folder(R):
    """The shared folder: the one this was started from, else the one used last, else (it was moved or renamed) the one
    in OneDrive that holds the app beside a "Premium Project team" folder. "" when none can be found now."""
    if HERE != (R / "start").resolve():
        if looks_like_app(HERE):
            write(R / "shared.txt", str(HERE), "utf-16")            # the encoding the desktop icon's script can read, whatever letters the path has
            return str(HERE)
        return ""
    last = read(R / "shared.txt")
    if last and looks_like_app(last):
        return last
    roots = {os.environ.get(k) for k in ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")} - {None, ""}
    for r in sorted(roots):
        for depth in ("*", "*/*", "*/*/*"):
            try:
                hit = next((d for d in sorted(Path(r).glob(depth)) if d.is_dir() and (d / "Premium Project team").is_dir() and looks_like_app(d)), None)
            except OSError:
                hit = None
            if hit:
                write(R / "shared.txt", str(hit), "utf-16")
                return str(hit)
    return ""


def say(R, text):
    """For the start page and the window: what is happening now."""
    print(text, flush=True)
    try:
        if (R / "loading").is_dir():
            write(R / "loading" / "status.js", "window.PPSTATUS=" + json.dumps({"state": "setup", "text": text}) + ";")
    except OSError:
        pass


def python_for(R, app, say_):
    """The laptop's own Python environment with what this copy of the app needs. Raises when it can't be made."""
    if os.environ.get("SOLAR_PYTHON"):                              # tests bring their own
        return os.environ["SOLAR_PYTHON"]
    venv = R / "venv"
    py = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not py.exists():
        say_("First start on this laptop: getting Python ready")
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
        (venv / "installed.txt").unlink(missing_ok=True)
    want = (Path(app) / "requirements.txt").read_bytes().replace(b"\r\n", b"\n")
    have = (venv / "installed.txt").read_bytes().replace(b"\r\n", b"\n") if (venv / "installed.txt").exists() else b""
    if want != have:
        say_("Installing what the app needs. The first start on a laptop takes a few minutes")
        subprocess.run([str(py), "-m", "pip", "install", "-r", str(Path(app) / "requirements.txt")], check=True)
        shutil.copyfile(Path(app) / "requirements.txt", venv / "installed.txt")
    return str(py)


def loads(py, app):
    """Does this copy open? It is loaded with an empty data folder of its own, never this laptop's data."""
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ, SOLAR_DATA=str(Path(tmp) / "data"), SOLAR_SHARED="", PYTHONDONTWRITEBYTECODE="1", SOLAR_NO_BROWSER="1")
        code = "import app; c = app.app.test_client(); assert c.get('/health').status_code == 200 and c.get('/setup').status_code == 200"
        r = subprocess.run([py, "-c", code], cwd=str(app), env=env, capture_output=True, text=True, timeout=300)
    return "" if r.returncode == 0 else (r.stderr.strip().splitlines() or ["it stopped"])[-1]


def ready(R, shared, now=time.time):
    """Get the laptop's own copy ready. Returns (folder of the copy to start or None, its id, a note for the pages)."""
    versions, cur = R / "versions", read(R / "current.txt")
    have = versions / cur if cur and (versions / cur / "app.py").is_file() else None
    note = ""
    if not shared:
        return have, cur, "" if have else "The shared folder can't be found on this laptop. Open it in OneDrive, wait for the green tick, and start the app from there."
    try:
        files = app_files(shared)
        bid = build_id(shared, files)
    except OSError:                                                  # OneDrive holds a file it has not brought down yet
        return have, cur, "OneDrive is still bringing the app's files. Wait for the green tick on the folder, then start again."
    if have and bid == cur:
        return have, cur, ""
    if (versions / bid / "ok").is_file():                            # an older version that is back in the folder and still here
        write(R / "current.txt", bid)
        return versions / bid, bid, ""
    why = whole(shared, files)
    if why:
        # half an update, or someone changed a file by hand. Changed by hand is fine once the folder has stopped moving.
        seen = read(R / "waiting.txt").split("|")
        if seen[0] != bid:
            write(R / "waiting.txt", f"{bid}|{int(now())}")
            seen = [bid, str(int(now()))]
        still = now() - float(seen[1]) >= SETTLE
        if "missing" in why or (have and not still):
            return have, cur, f"The newer app in the shared folder is not complete yet ({why}). This laptop stays on the version it has."
    say(R, "Getting this laptop's own copy of the app ready")
    part = versions / (bid + ".part")
    shutil.rmtree(part, ignore_errors=True)
    try:
        for rel in files:
            (part / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(shared) / rel, part / rel)
        if app_files(part) != files:
            raise OSError("a file changed while it was being copied")
        py = python_for(R, part, lambda t: say(R, t))
        bad = loads(py, part)
        if bad:
            raise RuntimeError(bad)
        (part / "ok").write_text("", encoding="utf-8")
        shutil.rmtree(versions / bid, ignore_errors=True)
        move(part, versions / bid)
    except Exception as e:                                           # noqa: BLE001
        shutil.rmtree(part, ignore_errors=True)
        note = f"The app in the shared folder could not be used ({e}). This laptop stays on the version it has." if have else f"The app could not be made ready: {e}"
        return have, cur, note
    write(R / "current.txt", bid)
    (R / "waiting.txt").unlink(missing_ok=True)
    return versions / bid, bid, ""


def tidy(R, cur):
    """Keep the newest few copies, and the fixed files the desktop icon points at."""
    versions = R / "versions"
    old = sorted((d for d in versions.glob("*") if d.is_dir() and d.name != cur), key=lambda d: d.stat().st_mtime, reverse=True)
    for d in old[KEEP - 1:]:
        shutil.rmtree(d, ignore_errors=True)
    app, start = versions / cur, R / "start"
    for n in ENTRY + ("VERSION", "static/brand/app.ico", "static/brand/logo.png", "static/premium/loading.html"):
        src, dst = app / n, start / n
        try:
            if src.is_file() and (not dst.exists() or dst.read_bytes() != src.read_bytes()):
                dst.parent.mkdir(parents=True, exist_ok=True)
                tmp = dst.with_name(dst.name + ".tmp")
                shutil.copyfile(src, tmp)
                os.replace(tmp, dst)
        except OSError:                                              # in use right now: the next start does it
            pass


def main(argv):
    R = root()
    R.mkdir(parents=True, exist_ok=True)
    shared = shared_folder(R)
    app, bid, note = ready(R, shared)
    if note:
        print(note, flush=True)
    if app is None:
        say(R, note)
        return 1
    tidy(R, bid)
    if os.name == "nt" and "--check" not in argv:                    # the desktop and Start menu icons point at the fixed files, not at OneDrive
        subprocess.Popen(["wscript", "//nologo", "//B", str(R / "start" / "Premium Project.vbs"), "/shortcuts"])
    version = read(app / "VERSION")
    if (R / "loading").is_dir():
        write(R / "loading" / "status.js", f"window.PPVERSION={json.dumps(version)};window.PPSTATUS=null;")
    if "--check" in argv:
        print(json.dumps({"app": str(app), "version": version, "build": bid, "shared": shared, "note": note}))
        return 0
    try:
        py = python_for(R, app, lambda t: say(R, t))
    except (OSError, subprocess.SubprocessError) as e:               # no internet to fetch a package this version wants
        py = R / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if not py.exists():
            say(R, f"The app could not be made ready: {e}")
            return 1
        note = note or "What the app needs could not be checked, because there is no internet. It started with what this laptop has."
        py = str(py)
    env = dict(os.environ, SOLAR_SHARED=shared, SOLAR_BUILD=bid, SOLAR_NOTE=note)
    return subprocess.call([py, "app.py"], cwd=str(app), env=env)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
