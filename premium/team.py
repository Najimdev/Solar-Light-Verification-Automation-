"""Share the work between laptops through one shared OneDrive (or SharePoint) folder, like the card app.

Every laptop keeps running its own copy of the app on 127.0.0.1 with its own database, so nothing is opened on
the network. What links them is a folder every team member syncs with OneDrive:

    <shared folder>/                    also holds the app itself (launch.py starts each laptop's own copy of it)
      Premium Project team/
        PremiumProject-team.json        marks the folder; names the admin's laptop and who stays admin
        devices/<laptop>/work.json.gz   everything this laptop decided (reviews, flags, dates, answers, users...)
        devices/<laptop>/files/...      the files this laptop uploaded (SW Maps exports, database files)
        devices/<laptop>/templates/...  the SW Maps templates it added
        devices/<laptop>/presence.json  who is signed in there, in which role, and when the laptop last shared
        devices/<laptop>/published/...  the admin's laptop only: the last copies of "Publish to managers"

Only the laptop named in a path writes there, so OneDrive never has two people editing one file. Each laptop
reads the others' work and takes each change, and when two laptops changed the same thing the later change wins.
Ids are the same on every laptop because they come from the files' contents, and uploads are matched by their
fingerprint (SHA-256), never by the laptop's own number. Something that can't be taken yet, because its file has
not arrived, is tried again every round until it can.

Admin never travels. A person who holds the Admin role is not written to the folder, and an admin found in someone
else's share arrives without that role. The other way round it does work: when the admin's laptop takes Admin away or
switches such a login off, that reaches every laptop (a line without password or role, only "off"). Who may use the app, and in which roles, is taken from the admin's
laptop only; from any other laptop only a person's own new password counts.

Not shared: email drafts (each person drafts and sends from their own Outlook), proof packs, the history, backups,
removing an upload, and a Before-going-live wipe (each laptop wipes its own copy).
"""
import gzip
import hashlib
import json
import re
import secrets
import shutil
import socket
import threading
import time
from datetime import datetime
from pathlib import Path

from solar.store import disk_name

from .db import BOARD
from .monitor import FAULT, STATE_WORDS, said

TEAM_DIR = "Premium Project team"
MARKER = "PremiumProject-team.json"
ONLINE_SECONDS = 180
EVERY = 20                        # seconds between rounds while the app is open
KICK = threading.Event()          # set it to run a round now: someone signed in, published or answered
MARK = ".2 "
ROUND = threading.RLock()         # one round at a time

# (table, natural key, the column(s) that say when a row last changed, columns not shared, insert new rows?)
SHARED = [
    ("projects", ("key",), None, (), True),
    ("review", ("cap",), ("at",), (), True),
    ("flagdec", ("alert",), ("at",), (), True),
    ("decisions", ("alert_id",), ("at",), (), True),
    ("install", ("project", "lamp"), ("at",), (), True),
    ("corrections", ("cap", "field"), ("at",), (), True),
    ("seals", ("cap",), ("at",), (), True),
    ("just", ("cap",), ("changed", "asked", "answered", "last_reminder"), ("email",), True),
    ("followplan", ("project", "round", "comm"), None, (), True),
    ("farmers", ("project", "lamp"), None, (), True),
    ("fieldmap", ("project", "template", "field"), None, (), True),
    ("sendback", ("project", "export", "cap", "alert", "what"), ("at",), ("id", "email"), True),
    ("missues", ("project", "lamp", "round", "problem"), ("changed", "updated", "opened"), ("id", "visit"), True),
    # monitoring visits come from the shared upload on every laptop; only the reviewer's answers travel
    ("visits", ("project", "round", "lamp", "upload"), ("edited",), ("id", "photo", "pr", "at", "lat", "lon", "acc", "fa"), False),
    ("rolelog", ("id",), None, (), True),
]
USER_COLS = ("username", "display_name", "roles", "role", "password_hash", "active", "created_at", "must_change", "last_login", "changed_at", "role_at", "pw_at")
CHECK_SETTINGS = ("settings", "status_names", "mistakes_confirmed", "mistakes_min", "warranty")      # and settings:<project>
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


# ------------------------------------------------------------------ the admin's laptop, and who stays admin
def marker(S):
    try:
        m = json.loads((Path(settings(S)["folder"]) / MARKER).read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_marker(S, **kw):
    p = Path(settings(S)["folder"]) / MARKER
    m = dict(marker(S), **kw)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(m), encoding="utf-8")
    tmp.replace(p)
    S.put("team_marker", m)


