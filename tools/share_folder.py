"""Put the app in the OneDrive folder the team shares. "Set up shared folder.bat" runs it, on the laptop where the owner pulls:

  1. find the folder: the one that holds "Premium Project team", else a new "Premium Project" folder in this laptop's OneDrive;
  2. say what will happen, and wait for Enter;
  3. copy the app's own files there, those listed in FILES.json and no others, and note the folder for the desktop icon;
  4. open the folder and say what comes next.

Run it again after a pull: only what changed is copied. It reads this laptop's settings and changes nothing in its data.
Only Python's own library is used.
"""
import json
import os
import sqlite3
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import launch  # noqa: E402

NAME, TEAM = "Premium Project", "Premium Project team"
DEEP = 4                       # how many folders down in OneDrive the team folder is looked for


class Stop(Exception):
    """What the person reads when it can't go on. Nothing was copied, unless it says so."""


def onedrives():
    """Every OneDrive folder on this laptop, the work one first."""
    found = [os.environ.get(k) for k in ("OneDriveCommercial", "OneDrive", "OneDriveConsumer")]
    if os.name == "nt":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\OneDrive\Accounts") as accounts:
                names = [winreg.EnumKey(accounts, i) for i in range(winreg.QueryInfoKey(accounts)[0])]
                for n in sorted(names):                              # Business1 comes before Personal
                    try:
                        with winreg.OpenKey(accounts, n) as k:
                            found.append(winreg.QueryValueEx(k, "UserFolder")[0])
                    except OSError:
                        pass
        except OSError:
            pass
    out = []
    for f in found:
        if f and Path(f).is_dir() and Path(f).resolve() not in out:
            out.append(Path(f).resolve())
    return out


def used_now():
    """The folder that holds the team folder this laptop already shares with, or None."""
    data = Path(os.environ["SOLAR_DATA"]) if os.environ.get("SOLAR_DATA") else launch.root() / "data"
    if not (data / "solar.db").is_file():
        return None
    try:
        db = sqlite3.connect((data / "solar.db").as_uri() + "?mode=ro", uri=True, timeout=5)
        try:
            row = db.execute("select value from settings where key='team_folder'").fetchone()
        finally:
            db.close()
        folder = json.loads(row[0]) if row else ""
    except (sqlite3.Error, ValueError):
        return None
    return Path(folder).resolve().parent if folder and Path(folder).is_dir() else None


def look(top, deep=DEEP):
    """(folders that hold a team folder, folders that hold only the app) under a OneDrive folder. One it may not open is passed over."""
    teams, apps, todo = [], [], [(Path(top), 0)]
    while todo:
        d, n = todo.pop()
        try:
            subs = [Path(e.path) for e in os.scandir(d) if e.is_dir()]
        except OSError:
            continue
        if any(s.name == TEAM for s in subs):
            teams.append(d.resolve())
        elif is_app(d):
            apps.append(d.resolve())
        elif n < deep:
            todo += [(s, n + 1) for s in subs if not s.name.startswith(".") and s.name not in ("node_modules", "__pycache__", "venv")]
    return teams, apps


def is_app(folder):
    """This app, put there to share: not a folder someone pulls to."""
    return (folder / "solar" / "store.py").is_file() and (folder / "VERSION").is_file() and not (folder / ".git").exists()


def inside(folder, tops):
    return any(Path(folder) == t or t in Path(folder).parents for t in tops)


def is_free(folder, files):
    """May the app be put here? Yes when it is new, is already this app, or holds nothing by the same names."""
    if not folder.exists() or (folder / TEAM).is_dir() or is_app(folder):
        return True
    return not any((folder / n).exists() for n in {rel.split("/")[0] for rel in files} | {"FILES.json"})


def pick(question, options):
    print(question)
    for i, o in enumerate(options, 1):
        print(f"  {i}. {o}")
    while True:
        a = input("Type the number and press Enter: ").strip()
        if a.isdigit() and 1 <= int(a) <= len(options):
            return options[int(a) - 1]


def choose(files):
    """(the shared folder, a note when the team's work is in another place that OneDrive does not share)."""
    tops, now = onedrives(), used_now()
    if now and (now != HERE or inside(now, tops)):
        return now, ""
    if not tops:
        raise Stop("OneDrive is not set up on this laptop. Open OneDrive, sign in, and start this again.")
    print("Looking for your team folder in OneDrive...", flush=True)
    seen = [look(t) for t in tops]
    teams, apps = (sorted({f for x in seen for f in x[i]}) for i in (0, 1))
    if teams or apps:
        found = teams or apps
        to = found[0] if len(found) == 1 else pick("The app is in more than one folder in OneDrive. Which one do you share?", found)
    else:
        top = tops[0] if len(tops) == 1 else pick("This laptop has more than one OneDrive. Which one do you share from?", tops)
        to = next(f for f in (top / (NAME + x) for x in ("", " app", *(f" app {n}" for n in range(2, 100)))) if f != HERE and is_free(f, files))
    return to, "moved" if now else ""


