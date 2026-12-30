"""Everything the app remembers, on this computer only: uploads, decisions on alerts, settings, audit trail.

* uploads are kept untouched, with the SHA-256 fingerprint taken on arrival, so a later edit can be proven;
* a decision is attached to an alert by the alert's stable id, so it survives a re-run of the checks;
* the audit trail chains each entry to the one before it (SHA-256), so a deleted or edited entry breaks the chain.
"""
import hashlib
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
create table if not exists uploads(id integer primary key, name text, sha256 text, size integer, kind text, at text, by text, path text, active integer default 1);
create table if not exists decisions(alert_id text primary key, state text, answer text, by text, at text, note text);
create table if not exists settings(key text primary key, value text);
create table if not exists audit(id integer primary key, at text, by text, action text, detail text, prev text, hash text);
"""

STATES = ("open", "answered", "approved", "returned")


def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


class _Rows:
    """A finished query: the rows are read while the lock is held, so two threads never share a cursor."""
    def __init__(self, cur):
        self._rows = cur.fetchall() if cur.description else []
        self._i = 0
        self.lastrowid, self.rowcount, self.description = cur.lastrowid, cur.rowcount, cur.description

    def fetchone(self):
        if self._i >= len(self._rows):
            return None
        self._i += 1
        return self._rows[self._i - 1]

    def fetchall(self):
        out, self._i = self._rows[self._i:], len(self._rows)
        return out

    def __iter__(self):
        return iter(self.fetchall())


class SafeConn:
    """One SQLite connection shared by the page threads and the background checks: every call holds the store lock."""
    def __init__(self, conn, lock):
        self._c, self._lock = conn, lock

    def execute(self, *a):
        with self._lock:
            return _Rows(self._c.execute(*a))

    def executemany(self, *a):
        with self._lock:
            return _Rows(self._c.executemany(*a))

    def executescript(self, *a):
        with self._lock:
            return self._c.executescript(*a)

    def commit(self):
        with self._lock:
            return self._c.commit()

    def backup(self, *a, **k):
        with self._lock:
            return self._c.backup(*a, **k)

    def close(self):
        with self._lock:
            return self._c.close()

    def __getattr__(self, name):
        return getattr(self._c, name)

    def __setattr__(self, name, value):
        if name in ("_c", "_lock"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._c, name, value)


def disk_name(name):
    """A file's own name as every laptop can save it: Windows refuses some signs that a phone or a Mac allows."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(name).name)


class Store:
    def __init__(self, data_dir):
        self.dir = Path(data_dir)
        (self.dir / "uploads").mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.dir / "solar.db", check_same_thread=False, timeout=15)
        # crash-safe: write-ahead log (a crash or power cut leaves the last good state; reads don't wait on writes)
        try:
            self.db.execute("pragma journal_mode=wal")
            self.db.execute("pragma synchronous=normal")
        except sqlite3.DatabaseError:
            pass
        self.db.row_factory = sqlite3.Row
        self.db = SafeConn(self.db, self.lock)
        self.db.executescript(SCHEMA)

    # ---- audit
    def audit(self, by, action, detail=""):
        with self.lock:
            last = self.db.execute("select hash from audit order by id desc limit 1").fetchone()
            prev = last["hash"] if last else ""
            at = now()
            h = hashlib.sha256(f"{prev}|{at}|{by}|{action}|{detail}".encode()).hexdigest()
            self.db.execute("insert into audit(at,by,action,detail,prev,hash) values(?,?,?,?,?,?)", (at, by, action, detail, prev, h))
            self.db.commit()

    def audit_rows(self, limit=500):
        return [dict(r) for r in self.db.execute("select * from audit order by id desc limit ?", (limit,))]

    def audit_check(self):
        """(ok, first bad id): every entry's hash must follow from the one before."""
        prev = ""
        for r in self.db.execute("select * from audit order by id"):
            h = hashlib.sha256(f"{prev}|{r['at']}|{r['by']}|{r['action']}|{r['detail']}".encode()).hexdigest()
            if r["prev"] != prev or r["hash"] != h:
                return False, r["id"]
            prev = r["hash"]
        return True, None

    # ---- uploads
    def add_upload(self, name, data, kind, by):
        import hashlib as h
        digest = h.sha256(data).hexdigest()
        with self.lock:
            dup = self.db.execute("select id from uploads where sha256=? and kind=? and active=1", (digest, kind)).fetchone()
            if dup:
                return dup["id"], False
            path = self.dir / "uploads" / f"{digest[:16]}_{disk_name(name)}"
            path.write_bytes(data)
            cur = self.db.execute("insert into uploads(name,sha256,size,kind,at,by,path) values(?,?,?,?,?,?,?)",
                                  (Path(name).name, digest, len(data), kind, now(), by, str(path)))
            self.db.commit()
        self.audit(by, f"uploaded {kind}", f"{Path(name).name} sha256 {digest}")
        return cur.lastrowid, True

    def uploads(self, kind=None, active=True):
        q = "select * from uploads where 1=1" + (" and kind=?" if kind else "") + (" and active=1" if active else "") + " order by id"
        return [dict(r) for r in self.db.execute(q, (kind,) if kind else ())]

    def set_active(self, upload_id, active, by):
        self.db.execute("update uploads set active=? where id=?", (1 if active else 0, upload_id))
        self.db.commit()
        self.audit(by, "restored upload" if active else "removed upload", str(upload_id))

    # ---- decisions
    def decisions(self):
        return {r["alert_id"]: dict(r) for r in self.db.execute("select * from decisions")}

    def decide(self, alert_id, state, by, answer=None, note=None):
        assert state in STATES
        with self.lock:
            old = self.db.execute("select * from decisions where alert_id=?", (alert_id,)).fetchone()
            ans = answer if answer is not None else (old["answer"] if old else "")
            nt = note if note is not None else (old["note"] if old else "")
            self.db.execute("insert or replace into decisions(alert_id,state,answer,by,at,note) values(?,?,?,?,?,?)", (alert_id, state, ans, by, now(), nt))
            self.db.commit()
        self.audit(by, f"alert {state}", f"{alert_id} {(answer or note or '')[:120]}")

    # ---- settings
    def get(self, key, default=None):
        r = self.db.execute("select value from settings where key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def put(self, key, value):
        self.db.execute("insert or replace into settings(key,value) values(?,?)", (key, json.dumps(value)))
        self.db.commit()