def lead(S):
    """The name of the admin's laptop, or "" when there is no team or nobody has chosen yet (a team from 1.9)."""
    if not settings(S)["folder"]:
        return ""
    return str((marker(S) or S.get("team_marker") or {}).get("admin_laptop") or "")


def is_lead(S):
    return bool(settings(S)["folder"]) and lead(S) == settings(S)["device"]


def may_give_access(S):
    """Roles are given, and figures published, on the admin's laptop. Without a team, or before the choice, any admin's laptop."""
    return not lead(S) or is_lead(S)


def admin_choice(S, U, who):
    """A team from before 2.0 had admins on every laptop. The first admin chooses once who stays; until then nobody
    loses anything. Returns None when there is nothing to choose, else who may choose and between whom."""
    if not settings(S)["folder"] or lead(S):
        return None
    m = marker(S)
    if not m:
        return None                                              # OneDrive has not brought the folder yet
    names = {u["username"]: dict(username=u["username"], name=u["display_name"], here=True) for u in U.all() if u["active"] and "admin" in u["roles"]}
    for un, name in (S.get("team_admins_seen") or {}).items():
        names.setdefault(un, dict(username=un, name=name, here=False))
    return dict(by=m.get("by") or "", mine=(m.get("by") or "") == who or not m.get("by"), admins=sorted(names.values(), key=lambda x: x["name"].lower()))


def choose_admins(S, U, keep, me_, who):
    """The choice: this laptop becomes the admin's laptop, those kept stay admin, the others become Reviewer."""
    if lead(S):
        return False, "That was already chosen."
    ch = admin_choice(S, U, who)
    if not ch:
        return False, "The team folder can't be found. Is OneDrive running?"
    keep = sorted(({x["username"] for x in ch["admins"]} & set(keep)) | {me_})
    for un in keep:                                              # this laptop's list must show who is admin, wherever they work
        u = U.get(un)
        if u and "admin" not in u["roles"]:
            U.update(un, roles=["admin", *u["roles"]])
            U.log_role(un, who, "Stays Admin: chosen when the app was updated to 2.0")
    S.put("team_lead_at", now())
    S.put("team_lead", 1)
    _write_marker(S, admin_laptop=settings(S)["device"], admin_since=S.get("team_lead_at"), admins=keep, chosen_by=me_, admins_at=now())
    gone = _apply_admins(S, U, who)
    return True, "Saved. This is the admin's laptop now." + (f" {', '.join(gone)} {'is' if len(gone) == 1 else 'are'} Reviewer now." if gone else "")


def _apply_admins(S, U, who="the admin"):
    """Bring this laptop's admins in line with the choice. On the other laptops the person who chose works as Reviewer."""
    m = marker(S)
    if not m.get("admin_laptop") or S.get("team_admins_done") == m.get("admins_at"):
        return []
    keep = set(m.get("admins") or [])
    if not is_lead(S):
        keep.discard(m.get("chosen_by"))
    out = []
    for u in U.all():
        if "admin" in u["roles"] and u["username"] not in keep:
            U.update(u["username"], roles=[x for x in u["roles"] if x != "admin"] + ["reviewer"])
            U.log_role(u["username"], who, "Admin changed to Reviewer: chosen when the app was updated to 2.0")
            out.append(u["display_name"])
    S.put("team_admins_done", m.get("admins_at"))
    return out


def used_as(S, role):
    """Remember which kinds of role sign in on this laptop: a laptop used only by managers takes only what they need."""
    from .users import WORKING
    k = "used_working" if role in WORKING else "used_" + role if role else ""
    if k and not S.get(k):
        S.put(k, 1)


def _works_here(S):
    return bool(S.get("used_working")) or bool(S.uploads(active=False))


def shared_name(S, shared):
    """The folder to share in OneDrive, by its own name: the one that holds the app and the team folder."""
    f = Path(settings(S)["folder"]).parent if settings(S)["folder"] else Path(shared) if shared else None
    return f.name if f else ""


def app_elsewhere(S, shared):
    """The name of the folder the app should be in, when the team's work is in one folder and the app in another."""
    f = settings(S)["folder"]
    if not f or (shared and Path(shared).resolve() == Path(f).parent.resolve()) or (Path(f).parent / "launch.py").is_file():
        return ""
    return Path(f).parent.name


