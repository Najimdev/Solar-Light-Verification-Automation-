"""Backups of this laptop's work, and putting one back (like the card app's Backups page).

A backup is one zip: the database (reviews, decisions, users, contacts, settings, the audit trail) and the data
folders (uploads, templates, monitoring photos, seals, exports). Tesseract and caches are left out; the app makes
them again.

* Back up now, any time. Automatic backup makes one a day, the first time the app is open after the hour chosen;
  the newest 7 automatic ones are kept, the ones made by hand are never removed.
* Where they go: a USB disk, a second drive or your own OneDrive. Not the team folder or the data folder itself,
  which every teammate (or a wipe) would reach. The default is the data folder's "backups" folder.
* Restore: a safety backup of the laptop is made first, then the backup is put back the next time the app starts
  (the database can't be swapped while the app runs). The laptop keeps its own team link.
"""
import json
import secrets
import shutil
import socket
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from . import golive, team

KEEP_AUTO = 7
PENDING = "restore_pending.zip"


def folder(S, data_dir):
    f = S.get("backup_folder") or ""
    return Path(f) if f else Path(data_dir) / "backups"


def set_folder(S, data_dir, path):
    p = Path((path or "").strip().strip('"')) if (path or "").strip() else None
    if p is None:
        S.put("backup_folder", "")
        return True, "Backups go to the data folder's backups folder."
    team = (S.get("team_folder") or "").lower()
    data = str(Path(data_dir).resolve()).lower()
    full = str(p.resolve()).lower() if p.exists() else str(p).lower()
    if team and full.startswith(team):
        return False, "Not the team folder: every teammate would get a copy of your backups."
    if full.startswith(data):
        return False, "Not inside the data folder: pick a USB disk, a second drive or your own OneDrive."
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        return False, "That folder can't be made on this laptop."
    S.put("backup_folder", str(p))
    return True, f"Backups now go to {p}."


def make(S, data_dir, kind="manual"):
    path = golive.backup(S, data_dir, out=folder(S, data_dir), prefix=f"backup_{kind}")
    good, msg = golive.verify(path)
    checks = S.get("backup_checks") or {}
    checks[path.name] = "ok" if good else msg
    S.put("backup_checks", checks)
    if not good:
        raise OSError("the new backup failed its check: " + msg)
    if kind == "auto":
        autos = sorted(folder(S, data_dir).glob("backup_auto_*.zip"))
        for old in autos[:-KEEP_AUTO]:
            try:
                old.unlink()
            except OSError:
                pass
        S.put("backup_last_auto", datetime.now().strftime("%Y-%m-%d"))
    return path


def listing(S, data_dir):
    out = []
    seen = set()
    for d in {folder(S, data_dir), Path(data_dir) / "backups"}:
        if not d.is_dir():
            continue
        for p in d.glob("*.zip"):
            if p.name in seen:
                continue
            seen.add(p.name)
            st = p.stat()
            kind = "Automatic" if p.name.startswith("backup_auto") else "Before a wipe" if p.name.startswith("before_wipe") \
                else "Safety copy" if p.name.startswith("before_restore") else "By hand"
            chk = (S.get("backup_checks") or {}).get(p.name)
            out.append(dict(name=p.name, size=f"{st.st_size / 1e6:.1f} MB", at=datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                            kind=kind, path=str(p), checked="ok" if chk == "ok" else (chk or ""), mtime=st.st_mtime))
    return sorted(out, key=lambda x: x["mtime"], reverse=True)


def find(S, data_dir, name):
    for b in listing(S, data_dir):
        if b["name"] == Path(name).name:
            return Path(b["path"])
    return None


def auto_due(S):
    if not S.get("backup_auto"):
        return False
    hour = int(S.get("backup_hour") or 12)
    return datetime.now().hour >= hour and S.get("backup_last_auto") != datetime.now().strftime("%Y-%m-%d")


