"""Share the work between laptops through one shared OneDrive (or SharePoint) folder, like the card app.

Every laptop keeps running its own copy of the app on 127.0.0.1 with its own database, so nothing is opened on
the network. What links them is a folder every team member syncs with OneDrive:

    <chosen folder>/Premium Project team/
        PremiumProject-team.json        marks the folder; holds the admin's public key for app updates
        devices/<laptop>/work.json.gz   everything this laptop decided (reviews, flags, dates, answers, users...)
        devices/<laptop>/files/...      the files this laptop uploaded (SW Maps exports, database files)
        devices/<laptop>/templates/...  the SW Maps templates it added
        devices/<laptop>/presence.json  who is signed in there and when the laptop last shared
        app/                            app updates from the admin (premium/updates.py)

Only the laptop named in a path writes there, so OneDrive never has two people editing one file. Each laptop
reads the others' work and takes each change, and when two laptops changed the same thing the later change wins.
Ids are the same on every laptop because they come from the files' contents, and uploads are matched by their
fingerprint (SHA-256), never by the laptop's own number.

Not shared: email drafts (each person drafts and sends from their own Outlook), proof packs, check settings,
removing an upload, and a Before-going-live wipe (each laptop wipes its own copy).
"""
import gzip
import hashlib
import json
import re
import shutil
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

TEAM_DIR = "Premium Project team"
MARKER = "PremiumProject-team.json"
ONLINE_SECONDS = 180
EVERY = 60                        # seconds between shares while the app is open

# (table, natural key, the column(s) that say when a row last changed, columns not shared, insert new rows?)
SHARED = [
    ("projects", ("key",), None, (), True),
    ("review", ("cap",), ("at",), (), True),
    ("flagdec", ("alert",), ("at",), (), True),
    ("decisions", ("alert_id",), ("at",), (), True),
    ("install", ("project", "lamp"), ("at",), (), True),
    ("corrections", ("cap", "field"), ("at",), (), True),
    ("seals", ("cap",), ("at",), (), True),
    ("just", ("cap",), ("asked", "answered", "last_reminder"), ("email",), True),
    ("followplan", ("project", "round", "comm"), None, (), True),
    ("farmers", ("project", "lamp"), None, (), True),
    ("fieldmap", ("project", "template", "field"), None, (), True),
    ("sendback", ("project", "export", "cap", "alert", "what"), ("at",), ("id", "email"), True),
    ("missues", ("project", "lamp", "round", "problem"), ("updated", "opened"), ("id", "visit"), True),
    # monitoring visits come from the shared upload on every laptop; only the reviewer's answers travel
    ("visits", ("project", "round", "lamp", "upload"), ("edited",), ("id", "photo", "pr", "at", "lat", "lon", "acc", "fa"), False),
    ("users", ("username",), ("changed_at",), (), True),
]
EXTRA = []                        # tables other modules add (assignments, contacts), same shape as SHARED
UPLOAD_COLS = {"visits": "upload"}


def now():
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def clean_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s or "").strip("-")[:40] or "laptop"


def team_dir(folder):
    f = Path((folder or "").strip().strip('"'))
    return f if f.name == TEAM_DIR else f / TEAM_DIR


def settings(S):
    return dict(folder=S.get("team_folder") or "", device=S.get("team_device") or clean_name(socket.gethostname()),
                last=S.get("team_last") or "", error=S.get("team_error") or "")


def connect(S, folder, device, by):
    """Join (or create) the team folder. Returns (ok, message)."""
    if not (folder or "").strip():
        return False, "Pick the shared OneDrive folder first."
    base = Path(folder.strip().strip('"'))
    if not base.is_dir():
        return False, "That folder can't be found on this laptop. Make sure OneDrive has synced it."
    t = team_dir(folder)
    created = not (t / MARKER).exists()
    t.mkdir(exist_ok=True)
    (t / "devices").mkdir(exist_ok=True)
    if created:
        (t / MARKER).write_text(json.dumps({"app": "Premium Project", "created": now(), "by": by}), encoding="utf-8")
    dev = clean_name(device or socket.gethostname())
    S.put("team_folder", str(t))
    S.put("team_device", dev)
    S.put("team_error", "")
    return True, ("Team folder made. Share it with the team in OneDrive, then they connect to it here."
                  if created else "Joined the team folder.")