def shared_version(shared):
    try:
        return (Path(shared) / "VERSION").read_text(encoding="utf-8").strip() if shared else ""
    except OSError:
        return ""


def anyone_shared(S):
    """Has another laptop's work arrived whole? Then there is nobody to sign in as yet, and waiting for OneDrive won't help."""
    return any(_read(d) is not None for d in _others(S))


def find_team(shared):
    """The team folder inside the folder the app was started from: "" when there is none, else (folder, ready)."""
    if not shared:
        return "", False
    t = Path(shared) / TEAM_DIR
    return (str(t), (t / MARKER).is_file()) if t.is_dir() else ("", False)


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
    dev = clean_name(device or socket.gethostname())
    taken = t / "devices" / dev / "owner.json"                   # two laptops with one name would overwrite each other's work
    if taken.exists() and S.get("team_id") != _owner(taken) and _owner(taken):
        return False, f"Another laptop in this team is already called {dev}. Give this one another name."
    if created:
        (t / MARKER).write_text(json.dumps({"app": "Premium Project", "created": now(), "by": by, "admin_laptop": dev, "admin_since": now()}), encoding="utf-8")
        S.put("team_lead_at", now())
        S.put("team_lead", 1)
    S.put("team_folder", str(t))
    S.put("team_device", dev)
    S.put("team_error", "")
    S.put("team_left", 0)
    return True, ("Team folder made. Share it with the team in OneDrive, then they connect to it here."
                  if created else "Joined the team folder.")


def _owner(p):
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("id") or ""
    except (OSError, ValueError, AttributeError):
        return ""


def auto_join(S, shared):
    """A new laptop started from the shared folder joins by itself. Returns "joined", "wait" (OneDrive is still
    bringing the folder) or "" (there is no team here, or someone stopped sharing on this laptop: that stays)."""
    if settings(S)["folder"]:
        return "joined"
    if S.get("team_left"):
        return ""
    t, ready = find_team(shared)
    if not t:
        return ""
    if not ready:
        return "wait"
    dev, n = clean_name(socket.gethostname()), 1
    while True:
        good, msg = connect(S, shared, dev, "")
        if good:
            return "joined"
        n += 1
        if n > 20 or "already called" not in msg:
            return "wait"
        dev = f"{clean_name(socket.gethostname())[:36]}-{n}"


def disconnect(S):
    S.put("team_folder", "")
    S.put("team_left", 1)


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
        from .users import ROLE_SHORT
        out.append(dict(name=d.name, me=d.name == cfg["device"], who=info.get("who", ""), username=info.get("username", ""), role=ROLE_SHORT.get(info.get("role", ""), ""), at=info.get("at", ""),
                        version=info.get("version", ""), online=age < ONLINE_SECONDS and bool(info.get("open", 1)), lead=d.name == lead(S)))
    return out


def online(S):
    """{name shown on decisions: role in use} of who is signed in now, on any laptop."""
    return {d["who"]: d["role"] for d in devices(S) if d["online"] and d["who"]}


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


def _at(v):
    """A time as text to the second. In a users row from 1.9 it may carry our own mark (see _mark)."""
    return str(v or "")[:19]


def _mark(row):
    """The one time 1.9 knows for a person, for rows 2.0 writes: the later of the two times, a mark, and the earlier one. The
    text only grows as changes come together, so 1.9 takes the newest; and what 1.9 sends back unchanged is known by the mark."""
    a, b = _at(row.get("role_at") or row.get("changed_at")), _at(row.get("pw_at") or row.get("changed_at"))
    return f"{max(a, b)}{MARK}{min(a, b)}"


def _user_rows(S):
    """The people as they travel: (rows, admins switched on again). Anyone holding Admin stays home, with the password.
    "role" and "active" are what 1.9 understands (someone with no role is switched off there); "on" is the real switch.
    An admin whose login was switched off goes as "off" only, so it stops on laptops that know them, too."""
    from .users import role_for_old, roles_of
    out, back, off = [], [], list(S.get("team_off") or [])
    for r in S.db.execute("select * from users").fetchall():
        r = dict(r)
        roles = roles_of(r)
        if "admin" not in roles:
            out.append({**{k: r.get(k) for k in USER_COLS}, "roles": json.dumps(roles), "role": role_for_old(roles), "on": r.get("active"), "active": 1 if r.get("active") and roles else 0, "changed_at": _mark(r)})
            continue
        if not is_lead(S):
            continue
        line = dict(username=r["username"], display_name=r["display_name"], created_at=r["created_at"], role="viewer", active=1 if r["active"] else 0, off_only=1,
                    role_at=r.get("role_at"), changed_at=_mark(r))
        if not r["active"]:
            out.append(line)
            if r["username"] not in off:
                off.append(r["username"])
        elif r["username"] in off:
            back.append(line)
    if off != (S.get("team_off") or []):
        S.put("team_off", off)
    return out, back


