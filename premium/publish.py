"""Publish to managers: one fixed copy of the figures, made when the admin presses the button and never changed.

Managers and super admins see this copy, never the figures of the moment. What moves live for them is only their own
activity: who is online, the role in use and their questions (premium/issues.py).

One copy is a folder  published/<id>/  in the data folder:

    info.json          when it was made, by whom, the app's version, a few totals for the list in Settings
    figures.json.gz    what the manager pages count from (premium/manager.py): no pins, no photos
    copy.db.gz         the database for the super admin's pages, cleaned by clean() below
    templates.zip      the SW Maps templates of the projects, so the same checks can be read

What clean() takes out: password hashes, sign-ins, every key and folder path, the history, email drafts. Names stay.
Phone numbers become a code plus the last 4 digits; the same number gets the same code, also inside a remark or an answer.

In the team folder the copy travels from the admin's laptop only, as two files with their SHA-256 in <id>.json:
<id>-figures.gz for managers and <id>-full.zip for super admins. A laptop fetches them only when such a person signed in.
"""
import gzip
import hashlib
import hmac
import io
import json
import os
import re
import secrets
import shutil
import sqlite3
import threading
import zipfile
from datetime import date, datetime
from pathlib import Path

from solar import store as store_mod

from . import db as dbm
from . import manager
from .work import KeptCache, Work

KEEP_SETTINGS = ("settings", "status_names", "mistakes_confirmed", "mistakes_min", "warranty", "checks_v19")     # and settings:<project>
ID = re.compile(r"^\d{8}-\d{6}$")
TEAM_KEEP = 2                              # how many copies stay in the team folder


def phone_code(salt, phone):
    """The same number always gets the same code, and the code can't be turned back into the number."""
    digits = re.sub(r"\D", "", str(phone or ""))
    if not digits:
        return ""
    if digits.startswith("234") and len(digits) > 10:
        digits = "0" + digits[3:]
    return "P-" + hmac.new(salt.encode(), digits.encode(), hashlib.sha256).hexdigest()[:6].upper() + " …" + digits[-4:]


# phone and account numbers, also written in groups ("0803 555 1234") and stuck to a word ("Tel.0803..."); never a date or a decimal
_NOT_IN = r"(?<!\d)(?<!\d[.,])"
_END = r"(?!\d)(?![.,]\d)"
_DATE = r"(?!(?:19|20)\d\d-\d\d-\d\d)(?!\d\d-\d\d-(?:19|20)\d\d)(?!20\d{6}-\d{6})"
PHONE = re.compile(_NOT_IN + r"(?:(?:\+|00)?234[\s().-]{0,3}(?:0[\s().-]{0,3})?|0)[789](?:[\s().-]{0,3}\d){9}" + _END
                   + "|" + _NOT_IN + r"\+\d(?:[\s().-]{0,3}\d){8,13}" + _END + "|" + _NOT_IN + r"\d{10,16}" + _END
                   + "|" + _NOT_IN + r"(?<!\d[ ()-])" + _DATE + r"\d(?:[ ()-]{0,2}\d){9,15}" + _END)
# where people type freely; the names of the columns, in any table
TYPED = {"comment", "sb_text", "answer", "note", "what", "problem", "owner", "damage", "feedback", "battery", "farmer", "household", "value", "uses", "name", "text"}
SKIP = {"id", "key", "lamp", "num", "capture", "export", "row", "feature", "time", "day", "at", "lamp_typed", "photos", "ocr", "evidence"}


def mask_phones(salt, text):
    """A phone or account number someone typed inside a sentence becomes its code, the rest of the sentence stays. With no
    salt (a SW Maps file read on a super admin's laptop, which never gets the salt) only the last 4 digits stay."""
    return PHONE.sub(lambda m: phone_code(salt, m.group()) if salt else "…" + re.sub(r"\D", "", m.group())[-4:], text) if isinstance(text, str) else text