def disconnect(S):
    S.put("team_folder", "")


def devices(S):
    """The laptops in the team: name, who is signed in, when it last shared, online or not."""
    cfg = settings(S)
    if not cfg["folder"]:
        return []
    out = []
    for d in sorted((Path(cfg["folder"]) / "devices").glob("*")):
        p = d / "presence.json"
        try:
            info = json.loads(p.read_text(encoding="utf-8"))
            age = time.time() - p.stat().st_mtime
        except (OSError, ValueError):
            info, age = {}, 1e9
        out.append(dict(name=d.name, me=d.name == cfg["device"], who=info.get("who", ""), at=info.get("at", ""),
                        version=info.get("version", ""), online=age < ONLINE_SECONDS))
    return out


# ------------------------------------------------------------------ writing this laptop's share
def _rows(S, table, keys, upload_sha):
    try:
        rows = [dict(r) for r in S.db.execute(f"select * from {table}")]
    except Exception:              # noqa: BLE001  (a table this copy doesn't have)
        return []
    col = UPLOAD_COLS.get(table)
    if col:
        for r in rows:
            r[col] = upload_sha.get(r[col], "")
    return rows


def write_share(S, D, data_dir, who="", version=""):
    """Write this laptop's work and new files into its own folder in the team folder."""
    cfg = settings(S)
    mine = Path(cfg["folder"]) / "devices" / cfg["device"]
    (mine / "files").mkdir(parents=True, exist_ok=True)
    with S.lock:
        ups = [dict(r) for r in S.db.execute("select * from uploads")]
        upload_sha = {u["id"]: u["sha256"] for u in ups}
        upx = {r["upload"]: dict(r) for r in S.db.execute("select * from uploadx")}
        dbf = {r["upload"]: r["kind"] for r in S.db.execute("select * from dbfiles")}
        tables = {t: _rows(S, t, k, upload_sha) for t, k, *_ in SHARED + EXTRA}
        tpls = [dict(r) for r in S.db.execute("select * from templates")]
    uploads = []
    for u in ups:
        x = upx.get(u["id"], {})
        uploads.append(dict(sha=u["sha256"], name=u["name"], kind=u["kind"], at=u["at"], by=u["by"], active=u["active"],
                            project=x.get("project"), purpose=x.get("purpose"), round=x.get("round"), released=x.get("released"),
                            released_at=x.get("released_at"), note=x.get("note"), dbkind=dbf.get(u["id"])))
        dest = mine / "files" / f"{u['sha256'][:16]}_{Path(u['name']).name}"
        if not dest.exists() and u["path"] and Path(u["path"]).exists():
            shutil.copy2(u["path"], dest)
    templates = []
    for t in tpls:
        src = Path(t["path"] or "")
        if src.is_file():
            rel = f"{clean_name(t['project'])}/{src.name}"
            dest = mine / "templates" / rel
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            templates.append(dict(t, file=rel))
    payload = dict(device=cfg["device"], at=now(), version=version, uploads=uploads, tables=tables, templates=templates)
    tmp = mine / "work.json.gz.tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(payload, f, default=str)
    tmp.replace(mine / "work.json.gz")
    (mine / "presence.json").write_text(json.dumps({"who": who, "at": now(), "version": version}), encoding="utf-8")


# ------------------------------------------------------------------ taking the others' work
def _later(a, b):
    """True when time a is later than time b (empty is earliest)."""
    return (a or "") > (b or "")


def _when(row, cols):
    return max((str(row.get(c) or "") for c in cols), default="")