def _write_if_new(path, data):
    """Write a file only when it changed, whole or not at all, so OneDrive has nothing to carry when nothing happened."""
    try:
        if path.exists() and path.read_bytes() == data:
            return False
    except OSError:
        pass
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    return True


def write_presence(S, who="", role="", version="", is_open=True):
    cfg = settings(S)
    mine = Path(cfg["folder"]) / "devices" / cfg["device"]
    mine.mkdir(parents=True, exist_ok=True)
    tmp = mine / "presence.json.tmp"
    tmp.write_text(json.dumps({"who": who, "role": role, "at": now(), "version": version, "open": 1 if is_open else 0}), encoding="utf-8")
    tmp.replace(mine / "presence.json")


def write_share(S, D, data_dir, who="", version="", role=""):
    """Write this laptop's work and new files into its own folder in the team folder. The work is written only when it changed."""
    cfg = settings(S)
    mine = Path(cfg["folder"]) / "devices" / cfg["device"]
    (mine / "files").mkdir(parents=True, exist_ok=True)
    if not (mine / "owner.json").exists():
        if not S.get("team_id"):
            S.put("team_id", secrets.token_hex(8))
        (mine / "owner.json").write_text(json.dumps({"id": S.get("team_id")}), encoding="utf-8")
    with S.lock:
        ups = [dict(r) for r in S.db.execute("select * from uploads")]
        upload_sha = {u["id"]: u["sha256"] for u in ups}
        upx = {r["upload"]: dict(r) for r in S.db.execute("select * from uploadx")}
        dbf = {r["upload"]: r["kind"] for r in S.db.execute("select * from dbfiles")}
        tables = {t: _rows(S, t, k, upload_sha) for t, k, *_ in SHARED + EXTRA}
        tables["users"], tables["users_back"] = _user_rows(S)
        for t, undone in (("flagdec", lambda r: r["state"] == "undone"), ("install", lambda r: not r["day"])):
            tables[t + "_undone"] = [r for r in tables[t] if undone(r)]        # apart, because 1.9 would read an undone decision as a decision
            tables[t] = [r for r in tables[t] if not undone(r)]
        checks = {r["key"]: json.loads(r["value"]) for r in S.db.execute("select key, value from settings") if r["key"] in CHECK_SETTINGS or r["key"].startswith("settings:")} \
            if is_lead(S) else {}
        admins = {} if lead(S) else {r["username"]: r["display_name"] for r in S.db.execute("select * from users") if "admin" in _roles(dict(r))}
        tpls = [dict(r) for r in S.db.execute("select * from templates")]
    uploads = []
    for u in ups:
        x = upx.get(u["id"], {})
        uploads.append(dict(sha=u["sha256"], name=u["name"], kind=u["kind"], at=u["at"], by=u["by"], active=u["active"],
                            project=x.get("project"), purpose=x.get("purpose"), round=x.get("round"), released=x.get("released"),
                            released_at=x.get("released_at"), note=x.get("note"), dbkind=dbf.get(u["id"])))
        dest = mine / "files" / f"{u['sha256'][:16]}_{disk_name(u['name'])}"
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
    payload = dict(device=cfg["device"], version=version, uploads=uploads, tables=tables, templates=templates)
    if checks:
        payload["checks"] = checks
    if admins:
        payload["admins"] = admins                               # names only, for the one choice of who stays admin
    _write_if_new(mine / "work.json.gz", gzip.compress(json.dumps(payload, default=str).encode("utf-8"), mtime=0))
    write_presence(S, who, role, version)


# ------------------------------------------------------------------ taking the others' work
def _later(a, b):
    """True when time a is later than time b (empty is earliest)."""
    return (a or "") > (b or "")


def _when(row, cols):
    return max((str(row.get(c) or "").replace("T", " ")[:19] for c in cols), default="")            # both ways of writing a time, compared as one


def _roles(row):
    from .users import roles_of
    return roles_of(row)


