"""Before going live: wipe the test run, after saving a backup of everything first.

Like the card app's "Before going live", this clears the work done while trying the app out, and keeps the setup:

Cleared   SW Maps uploads (installation and monitoring) and their files, reviews, flag decisions, send-backs,
          justifications, corrections, email drafts and their files, install dates, monitoring visits, repairs,
          follow-up plans, sealed proofs, proof packs and the checks' saved results.
          The database files (allocation, farmer list) too, unless "keep database files" is ticked.
Kept      logins, projects, SW Maps templates and their field matches, settings and check limits, the place list,
          the engines, and the audit trail (which records the wipe, so the chain of entries stays whole).

The backup is a zip of the database and every data folder, in the data folder's "backups" folder.
"""
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

FOLDERS = ("uploads", "exports", "monitoring", "seals", "templates", "published")
# (table, what it holds) for the work of a test run
WORK = (("review", "review stages"), ("flagdec", "flag decisions"), ("sendback", "send-back lines"), ("emails", "email drafts"),
        ("visits", "monitoring visits"), ("missues", "repairs"), ("followplan", "follow-up plans"), ("seals", "sealed proofs"),
        ("packs", "proof packs"), ("seen", "read marks"), ("just", "justifications"), ("corrections", "corrections"),
        ("decisions", "check decisions"), ("issues", "questions from managers"), ("issue_msgs", "messages in the Issue box"))
DBFILE_KINDS = ("allocation", "dbfile")


def backup(store, data_dir, out=None, prefix="before_wipe"):
    """Zip the database (a consistent copy) and the data folders. Returns the zip's path."""
    data_dir = Path(data_dir)
    out = Path(out) if out else data_dir / "backups"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{prefix}_{datetime.now():%Y-%m-%d_%H%M%S}.zip"
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "solar.db"
        with store.lock:
            dst = sqlite3.connect(str(copy))
            store.db.backup(dst)
            dst.close()
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
            z.write(copy, "solar.db")
            for name in FOLDERS:
                d = data_dir / name
                if not d.is_dir():
                    continue
                for f in d.rglob("*"):
                    if f.is_file() and not (name == "published" and "work" in f.relative_to(d).parts):     # an opened copy is made again when needed
                        z.write(f, str(f.relative_to(data_dir)))
    return path


def verify(path):
    """(ok, message): the zip opens, every file in it reads back, and its database passes SQLite's own check."""
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
            if bad:
                return False, f"{bad} in the backup is damaged."
            if "solar.db" not in z.namelist():
                return False, "The backup has no database in it."
            with tempfile.TemporaryDirectory() as tmp:
                z.extract("solar.db", tmp)
                con = sqlite3.connect(str(Path(tmp) / "solar.db"))
                r = con.execute("pragma quick_check").fetchone()[0]
                n = con.execute("select count(*) from audit").fetchone()[0]
                con.close()
        if r != "ok":
            return False, f"The database in the backup has a problem ({r})."
        return True, f"Checked: it opens and its database is whole ({n} audit entries)."
    except (zipfile.BadZipFile, OSError, sqlite3.Error) as e:
        return False, f"The backup could not be read back ({e})."


def counts(store, keep_dbfiles=False):
    """What a wipe would remove, as [(label, n)], without changing anything."""
    db = store.db
    with store.lock:
        out = []
        kinds = DBFILE_KINDS if keep_dbfiles else ()
        q = "select count(*) from uploads" + (f" where kind not in ({','.join('?' * len(kinds))})" if kinds else "")
        out.append(("uploaded files", db.execute(q, kinds).fetchone()[0]))
        have = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        for table, label in WORK:
            if table not in have:                    # a published copy has no questions in it
                continue
            out.append((label, db.execute(f"select count(*) from {table}").fetchone()[0]))
        if not keep_dbfiles:
            out.append(("install dates", db.execute("select count(*) from install where coalesce(day,'')!=''").fetchone()[0]))
            out.append(("farmer names", db.execute("select count(*) from farmers").fetchone()[0]))
    return [(k, n) for k, n in out if n]


def wipe(store, data_dir, keep_dbfiles=False):
    """Clear the test run (see the module text). Returns [(label, n)] of what was removed."""
    data_dir = Path(data_dir)
    removed = counts(store, keep_dbfiles)
    db = store.db
    with store.lock:
        if keep_dbfiles:
            kinds = ",".join("?" * len(DBFILE_KINDS))
            gone = db.execute(f"select id, path from uploads where kind not in ({kinds})", DBFILE_KINDS).fetchall()
        else:
            gone = db.execute("select id, path from uploads").fetchall()
        ids = [r[0] for r in gone]
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            marks = ",".join("?" * len(part))
            db.execute(f"delete from uploads where id in ({marks})", part)
            db.execute(f"delete from uploadx where upload in ({marks})", part)
            db.execute(f"delete from dbfiles where upload in ({marks})", part)
        for table, _ in WORK:
            db.execute(f"delete from {table}")
        if not keep_dbfiles:
            db.execute("delete from install")
            db.execute("delete from farmers")
            db.execute("delete from uploadx")
            db.execute("delete from dbfiles")
        db.execute("insert or replace into settings(key,value) values('published_wiped','1')")     # so the copies in the team folder go too (premium/publish.py)
        db.commit()
    for _, p in gone:
        try:
            Path(p).unlink()
        except (OSError, TypeError):
            pass
    for name in ("exports", "monitoring", "seals", "thumbs", "published"):
        d = data_dir / name
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
    return removed