CLASH_MINUTES = 30
CLASH_TABLES = {"review", "flagdec", "decisions", "install", "corrections", "just", "visits", "missues", "assign"}
QUIET = {"at", "by", "edited", "updated", "opened", "asked", "answered", "last_reminder", "reminders", "changed_at", "last_login"}


def _clash_schema(S):
    S.db.execute("create table if not exists clashes(id integer primary key, tbl text, key text, mine text, theirs text, "
                 "kept text, device text, at text, state text default 'open')")


def _minutes_apart(a, b):
    try:
        return abs((datetime.fromisoformat(str(a).replace("T", " ")) - datetime.fromisoformat(str(b).replace("T", " "))).total_seconds()) / 60
    except ValueError:
        return 1e9


def merge_table(S, table, keys, tcols, skip, insert, rows, sha_upload, since="", device=""):
    """Take one table's rows. When this laptop changed the same row since it last shared, and the other change is
    within half an hour and says something different, the later change is kept (so every laptop agrees) and both
    are written down as a clash for a person to choose on the Team sharing page."""
    n = 0
    _clash_schema(S)
    try:
        cols = [r[1] for r in S.db.execute(f"pragma table_info({table})")]
    except Exception:              # noqa: BLE001
        return 0
    if not cols:
        return 0
    col = UPLOAD_COLS.get(table)
    for r in rows:
        r = {k: v for k, v in r.items() if k in cols and k not in skip}
        if col:
            r[col] = sha_upload.get(r.get(col))
            if r[col] is None:
                continue
        if any(k not in r for k in keys):
            continue
        where = " and ".join(f"{k} is ?" for k in keys)
        cur = S.db.execute(f"select * from {table} where {where}", [r[k] for k in keys]).fetchone()
        if cur is None:
            if not insert:
                continue
            S.db.execute(f"insert into {table}({','.join(r)}) values({','.join('?' * len(r))})", list(r.values()))
            n += 1
        elif tcols and _later(_when(r, tcols), _when(dict(cur), tcols)):
            mine = dict(cur)
            sets = {k: v for k, v in r.items() if k not in keys}
            differs = [k for k, v in sets.items() if k not in QUIET and str(mine.get(k) or "") != str(v or "")]
            if (table in CLASH_TABLES and differs and since and _later(_when(mine, tcols), since)
                    and _minutes_apart(_when(mine, tcols), _when(r, tcols)) <= CLASH_MINUTES):
                S.db.execute("insert into clashes(tbl,key,mine,theirs,kept,device,at) values(?,?,?,?,?,?,?)",
                             (table, json.dumps({k: r[k] for k in keys}, default=str), json.dumps(mine, default=str),
                              json.dumps(r, default=str), "theirs", device, now()))
            if sets:
                S.db.execute(f"update {table} set {', '.join(k + '=?' for k in sets)} where {where}", [*sets.values(), *[r[k] for k in keys]])
                n += 1
    return n


def take(S, D, W, data_dir, who=""):
    """Read every other laptop's share and take what is new. Returns a list of (laptop, changes)."""
    cfg = settings(S)
    t = Path(cfg["folder"])
    seen = S.get("team_seen") or {}
    report = []
    for d in sorted((t / "devices").glob("*")):
        if d.name == cfg["device"] or not (d / "work.json.gz").exists():
            continue
        st = (d / "work.json.gz").stat()
        stamp = f"{st.st_mtime}-{st.st_size}"
        if seen.get(d.name) == stamp:
            continue
        try:
            with gzip.open(d / "work.json.gz", "rt", encoding="utf-8") as f:
                pay = json.load(f)
        except (OSError, ValueError, EOFError):
            continue                       # OneDrive is still bringing it in: try again next time
        n = _take_one(S, D, W, data_dir, d, pay, who)
        seen[d.name] = stamp
        if n:
            report.append((d.name, n))
    S.put("team_seen", seen)
    return report