def merge_users(S, rows, device, lead_name):
    """Take the people in another laptop's share. Admin never arrives, and only the admin's laptop can take Admin away
    from someone here or switch them off. Roles, the name and on or off come from the admin's laptop only (from anyone while a team from 1.9 has
    not chosen it yet); a new password counts from any laptop, because people choose their own where they sign in."""
    from .users import clean_roles, clean_username, role_for_old
    n = 0
    trusted = not lead_name or device == lead_name
    from_lead = bool(lead_name) and device == lead_name
    dupes = [d for d in (S.get("team_dupes") or []) if d.get("device") != device]
    seen_admins = dict(S.get("team_admins_seen") or {})
    for r in rows:
        un = clean_username(r.get("username"))
        if not un or un != r.get("username"):
            continue
        raw = _roles(r)
        if "admin" in raw and not lead_name:
            seen_admins[un] = str(r.get("display_name") or un)
        roles = [x for x in raw if x != "admin"] or (["reviewer"] if "admin" in raw else [])
        cur = S.db.execute("select * from users where username=?", (un,)).fetchone()
        if r.get("roles") is None and not r.get("off_only") and MARK in str(r.get("changed_at") or ""):
            continue                                             # 1.9 sends back what it was given: nobody changed anything there
        role_at, pw_at, changed_at = _at(r.get("role_at") or r.get("changed_at")), _at(r.get("pw_at") or r.get("changed_at")), _at(r.get("changed_at"))
        on = 1 if (r["on"] if "on" in r else r.get("active")) else 0
        plain = r.get("roles") is None                           # written by 1.9, which knows one role and one time per person
        if r.get("off_only"):
            if from_lead and cur is not None and (cur["created_at"] or "") == (r.get("created_at") or "") and _later(role_at, _at(cur["role_at"] or cur["changed_at"])) and cur["active"] != on:
                S.db.execute("update users set active=?, role_at=?, changed_at=? where username=?", (on, role_at, max(_at(cur["changed_at"]), changed_at), un))
                if not on:
                    S.db.execute("delete from sessions where username=?", (un,))
                n += 1
            continue
        if cur is None:
            if not trusted:
                roles = []                                       # a person only that laptop knows: no access until the admin gives it
            S.db.execute(f"insert into users({','.join(USER_COLS)}) values({','.join('?' * len(USER_COLS))})",
                         (un, r.get("display_name") or un, json.dumps(roles), role_for_old(roles), r.get("password_hash"), on, r.get("created_at"),
                          r.get("must_change") or 0, r.get("last_login"), changed_at, role_at, pw_at))
            n += 1
            continue
        cur = dict(cur)
        if (cur.get("created_at") or "") != (r.get("created_at") or ""):
            dupes.append(dict(username=un, device=device))       # two different people, or one made twice: never mixed
            continue
        if _later(r.get("last_login"), cur.get("last_login")):
            S.db.execute("update users set last_login=? where username=?", (r["last_login"], un))
        if "admin" in _roles(cur) and not from_lead:
            continue
        sets = {}
        was = _at(cur.get("role_at") or cur.get("changed_at"))
        if plain and cur.get("roles") is not None and r.get("role") == cur.get("role") and on == (1 if cur["active"] and _roles(cur) else 0):
            pass                                                 # 1.9 shows a manager as viewer: the same as it was sent, so nothing was changed there
        elif trusted and (_later(role_at, was) or (cur.get("roles") is None and role_at >= was)):       # this laptop ran 1.9, which kept one plain role
            roles = clean_roles(roles)
            sets.update(roles=json.dumps(roles), role=role_for_old(roles), active=on, display_name=r.get("display_name") or un, role_at=role_at)
        if r.get("password_hash") and r["password_hash"] != cur["password_hash"] and _later(pw_at, _at(cur.get("pw_at") or cur.get("changed_at"))) and "admin" not in _roles(cur):
            sets.update(password_hash=r["password_hash"], must_change=r.get("must_change") or 0, pw_at=pw_at)
        if sets:
            sets["changed_at"] = max(_at(cur.get("changed_at")), changed_at)
            S.db.execute(f"update users set {', '.join(k + '=?' for k in sets)} where username=?", (*sets.values(), un))
            if sets.get("active") == 0 or ("password_hash" in sets and sets["password_hash"] != cur["password_hash"]):
                S.db.execute("delete from sessions where username=?", (un,))
            n += 1
    if dupes != (S.get("team_dupes") or []):
        S.put("team_dupes", dupes)
    if seen_admins != (S.get("team_admins_seen") or {}):
        S.put("team_admins_seen", seen_admins)
    return n


