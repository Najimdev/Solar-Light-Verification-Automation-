"""Logins on this laptop: who may use the app and what each person may do.

Modelled on the prepaid card app's users: a username, the name shown on decisions, a role, a hashed password
and "must change" for a password the admin set. Users are kept in this laptop's own database (solar.db); they are
not shared with other laptops or with the card app.

Roles
  admin     everything, including users, settings, engines and Before going live
  reviewer  checks, reviews, flags, send-backs, emails, monitoring and proof packs
  viewer    looks only: every page, no changes

Passwords are stored as PBKDF2-SHA256 hashes in the same format the card app's library writes
(pbkdf2:sha256:<rounds>$<salt>$<hex>), never as the password itself.
"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta

ROLES = {"admin": "Admin: everything, including users, settings and Before going live",
         "reviewer": "Reviewer: checks, reviews, emails and monitoring",
         "viewer": "Viewer: looks only, can't change anything"}
ROLE_SHORT = {"admin": "Admin", "reviewer": "Reviewer", "viewer": "Viewer"}
ROUNDS = 260000
IDLE_HOURS = 12                      # a sign-in ends after this long without using the app
MIN_LEN = 8

SCHEMA = """
create table if not exists users(username text primary key, display_name text, role text, password_hash text,
    active integer default 1, created_at text, must_change integer default 0, last_login text);
create table if not exists sessions(token text primary key, username text, created text, seen text);
"""


def now():
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def hash_password(pw):
    salt = secrets.token_hex(8)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), salt.encode("utf-8"), ROUNDS).hex()
    return f"pbkdf2:sha256:{ROUNDS}${salt}${h}"


def check_password(stored, pw):
    try:
        method, salt, h = (stored or "").split("$", 2)
        kind, algo, rounds = method.split(":")
        if kind != "pbkdf2":
            raise ValueError
        got = hashlib.pbkdf2_hmac(algo, (pw or "").encode("utf-8"), salt.encode("utf-8"), int(rounds)).hex()
        return hmac.compare_digest(got, h)
    except (ValueError, TypeError):
        try:                                   # a hash another tool wrote (e.g. scrypt): ask its library
            from werkzeug.security import check_password_hash
            return check_password_hash(stored, pw or "")
        except Exception:                      # noqa: BLE001
            return False


def password_problem(pw, username=""):
    if len(pw or "") < MIN_LEN:
        return f"The password needs at least {MIN_LEN} characters."
    if username and pw.lower() == username.lower():
        return "The password can't be the same as the username."
    return ""


def clean_username(u):
    u = (u or "").strip().lower()
    return u if u and all(c.isalnum() or c in "._-" for c in u) and len(u) <= 40 else ""


class Users:
    def __init__(self, store):
        self.S = store
        with store.lock:
            store.db.executescript(SCHEMA)
            cols = [r[1] for r in store.db.execute("pragma table_info(users)")]
            if "changed_at" not in cols:              # when the login last changed, so team sharing keeps the latest
                store.db.execute("alter table users add column changed_at text")
            store.db.commit()

    def _q(self, sql, a=()):
        with self.S.lock:
            return [dict(r) for r in self.S.db.execute(sql, a)]

    def _x(self, sql, a=()):
        with self.S.lock:
            self.S.db.execute(sql, a)
            self.S.db.commit()

    # ---- people
    def all(self):
        return self._q("select username, display_name, role, active, created_at, must_change, last_login from users order by username")

    def get(self, username):
        r = self._q("select * from users where username=?", (username or "",))
        return r[0] if r else None

    def count(self, active_admins=False):
        if active_admins:
            return self._q("select count(*) n from users where lower(trim(role))='admin' and active=1")[0]["n"]
        return self._q("select count(*) n from users")[0]["n"]

    def add(self, username, display_name, role, password, must_change=1):
        un = clean_username(username)
        if not un:
            raise ValueError("Use letters, numbers, dots or dashes for the username (no spaces).")
        if self.get(un):
            raise ValueError(f"There is already a login called {un}.")
        if role not in ROLES:
            raise ValueError("Pick a role.")
        p = password_problem(password, un)
        if p:
            raise ValueError(p)
        self._x("insert into users(username,display_name,role,password_hash,active,created_at,must_change,changed_at) values(?,?,?,?,1,?,?,?)",
                (un, (display_name or "").strip() or un, role, hash_password(password), now(), 1 if must_change else 0, now()))
        return un

    def update(self, username, **kw):
        allowed = {"display_name", "role", "password_hash", "active", "must_change", "last_login"}
        sets = {k: v for k, v in kw.items() if k in allowed}
        if not sets:
            return
        if set(sets) - {"last_login"}:
            sets["changed_at"] = now()
        self._x(f"update users set {', '.join(k + '=?' for k in sets)} where username=?", (*sets.values(), username))
        if sets.get("active") == 0 or "password_hash" in sets:
            self.end_sessions(username)

    def set_password(self, username, password, must_change=0):
        p = password_problem(password, username)
        if p:
            raise ValueError(p)
        self.update(username, password_hash=hash_password(password), must_change=1 if must_change else 0)

    # ---- signing in
    def login(self, username, password):
        """The new sign-in's token, or None when the username or password is wrong or the login is switched off."""
        u = self.get(clean_username(username))
        if not u or not u["active"] or not check_password(u["password_hash"], password):
            return None
        tok = secrets.token_urlsafe(32)
        self._x("insert into sessions(token,username,created,seen) values(?,?,?,?)", (tok, u["username"], now(), now()))
        self._x("update users set last_login=? where username=?", (now(), u["username"]))
        return tok

    def from_token(self, token):
        if not token:
            return None
        r = self._q("select s.seen, u.* from sessions s join users u on u.username=s.username where s.token=?", (token,))
        if not r:
            return None
        u = r[0]
        try:
            idle = datetime.now() - datetime.fromisoformat(u["seen"])
        except ValueError:
            idle = timedelta(days=999)
        if not u["active"] or idle > timedelta(hours=IDLE_HOURS):
            self.logout(token)
            return None
        if idle > timedelta(minutes=1):
            self._x("update sessions set seen=? where token=?", (now(), token))
        u.pop("password_hash", None)
        u["role"] = str(u["role"] or "").strip().lower()       # "Admin " is admin; blank or unknown stays no access
        return u

    def logout(self, token):
        self._x("delete from sessions where token=?", (token or "",))

    def end_sessions(self, username):
        self._x("delete from sessions where username=?", (username,))
