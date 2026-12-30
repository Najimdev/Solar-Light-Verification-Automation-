"""Logins on this laptop: who may use the app and what each person may do.

Modelled on the prepaid card app's users: a username, the name shown on decisions, one or more roles, a hashed
password and "must change" for a password the admin set. Users are kept in this laptop's own database (solar.db) and
travel to the team's laptops (premium/team.py), except the Admin role, which never leaves the laptop it was given on.

Roles
  admin       everything, including users, settings, engines and Before going live
  reviewer    checks, reviews, flags, send-backs, emails, monitoring and proof packs
  viewer      looks only: every working page, no changes
  superadmin  every page with its buttons, as last published (premium/publish.py); changes nothing
  manager     the report pages only, as last published (premium/manager.py); changes nothing

One person can hold several roles. The role in use is kept with the sign-in; only that role counts, never all of them
added together, and it is checked on every click. A missing or unknown role opens nothing.

Two columns hold them: "roles" is the full list, and "role" is the one role a laptop still on version 1.9 understands
(1.9 lets a role it does not know change reviews, so Manager and Super admin reach it as "viewer").

Passwords are stored as PBKDF2-SHA256 hashes in the same format the card app's library writes
(pbkdf2:sha256:<rounds>$<salt>$<hex>), never as the password itself.
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta

ROLES = {"admin": "Admin: everything, including users, settings and Before going live",
         "reviewer": "Reviewer: checks, reviews, emails and monitoring",
         "viewer": "Viewer: looks at the working pages, changes nothing",
         "superadmin": "Super admin · view only: sees every page as published, changes nothing",
         "manager": "Manager: report pages only, as published"}
ROLE_SHORT = {"admin": "Admin", "reviewer": "Reviewer", "viewer": "Viewer", "superadmin": "Super admin · view only", "manager": "Manager"}
PUBLISHED = ("superadmin", "manager")    # these see the last published copy, never the figures of the moment
WORKING = ("admin", "reviewer", "viewer")
ROUNDS = 260000
IDLE_HOURS = 12                      # a sign-in ends after this long without using the app
MIN_LEN = 8

SCHEMA = """
create table if not exists users(username text primary key, display_name text, role text, password_hash text,
    active integer default 1, created_at text, must_change integer default 0, last_login text);
create table if not exists sessions(token text primary key, username text, created text, seen text);
create table if not exists rolelog(id text primary key, username text, at text, by text, text text);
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


def clean_roles(roles):
    """A list of known roles in one fixed order, each once. Anything unknown is left out: it is never a role."""
    if isinstance(roles, str):
        roles = [roles]
    have = {str(x or "").strip().lower() for x in roles or []}
    return [k for k in ROLES if k in have]


def roles_of(row):
    """The roles in a row of the users table. A row from before 2.0 has only the "role" column."""
    if row.get("roles") is not None:
        try:
            v = json.loads(row["roles"])
        except (TypeError, ValueError):
            v = []
        return clean_roles(v if isinstance(v, list) else [])
    return clean_roles(row.get("role"))


def role_for_old(roles):
    """The one role a 1.9 laptop gets for this person: never more than what they hold. With no role it is viewer too, because
    1.9 lets a blank role change reviews; such a person also reaches 1.9 as switched off (premium/team.py)."""
    return next((k for k in ("admin", "reviewer") if k in roles), "viewer")