CLASH_MINUTES = 30
CLASH_TABLES = {"review", "flagdec", "decisions", "install", "corrections", "just", "visits", "missues", "assign"}
QUIET = {"at", "by", "edited", "updated", "changed", "opened", "asked", "answered", "last_reminder", "reminders", "changed_at", "last_login"}


def _clash_schema(S):
    S.db.execute("create table if not exists clashes(id integer primary key, tbl text, key text, mine text, theirs text, "
                 "kept text, device text, at text, state text default 'open')")


def _wins(table, r, mine, keys, tcols):
    """Is the other laptop's row the one to keep? The later change wins. Two changes in one second: every laptop picks the
    same one, by comparing what they say. 1.9 wrote only the day for repairs and answers, so there a repair that is
    further along, or an answer where this laptop has none, counts as later than a change of the same day."""
    a, b = _when(r, tcols), _when(mine, tcols)
    if _later(a, b):
        return True
    if len(a) == 10 and b[:10] == a and "changed" not in r:
        if table == "missues":
            return _step(r) > _step(mine)
        if table == "just":
            return bool(r.get("answer")) and not mine.get("answer")
    if a and a == b and (table in CLASH_TABLES or table == "issues"):
        what = [k for k in sorted(r) if k not in keys and k not in QUIET and k != UPLOAD_COLS.get(table)]
        return [str(r[k] if r[k] is not None else "") for k in what] > [str(mine.get(k) if mine.get(k) is not None else "") for k in what]
    return False


def _step(r):
    return BOARD.index(r.get("stage")) if r.get("stage") in BOARD else -1


def _minutes_apart(a, b):
    try:
        return abs((datetime.fromisoformat(str(a).replace("T", " ")) - datetime.fromisoformat(str(b).replace("T", " "))).total_seconds()) / 60
    except ValueError:
        return 1e9


def merge_table(S, table, keys, tcols, skip, insert, rows, sha_upload, since="", device="", left=None, old=False):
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
                if left is not None and _when(r, tcols or ()):
                    left.append(table)                       # an answer to a file that has not arrived: tried again next round
                continue
        if any(k not in r for k in keys):
            continue
        if table == "missues" and r.get("state") == "stolen" and r.get("problem") == FAULT["stolen"]:
            # a laptop still on 1.9 calls "not in place, no reason" stolen: here it is the same repair, named missing
            v = S.db.execute("select state from visits where project is ? and lamp is ? and round is ? order by at desc limit 1", (r.get("project"), r.get("lamp"), r.get("round"))).fetchone()
            if v and v[0] == "missing":
                r.update(state="missing", problem=FAULT["missing"])
        where = " and ".join(f"{k} is ?" for k in keys)
        cur = S.db.execute(f"select * from {table} where {where}", [r[k] for k in keys]).fetchone()
        if table == "visits" and old and cur is not None and cur["state"] == "missing" and r.get("state") == "stolen" and not said(dict(STATE_WORDS)["stolen"], str(r.get("damage") or "").lower())[0]:
            r["state"] = "missing"                               # 1.9 sends its own word for it along with every answer
        if cur is None:
            if not insert:
                if left is not None and _when(r, tcols or ()):
                    left.append(table)
                continue
            S.db.execute(f"insert into {table}({','.join(r)}) values({','.join('?' * len(r))})", list(r.values()))
            n += 1
        elif tcols and _wins(table, r, dict(cur), keys, tcols):
            mine = dict(cur)
            sets = {k: v for k, v in r.items() if k not in keys}
            if "changed" in cols and "changed" not in r:         # from 1.9, which knows only the day: taken once, so a later change here on the same day stays
                key, what = json.dumps([r[k] for k in keys], default=str), json.dumps(r, sort_keys=True, default=str)
                S.db.execute("create table if not exists taken19(tbl text, key text, what text, primary key(tbl, key))")
                if S.db.execute("select 1 from taken19 where tbl=? and key=? and what=?", (table, key, what)).fetchone():
                    continue
                S.db.execute("insert or replace into taken19(tbl,key,what) values(?,?,?)", (table, key, what))
                sets["changed"] = now()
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