def _take_one(S, D, W, data_dir, d, pay, who):
    n = 0
    new_monitoring = []
    # files first: uploads matched by fingerprint
    with S.lock:
        local = {r["sha256"]: r["id"] for r in S.db.execute("select id, sha256 from uploads")}
    for u in pay.get("uploads", []):
        if u["sha"] in local:
            uid = local[u["sha"]]
            x = D.upx(uid)
            if u.get("released") and not x.get("released"):
                D.set_upx(uid, released=1, released_at=u.get("released_at"))
                n += 1
            continue
        src = d / "files" / f"{u['sha'][:16]}_{Path(u['name']).name}"
        if not src.exists():
            continue                       # not synced yet
        data = src.read_bytes()
        if hashlib.sha256(data).hexdigest() != u["sha"]:
            continue                       # half synced, or not the file it says it is
        uid, _ = S.add_upload(u["name"], data, u["kind"], u.get("by") or d.name)
        with S.lock:
            S.db.execute("update uploads set at=?, active=? where id=?", (u.get("at"), 1 if u.get("active") else 0, uid))
            S.db.commit()
        D.set_upx(uid, project=u.get("project") or "solar", purpose=u.get("purpose") or "", round=u.get("round") or "",
                  released=u.get("released") or 0, released_at=u.get("released_at"), note=u.get("note"))
        if u.get("dbkind"):
            D.run("insert into dbfiles(project,upload,kind) values(?,?,?)", u.get("project") or "solar", uid, u["dbkind"])
        local[u["sha"]] = uid
        if u.get("purpose") == "monitoring":
            new_monitoring.append(uid)
        n += 1
    # templates
    have = {(r["project"], r["name"], r["version"], r["purpose"]) for r in D.q("select * from templates")}
    for tp in pay.get("templates", []):
        k = (tp["project"], tp["name"], tp["version"], tp["purpose"])
        src = d / "templates" / tp["file"]
        if k in have or not src.exists():
            continue
        # the folder is shared, so what it says is checked: only template files, from its own templates folder, for a known kind of name
        if src.suffix.lower() != ".swmt" or not src.resolve().is_relative_to((d / "templates").resolve()) or not re.fullmatch(r"[a-z0-9-]{1,40}", str(tp["project"])):
            continue
        dest = W.template_dir(tp["project"]) / src.name
        if not dest.exists():
            shutil.copy2(src, dest)
        D.run("insert into templates(project,purpose,name,version,path,at) values(?,?,?,?,?,?)", tp["project"], tp["purpose"],
              tp["name"], tp["version"], str(dest), tp.get("at"))
        n += 1
    if n:
        W.invalidate()
    for uid in new_monitoring:                  # make this laptop's own visits (with photos) from the shared export
        u = next(x for x in S.uploads(active=False) if x["id"] == uid)
        try:
            W.ingest_monitoring(D.upx(uid).get("project") or "solar", u, D.upx(uid).get("round"), u["by"])
        except Exception:                       # noqa: BLE001  (a template that hasn't arrived yet)
            pass
    sha_upload = {sha: uid for sha, uid in local.items()}
    tables = pay.get("tables", {})
    with S.lock:
        since = S.get("team_last") or ""
        for table, keys, tcols, skip, insert in SHARED + EXTRA:
            n += merge_table(S, table, keys, tcols, skip, insert, tables.get(table, []), sha_upload, since, d.name)
        S.db.commit()
    if n:
        W.invalidate()
        S.audit(who or "team sharing", "took the team's work", f"{n} changes from {d.name}")
    return n


# ------------------------------------------------------------------ clashes a person chooses between
SHOWN = {"review": ("stage", "comment"), "flagdec": ("state",), "decisions": ("state", "answer", "note"), "install": ("day",),
         "corrections": ("value",), "just": ("state", "answer"), "visits": ("state", "hours", "damage", "uses", "feedback"),
         "missues": ("stage", "owner", "problem"), "assign": ("username",)}
WHAT = {"review": "Review stage", "flagdec": "Flag decision", "decisions": "Check decision", "install": "Date installed",
        "corrections": "Correction", "just": "Justification", "visits": "Monitoring answers", "missues": "Repair", "assign": "Reviewer"}