def number(v):
    return tuple(int(x) for x in v.split(".") if x.isdigit())


def put(to, files):
    """Copy what is new or changed, and take away the app's own files that this version no longer has. FILES.json goes last:
    until it is there, the other laptops see an update that is not complete and stay on the version they have."""
    old, copied = launch.file_list(to), 0
    for rel in [*files, "FILES.json"]:
        data, dst = (HERE / rel).read_bytes(), to / rel
        if dst.is_file() and dst.read_bytes() == data:
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp")
        tmp.write_bytes(data)
        launch.move(tmp, dst)
        copied += 1
    for rel, was in old.items():
        p = to / rel
        if rel not in files and to in p.resolve().parents and p.is_file() and launch.fingerprint(p, p.read_bytes()) == was:
            p.unlink()
    return copied


def close_app():
    """A copy that is open still belongs to the folder it was started from. It is asked to close, as an update does."""
    url = f"http://127.0.0.1:{os.environ.get('SOLAR_PORT') or 5057}"
    try:
        with urllib.request.urlopen(url + "/health", timeout=2) as r:
            if "build" not in json.loads(r.read()):
                return False
        urllib.request.urlopen(urllib.request.Request(url + "/api/quit", data=b"", method="POST"), timeout=5).close()
        return True
    except (OSError, ValueError):
        return False


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(errors="replace")                              # a folder name may hold letters this window can't show
    files = launch.file_list(HERE)
    why = launch.whole(HERE, launch.app_files(HERE)) if files else "FILES.json is missing"
    if why:
        raise Stop(f"The app in this folder is not complete ({why}). Pull again, then start this again. Nothing was copied.")
    to, note = choose(files)
    if to == HERE:
        print(f"This folder is already the one you share:\n  {to}\nNothing had to be copied.")
        return 0
    mine, theirs = launch.read(HERE / "VERSION"), launch.read(to / "VERSION") if (to / "solar").is_dir() else ""
    print(f"\nVersion {mine} of the app goes in this folder:\n  {to}\nOnly the app's own files are copied. Your data, backups and spreadsheets stay where they are.")
    if theirs:
        print(f"It holds version {theirs} now.")
    print("If Premium Project is open on this laptop, it closes. Your work is saved.\n")
    if theirs and number(theirs) > number(mine):
        if input(f"The folder has a NEWER version than this one. Pull first, or type BACK to put everyone back on {mine}: ").strip().upper() != "BACK":
            raise Stop("Nothing was copied.")
    else:
        input("Press Enter to go on, or close this window to stop. ")
    try:
        n = put(to, files)
    except OSError as e:
        raise Stop(f"A file could not be copied ({e}). Wait until OneDrive shows a green tick, then start this again.") from e
    launch.write(launch.root() / "shared.txt", str(to), "utf-16")    # the desktop icon takes its updates from there now
    close_app()
    print(f"\nDone. {n} files copied." if n else "\nDone. The folder already had this version.")
    print("\nNext:")
    if (to / TEAM).is_dir():
        steps = [f"Double-click {NAME} in the folder that opens now, and sign in.", "Wait for the green tick in OneDrive. Everyone gets this version the next time they start the app."]
    else:
        steps = [f"Double-click {NAME} in the folder that opens now, and sign in.",
                 *(["On Team sharing, press Stop sharing on this laptop. It shares in a folder that is not in OneDrive."] if note else []),
                 "On Team sharing, press Start sharing.",
                 "Add each person on Users.",
                 f'In OneDrive, share the folder "{to.name}" with them, with Can edit.',
                 f"Each person double-clicks {NAME} in that folder once."]
    for i, s in enumerate(steps, 1):
        print(f"  {i}. {s}")
    if os.name == "nt" and not os.environ.get("SOLAR_NO_BROWSER"):
        os.startfile(to)                                             # noqa: S606
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (Stop, EOFError, KeyboardInterrupt) as e:
        print("\n" + (str(e) or "Stopped. Nothing was copied."))
        raise SystemExit(1) from None