def _sound(pay):
    """The share with anything of the wrong kind left out, so one damaged line never stops the rest."""
    def lines(v, *text):
        plain = (str, int, float, type(None))
        return [r for r in (v if isinstance(v, list) else []) if isinstance(r, dict) and all(isinstance(x, plain) for x in r.values()) and all(isinstance(r.get(k), str) and r[k] for k in text)]
    tables = pay.get("tables") if isinstance(pay.get("tables"), dict) else {}
    need = {"issues": ("id", "username", "at"), "issue_msgs": ("id", "issue", "at"), "users": ("username",), "users_back": ("username",)}
    out = dict(pay, tables={str(k): lines(v, *need.get(k, ())) for k, v in tables.items()})
    out["uploads"] = [u for u in lines(pay.get("uploads"), "sha", "name", "kind") if re.fullmatch(r"[0-9a-f]{64}", u["sha"]) and len(u["name"]) <= 200]
    out["templates"] = lines(pay.get("templates"), "project", "name", "file")
    for k in ("checks", "admins"):
        out[k] = pay[k] if isinstance(pay.get(k), dict) else {}
    return out


def _read(d):
    """A laptop's share, or None while OneDrive is still bringing it in."""
    try:
        with gzip.open(d / "work.json.gz", "rt", encoding="utf-8") as f:
            pay = json.load(f)
        return _sound(pay) if isinstance(pay, dict) else None
    except (OSError, ValueError, EOFError):
        return None


def _others(S):
    cfg = settings(S)
    return [d for d in sorted((Path(cfg["folder"]) / "devices").glob("*")) if d.name != cfg["device"] and (d / "work.json.gz").exists()]


def take_users(S):
    """Only the people, from every other laptop: used when a sign-in fails, because the login may just have been made."""
    n = 0
    with ROUND:
        for d in _others(S):
            pay = _read(d)
            if pay:
                with S.lock:
                    try:
                        n += merge_users(S, (pay.get("tables") or {}).get("users") or [], d.name, lead(S))
                        S.db.commit()
                    except Exception:                            # noqa: BLE001  (one laptop's damaged list never stops a sign-in)
                        S.db.rollback()
    return n


def take(S, D, W, data_dir, who=""):
    """Read every other laptop's share and take what is new. Returns a list of (laptop, changes)."""
    seen = S.get("team_seen") or {}
    works = _works_here(S)
    bad, now_bad = S.get("team_bad") or {}, {}
    report = []
    for d in _others(S):
        st = (d / "work.json.gz").stat()
        stamp = f"2.0-{st.st_mtime}-{st.st_size}" + ("" if works else "-people")       # a share 1.9 already read is read once more: it left things out
        if seen.get(d.name) == stamp:
            continue
        pay = _read(d)
        if pay is None:
            continue                       # OneDrive is still bringing it in: try again next time
        left = []
        try:
            n = _take_one(S, D, W, data_dir, d, pay, who, works, left)
        except OSError:                    # a file OneDrive holds back: this laptop's work is read again next round, the others go on
            with S.lock:
                S.db.rollback()
            continue
        except Exception:                  # noqa: BLE001  (one laptop's damaged work never stops the others, or this one's own share)
            with S.lock:
                S.db.rollback()
            if bad.get(d.name) != stamp:
                import logging
                logging.getLogger("premium").exception("the work of %s could not be read", d.name)
            now_bad[d.name] = stamp
            continue
        if not left:                       # everything in it was taken; otherwise it is read again next round
            seen[d.name] = stamp
        if n:
            report.append((d.name, n))
    S.put("team_seen", seen)
    if now_bad != bad:
        S.put("team_bad", now_bad)
    return report


PEOPLE_TABLES = ("rolelog", "issues", "issue_msgs")              # all a manager's laptop needs, beside the published copy