class Users:
    def __init__(self, store):
        self.S = store
        with store.lock:
            store.db.executescript(SCHEMA)
            cols = [r[1] for r in store.db.execute("pragma table_info(users)")]
            if "changed_at" not in cols:              # when the login last changed, so team sharing keeps the latest
                store.db.execute("alter table users add column changed_at text")
            for col in ("roles", "last_role", "role_at", "pw_at"):          # role_at, pw_at: when each part last changed (premium/team.py)
                if col not in cols:
                    store.db.execute(f"alter table users add column {col} text")
            if "role" not in [r[1] for r in store.db.execute("pragma table_info(sessions)")]:
                store.db.execute("alter table sessions add column role text")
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
        out = self._q("select username, display_name, role, roles, active, created_at, must_change, last_login from users order by username")
        for u in out:
            u["roles"] = roles_of(u)
        return out

    def get(self, username):
        r = self._q("select * from users where username=?", (username or "",))
        if not r:
            return None
        r[0]["roles"] = roles_of(r[0])
        return r[0]

    def count(self, active_admins=False):
        if active_admins:
            return sum(1 for u in self.all() if u["active"] and "admin" in u["roles"])
        return self._q("select count(*) n from users")[0]["n"]

    def add(self, username, display_name, roles, password, must_change=1):
        un = clean_username(username)
        if not un:
            raise ValueError("Use letters, numbers, dots or dashes for the username (no spaces).")
        if self.get(un):
            raise ValueError(f"There is already a login called {un}.")
        roles = clean_roles(roles)
        if not roles:
            raise ValueError("Pick a role.")
        p = password_problem(password, un)
        if p:
            raise ValueError(p)
        self._x("insert into users(username,display_name,role,roles,password_hash,active,created_at,must_change,changed_at,role_at,pw_at) values(?,?,?,?,?,1,?,?,?,?,?)",
                (un, (display_name or "").strip() or un, role_for_old(roles), json.dumps(roles), hash_password(password), now(), 1 if must_change else 0, now(), now(), now()))
        return un

    def update(self, username, **kw):
        allowed = {"display_name", "roles", "password_hash", "active", "must_change", "last_login"}
        sets = {k: v for k, v in kw.items() if k in allowed}
        if "roles" in sets:
            roles = clean_roles(sets["roles"])
            sets.update(roles=json.dumps(roles), role=role_for_old(roles))
        if not sets:
            return
        if set(sets) - {"last_login"}:
            before = self.get(username) or {}
            sets["changed_at"] = now()
            # a row from before 2.0 has one stamp for both parts: keep it for the part that is not changing now
            sets["role_at"] = now() if {"roles", "active", "display_name"} & set(sets) else before.get("role_at") or (before.get("changed_at") or "")[:19]
            sets["pw_at"] = now() if {"password_hash", "must_change"} & set(sets) else before.get("pw_at") or (before.get("changed_at") or "")[:19]
        self._x(f"update users set {', '.join(k + '=?' for k in sets)} where username=?", (*sets.values(), username))
        if sets.get("active") == 0 or "password_hash" in sets:
            self.end_sessions(username)

    def set_password(self, username, password, must_change=0):
        p = password_problem(password, username)
        if p:
            raise ValueError(p)
        self.update(username, password_hash=hash_password(password), must_change=1 if must_change else 0)

    # ---- what was given, taken away and switched, kept per person (it travels with the team's work)
    def log_role(self, username, by, text):
        self._x("insert into rolelog(id,username,at,by,text) values(?,?,?,?,?)", (secrets.token_hex(8), username, now(), by, text))

    def role_log(self, username, limit=20):
        return self._q("select * from rolelog where username=? order by at desc, rowid desc limit ?", (username, limit))

    # ---- signing in
    def login(self, username, password):
        """The new sign-in's token, or None when the username or password is wrong or the login is switched off."""
        u = self.get(clean_username(username))
        if not u or not u["active"] or not check_password(u["password_hash"], password):
            return None
        tok = secrets.token_urlsafe(32)
        role = u.get("last_role") if u.get("last_role") in u["roles"] else (u["roles"] or [""])[0]
        self._x("insert into sessions(token,username,created,seen,role) values(?,?,?,?,?)", (tok, u["username"], now(), now(), role))
        self._x("update users set last_login=? where username=?", (now(), u["username"]))
        return tok

    def from_token(self, token):
        if not token:
            return None
        r = self._q("select s.seen, s.role as in_use, u.* from sessions s join users u on u.username=s.username where s.token=?", (token,))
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
        u["roles"] = roles_of(u)
        use = u.pop("in_use")
        if use is None:                                        # signed in before 2.0: carry on in the role they had
            use = (u["roles"] or [""])[0]
            self._x("update sessions set role=? where token=?", (use, token))
        if use and use not in u["roles"] and u["roles"]:       # that role was taken away: this sign-in ends now
            self.logout(token)
            return dict(u, role="", ended=True)
        u["role"] = use if use in u["roles"] else ""           # blank or unknown is no access, never a default
        return u

    def switch(self, token, role):
        """Use another of this person's roles, without signing in again. Returns False when it is not theirs."""
        u = self.from_token(token)
        if not u or role not in u["roles"]:
            return False
        self._x("update sessions set role=? where token=?", (role, token))
        self._x("update users set last_role=? where username=?", (role, u["username"]))
        return True

    def logout(self, token):
        self._x("delete from sessions where token=?", (token or "",))

    def end_sessions(self, username):
        self._x("delete from sessions where username=?", (username,))