def check(zpath):
    """(ok, message, what it holds) for a backup zip."""
    try:
        z = zipfile.ZipFile(zpath)
    except (zipfile.BadZipFile, OSError):
        return False, "That file is not a backup zip.", {}
    names = z.namelist()
    if "solar.db" not in names:
        return False, "That zip has no database in it, so it is not a Premium Project backup.", {}
    for n in names:
        if n.startswith("/") or ".." in Path(n).parts:
            return False, "That zip has a file that points outside the data folder, so it was not used.", {}
    held = {k: sum(1 for n in names if n.startswith(k + "/")) for k in golive.FOLDERS}
    return True, "", held


def stage(S, data_dir, zpath):
    """Make a safety copy, then leave the backup to be put back when the app next starts."""
    good, msg, _ = check(zpath)
    if not good:
        return False, msg
    safety = golive.backup(S, data_dir, out=Path(data_dir) / "backups", prefix="before_restore")
    shutil.copy2(zpath, Path(data_dir) / PENDING)
    return True, safety.name


def apply_pending(data_dir):
    """Called as the app starts, before the database is opened. Returns a message, or '' when nothing was waiting."""
    data_dir = Path(data_dir)
    z = data_dir / PENDING
    if not z.exists():
        return ""
    good, msg, _ = check(z)
    if not good:
        z.rename(data_dir / (PENDING + ".bad"))
        return "The waiting backup could not be used: " + msg
    keep = {}
    db = data_dir / "solar.db"
    if db.exists():
        try:
            con = sqlite3.connect(str(db))
            keep = {k: v for k, v in con.execute("select key, value from settings where key in ('team_folder','team_device','team_id')")}
            con.close()
        except sqlite3.Error:
            keep = {}
    for name in golive.FOLDERS:
        d = data_dir / name
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    for suffix in ("", "-wal", "-shm"):
        p = data_dir / f"solar.db{suffix}"
        if p.exists():
            p.unlink()
    with zipfile.ZipFile(z) as zf:
        zf.extractall(data_dir)
    con = sqlite3.connect(str(db))
    for k, v in keep.items():
        con.execute("insert or replace into settings(key,value) values(?,?)", (k, v))
    if "team_id" not in keep:
        # another computer, or this one after it was emptied: a place of its own in the team folder, so the old laptop, if it
        # still runs, never writes over this one's work
        had = {k: json.loads(v) for k, v in con.execute("select key, value from settings where key in ('team_folder','team_device')")}
        if had.get("team_folder"):
            taken = {had.get("team_device")} | {p.name for p in (Path(had["team_folder"]) / "devices").glob("*")}
            name, n = team.clean_name(socket.gethostname()), 1
            while (name if n == 1 else f"{name[:36]}-{n}") in taken:
                n += 1
            con.execute("insert or replace into settings(key,value) values('team_device',?)", (json.dumps(name if n == 1 else f"{name[:36]}-{n}"),))
            con.execute("insert or replace into settings(key,value) values('team_id',?)", (json.dumps(secrets.token_hex(8)),))
    con.execute("delete from settings where key='team_seen'")          # everything in the team folder is read once more: the backup is older than it
    if con.execute("select 1 from settings where key='team_lead' and value='1'").fetchone() and "role_at" in [r[1] for r in con.execute("pragma table_info(users)")]:
        # the admin's laptop says who has access: what its list shows now must win over later changes the others still hold
        con.execute("update users set role_at=?", (datetime.now().replace(microsecond=0).isoformat(sep=" "),))
    # the admin's laptop put back on another computer: this one becomes the admin's laptop, and the old one gives way
    con.execute("update settings set value=? where key='team_lead_at'", (json.dumps(datetime.now().replace(microsecond=0).isoformat(sep=' ')),))
    # files are found where they were unpacked, even if the backup came from another laptop or data folder
    for i, path in con.execute("select id, path from uploads").fetchall():
        con.execute("update uploads set path=? where id=?", (str(data_dir / "uploads" / Path(path or "").name), i))
    try:
        for i, proj, path in con.execute("select id, project, path from templates").fetchall():
            con.execute("update templates set path=? where id=?", (str(data_dir / "templates" / proj / Path(path or "").name), i))
    except sqlite3.Error:
        pass
    con.commit()
    con.close()
    z.unlink()
    return "A backup was put back."