def _take_one(S, D, W, data_dir, d, pay, who, works=True, left=None):
    n = 0
    left = [] if left is None else left
    old = str(pay.get("version") or "1").startswith("1")
    tables = pay.get("tables") or {}
    with S.lock:
        n += merge_users(S, [*(tables.get("users") or []), *(tables.get("users_back") or [])], d.name, lead(S))
        for un, name in (pay.get("admins") or {}).items():
            sa = S.get("team_admins_seen") or {}
            if not lead(S) and sa.get(un) != name:
                S.put("team_admins_seen", dict(sa, **{str(un): str(name)}))
        for table, keys, tcols, skip, insert in SHARED + EXTRA:
            if table in PEOPLE_TABLES:
                n += merge_table(S, table, keys, tcols, skip, insert, tables.get(table, []), {}, "", d.name)
        S.db.commit()
    if not works:
        return n
    new_monitoring = []
    if d.name == lead(S):                  # the limits of the checks are the admin's, so every laptop counts the same
        for k, v in (pay.get("checks") or {}).items():
            if (k in CHECK_SETTINGS or re.fullmatch(r"settings:[a-z0-9-]{1,40}", k)) and S.get(k) != v and (S.get(k) is None or type(S.get(k)) is type(v)):
                S.put(k, v)
                n += 1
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
        src = d / "files" / f"{u['sha'][:16]}_{disk_name(u['name'])}"
        if not src.exists():
            left.append("uploads")
            continue                       # not synced yet
        try:
            data = src.read_bytes()
        except OSError:                    # OneDrive still holds it in the cloud
            left.append("uploads")
            continue
        if hashlib.sha256(data).hexdigest() != u["sha"]:
            left.append("uploads")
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
        if k in have:
            continue
        if not src.exists():
            left.append("templates")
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
    with S.lock:
        since = S.get("team_last") or ""
        for table, keys, tcols, skip, insert in SHARED + EXTRA:
            if table not in PEOPLE_TABLES:
                n += merge_table(S, table, keys, tcols, skip, insert, tables.get(table, []) + tables.get(table + "_undone", []), sha_upload, since, d.name, left, old)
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
                    row[tcols[0]] = now().replace(" ", "T") if "T" in str(row.get(tcols[0]) or "") else now()       # written the way the table writes it, for 1.9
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


def sync(S, D, W, data_dir, who="", version="", role="", pub=None):
    """One round: take the others' work, then share ours. Returns (ok, message)."""
    with ROUND:
        return _sync(S, D, W, data_dir, who, version, role, pub)


def _sync(S, D, W, data_dir, who, version, role, pub):
    from .users import Users
    cfg = settings(S)
    if not cfg["folder"]:
        return False, "Team sharing is not set up."
    if not (Path(cfg["folder"]) / MARKER).exists():
        S.put("team_error", "The team folder can't be found. Is OneDrive running?")
        return False, S.get("team_error")
    try:
        m = marker(S)
        if S.get("team_lead") and m:
            if m.get("admin_laptop") and m["admin_laptop"] != cfg["device"] and _later(m.get("admin_since"), S.get("team_lead_at")):
                S.put("team_lead", 0)                            # the admin's work was put back on another laptop: that one leads now
            elif m.get("admin_laptop") != cfg["device"]:
                _write_marker(S, admin_laptop=cfg["device"], admin_since=S.get("team_lead_at"))
        if m and m != S.get("team_marker"):
            S.put("team_marker", m)                              # kept, so the admin's laptop is known while OneDrive is off
        _apply_admins(S, Users(S))
        got = take(S, D, W, data_dir, who)
        write_share(S, D, data_dir, who, version, role)
        if pub is not None and lead(S):
            if is_lead(S):
                pub.share(Path(cfg["folder"]) / "devices" / cfg["device"])
            elif S.get("used_manager") or S.get("used_superadmin"):
                pub.fetch(cfg["folder"], lead(S), bool(S.get("used_superadmin")))
    except OSError as e:
        S.put("team_error", f"Could not reach the team folder ({e}).")
        return False, S.get("team_error")
    S.put("team_last", now())
    stuck = ", ".join(sorted(S.get("team_bad") or {}))
    S.put("team_error", f"The work of {stuck} can't be read. Everything else is shared. On that laptop, close the app and start it again." if stuck else "")
    import logging
    if got:
        logging.getLogger("premium").info("team sharing: %s", ", ".join(f"{n} changes from {name}" for name, n in got))
        return True, "Took " + ", ".join(f"{n} changes from {name}" for name, n in got) + ", and shared this laptop's work."
    return True, "Shared this laptop's work. Nothing new from the others."


def start_background(S, D, W, data_dir, who_fn, version, pub=None):
    """A round every 20 seconds while the app is open (only when a team folder is set), and at once when KICK is set."""
    def loop():
        while True:
            KICK.wait(EVERY)
            KICK.clear()
            try:
                if settings(S)["folder"]:
                    who, role = (list(who_fn()) + [""])[:2]
                    sync(S, D, W, data_dir, who, version, role, pub)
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