def mask_all(salt, v):
    """The same for everything inside a list or a dictionary, but for the numbers of lamps, records and dates."""
    if isinstance(v, dict):
        return {k: x if k in SKIP else mask_all(salt, x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return type(v)(mask_all(salt, x) for x in v)
    return mask_phones(salt, v)


def clean(db, salt):
    """Take everything private out of a copy of the database. Works on the copy only."""
    db.row_factory = sqlite3.Row
    have = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    # only the tables the pages read; any other table (also one a later version adds) goes, so nothing slips in by itself
    keep = {"projects", "review", "flagdec", "decisions", "install", "corrections", "seals", "just", "followplan", "farmers", "fieldmap",
            "sendback", "missues", "visits", "assign", "contacts", "uploads", "uploadx", "dbfiles", "templates", "packs", "kept", "settings"}
    for t in sorted(have - keep):
        if not t.startswith("sqlite_"):
            db.execute(f'drop table "{t}"')
    db.executescript(store_mod.SCHEMA)     # empty audit table, so the pages still open
    db.executescript(dbm.SCHEMA)
    for r in db.execute("select key from settings").fetchall():
        if r["key"] not in KEEP_SETTINGS and not r["key"].startswith("settings:"):
            db.execute("delete from settings where key=?", (r["key"],))
    if "contacts" in have:
        for r in db.execute("select email, phone from contacts").fetchall():
            db.execute("update contacts set phone=? where email=?", (phone_code(salt, r["phone"]), r["email"]))
    for t in sorted(have & keep - {"uploads", "templates", "settings", "kept"}):
        cols = [r[1] for r in db.execute(f"pragma table_info({t})") if r[1] in TYPED]
        for r in db.execute(f"select rowid as rid, {', '.join(cols)} from {t}").fetchall() if cols else []:
            for c in cols:
                m = mask_phones(salt, r[c])
                if m != r[c]:
                    db.execute(f"update {t} set {c}=? where rowid=?", (m, r["rid"]))
    for t, col in (("uploads", "path"), ("templates", "path"), ("visits", "photo")):
        for r in db.execute(f"select id, {col} p from {t}").fetchall():
            name = re.split(r"[\\/]", r["p"] or "")[-1]                # the file's own name, never a folder of this laptop
            db.execute(f"update {t} set {col}=? where id=?", (name, r["id"]))
    db.commit()
    db.execute("vacuum")                   # deleted rows are really gone from the file, not only marked free


class KeptPlaces:
    """The place list's answers for the pins in a copy, so a laptop without the list reads the same ones."""
    def __init__(self, places, cache):
        self.p, self.c = places, cache

    @property
    def ready(self):
        return True

    def _ask(self, how, args):
        k = (how, *args)
        v = self.c.get(k)
        if v is None:
            v = {"v": getattr(self.p, how)(*args)} if self.p is not None and self.p.ready else {"v": [] if how == "nearest" else None}
            self.c[k] = v
        return v["v"]

    def find_near(self, name, lat, lon, km=25.0):
        return self._ask("find_near", (name, lat, lon, km))

    def nearest(self, lat, lon, k=3):
        return self._ask("nearest", (lat, lon, k))


class CopyStore(store_mod.Store):
    """The database of a published copy: read only. What a page tries to write while it is shown is left out."""
    frozen = False

    def freeze(self):
        self.frozen = True
        self.db.commit()
        self.db.execute("pragma query_only=1")

    def audit(self, *a, **k):
        if not self.frozen:
            super().audit(*a, **k)

    def put(self, key, value):
        if not self.frozen:
            super().put(key, value)


class CopyWork(Work):
    """The pages' figures from a published copy: worked out once, on the day the copy was made, then left alone."""
    def __init__(self, store, db, places, data_dir, day):
        self.day = day
        super().__init__(store, db, places, data_dir, "")

    def today(self):
        return self.day

    def settings(self, project="solar"):
        return dict(super().settings(project), ocr_kept=True)

    def workspace(self, project="solar", progress=None):
        c = self.cache.get(project)
        if not c:
            c = self.cache[project] = masked(super().workspace(project, progress))
        return c

    def no_wait(self, on=True):
        self._tl.nowait = False


def masked(w):
    """What the checks read from the SW Maps files themselves, without the phone numbers typed in it. A new dictionary:
    the figures of the moment may share the old one."""
    def one(d):
        return {k: v if k in SKIP or not isinstance(v, str) else mask_phones("", v) for k, v in d.items()}
    return dict(w, res=dict(w["res"], captures=[one(c) for c in w["res"]["captures"]], alerts=[one(a) for a in w["res"]["alerts"]]))


class Copy:
    """One opened copy: S, D and W as the pages expect them."""
    def __init__(self, S, D, W, info, folder):
        self.S, self.D, self.W, self.info, self.dir = S, D, W, info, folder


class Published:
    def __init__(self, S, data_dir, places=None):
        self.S, self.dir, self.places = S, Path(data_dir) / "published", places
        self.data = Path(data_dir)
        self.lock = threading.RLock()
        self.open_, self.figs, self.state = {}, {}, {}

    # ---- which copies are here
    def all(self):
        out = []
        for d in sorted(self.dir.glob("*/info.json"), reverse=True):
            try:
                i = json.loads(d.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if i.get("id") == d.parent.name and ID.match(i["id"]):
                i["full"] = (d.parent / "copy.db.gz").exists()
                out.append(i)
        return out

    def info(self, pid=None):
        return next((i for i in self.all() if pid in (None, i["id"])), None)

    # ---- making one (the admin's laptop only)
    def publish(self, D, W, who, version):
        """Returns the new copy's info. Raises ValueError, in words for the page, when it can't be made now."""
        if W.job()["running"]:
            raise ValueError("The photo and number checks are still running. Publish when they are done.")
        with self.lock:
            stamp = datetime.now().replace(microsecond=0)
            pid = stamp.strftime("%Y%m%d-%H%M%S")
            if (self.dir / pid).exists():
                raise ValueError("A copy was published this second. Wait a moment, then press it again.")
            tmp = self.dir / f"{pid}.part"
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            try:
                salt = self.S.get("publish_salt")
                if not salt:
                    salt = secrets.token_hex(16)
                    self.S.put("publish_salt", salt)            # stays on this laptop: the codes can't be guessed back
                con = sqlite3.connect(tmp / "copy.db")
                self.S.db.backup(con)
                clean(con, salt)
                con.close()
                files = {}
                with zipfile.ZipFile(tmp / "templates.zip", "w", zipfile.ZIP_DEFLATED) as z:
                    for t in D.templates():
                        p = Path(t["path"] or "")
                        if p.is_file():
                            files[t["id"]] = f"{t['id']}/{p.name}"
                            z.write(p, files[t["id"]])
                info = dict(id=pid, at=stamp.isoformat(sep=" ")[:16], by=who, version=version, day=stamp.date().isoformat())
                self._gz(tmp / "copy.db", tmp / "copy.db.gz")
                (tmp / "copy.db").unlink()
                (tmp / "info.json").write_text(json.dumps(info), encoding="utf-8")
                # the figures are worked out from the copy itself, so what is published is what the copy holds
                live = {p["key"]: W.workspace(p["key"]) for p in D.projects()}
                cp = self._open(tmp, info, live)
                fig = mask_all(salt, manager.figures(cp.W, cp.D, info))
                info.update(manager.totals(fig))
                # what the place list answered was kept while the copy was opened: write it into the copy
                cp.S.db.close()
                (tmp / "work" / "solar.db").replace(tmp / "copy.db")
                con = sqlite3.connect(tmp / "copy.db")
                con.execute("pragma journal_mode=delete")
                for t, col in (("uploads", "path"), ("templates", "path"), ("visits", "photo")):
                    for i, p in con.execute(f"select id, {col} from {t}").fetchall():
                        con.execute(f"update {t} set {col}=? where id=?", (re.split(r"[\\/]", p or "")[-1], i))
                con.commit()
                con.execute("vacuum")
                con.close()
                self._gz(tmp / "copy.db", tmp / "copy.db.gz")
                (tmp / "copy.db").unlink()
                shutil.rmtree(tmp / "work", ignore_errors=True)
                with gzip.open(tmp / "figures.json.gz", "wt", encoding="utf-8") as f:
                    json.dump(fig, f, default=str)
                (tmp / "info.json").write_text(json.dumps(info), encoding="utf-8")
                tmp.replace(self.dir / pid)
                self.S.put("published_wiped", 0)
            except BaseException:
                shutil.rmtree(tmp, ignore_errors=True)
                raise
            return info

    @staticmethod
    def _gz(src, dst):
        with open(src, "rb") as a, gzip.open(dst, "wb") as b:
            shutil.copyfileobj(a, b)

    # ---- reading one
    def figures(self, pid=None):
        """(info, figures) of the newest copy, or of one named copy; (None, None) when there is none."""
        i = self.info(pid)
        if not i:
            return None, None
        with self.lock:
            if i["id"] not in self.figs:
                try:
                    with gzip.open(self.dir / i["id"] / "figures.json.gz", "rt", encoding="utf-8") as f:
                        self.figs = {**dict(list(self.figs.items())[-2:]), i["id"]: json.load(f)}
                except (OSError, ValueError, EOFError):
                    return None, None
            return i, self.figs[i["id"]]

    def missing_files(self, d):
        """SW Maps files the copy needs that have not reached this laptop yet."""
        return self._place_files(d, None)[1]

    def _find(self, name, sha):
        """An uploaded file by its fingerprint: from this laptop, or from the team folder once it has arrived whole."""
        base = f"{(sha or '')[:16]}_{re.sub(r'^[0-9a-f]{16}_', '', name)}"
        for p in (self.data / "uploads" / name, self.dir / "files" / base):
            if p.is_file():
                return p
        folder = self.S.get("team_folder") or ""
        for p in sorted((Path(folder) / "devices").glob("*/files/*")) if folder else []:
            if p.name == base:
                try:
                    data = p.read_bytes()
                except OSError:
                    continue
                if hashlib.sha256(data).hexdigest() == sha:
                    (self.dir / "files").mkdir(parents=True, exist_ok=True)
                    tmp = self.dir / "files" / (base + ".part")
                    tmp.write_bytes(data)
                    tmp.replace(self.dir / "files" / base)
                    return self.dir / "files" / base
        return None

    def _place_files(self, d, con):
        paths, missing = {}, []
        own = con or sqlite3.connect(d / "work" / "solar.db")
        for i, name, sha, active in own.execute("select id, path, sha256, active from uploads").fetchall():
            p = self._find(name, sha)
            if p:
                paths[i] = str(p)
            elif active:
                missing.append(name)
        if con is None:
            own.close()
        return paths, missing

    def _open(self, d, info, live=None):
        """Open a copy's database in a work folder beside it, point it at the files on this laptop, and freeze it."""
        w = d / "work"
        shutil.rmtree(w, ignore_errors=True)
        w.mkdir(parents=True)
        with gzip.open(d / "copy.db.gz", "rb") as a, open(w / "solar.db", "wb") as b:
            shutil.copyfileobj(a, b)
        con = sqlite3.connect(w / "solar.db")
        paths, missing = self._place_files(d, con)
        if missing and live is None:
            con.close()
            raise FileNotFoundError(f"{len(missing)} SW Maps file{'s' if len(missing) != 1 else ''} still to arrive")
        for i, p in paths.items():
            con.execute("update uploads set path=? where id=?", (p, i))
        tdir = w / "templates"
        if (d / "templates.zip").exists():
            with zipfile.ZipFile(d / "templates.zip") as z:
                names = {n.split("/")[0]: n for n in z.namelist() if re.fullmatch(r"\d+/[^/\\]+\.swmt", n, re.I)}
                for i, n in names.items():
                    (tdir / i).mkdir(parents=True, exist_ok=True)
                    (tdir / n).write_bytes(z.read(n))
                    con.execute("update templates set path=? where id=?", (str(tdir / n), int(i)))
        con.commit()
        con.close()
        S = CopyStore(w)
        D = dbm.DB(S)
        W = CopyWork(S, D, None, w, date.fromisoformat(info["day"]))
        if live is not None:
            on = self.places is not None and self.places.ready
        else:
            on = bool(S.db.execute("select 1 from kept where kind='place' limit 1").fetchone())
        W.places = KeptPlaces(self.places if live is not None else None, KeptCache(S, "place")) if on else _NoPlaces()
        for k, c in (live or {}).items():
            # the checks just ran on these very files with these settings: keep their result instead of running them twice
            W.cache[k] = masked(dict(c, settings=W.settings(k)))
            if on:
                for cap in c["res"]["captures"]:
                    if cap["community_typed"].strip():
                        W.places.find_near(cap["community_typed"] if not cap["comm_obj"] else cap["comm_obj"].name, cap["lat"], cap["lon"], c["settings"].get("places_km", 25))
                        W.places.nearest(cap["lat"], cap["lon"], 3)
        S.freeze()
        return Copy(S, D, W, info, d)

    def get(self):
        """The newest copy, opened, for the super admin's pages; or (None, why) while it is not ready.
        Opening reads every photo once, so it runs in the background and the page waits with a plain message."""
        i = self.info()
        if not i or not i["full"]:
            return None, "none"
        with self.lock:
            if i["id"] in self.open_:
                return self.open_[i["id"]], ""
            st = self.state.get(i["id"])
            if not st or (st["state"] == "error" and (datetime.now() - st["at"]).total_seconds() > 20):
                self.state[i["id"]] = {"state": "opening", "at": datetime.now(), "why": ""}
                threading.Thread(target=self._open_later, args=(i,), daemon=True).start()
                st = self.state[i["id"]]
        return None, st["why"] or "opening"

    def _open_later(self, i):
        try:
            cp = self._open(self.dir / i["id"], i)
            for p in cp.D.projects():
                cp.W.workspace(p["key"])
            with self.lock:
                for old in self.open_.values():
                    try:
                        old.S.db.close()
                    except Exception:          # noqa: BLE001
                        pass
                self.open_ = {i["id"]: cp}
                self.state[i["id"]] = {"state": "open", "at": datetime.now(), "why": ""}
        except FileNotFoundError as e:
            self.state[i["id"]] = {"state": "error", "at": datetime.now(), "why": str(e)}
        except Exception as e:                 # noqa: BLE001
            import logging
            logging.getLogger("premium").exception("the published copy could not be opened")
            self.state[i["id"]] = {"state": "error", "at": datetime.now(), "why": f"It could not be opened yet ({type(e).__name__})"}

    def visit_photo(self, cp, v):
        """A monitoring photo of a copy: read from its survey file (the copy holds only the photo's name)."""
        from solar import ingest
        u = cp.D.one("select * from uploads where id=?", v["upload"])
        if not u or not v["photo"] or not Path(u["path"]).is_file():
            return None
        want = re.sub(r"^[0-9a-f]{10}_", "", v["photo"]).lower()
        p = cp.D.upx(u["id"]).get("project") or "solar"
        ex, _ = ingest.read_upload(u["name"], Path(u["path"]).read_bytes(), cp.W.templates(p, "monitoring") + cp.W.templates(p, "installation"))
        return next((b for e in ex for n, b in e.photos.items() if Path(n).name.lower() == want), None)

    # ---- through the team folder
    def share(self, mine):
        """The admin's laptop puts its newest copies in its own part of the team folder."""
        out = Path(mine) / "published"
        ids = [i["id"] for i in self.all()][:TEAM_KEEP]
        if not ids and self.S.get("published_wiped") and out.exists() and any(out.glob("*.json")) and not (out / "none.json").exists():
            for f in out.glob("*"):                              # wiped before going live: the test figures must not stay with the managers
                f.unlink(missing_ok=True)
            (out / "none.json").write_text(json.dumps({"at": datetime.now().replace(microsecond=0).isoformat(sep=" ")}), encoding="utf-8")
        for i in ids:
            if (out / f"{i}.json").exists():
                continue
            out.mkdir(parents=True, exist_ok=True)
            d = self.dir / i
            full = io.BytesIO()
            with zipfile.ZipFile(full, "w", zipfile.ZIP_STORED) as z:
                for n in ("copy.db.gz", "templates.zip"):
                    z.write(d / n, n)
            parts = {f"{i}-figures.gz": (d / "figures.json.gz").read_bytes(), f"{i}-full.zip": full.getvalue()}
            for n, b in parts.items():
                (out / (n + ".tmp")).write_bytes(b)
                os.replace(out / (n + ".tmp"), out / n)
            meta = dict(json.loads((d / "info.json").read_text(encoding="utf-8")), sha={n: hashlib.sha256(b).hexdigest() for n, b in parts.items()})
            (out / f"{i}.json.tmp").write_text(json.dumps(meta), encoding="utf-8")
            os.replace(out / f"{i}.json.tmp", out / f"{i}.json")
        for f in out.glob("*") if ids and out.exists() else []:
            if not f.name.startswith(tuple(ids)):
                f.unlink(missing_ok=True)

    def fetch(self, team_folder, admin_laptop, full):
        """Take the newest copy the admin's laptop published. A file OneDrive has only half brought is left for the next round."""
        src = Path(team_folder) / "devices" / admin_laptop / "published" if admin_laptop else None
        if not src or not src.is_dir():
            return False
        names = sorted((f for f in src.glob("*.json") if ID.match(f.stem)), reverse=True)
        if not names and (src / "none.json").exists():
            with self.lock:
                for i in self.all():
                    self.figs.pop(i["id"], None)
                    cp = self.open_.pop(i["id"], None)
                    if cp:
                        cp.S.db.close()                          # Windows can't delete a file that is still open
                    shutil.rmtree(self.dir / i["id"], ignore_errors=True)
            return False
        for f in names[:1]:
            pid, d = f.stem, self.dir / f.stem
            want = [f"{pid}-figures.gz"] + ([f"{pid}-full.zip"] if full else [])
            if (d / "info.json").exists() and (not full or (d / "copy.db.gz").exists()):
                return False
            try:
                meta = json.loads(f.read_text(encoding="utf-8"))
                parts = {n: (src / n).read_bytes() for n in want}
            except (OSError, ValueError):
                return False
            if meta.get("id") != pid or any(hashlib.sha256(b).hexdigest() != (meta.get("sha") or {}).get(n) for n, b in parts.items()):
                return False
            meta.pop("sha")
            with self.lock:
                tmp = self.dir / f"{pid}.part"
                shutil.rmtree(tmp, ignore_errors=True)
                tmp.mkdir(parents=True)
                (tmp / "figures.json.gz").write_bytes(parts[want[0]])
                if full:
                    with zipfile.ZipFile(io.BytesIO(parts[want[1]])) as z:
                        for n in ("copy.db.gz", "templates.zip"):
                            (tmp / n).write_bytes(z.read(n))
                (tmp / "info.json").write_text(json.dumps(meta), encoding="utf-8")
                if d.exists():
                    self.figs.pop(pid, None)
                    shutil.rmtree(d, ignore_errors=True)
                tmp.replace(d)
            return True
        return False


class _NoPlaces:
    ready = False

    def nearest(self, *a):
        return []

    def find_near(self, *a):
        return None


def changed_since(S, D, info):
    """What the admin did since the last copy, in words: '3 lamps reviewed, 1 export uploaded'."""
    if not info:
        return ""
    at = info["at"].replace(" ", "T")
    n = D.one("select count(*) n from review where substr(replace(at,' ','T'),1,16) > ?", at)["n"]
    u = D.one("select count(*) n from uploads where substr(replace(at,' ','T'),1,16) > ?", at)["n"]
    out = ([f"{n} lamp{'s' if n != 1 else ''} reviewed"] if n else []) + ([f"{u} file{'s' if u != 1 else ''} uploaded"] if u else [])
    return ", ".join(out)