def clashes(S):
    with S.lock:
        _clash_schema(S)
        rows = [dict(r) for r in S.db.execute("select * from clashes where state='open' order by id desc limit 100")]
    out = []
    for r in rows:
        mine, theirs = json.loads(r["mine"]), json.loads(r["theirs"])
        cols = SHOWN.get(r["tbl"], ())
        out.append(dict(id=r["id"], what=WHAT.get(r["tbl"], r["tbl"]), key=", ".join(f"{v}" for v in json.loads(r["key"]).values()),
                        device=r["device"], mine=", ".join(f"{c}: {mine.get(c)}" for c in cols if mine.get(c) not in (None, "")),
                        theirs=", ".join(f"{c}: {theirs.get(c)}" for c in cols if theirs.get(c) not in (None, "")),
                        mine_by=mine.get("by", ""), theirs_by=theirs.get("by", "")))
    return out


def resolve(S, cid, keep, who):
    """keep 'mine' puts this laptop's version back (with a new time, so it reaches every laptop); 'theirs' leaves it."""
    with S.lock:
        _clash_schema(S)
        r = S.db.execute("select * from clashes where id=?", (cid,)).fetchone()
        if not r:
            return False, "That clash is not open any more."
        r = dict(r)
        if keep == "mine":
            row = json.loads(r["mine"])
            spec = next((x for x in SHARED + EXTRA if x[0] == r["tbl"]), None)
            if spec:
                _, keys, tcols, skip, _ = spec
                if tcols:
                    row[tcols[0]] = now()
                if "by" in row:
                    row["by"] = who
                sets = {k: v for k, v in row.items() if k not in keys and k not in skip}
                cols = [c[1] for c in S.db.execute(f"pragma table_info({r['tbl']})")]
                sets = {k: v for k, v in sets.items() if k in cols}
                where = " and ".join(f"{k} is ?" for k in keys)
                S.db.execute(f"update {r['tbl']} set {', '.join(k + '=?' for k in sets)} where {where}", [*sets.values(), *[row[k] for k in keys]])
        S.db.execute("update clashes set state=?, kept=? where id=?", ("done", keep, cid))
        S.db.commit()
    return True, "Your version is back and goes to the team at the next share." if keep == "mine" else "The other laptop's version stays."


def sync(S, D, W, data_dir, who="", version=""):
    """One round: take the others' work, then share ours. Returns (ok, message)."""
    cfg = settings(S)
    if not cfg["folder"]:
        return False, "Team sharing is not set up."
    if not (Path(cfg["folder"]) / MARKER).exists():
        S.put("team_error", "The team folder can't be found. Is OneDrive running?")
        return False, S.get("team_error")
    try:
        got = take(S, D, W, data_dir, who)
        write_share(S, D, data_dir, who, version)
    except OSError as e:
        S.put("team_error", f"Could not reach the team folder ({e}).")
        return False, S.get("team_error")
    S.put("team_last", now())
    S.put("team_error", "")
    import logging
    if got:
        logging.getLogger("premium").info("team sharing: %s", ", ".join(f"{n} changes from {name}" for name, n in got))
    if got:
        return True, "Took " + ", ".join(f"{n} changes from {name}" for name, n in got) + ", and shared this laptop's work."
    return True, "Shared this laptop's work. Nothing new from the others."


def start_background(S, D, W, data_dir, who_fn, version):
    """Share every minute while the app is open (only when a team folder is set)."""
    def loop():
        while True:
            time.sleep(EVERY)
            try:
                if settings(S)["folder"]:
                    sync(S, D, W, data_dir, who_fn(), version)
            except Exception as e:      # noqa: BLE001  (never stop the app over sharing)
                import logging
                logging.getLogger("premium").exception("team sharing stopped for a moment")
                try:
                    S.put("team_error", f"Sharing stopped for a moment ({e}).")
                except Exception:       # noqa: BLE001
                    pass
    th = threading.Thread(target=loop, name="team-sharing", daemon=True)
    th.start()
    return th
