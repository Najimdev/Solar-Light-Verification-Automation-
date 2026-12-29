"""Premium Project: a local web app (127.0.0.1 only) that checks, reviews and monitors farmer projects.

Solar Light is the first project: SW Maps lamp captures are checked (numbers, pins, photos, tamper,
timing), reviewed and approved, sealed as proof, then followed through first-year monitoring.
More projects can be added, each with its own database files and SW Maps templates.

Run it with start.bat / start.sh, or:  python app.py
Everything (uploads, decisions, emails, audit trail) stays in the data folder on this computer.
"""
import io
from collections import Counter
import json
import os
import re
import sys
import threading
import webbrowser
from datetime import date, datetime
from pathlib import Path

from flask import Flask, Response, abort, jsonify, redirect, render_template, request, send_file

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from solar import allocation, analysis, ingest, ocr, reports, store, template  # noqa: E402
from solar.places import Places  # noqa: E402
from premium import backups, db as dbm, engines, field, golive, insight, issues as issues_mod, mail, manager, publish, monitor as mon_mod, packs, team, users as users_mod, view  # noqa: E402
from premium import people, preview  # noqa: E402
from premium.work import CHECKS, Work, lamp_neighbour, lamps, once, safe_name  # noqa: E402

APP_NAME = "Premium Project"
VERSION = (Path(__file__).resolve().parent / "VERSION").read_text().strip() if (Path(__file__).resolve().parent / "VERSION").exists() else "1.2"


def data_dir():
    if os.environ.get("SOLAR_DATA"):
        return Path(os.environ["SOLAR_DATA"])
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "SolarLampVerification" / "data"


app = Flask(__name__)
app.secret_key = os.environ.get("SOLAR_SECRET", "solar-local-only")
app.config["MAX_CONTENT_LENGTH"] = 600 * 1024 * 1024
app.jinja_env.filters["fromjson"] = lambda s: json.loads(s or "[]")


def nicedate(v):
    """2026-11-24 -> 24 Nov 2026 (anything else is shown as it is)."""
    d = dbm.parse_day(v) if v else None
    return f"{d.day} {d:%b %Y}" if d else (v or "")


app.jinja_env.filters["nicedate"] = nicedate
app.jinja_env.filters.update(lamps=lamps, once=once)      # each lamp counted once (premium/work.py)
DATA = data_dir()
DATA.mkdir(parents=True, exist_ok=True)
(DATA / "exports").mkdir(exist_ok=True)
import logging
from logging.handlers import TimedRotatingFileHandler

(DATA / "logs").mkdir(parents=True, exist_ok=True)
log = logging.getLogger("premium")
if not log.handlers:
    _h = TimedRotatingFileHandler(DATA / "logs" / "app.log", when="midnight", backupCount=30, encoding="utf-8")
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
RESTORED = backups.apply_pending(DATA)   # a backup chosen on the Backups page goes back before the database opens
LIVE_S = store.Store(DATA)
if RESTORED:
    log.info("start: %s", RESTORED)
LIVE_D = dbm.DB(LIVE_S)
PLACES = Places(DATA)
insight.init(LIVE_S)
team.EXTRA[:] = [("assign", ("project", "grp"), ("at",), (), True), ("contacts", ("email",), ("at",), (), True)] + issues_mod.SHARED
engines.find(DATA)                      # also looks at the app's own Tesseract copy in the data folder
LIVE_W = Work(LIVE_S, LIVE_D, PLACES, DATA, os.environ.get("SOLAR_USER") or "")

CUR = threading.local()                 # who is signed in, for this request, and the published copy it reads


class _Now:
    """S, D and W as a page uses them: the live work for the people who do the work, and the last published copy for a
    super admin. One switch in one place, so no page can mix the two."""
    def __init__(self, live, part):
        object.__setattr__(self, "_live", live)
        object.__setattr__(self, "_part", part)

    def _it(self):
        pub = getattr(CUR, "pub", None)
        return getattr(pub, self._part) if pub is not None else self._live

    def __getattr__(self, name):
        return getattr(self._it(), name)

    def __setattr__(self, name, value):
        setattr(self._it(), name, value)


S, D, W = _Now(LIVE_S, "S"), _Now(LIVE_D, "D"), _Now(LIVE_W, "W")
U = users_mod.Users(LIVE_S)
PUB = publish.Published(LIVE_S, DATA, PLACES)          # the copies "Publish to managers" made
BOX = issues_mod.Issues(LIVE_S)
LAST_WHO = ["", ""]                     # the last person who used the app and the role in use (shown to teammates)
SHARED_DIR = os.environ.get("SOLAR_SHARED") or ""       # the OneDrive folder this copy was started from (launch.py)
COOKIE = "pp_session"
PUBLIC = ("/login", "/setup", "/health", "/version.js", "/api/quit", "/favicon.ico", "/app/close/status")
NO_ROLE_OK = ("/logout", "/password", "/close", "/app/close", "/app/close/now")
ADMIN_ONLY = ("/api/assign", "/api/statusnames", "/api/settings", "/api/places", "/api/template", "/api/fieldmap", "/api/project", "/api/users", "/api/golive", "/api/engines",
              "/api/team/connect", "/api/team/admins", "/api/backup", "/api/restore", "/api/publish", "/download/backup", "/download/log")
# What a view-only role may send: nothing but its own questions, its own password, which role it uses, and leaving.
# Everything else is refused here, before the page's own code runs, so a new button is refused without anyone thinking of it.
VIEW_POST = ("/api/issues", "/api/role", "/password", "/logout", "/app/close", "/app/close/now")
VIEW_NOT = ("/download/backup", "/download/log", "/download/diagnostics.txt", "/download/audit.xlsx")
VIEW_ONLY = "View only. Nothing was changed."


def me():
    return getattr(CUR, "u", None)


def role():
    return (me() or {}).get("role") or ""


def user():
    u = me()
    return (u or {}).get("display_name") or (u or {}).get("username") or "M&E"


@app.before_request
def sign_in_guard():
    """Every page and action needs a signed-in user; what a user may change depends on the role."""
    path = request.path
    CUR.u = CUR.pub = None
    LIVE_W.no_wait(request.method == "GET" and (path == "/" or path.startswith("/frag/")))   # pages never wait for the checks
    if path.startswith("/static/") or path in PUBLIC:
        return None
    wants_json = path.startswith(("/api/", "/frag/"))
    if not U.count():
        return (jsonify(ok=False, login=True, toast="Create the first admin login first."), 401) if wants_json else redirect("/setup")
    u = U.from_token(request.cookies.get(COOKIE))
    if not u or u.get("ended"):
        why = "?why=role" if u else ""
        return (jsonify(ok=False, login=True, go="/login" + why, toast="Please sign in again."), 401) if wants_json else redirect("/login" + why)
    CUR.u = u
    LAST_WHO[:] = [u.get("display_name") or u["username"], u["role"]]
    if u["role"] not in users_mod.ROLES and path not in NO_ROLE_OK:        # missing or unknown: no access, never a default
        return (jsonify(ok=False, toast="Your login has no access yet. Ask an admin."), 403) if wants_json else (auth_page("none", u=u), 403)
    if u.get("must_change") and path not in ("/password", "/logout"):
        return (jsonify(ok=False, login=True, toast="Choose your own password first."), 401) if wants_json else redirect("/password")
    if u["role"] in users_mod.PUBLISHED:
        return view_only_guard(u, path, wants_json)
    if path.startswith("/m/") and u["role"] != "admin":                   # the admin may open a manager page someone asked about
        return redirect("/")
    if request.method != "GET" and path.startswith("/api/") and path != "/api/role":
        if u["role"] == "viewer":
            return jsonify(ok=False, toast="Your login can look but not change anything. Ask an admin if you need more."), 403
        if u["role"] != "admin" and path.startswith(ADMIN_ONLY):
            return jsonify(ok=False, toast="Only an admin can change this."), 403
    return None


def view_only_guard(u, path, wants_json):
    """Super admin and Manager: reading the last published copy, and nothing else but the short list in VIEW_POST."""
    if request.method not in ("GET", "HEAD"):
        if path in VIEW_POST:
            return None
        log.info("%s %s: view only, refused", user(), path)
        return jsonify(ok=False, viewonly=True, toast=VIEW_ONLY), 403
    if path in NO_ROLE_OK:
        return None
    if u["role"] == "manager":
        if path.startswith("/m/"):
            return None
        return (jsonify(ok=False, toast="Your login opens the report pages only."), 403) if wants_json or path != "/" else redirect("/m/dashboard")
    if path.startswith(VIEW_NOT):
        return Response("This stays on the admin's laptop.", 403, mimetype="text/plain")
    if path.startswith("/m/") or path in ("/api/job", "/frag/page/issues"):
        return None
    cp, why = PUB.get()
    if cp is None:
        return (jsonify(ok=False, toast="The published figures are not ready yet."), 503) if path != "/" else no_figures(why)
    CUR.pub = cp
    return None


def shell_ctx():
    """What the shell shows to everyone: who is signed in, the role in use, the other roles, and the date of the figures."""
    u = me() or {}
    pub = u.get("role") in users_mod.PUBLISHED
    return dict(app_name=APP_NAME, version=VERSION, user=user(), me=u, real_role=u.get("role", ""), role_short=users_mod.ROLE_SHORT, view_only=pub,
                figures=PUB.info() if pub else None, news=BOX.news(u.get("username", "")) if pub else 0)


def no_figures(why):
    """Before the first publish, or while this laptop is still getting the copy ready. The page looks again by itself."""
    return render_template("premium/nofigures.html", unpublished=why == "none", why="" if why in ("none", "opening") else why, checked=datetime.now().strftime("%Y-%m-%d %H:%M"),
                           page="dashboard", pages=manager.PAGES if role() == "manager" else [], **shell_ctx())


def auth_page(mode, msg="", **kw):
    return render_template("premium/auth.html", mode=mode, msg=msg, app_name=APP_NAME, version=VERSION, **kw)


def signed_in(token, go="/"):
    r = redirect(go)
    r.set_cookie(COOKIE, token, httponly=True, samesite="Lax")
    return r


@app.route("/setup", methods=["GET", "POST"])
def setup_page():
    if U.count():
        return redirect("/login")
    joining = team.auto_join(LIVE_S, SHARED_DIR)
    if joining == "joined":                      # a new laptop in the shared folder: the people come from the admin's laptop
        team.take_users(LIVE_S)
        team.KICK.set()
        if U.count():
            return redirect("/login")
        return auth_page("join", nobody=team.anyone_shared(LIVE_S))
    if joining or request.args.get("join"):
        return auth_page("join")
    if SHARED_DIR and request.method == "GET" and not request.args.get("first") and not LIVE_S.get("team_left"):
        return auth_page("ask")                  # the app's folder is here but no team in it yet: only a person knows which of the two this is
    if request.method == "POST":
        f = request.form
        if f.get("password", "") != f.get("password2", ""):
            return auth_page("setup", "The two passwords are not the same.", form=f)
        try:
            un = U.add(f.get("username", ""), f.get("display_name", ""), "admin", f.get("password", ""), must_change=0)
        except ValueError as e:
            return auth_page("setup", str(e), form=f)
        S.audit(un, "created the first admin login", un)
        return signed_in(U.login(un, f["password"]))
    return auth_page("setup")


@app.route("/login", methods=["GET", "POST"])
def login_page():
    if not U.count():
        return redirect("/setup")
    if request.method == "POST":
        tok = U.login(request.form.get("username", ""), request.form.get("password", ""))
        if not tok and team.settings(LIVE_S)["folder"]:         # a login or password the admin just made may still be in the team folder
            team.take_users(LIVE_S)
            tok = U.login(request.form.get("username", ""), request.form.get("password", ""))
        if not tok:
            return auth_page("login", "That username and password don't match, or the login is switched off.", form=request.form)
        u = U.from_token(tok)
        if u["role"] not in users_mod.PUBLISHED:
            LIVE_S.audit(u["display_name"], "signed in", u["username"])
        team.used_as(LIVE_S, u["role"])
        LAST_WHO[:] = [u["display_name"], u["role"]]
        team.KICK.set()                                          # share at once, so teammates see who is online
        return signed_in(tok, "/password" if u.get("must_change") else "/")
    return auth_page("login", "The admin changed your role. Sign in again to go on." if request.args.get("why") == "role" else "")


@app.route("/password", methods=["GET", "POST"])
def password_page():
    u = me()
    if request.method == "POST":
        f = request.form
        full = U.get(u["username"])
        if not users_mod.check_password(full["password_hash"], f.get("current", "")):
            return auth_page("password", "Your current password is not right.", u=u)
        if f.get("new", "") != f.get("new2", ""):
            return auth_page("password", "The two new passwords are not the same.", u=u)
        if f.get("new") == f.get("current"):
            return auth_page("password", "Choose a password that is different from the one the admin gave you.", u=u)
        try:
            U.set_password(u["username"], f.get("new", ""))
        except ValueError as e:
            return auth_page("password", str(e), u=u)
        if u["role"] not in users_mod.PUBLISHED:
            LIVE_S.audit(user(), "changed own password", u["username"])
        return signed_in(U.login(u["username"], f["new"]))
    return auth_page("password", u=u)


@app.route("/logout", methods=["POST", "GET"])
def logout_page():
    U.logout(request.cookies.get(COOKIE))
    LAST_WHO[:] = ["", ""]
    team.KICK.set()
    r = redirect("/login")
    r.delete_cookie(COOKIE)
    return r


@app.route("/api/role", methods=["POST"])
def api_role():
    """Use another of your own roles. Nothing is changed but the role in use."""
    to, was = request.form.get("role", ""), role()
    if not U.switch(request.cookies.get(COOKIE), to):
        return bad("That role is not one of yours.")
    if to != was:
        U.log_role(me()["username"], user(), f"Switched from {users_mod.ROLE_SHORT.get(was, was)} to {users_mod.ROLE_SHORT[to]}")
        team.used_as(LIVE_S, to)
        LAST_WHO[:] = [user(), to]
        team.KICK.set()
    return jsonify(ok=True, toast=f"You are using the app as {users_mod.ROLE_SHORT[to]}.", home="/")


def role_words(roles):
    names = [users_mod.ROLE_SHORT[r] for r in roles]
    return " and ".join([", ".join(names[:-1])] * bool(names[:-1]) + names[-1:])


def note_roles(un, before, after):
    """What was given and taken away, in the person's history (it travels to the team)."""
    given, gone = [r for r in after if r not in before], [r for r in before if r not in after]
    if given:
        U.log_role(un, user(), f"{role_words(given)} given by {user()}")
    if gone:
        U.log_role(un, user(), f"{role_words(gone)} removed by {user()}")


@app.route("/api/users", methods=["POST"])
def api_users():
    f = request.form
    a, un = f.get("action", ""), users_mod.clean_username(f.get("username", ""))
    roles = users_mod.clean_roles(f.getlist("roles"))
    if a in ("add", "save") and len(roles) != len(set(f.getlist("roles"))):
        return bad("Pick a role from the list.")
    if a != "reset" and not team.may_give_access(LIVE_S) and (a != "save" or (U.get(un) or {}).get("roles") != roles):
        return bad(f"Only the admin's laptop ({team.lead(LIVE_S)}) can give or remove access.")
    try:
        if a == "add":
            if f.get("password", "") != f.get("password2", ""):
                return bad("The two passwords are not the same.")
            un = U.add(f.get("username", ""), f.get("display_name", ""), roles, f.get("password", ""), must_change=1)
            note_roles(un, [], roles)
            LIVE_S.audit(user(), "added a login", f"{un} ({role_words(roles)})")
            team.KICK.set()
            return ok(f"{un} can sign in now. They choose their own password the first time.", go="users")
        t = U.get(un)
        if not t:
            return bad("That login is not on this laptop.")
        last_admin = "admin" in t["roles"] and t["active"] and U.count(active_admins=True) <= 1
        if a == "save":
            if last_admin and "admin" not in roles:
                return bad("This is the only admin. Make someone else an admin first.")
            U.update(un, roles=roles, display_name=(f.get("display_name") or t["display_name"]).strip())
            note_roles(un, t["roles"], roles)
            LIVE_S.audit(user(), "changed a login", f"{un}: {role_words(roles) or 'no role'}")
            team.KICK.set()
            return ok(f"{un} saved." + ("" if roles else " With no role ticked, this login opens nothing."), go="users")
        if a == "toggle":
            if un == me()["username"]:
                return bad("You can't switch off your own login.")
            if last_admin:
                return bad("This is the only admin. Make someone else an admin first.")
            U.update(un, active=0 if t["active"] else 1)
            U.log_role(un, user(), f"Switched {'off' if t['active'] else 'on'} by {user()}")
            LIVE_S.audit(user(), "switched a login " + ("off" if t["active"] else "on"), un)
            team.KICK.set()
            return ok(f"{un} is switched {'off' if t['active'] else 'on'}.", go="users")
        if a == "reset":
            if f.get("password", "") != f.get("password2", ""):
                return bad("The two passwords are not the same.")
            U.set_password(un, f.get("password", ""), must_change=0 if un == me()["username"] else 1)
            LIVE_S.audit(user(), "set a new password for a login", un)
            team.KICK.set()
            return ok(f"New password set for {un}." + ("" if un == me()["username"] else " They choose their own when they next sign in."), go="users")
    except ValueError as e:
        return bad(str(e))
    return bad("Unknown action.")


@app.route("/api/issues", methods=["POST"])
def api_issues():
    """Ask or flag, reply and reopen (the person who asked); answer, close and reopen (an admin)."""
    f, u = request.form, me()
    a, asker, admin = f.get("action", ""), role() in users_mod.PUBLISHED, role() == "admin"
    if not asker and not admin:
        return bad("Only the admin answers here.", 403)
    try:
        if a == "new":
            if not asker:
                return bad("Ask or flag is for managers and the super admin.")
            i = PUB.info() or {}
            BOX.new(u, users_mod.ROLE_SHORT[role()], f.get("kind", ""), f.get("text", ""), figures=i.get("at", ""), copy=i.get("id", ""),
                    **{k: f.get(k, "") for k in ("title", "page", "link", "filters", "numbers", "record")})
            team.KICK.set()
            return ok("Sent to the admin. The answer shows on My questions.")
        t = BOX.get(f.get("id"))
        if not t or (asker and t["username"] != u["username"]):
            return bad("That question is not here any more.")
        if a == "reply" and asker:
            BOX.reply(t["id"], u, f.get("text", ""))
            said = "Your reply is sent."
        elif a == "reopen":
            BOX.reopen(t["id"])
            said = "Opened again."
        elif a in ("answer", "answerclose") and admin:
            BOX.answer(t["id"], u, f.get("text", ""), close=a == "answerclose")
            said = "Answered" + (" and closed." if a == "answerclose" else ".")
        elif a == "close" and admin:
            BOX.close(t["id"])
            said = "Closed."
        else:
            return bad("Unknown action.")
    except ValueError as e:
        return bad(str(e))
    team.KICK.set()
    return ok(said, go="issues")


@app.route("/api/publish", methods=["POST"])
def api_publish():
    if not team.may_give_access(LIVE_S):
        return bad(f"Publish from the admin's laptop ({team.lead(LIVE_S)}).")
    try:
        i = PUB.publish(LIVE_D, LIVE_W, user(), VERSION)
    except ValueError as e:
        return bad(str(e))
    LIVE_S.audit(user(), "published to managers", f"{i['captured']} captured, {i['approved']} final approved, {i['errors']} open errors, {i['visited']} visited")
    team.KICK.set()
    return ok(f"Published. Managers now see the figures of {nicedate(i['at'])}, {i['at'][11:16]}.", go="settings")


def ok(msg, **kw):
    if request.method == "POST":                 # every action that changed something, in the daily log
        log.info("%s %s: %s", user(), request.path, msg)
    return jsonify(ok=True, toast=msg, **kw)


def bad(msg, code=400):
    if request.method == "POST":
        log.warning("%s %s refused: %s", user(), request.path, msg)
    return jsonify(ok=False, toast=msg), code


def changed(full=False):
    """A decision only changes the lists, which are rebuilt from the saved checks; the checks run again by
    themselves when an upload, a setting or a template changes. full=True runs every check again."""
    if full:
        W.invalidate()


def item(cap_id):
    for p in D.projects():
        items, _ = W.items(p["key"])
        for L in items:
            if L["id"] == cap_id:
                return L, items, p
    return None, [], None


def due_date(days=3):
    return mail.M.due_text(request.form.get("due", ""), days)


def group_of(project, kind, key):
    """The farmer group an email is about, from its key (a group, a community or an export)."""
    try:
        items, _ = W.items(project)
    except Exception:          # noqa: BLE001
        return ""
    groups = {L["group"] for L in items}
    if key in groups:
        return key
    by = Counter(L["group"] for L in items if key in (L["comm"], L["export"]))
    return by.most_common(1)[0][0] if by else ""


def save_email(project, kind, key, to, cc, subject, plain, rich, attach=(), status="Draft"):
    if not to:                                  # the contact directory fills To and Cc (field coordinators, then program coordinators)
        to, cc2 = insight.recipients(D, group_of(project, kind, key))
        cc = cc or cc2
    name = f"{datetime.now():%Y%m%d_%H%M%S}_{safe_name(kind)}_{safe_name(key)}.eml"
    path = DATA / "exports" / name
    path.write_bytes(mail.build_eml(to, cc, subject, plain, rich, attach))
    if S.get("open_outlook", True) and mail.open_in_mail(path):   # straight into Outlook as an unsent draft, like the card app
        status = "In Outlook"
    return D.add_email(user(), project=project, kind=kind, key=key, recipient=to, cc=cc, subject=subject, plain=plain, rich=rich,
                       file=name, attach=json.dumps([Path(a).name for a in attach]), status=status)


# ------------------------------------------------------------------ pages made only when opened (heavy Setup and report pages)
LAZY = {"users": ("Users", "p_admin.html"), "engines": ("Engines", "p_admin.html"), "golive": ("Before going live", "p_admin.html"),
        "team": ("Team sharing", "p_team.html"), "backups": ("Backups", "p_team.html"), "trouble": ("Troubleshooting", "p_team.html"),
        "workload": ("Workload", "p_insight.html"), "issues": ("Issue box", "p_issues.html"), "mistakes": ("Repeat mistakes", "p_insight.html"),
        "learning": ("Learning", "p_insight.html"), "contacts": ("Contact directory", "p_insight.html"),
        "scorecard": ("Enumerator scorecard", "p_people.html"), "teams": ("Trainers and groups", "p_people.html")}


HIDDEN = "Kept on the admin's laptop"             # what a view-only role reads where the admin sees a folder or a file name


def lazy_ctx(file):
    u = me() or {}
    sup = role() == "superadmin"                        # sees the admin's pages; every button is refused by the guard
    admin = role() == "admin" or sup
    ctx = dict(me=u, role="admin" if sup else role(), real_role=role(), view_only=sup, roles=users_mod.ROLES, role_short=users_mod.ROLE_SHORT, file=file)
    if file == "p_issues.html":
        mine = BOX.all(u["username"]) if sup else []
        if sup:
            BOX.seen(u["username"])
        ctx.update(asker=sup, issues=mine if sup else BOX.all() if admin else [])
    elif file == "p_admin.html":
        ctx.update(logins=[dict(x, log=U.role_log(x["username"], 8)) for x in U.all()] if admin else [], team_choice=None if sup else team.admin_choice(LIVE_S, U, user()),
                   may_give=team.may_give_access(LIVE_S), lead=team.lead(LIVE_S), online=team.online(LIVE_S), dupes=LIVE_S.get("team_dupes") or [], tess=engines.tesseract_status(DATA), pkgs=engines.packages(),
                   installer_page=engines.INSTALLER_PAGE, engines_dir=HIDDEN if sup else str(engines.local_dir(DATA)), wipe_counts=golive.counts(S),
                   data_path=HIDDEN if sup else str(DATA), places_ok=PLACES.ready)
        if sup and ctx["tess"].get("path"):
            ctx["tess"] = dict(ctx["tess"], path=HIDDEN)
    elif file == "p_team.html":
        cfg = team.settings(LIVE_S)
        ctx.update(team_cfg=dict(cfg, folder=HIDDEN if cfg["folder"] else "", error="") if sup else cfg, team_devices=team.devices(LIVE_S),
                   team_clashes=[] if sup else team.clashes(LIVE_S), folder_name="" if sup else team.shared_name(LIVE_S, SHARED_DIR), shared_version=team.shared_version(SHARED_DIR),
                   app_elsewhere="" if sup or not team.is_lead(LIVE_S) else team.app_elsewhere(LIVE_S, SHARED_DIR),
                   shared_dir="" if sup else SHARED_DIR, team_choice=None if sup else team.admin_choice(LIVE_S, U, user()), lead=team.lead(LIVE_S),
                   backup_list=[] if sup or not admin else backups.listing(LIVE_S, DATA), backup_dir=HIDDEN if sup else str(backups.folder(LIVE_S, DATA)),
                   backup_auto=LIVE_S.get("backup_auto") or False, backup_hour=LIVE_S.get("backup_hour") or 12, restored="" if sup else RESTORED,
                   trouble=trouble_info(hide=sup), selfcheck=None if sup else self_check(),
                   log_files=[] if sup else sorted([f.name for f in (DATA / "logs").glob("app.log*")], reverse=True)[:10])
    elif file == "p_people.html":
        its = all_items()
        everything = []
        for p in D.projects():
            ls, _ = W.items(p["key"])
            everything += [dict(L, pname=p["name"]) for L in ls]
        m = insight.mistakes(its, bool(S.get("mistakes_confirmed")), int(S.get("mistakes_min") or 3), today=W.today())
        ctx.update(card=people.scorecard(its, m, insight.contacts(D)), grows=people.groups(everything, W.workspace("solar")["comms"]),
                   trows=people.trainers(everything))
    else:
        from premium.work import title as check_title
        its = all_items()
        learned = D.learned()
        codes = insight.sure_codes(learned)
        wrows, wpeople = insight.workload(its, insight.assignments(D), [x for x in U.all() if x["active"] and {"admin", "reviewer"} & set(x["roles"])])
        ctx.update(mistakes=insight.mistakes(its, bool(S.get("mistakes_confirmed")), int(S.get("mistakes_min") or 3), today=W.today()),
                   learning=insight.learning_rows(learned, check_title), sure_n=sum(1 for L in its if insight.is_sure(L, codes)),
                   wrows=wrows, wpeople=wpeople, contacts=insight.contacts(D), contact_roles=insight.ROLES)
    return ctx


@app.route("/frag/page/<pid>")
def frag_page(pid):
    if pid not in LAZY:
        abort(404)
    return render_template("premium/lazy.html", **lazy_ctx(LAZY[pid][1]))


# ------------------------------------------------------------------ the manager's report pages (premium/manager.py)
def m_figures():
    """The copy a report page counts from: the newest, or an older one the admin opens from a question."""
    want = request.args.get("copy", "")
    if want and publish.ID.match(want):
        i, fig = PUB.figures(want)
        if fig:
            return i, fig, ""
        i, fig = PUB.figures()
        return i, fig, "That copy is not on this laptop. These are the latest figures."
    return *PUB.figures(), ""


@app.route("/m/questions")
def m_questions():
    u = me()
    mine = BOX.all(u["username"])
    BOX.seen(u["username"])
    return render_template("premium/m.html", page="questions", title="My questions", pages=manager.PAGES, asker=True, issues=mine, f=None, **dict(shell_ctx(), role=""))


@app.route("/m/<page>")
@app.route("/m/<page>.xlsx", defaults={"xl": True})
def m_page(page, xl=False):
    names = {k: t for k, t, _ in manager.PAGES}
    if page not in names and page not in ("find", "lamp"):
        abort(404)
    info, fig, note = m_figures()
    if not fig:
        return no_figures("none" if not info else "opening")
    f = manager.Filter(fig, request.args)
    args, base = request.args, dict(shell_ctx(), role="", pages=manager.PAGES, f=f, months=manager.MONTHS, note=note, copy=request.args.get("copy", ""), fig_info=info)
    base["figures"] = info
    if page == "find":
        q = args.get("q", "")[:80]
        hits, go = manager.find(fig, q)
        return render_template("premium/m.html", page="find", title="Find", q=q, hits=hits, go=go, **base)
    if page == "lamp":
        L = manager.lamp(fig, args.get("id", ""))
        if not L:
            abort(404)
        return render_template("premium/m.html", page="lamp", title=f"Lamp {L['num']}", L=L, **base)
    op = None
    if args.get("open"):
        op = manager.opened(fig, f, args["open"][:200], args.get("todate") == "1", args.get("oc", ""), args.get("og", ""))
    p = manager.build(fig, f, page)
    if xl:
        name = safe_name(f"{names[page]}_{op['title'] if op else f.words()}_{info['day']}")
        return send_file(io.BytesIO(manager.excel(p, op)), as_attachment=True, download_name=f"{name}.xlsx",
                         mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return render_template("premium/m.html", page=page, title=names[page], p=p, op=op, **base)


# ------------------------------------------------------------------ the app page
@app.route("/")
def index():
    sup = role() == "superadmin"
    sc = None if sup else self_check()
    if not sup and backups.auto_due(LIVE_S):
        try:
            backups.make(LIVE_S, DATA, "auto")
        except Exception:      # noqa: BLE001  (a missing USB disk must not stop the page)
            pass
    boxed = dict(issues=BOX.news(me()["username"]) or None, issues_label="My questions") if sup else dict(issues=BOX.open_count() or None, issues_label="Issue box") if role() == "admin" else {}
    ctx = view.build(W, user(), boxed)
    ctx["checks_js"] = [[name, key] for name, key, _ in CHECKS]
    ctx["rounds_js"] = [[r["key"], r["short"]] for r in ctx["mon"]["rounds"]]
    ctx.update(shell_ctx())
    ctx.update(role="admin" if sup else role(), selfcheck=sc, job=W.job(), team_on=bool(team.settings(LIVE_S)["folder"]), team_last=team.settings(LIVE_S)["last"],
               team_choice=None if sup or role() != "admin" else team.admin_choice(LIVE_S, U, user()),
               published=[] if sup or role() != "admin" else PUB.all(), changed_since="" if sup or role() != "admin" else publish.changed_since(LIVE_S, LIVE_D, PUB.info()),
               may_give=team.may_give_access(LIVE_S), lead=team.lead(LIVE_S),
               lazy_pages=[(k, v[0]) for k, v in LAZY.items() if k != "issues" or boxed],
               inactive=[dict(L, pname=p["name"]) for p in D.projects() for L in W.inactive(p["key"])],
               status_names=dict(insight.STATUS_DEFAULT, **(S.get("status_names") or {})), open_outlook=S.get("open_outlook", True),
               pole_line=getattr(W, "pole_line", 0.35), pole_answers=len(D.q("select 1 from flagdec where code='photo_no_pole' and state!='undone'")))
    mon = ctx["mon"]
    svisits = D.visits("solar")
    wcfg = S.get("warranty") or {}
    crow, cskip = field.claims(mon["issues"], D.install_dates("solar"), int(wcfg.get("months") or 12))
    today = W.today()
    ctx.update(reminders=field.reminders(mon["fus"], insight.contacts(D)), fsum=field.feedback_summary(svisits, mon["by_num"]),
               claims=crow, claims_skipped=cskip, warranty=wcfg,
               months=[(date(today.year - (today.month - k <= 0), (today.month - k - 1) % 12 + 1, 1)).strftime("%Y-%m") for k in range(12)])
    codes = insight.sure_codes(D.learned())
    assign = insight.assignments(D)
    for L in ctx["qrows"]:
        L["who"] = assign.get((L["proj"], L["group"]), "")
        L["sure"] = insight.is_sure(L, codes)
    return render_template("premium/index.html", icons=icons(), **ctx)


_ICONS = {}


def icons():
    """The icons the page's script draws (same pictures as in the templates)."""
    if not _ICONS:
        from flask import render_template_string
        for n in ["download", "print", "clock", "archive", "camera", "right", "doc", "calendar", "list", "check", "refresh", "upload", "flag",
                  "left", "gear", "home", "map", "mail", "shield", "search", "external", "x", "alert", "users", "info", "lock", "book", "brain", "save"]:
            _ICONS[n] = render_template_string('{% from "premium/_icons.html" import icon %}{{ icon(n, 16) }}', n=n)
        for n in ["lamp", "layers", "plus", "eye", "play", "seal", "chart", "route", "hash", "chat"]:
            _ICONS[n] = render_template_string('{% from "premium/sicons.html" import si %}{{ si(n, 16) }}', n=n)
    return _ICONS


@app.route("/frag/lamp/<cid>")
def frag_lamp(cid):
    L, items, p = item(cid)
    if not L:
        abort(404)
    rel = [x for x in items if x["released"] or x["upload"] == L["upload"]]
    q = sorted([x for x in items if x["released"]], key=lambda x: (-(x["stage"] == "submitted"), -x["risk"]))
    pos = next((i for i, x in enumerate(q) if x["id"] == cid), -1)
    nb = lamp_neighbour(L, rel)
    w = W.workspace(p["key"])
    mon = W.monitoring(p["key"], items, w["comms"]) if p["key"] == "solar" else None
    comm = next((c for c in w["comms"] if c.name == L["comm"]), None)
    comm_caps = [x for x in items if x["comm"] == L["comm"]]
    used = sum(1 for x in items if x["n"] is not None and x["n"] == L["n"])
    prevs = sorted([x for x in items if x["fa"] == L["fa"] and x["dt"] and L["dt"] and x["dt"] < L["dt"]], key=lambda x: x["dt"])
    prev = prevs[-1] if prevs else None
    near = PLACES.nearest(L["lat"], L["lon"], 2) if (PLACES.ready and L["lat"] is not None) else []
    hist = [r for r in S.audit_rows(2000) if cid in (r["detail"] or "")][:40]
    return render_template("premium/lamp.html", L=L, p=p, pos=pos + 1, total=len(q), prev_id=q[pos - 1]["id"] if pos > 0 else "",
                           next_id=q[pos + 1]["id"] if 0 <= pos < len(q) - 1 else "", nb=nb, mon=mon, comm=comm, comm_caps=comm_caps, used=used,
                           prev=prev, near=near, hist=hist, settings=W.settings(p["key"]), **lamp_map(L, items),
                           stage_label=dbm.STAGE_LABEL, slabel=mon_mod.SLABEL, just=D.justs().get(cid), ocr_ok=ocr.available(),
                           is_admin=role() in ("admin", "superadmin"), fas=sorted({x["fa"] for x in items if x["fa"]}))


def lamp_map(L, items):
    """For the lamp page's map: the other captured lamps around this one (the same community, or within 3 km;
    also those still at the upload check), the nearest with its distance, and the enumerator's route that day."""
    if L["lat"] is None:
        return dict(map_others=[], map_near=None, map_route=[])
    from solar.places import haversine_km
    others = []
    for o in items:
        if o["id"] == L["id"] or o["lat"] is None:
            continue
        m = round(haversine_km(L["lat"], L["lon"], o["lat"], o["lon"]) * 1000)
        if o["comm"] == L["comm"] or m <= 3000:
            others.append(dict(id=o["id"], num=o["num"], lat=o["lat"], lon=o["lon"], st=o["st"], m=m))
    others = sorted(others, key=lambda o: o["m"])[:150]
    near = others[0] if others else None
    route = sorted([o for o in items if o["fa"] == L["fa"] and o["day"] == L["day"] and o["lat"] is not None and o["dt"]], key=lambda o: o["dt"])
    route = [dict(id=o["id"], num=o["num"], lat=o["lat"], lon=o["lon"], time=o["time"]) for o in route] if len(route) > 1 else []
    return dict(map_others=others, map_near=near, map_route=route)


@app.route("/frag/survey/<int:vid>")
def frag_survey(vid):
    v = D.visit(vid)
    if not v:
        abort(404)
    items, _ = W.items(v["project"])
    L = next((x for x in items if x["n"] is not None and str(x["n"]) == v["lamp"]), None)
    mon = W.monitoring(v["project"], items, W.workspace(v["project"])["comms"])
    rnd = next((r for r in mon["rounds"] if r["key"] == v["round"]), {"name": v["round"], "short": v["round"]})
    h = mon["hist"].get(v["lamp"], {})
    prev = None
    for r in mon["rkeys"]:
        if r == v["round"]:
            break
        if h.get("visits", {}).get(r):
            prev = h["visits"][r]
    return render_template("premium/survey.html", v=v, L=L, rnd=rnd, prev=prev, states=mon_mod.STATES, slabel=mon_mod.SLABEL, uses=mon_mod.USES,
                           issue=next((i for i in D.missues(v["project"]) if i["visit"] == vid), None))


@app.route("/frag/email/<int:eid>")
def frag_email(eid):
    e = D.email(eid)
    if not e:
        abort(404)
    return Response(mail.preview_doc(e["rich"]), mimetype="text/html")


@app.route("/frag/seal/<cap>")
def frag_seal(cap):
    s = D.seals().get(cap)
    if not s:
        abort(404)
    L, _, _ = item(cap)
    ok_, why = packs.check_seal(DATA, cap, s["sha"]) if getattr(CUR, "pub", None) is None else (True, "Checked on the admin's laptop, where the archive is kept")
    return render_template("premium/seal.html", s=s, L=L, m=json.loads(s["manifest"]), ok=ok_, why=why)


THUMB_PX = 360


def thumb_path(cid, slot):
    """A capture id holds its export's fingerprint, so one small copy per capture and photo slot stays right."""
    return DATA / "thumbs" / (safe_name(f"{cid}_{slot}") + ".jpg")


def make_thumb(raw):
    from PIL import Image
    im = Image.open(io.BytesIO(raw))
    im.draft("RGB", (THUMB_PX * 2, THUMB_PX * 2))       # JPEG: decode at a smaller size straight away
    im = im.convert("RGB")
    im.thumbnail((THUMB_PX, THUMB_PX))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=72, optimize=True)
    return out.getvalue()


@app.route("/photo/<cid>/<slot>")
def photo(cid, slot):
    small = request.args.get("s") == "1"
    kept = getattr(CUR, "pub", None) is None               # a published copy is only read: no small copies are saved for it
    if small and kept:
        tp = thumb_path(cid, slot)
        if tp.exists():
            return send_file(tp, mimetype="image/jpeg", max_age=86400)
    L, items, p = item(cid)
    if not L:
        abort(404)
    b = W.photo(p["key"], cid, slot)
    if not b:
        abort(404)
    if small:
        try:
            t = make_thumb(b)
            if not kept:
                return Response(t, mimetype="image/jpeg", headers={"Cache-Control": "no-store"})
            tp.parent.mkdir(parents=True, exist_ok=True)
            tmp = tp.with_suffix(".part")
            tmp.write_bytes(t)
            os.replace(tmp, tp)
            return Response(t, mimetype="image/jpeg", headers={"Cache-Control": "max-age=86400"})
        except Exception:      # noqa: BLE001  (an odd photo still shows, full size)
            log.warning("small copy failed for %s %s", cid, slot)
    return Response(b, mimetype="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.route("/ocrcrop/<cid>")
def ocrcrop(cid):
    for pk in [p["key"] for p in D.projects()]:
        c = next((x for x in W.workspace(pk)["res"]["captures"] if x["id"] == cid), None)
        if c and c.get("ocr_crop"):
            return Response(c["ocr_crop"], mimetype="image/jpeg")
    abort(404)


@app.route("/mphoto/<int:vid>")
def mphoto(vid):
    v = D.visit(vid)
    if v and getattr(CUR, "pub", None) is not None:
        b = PUB.visit_photo(CUR.pub, v)
        return Response(b, mimetype="image/jpeg", headers={"Cache-Control": "no-store"}) if b else abort(404)
    if not v or not v["photo"] or not Path(v["photo"]).exists():
        abort(404)
    return send_file(v["photo"], mimetype="image/jpeg", max_age=3600)


@app.route("/download/<path:name>")
def download(name):
    if getattr(CUR, "pub", None) is not None:                    # files made on this laptop are live work, not part of the published copy
        abort(404)
    p = DATA / "exports" / Path(name).name
    if not p.exists():
        abort(404)
    return send_file(p, as_attachment=True, download_name=p.name)


# ------------------------------------------------------------------ uploads
def detect_purpose(name, data, project):
    """'monitoring' when the export matches one of the project's monitoring templates."""
    mt = W.templates(project, "monitoring")
    if not mt:
        return "installation"
    ex, _ = ingest.read_upload(name, data, mt)
    return "monitoring" if any(e.accepted for e in ex) else "installation"


def guess_kind(name, data, kind):
    if kind != "auto":
        return kind
    if name.lower().endswith((".xlsx", ".xlsb", ".csv", ".xlsm")):
        try:
            allocation.load(name, data)
            return "allocation"
        except Exception:      # noqa: BLE001
            return "dbfile"
    return "export"


KIND_LABEL = {"allocation": "Allocation sheet", "dbfile": "Farmer list or other database file", "install_dates": "Dates installed",
              "export": "SW Maps export", "monitoring": "SW Maps export: monitoring survey"}


@app.route("/api/upload/preview", methods=["POST"])
def api_upload_preview():
    """What each chosen file holds, before anything is saved (see premium/preview.py)."""
    project = request.form.get("project") or "solar"
    kind = request.form.get("kind") or "auto"
    files = [f for f in request.files.getlist("file") if f and f.filename]
    if not files:
        return bad("Choose a file first.")
    w = W.workspace(project)
    items, _ = W.items(project)
    known = {str(L["n"]) for L in items if L["n"] is not None}
    shas = {u["sha256"] for u in S.uploads()}
    nm = float((w["settings"] or {}).get("name_match") or analysis.DEFAULTS["name_match"])

    def read_exports(name, data):
        purpose = "monitoring" if kind == "monitoring" else detect_purpose(name, data, project)
        tpls = (W.templates(project, "monitoring") + W.templates(project, "installation")) if purpose == "monitoring" else W.templates(project)
        if not tpls:
            return [], [], purpose, []
        ex, problems = ingest.read_upload(name, data, tpls)
        return ex, problems, purpose, tpls

    out = []
    for f in files:
        data = f.read()
        k = guess_kind(f.filename, data, kind)
        s = preview.file_summary(f.filename, data, k, shas, read_exports, known, w["comms"], nm)
        s["kind_label"] = KIND_LABEL["monitoring"] if s.get("purpose") == "monitoring" else KIND_LABEL.get(k, k)
        out.append(s)
    return jsonify(ok=True, files=out, project=D.project(project)["name"])


@app.route("/api/upload", methods=["POST"])
def api_upload():
    project = request.form.get("project") or "solar"
    kind = request.form.get("kind") or "auto"
    rnd = request.form.get("round") or ""
    files = [f for f in request.files.getlist("file") if f and f.filename]
    if not files:
        return bad("Choose a file first.")
    msgs, made = [], []
    for f in files:
        data = f.read()
        k = guess_kind(f.filename, data, kind)
        if k == "allocation":
            try:
                comms, info = allocation.load(f.filename, data)
            except Exception as e:     # noqa: BLE001
                msgs.append(f"{f.filename}: {e}")
                continue
            for u in W.uploads(project):
                if u["kind"] == "allocation":
                    S.set_active(u["id"], False, user())
            uid, new = S.add_upload(f.filename, data, "allocation", user())
            S.set_active(uid, True, user())
            D.set_upx(uid, project=project, purpose="allocation", released=1)
            msgs.append(f"Allocation read: {info['communities']} communities, {info['lamps']} lamps."
                        + (f" {info['total_rows']} total row{'s' if info['total_rows'] != 1 else ''} left out." if info["total_rows"] else "")
                        + (" " + " ".join(info["notes"]) if info["notes"] else ""))
        elif k == "dbfile":
            uid, new = S.add_upload(f.filename, data, "dbfile", user())
            D.set_upx(uid, project=project, purpose="dbfile", released=1)
            if new:
                D.run("insert into dbfiles(project,upload,kind) values(?,?,?)", project, uid, request.form.get("dbkind") or "Other")
            n = read_farmer_list(project, f.filename, data)
            msgs.append(f"{f.filename} saved" + (f": farmer names for {n} lamps." if n else "."))
        elif k == "install_dates":
            try:
                n, miss, wrong = read_install_dates(project, f.filename, data, "bulk upload")
            except Exception as e:     # noqa: BLE001
                msgs.append(f"{f.filename}: {e}.")
                continue
            msgs.append(f"Date installed set for {n} lamps" + (f"; {miss} rows had no lamp number or date" if miss else "")
                        + (f"; {wrong} impossible date{'s' if wrong != 1 else ''} left out (still to come, or before {dbm.FIRST_DAY.year})" if wrong else "") + ".")
        else:
            purpose = "monitoring" if k == "monitoring" else detect_purpose(f.filename, data, project)
            tpls = (W.templates(project, "monitoring") + W.templates(project, "installation")) if purpose == "monitoring" else W.templates(project)
            if not tpls:
                msgs.append(f"{f.filename}: this project has no SW Maps template yet. Add one on Templates and fields first.")
                continue
            ex, problems = ingest.read_upload(f.filename, data, tpls)
            if not ex:
                msgs.append(f"{f.filename}: no SW Maps export found inside" + (f" ({'; '.join(problems[:2])})" if problems else "") + ".")
                continue
            uid, new = S.add_upload(f.filename, data, "swmaps", user())
            if not new:
                msgs.append(f"{f.filename} was uploaded before, so it was not added again.")
                continue
            D.set_upx(uid, project=project, purpose=purpose, round=rnd, released=1 if purpose == "monitoring" else 0)
            if purpose == "monitoring":
                u = next(x for x in S.uploads() if x["id"] == uid)
                before = len(D.visits(project))
                n, pr = W.ingest_monitoring(project, u, rnd, user())
                again = n - (len(D.visits(project)) - before)
                msgs.append(f"{f.filename}: {n} monitoring visits read" + (f", {again} already in the app and counted once" if again else "")
                            + (f" ({pr[0]})" if pr else "") + ".")
            else:
                acc = [e for e in ex if e.accepted]
                made.append((uid, f.filename, acc))
                msgs.append(f"{f.filename}: {len(acc)} export(s) accepted" + (f", {len(ex) - len(acc)} not matching the template" if len(acc) != len(ex) else "")
                            + ". They wait at the upload check.")
    changed()
    if made:
        W.start_checks(project)          # photo and number checks run now, in the background
    if made and request.form.get("receipt") == "1":
        for uid, fname, acc in made:
            rows = sum(len(e.rows) for e in acc)
            subject, plain, rich = mail.receipt(D.project(project)["name"], user(), "", Path(fname).stem, f"{datetime.now():%d %b %Y %H:%M}",
                                                rows, sum(len(e.photos) for e in acc), f"{round(max([e.score for e in acc] or [0]) * 100)}%")
            save_email(project, "Receipt", Path(fname).stem, "", "", subject, plain, rich)
    return ok(" ".join(msgs) or "Nothing was added.", go="ucheck" if made else None)
    # (the page that opens shows a progress line until the checks are done, then shows the results)


def read_farmer_list(project, name, data):
    """A farmer list with a lamp number column and a farmer name column: names show on lamp profiles."""
    try:
        sheets = allocation._sheets(name, data)
    except Exception:          # noqa: BLE001
        return 0
    for rows in sheets.values():
        for r_i, row in enumerate(rows[:15]):
            heads = [template.norm(c) for c in row]
            ln = next((i for i, h in enumerate(heads) if ("lamp" in h or "pole" in h or "item" in h) and "number" in h), None)
            fn = next((i for i, h in enumerate(heads) if "farmer" in h and "name" in h), None)
            if fn is None:
                fn = next((i for i, h in enumerate(heads) if h == "farmer"), None)
            hh = next((i for i, h in enumerate(heads) if "household" in h), None)
            if ln is None or fn is None:
                continue
            out = []
            for row2 in rows[r_i + 1:]:
                row2 = list(row2) + [None] * 30
                n = analysis.lamp_int(row2[ln])
                if n is not None and row2[fn]:
                    out.append((str(n), str(row2[fn]).strip(), str(row2[hh]).strip() if hh is not None and row2[hh] else ""))
            if out:
                D.set_farmers(project, out, user(), name)
                return len(out)
    return 0


def read_install_dates(project, name, data, how):
    sheets = allocation._sheets(name, data)
    for rows in sheets.values():
        for r_i, row in enumerate(rows[:15]):
            heads = [template.norm(c) for c in row]
            ln = next((i for i, h in enumerate(heads) if "number" in h or h in ("lamp", "pole")), None)
            dn = next((i for i, h in enumerate(heads) if "date" in h or "installed" in h), None)
            if ln is None or dn is None:
                continue
            n = miss = wrong = 0
            for row2 in rows[r_i + 1:]:
                row2 = list(row2) + [None] * 10
                lamp, day = analysis.lamp_int(row2[ln]), dbm.parse_day(row2[dn])
                if lamp is None or not day:
                    if any(x not in (None, "") for x in row2[:5]):
                        miss += 1
                    continue
                if dbm.impossible_install(day):
                    wrong += 1
                    continue
                D.set_install(project, str(lamp), day, user(), how)
                n += 1
            return n, miss, wrong
    raise ValueError("no sheet has a lamp number column and a date column")


@app.route("/api/upload/<int:uid>/<action>", methods=["POST"])
def api_upload_action(uid, action):
    if action == "aside":
        S.set_active(uid, False, user())
        msg = "Set aside: kept, but left out of the checks."
    elif action == "restore":
        S.set_active(uid, True, user())
        msg = "Restored to the checks."
    elif action == "release":
        D.set_upx(uid, released=1, released_at=datetime.now().isoformat(timespec="seconds"))
        D.audit(user(), "sent to the review queue", f"upload {uid}" + (" with open flags" if request.form.get("force") else ""))
        msg = "Sent to the review queue" + (" with its open flags." if request.form.get("force") else ".")
    else:
        abort(404)
    changed()
    return ok(msg)


# ------------------------------------------------------------------ review
@app.route("/api/flag", methods=["POST"])
def api_flag():
    f = request.form
    L = item(f["cap"])[0] if f.get("cap") else None
    if f.get("cap") and not L:
        abort(404)
    if f["state"] not in ("confirmed", "cleared", "undo"):
        return bad("Unknown decision.")
    D.decide_flag(f["alert"], f.get("cap", ""), f.get("code", ""), f["state"], user(), lamp=L["num"] if L else "whole file")
    if L and f["state"] == "confirmed" and f.get("sendback") != "0":
        a = next((a for a in L["alerts"] if a["id"] == f["alert"]), None)
        if a:
            D.add_sendback(user(), project=L["proj"], export=L["export"], cap=L["id"], lamp=L["num"], comm=L["comm"], alert=a["id"],
                           tone="red" if a["sev"] == "High" else "amber", what=a["action"] or a["title"], detail=a["text"])
    if f["state"] == "undo":
        D.run("update sendback set state='removed' where alert=? and state='ready'", f["alert"])
    changed()
    return ok({"confirmed": "Issue confirmed. It goes in the send-back note.", "cleared": "Issue cleared.", "undo": "Decision undone."}[f["state"]])


@app.route("/api/flags/bulk", methods=["POST"])
def api_flags_bulk():
    title_, state = request.form["title"], request.form["state"]
    caps = set(request.form.getlist("cap"))
    n = 0
    for p in D.projects():
        items, _ = W.items(p["key"])
        for L in items:
            if caps and L["id"] not in caps:
                continue
            hit = False
            for a in L["alerts"]:
                if a["title"] == title_ and a["dec"] != state:
                    D.decide_flag(a["id"], L["id"], a["code"], state, user(), lamp=L["num"])
                    hit = True
            n += hit
    changed()
    return ok(f"{'Confirmed' if state == 'confirmed' else 'Cleared'} on {n} lamp{'s' if n != 1 else ''}. Undo is on each lamp page.")


@app.route("/api/correct", methods=["POST"])
def api_correct():
    L, _, _ = item(request.form["cap"])
    if not L:
        abort(404)
    value = request.form["value"].strip()
    D.correct(L["id"], request.form.get("field", "lamp"), value, user(), lamp=L["num"])
    if request.form.get("alert"):
        D.decide_flag(request.form["alert"], L["id"], "lamp_number_mismatch", "cleared", user(), lamp=L["num"])
    changed()
    return ok(f"Lamp number corrected to {value}. The SW Maps file is not changed.")


@app.route("/api/stage", methods=["POST"])
def api_stage():
    f = request.form
    L, items, p = item(f["cap"])
    if not L:
        abort(404)
    stage = f["stage"]
    if stage == "handback":
        D.set_stage(L["id"], "none", user(), lamp=L["num"])
        changed()
        return ok("Lamp handed back to the queue.")
    open_ = [a for a in L["alerts"] if not a["dec"]]
    if stage in ("submitted", "approved") and open_ and not f.get("force"):
        return bad(f"Decide each flag first: confirm or clear it ({len(open_)} still open).")
    if stage == "approved" and L["stage"] != "submitted" and not f.get("force"):
        return bad("Submit the lamp first. Final approval comes after the review.")
    D.set_stage(L["id"], stage, user(), comment=f.get("comment"), lamp=L["num"], sb_kind=f.get("sb_kind"), sb_text=f.get("sb_text"))
    msg = {"draft": "Draft saved.", "submitted": "Submitted for final approval.", "approved": "Final approved.",
           "returned": "Returned.", "none": "Review undone."}[stage]
    if stage == "returned" and f.get("sb_text"):
        kind = f.get("sb_kind") or "Justification required"
        for line in [x.strip() for x in f["sb_text"].splitlines() if x.strip()]:
            D.add_sendback(user(), project=L["proj"], export=L["export"], cap=L["id"], lamp=L["num"], comm=L["comm"], alert="",
                           tone="red" if kind == "Recapture" else "amber", what=kind, detail=line)
        D.set_just(L["id"], user(), project=L["proj"], lamp=L["num"], grp=L["group"], comm=L["comm"], kind=kind, what=f["sb_text"], state="toemail")
        msg = f"Sent back to {L['group']}. It is in Send back and in Justifications, to email."
    if stage == "approved":
        seal_lamp(L)
        msg = "Final approved and sealed in the proof archive."
    changed()
    return ok(msg, next=f.get("next") or "")


@app.route("/api/bulk/approve", methods=["POST"])
def api_bulk_approve():
    n, kept = 0, []
    for p in D.projects():
        items, _ = W.items(p["key"])
        sub = [L for L in items if L["released"] and L["stage"] == "submitted" and L["st"] == "ok"]
        spot = {L["id"] for L in sub[::7]} if len(sub) >= 7 else set()     # every 7th is kept back for a person to open
        for L in sub:
            if L["id"] in spot:
                kept.append(L["num"])
                continue
            D.set_stage(L["id"], "approved", user(), comment="approved in bulk (Verified)", lamp=L["num"])
            seal_lamp(L)
            n += 1
    changed()
    if not n and not kept:
        return ok("No submitted lamp marked Verified is waiting.")
    return ok(f"{n} lamps approved and sealed." + (f" {len(kept)} kept back as spot checks: {', '.join(kept)}." if kept else ""))


def seal_lamp(L):
    photos = [(slot, W.photo(L["proj"], L["id"], slot)) for slot, p in L["photos"].items() if p["present"]]
    photos = [(s, b) for s, b in photos if b]
    hist = [r for r in S.audit_rows(5000) if L["id"] in (r["detail"] or "")]
    sha, manifest = packs.seal(DATA, L, photos, hist, user())
    D.run("insert or replace into seals(cap,project,lamp,at,sha,manifest) values(?,?,?,?,?,?)", L["id"], L["proj"], L["num"],
          datetime.now().isoformat(timespec="seconds"), sha, json.dumps(manifest))
    D.audit(user(), "sealed", f"lamp {L['num']} ({L['id']}) seal {sha}")


@app.route("/api/seal", methods=["POST"])
def api_seal():
    n = 0
    seals = D.seals()
    for p in D.projects():
        items, _ = W.items(p["key"])
        for L in items:
            if L["stage"] == "approved" and L["id"] not in seals:
                seal_lamp(L)
                n += 1
    return ok(f"{n} lamps sealed." if n else "Every approved lamp is already sealed.")


@app.route("/api/seal/check", methods=["POST"])
def api_seal_check():
    res, bad_ = {}, []
    for cap, s in D.seals().items():
        ok_, why = packs.check_seal(DATA, cap, s["sha"])
        res[cap] = ok_
        if not ok_:
            bad_.append(f"lamp {s['lamp']}: {why}")
    D.audit(user(), "seal integrity checked", f"{len(res)} seals, {len(bad_)} failed")
    msg = (f"All {len(res)} sealed lamps check out. Nothing changed since sealing." if not bad_ else
           f"{len(bad_)} of {len(res)} seals fail: " + "; ".join(bad_[:3]))
    return jsonify(ok=True, toast=msg, results=res, warn=bool(bad_))


@app.route("/api/archive", methods=["POST"])
def api_archive():
    pw = request.form.get("password", "")
    if len(pw) < 8:
        return bad("Use a password of at least 8 characters.")
    by_cap = {}
    for p in D.projects():
        for L in W.items(p["key"])[0]:
            by_cap[L["id"]] = L
    data, n = packs.encrypted_archive(DATA, D.seals(), by_cap, pw, APP_NAME)
    name = f"proof_archive_{datetime.now():%Y-%m-%d_%H%M%S}.zip"
    (DATA / "exports" / name).write_bytes(data)
    D.audit(user(), "encrypted archive made", f"{name}: {n} lamps, sha256 {packs.sha(data)}")
    return ok(f"Encrypted pack made with {n} lamps. Keep the password apart from the file.", download=f"/download/{name}")


# ------------------------------------------------------------------ send back and justifications
@app.route("/api/sendback/add", methods=["POST"])
def api_sendback_add():
    f = request.form
    L = item(f["cap"])[0] if f.get("cap") else None
    if L:
        a = next((a for a in L["alerts"] if a["id"] == f.get("alert")), None)
        i = D.add_sendback(user(), project=L["proj"], export=L["export"], cap=L["id"], lamp=L["num"], comm=L["comm"], alert=f.get("alert", ""),
                           tone="red" if (a and a["sev"] == "High") else "amber", what=(a["action"] if a else f.get("what", "")),
                           detail=(a["text"] if a else f.get("detail", "")))
    else:
        i = D.add_sendback(user(), project=f.get("project", "solar"), export=f["export"], cap="", lamp="All lamps", comm="Whole file",
                           alert=f.get("alert", ""), tone=f.get("tone", "amber"), what=f.get("what", ""), detail=f.get("detail", ""))
    return ok("Added to Send back." if i else "Already in the Send back list.")


@app.route("/api/sendback/<int:sid>/remove", methods=["POST"])
def api_sendback_remove(sid):
    D.run("update sendback set state='removed' where id=?", sid)
    D.audit(user(), "removed from send back", str(sid))
    return ok("Line removed.")


@app.route("/api/sendback/email", methods=["POST"])
def api_sendback_email():
    export = request.form["export"]
    rows = [r for r in D.sendback(state="ready") if r["export"] == export]
    if not rows:
        return bad("No lines to send for this file.")
    proj = D.project(rows[0]["project"])
    lines = [[r["lamp"], r["detail"], r["what"]] for r in rows]
    subject, plain, rich = mail.sendback(proj["name"], user(), export, request.form.get("to_name") or "", lines, due_date(3))
    xl = DATA / "exports" / f"Corrections_{safe_name(export)}.xlsx"
    xl.write_bytes(packs.sheet(["Lamp", "Community", "What is wrong", "What to do", "Corrected? (Yes/No)", "Explanation"],
                               [[r["lamp"], r["comm"], r["detail"], r["what"], "", ""] for r in rows], "Corrections"))
    eid = save_email(proj["key"], "Send back", export, "", "", subject, plain, rich, [str(xl)])
    D.run(f"update sendback set state='sent', email=? where id in ({','.join(str(r['id']) for r in rows)})", eid)
    D.audit(user(), "send back email", f"{export}: {len(rows)} lines")
    return ok("Email draft made. Look it over on the Emails page, then open it in Outlook.", go="emails", email=eid)


@app.route("/api/just/email", methods=["POST"])
def api_just_email():
    by_group = {}
    for c in request.form.getlist("cap"):
        L = item(c)[0]
        if L:
            by_group.setdefault(L["group"], []).append(L)
    if not by_group:
        return bad("Tick at least one lamp.")
    due = due_date(3)
    js = D.justs()
    for g, ls in by_group.items():
        proj = D.project(ls[0]["proj"])
        lines = [[L["num"], L["issue"][2] if L["issue"] else (js.get(L["id"]) or {}).get("what", ""), L["action"] or "Explain or recapture."] for L in ls]
        subject, plain, rich = mail.sendback(proj["name"], user(), f"{g}: {len(ls)} lamp{'s' if len(ls) > 1 else ''} to explain", f"{g} coordinator",
                                             lines, due)
        rows = [[L["num"], L["comm"], L["fa"], L["issue"][2] if L["issue"] else "", L["action"], "", ""] for L in ls]
        xl = DATA / "exports" / f"Justifications_{safe_name(g)}_{date.today():%Y-%m-%d}.xlsx"
        xl.write_bytes(packs.sheet(["Lamp", "Community", "Field assistant", "What was found", "What to do", "ANSWER", "Recaptured? (Yes/No)"], rows,
                                   "Justifications"))
        eid = save_email(proj["key"], "Justification", g, "", "", subject, plain, rich, [str(xl)])
        for L in ls:
            D.set_just(L["id"], user(), project=L["proj"], lamp=L["num"], grp=L["group"], comm=L["comm"], kind="Justification required",
                       what=L["issue"][2] if L["issue"] else "", state="waiting", email=eid, asked=date.today().isoformat())
    return ok(f"Email drafts made for {len(by_group)} group{'s' if len(by_group) > 1 else ''}, with the lamp sheet attached.", go="emails")


@app.route("/api/just/answer", methods=["POST"])
def api_just_answer():
    cap = request.form["cap"]
    D.set_just(cap, user(), answer=request.form["answer"].strip(), answered=date.today().isoformat(), state="responded")
    D.audit(user(), "justification answer added", f"{cap}: {request.form['answer'][:100]}")
    return ok("Answer saved.")


@app.route("/api/just/decide", methods=["POST"])
def api_just_decide():
    cap, d = request.form["cap"], request.form["decision"]
    L = item(cap)[0]
    state = {"approve": "approved", "return": "waiting", "recapture": "recapture", "recaptured": "recaptured"}[d]
    D.set_just(cap, user(), state=state)
    if d == "approve" and L:
        for a in L["alerts"]:
            if a["dec"] != "cleared":
                D.decide_flag(a["id"], cap, a["code"], "cleared", user(), lamp=L["num"])
        D.set_stage(cap, "submitted", user(), comment="justification approved", lamp=L["num"])
    D.audit(user(), f"justification {state}", cap)
    changed()
    return ok({"approve": "Approved. It goes to final approval.", "return": "Returned to the coordinator.",
               "recapture": "Marked for recapture.", "recaptured": "Marked as recaptured."}[d])


@app.route("/api/just/remind", methods=["POST"])
def api_just_remind():
    eid = int(request.form["email"])
    js = [j for j in D.justs().values() if j.get("email") == eid and j["state"] == "waiting"]
    if not js:
        return bad("Nothing is still waiting on this email.")
    g = js[0]["grp"]
    oldest = max(((date.today() - (dbm.parse_day(j["asked"]) or date.today())).days for j in js), default=0)
    proj = D.project(js[0]["project"])
    subject, plain, rich = mail.reminder(proj["name"], user(), g, [["Lamps to explain or recapture", len(js), oldest]], oldest, due_date(2))
    rid = save_email(proj["key"], "Reminder", g, "", "", subject, plain, rich)
    for j in js:
        D.set_just(j["cap"], user(), reminders=(j.get("reminders") or 0) + 1, last_reminder=date.today().isoformat())
    return ok(f"Reminder drafted for {g}.", go="emails", email=rid)


@app.route("/api/answers", methods=["POST"])
def api_answers():
    f = request.files.get("file")
    if not f or not f.filename:
        return bad("Choose the filled workbook first.")
    data = f.read()
    known = {}
    for p in D.projects():
        for L in W.items(p["key"])[0]:
            for a in L["alerts"]:
                known[a["id"]] = L
    n = miss = 0
    try:
        rows = reports.read_answers(data)
    except Exception as e:     # noqa: BLE001
        return bad(f"{f.filename} could not be read ({e}).")
    for r in rows:
        L = known.get(r["alert_id"])
        if L:
            D.set_just(L["id"], user(), project=L["proj"], lamp=L["num"], grp=L["group"], comm=L["comm"], answer=r["answer"],
                       answered=date.today().isoformat(), state="recaptured" if r["recaptured"] else "responded")
            n += 1
        else:
            miss += 1
    D.audit(user(), "answers read back", f"{f.filename}: {n} answers, {miss} not matched")
    return ok(f"{n} answer(s) read from {f.filename}" + (f"; {miss} row(s) matched no current flag." if miss else "."), go="just")


def _decs():
    return {a: {"state": "approved" if r["state"] == "cleared" else "open", "answer": ""} for a, r in D.flagdecs().items()}


@app.route("/download/grouppack/<group>.xlsx")
def grouppack(group):
    w = W.workspace("solar")
    data = reports.excel_pack(w["res"], _decs(), group, w["exports"])
    D.audit(user(), "group pack made", group)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"{safe_name(group)}_lamps_and_flags.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/api/grouppack/email", methods=["POST"])
def api_grouppack_email():
    group = request.form["group"]
    w = W.workspace("solar")
    ls = [L for L in W.items("solar")[0] if L["group"] == group and L["released"]]
    xl = DATA / "exports" / f"{safe_name(group)}_lamps_and_flags_{date.today():%Y-%m-%d}.xlsx"
    xl.write_bytes(reports.excel_pack(w["res"], _decs(), group, w["exports"]))
    subject, plain, rich = mail.grouppack("Solar Light", user(), group, len(ls), sum(L["st"] == "flag" for L in ls),
                                          sum(L["st"] == "check" for L in ls), due_date(3))
    eid = save_email("solar", "Group pack", group, "", "", subject, plain, rich, [str(xl)])
    return ok(f"Email draft made for {group}.", go="emails", email=eid)


# ------------------------------------------------------------------ emails
@app.route("/api/email/<int:eid>/open", methods=["POST"])
def api_email_open(eid):
    e = D.email(eid)
    if not e:
        abort(404)
    p = DATA / "exports" / e["file"]
    if not p.exists():
        p.write_bytes(mail.build_eml(e["recipient"], e["cc"], e["subject"], e["plain"], e["rich"]))
    opened = mail.open_in_mail(p)
    D.run("update emails set status='In Outlook' where id=?", eid)
    D.audit(user(), "draft opened in Outlook" if opened else "draft saved for Outlook", e["file"])
    if opened:
        return ok("Saved and opened in Outlook. Nothing is sent until you press Send there.")
    return ok(f"Saved as {e['file']}. Open the file to see the draft in Outlook; nothing is sent until you press Send there.",
              download=f"/download/{e['file']}")


@app.route("/api/email/<int:eid>/to", methods=["POST"])
def api_email_to(eid):
    e = D.email(eid)
    if not e:
        abort(404)
    to, cc = request.form.get("to", "").strip(), request.form.get("cc", "").strip()
    D.run("update emails set recipient=?, cc=? where id=?", to, cc, eid)
    attach = [str(DATA / "exports" / n) for n in json.loads(e["attach"] or "[]")]
    (DATA / "exports" / e["file"]).write_bytes(mail.build_eml(to, cc, e["subject"], e["plain"], e["rich"], attach))
    D.audit(user(), "email recipients set", f"#{eid} to {to} cc {cc}")
    return ok("Recipients saved on the draft.")


# ------------------------------------------------------------------ monitoring
@app.route("/api/visit/<int:vid>", methods=["POST"])
def api_visit(vid):
    v = D.visit(vid)
    if not v:
        abort(404)
    f = request.form
    kw = {k: f[k] for k in ("still", "state", "battery", "damage", "feedback") if k in f}
    if "hours" in f:
        try:
            kw["hours"] = float(f["hours"]) if f["hours"] else None
        except ValueError:
            return bad("Hours must be a number.")
    if "uses" in f:
        kw["uses"] = [u for u in f["uses"].split("|") if u]
    if f.get("accept"):
        kw["accepted"] = 1
    if kw:
        D.update_visit(vid, user(), **kw)
        D.audit(user(), "survey accepted" if f.get("accept") else "survey answer changed", f"visit {vid} lamp {v['lamp']}: {json.dumps(kw)[:150]}")
    return ok("Survey accepted." if f.get("accept") else "Answer saved.")


@app.route("/api/visit/<int:vid>/reread", methods=["POST"])
def api_visit_reread(vid):
    v = D.visit(vid)
    if not v:
        abort(404)
    items, _ = W.items(v["project"])
    L = next((x for x in items if x["n"] is not None and str(x["n"]) == v["lamp"]), None)
    pb = Path(v["photo"]).read_bytes() if v["photo"] and Path(v["photo"]).exists() else None
    inst = [(s, W.photo(v["project"], L["id"], s)) for s, p in L["photos"].items() if p["present"]] if L else []
    pr = mon_mod.photo_checks(dict(v, photo_name=Path(v["photo"]).name if v["photo"] else ""), pb, L, [(s, b) for s, b in inst if b])
    pr.update({k: v["pr"].get(k) for k in ("has", "export")})
    D.update_visit(vid, user(), pr=pr)
    return ok("Photo read again: " + ("it agrees with the survey." if pr["agree"] else pr["note"]))


@app.route("/api/missue", methods=["POST"])
def api_missue():
    f = request.form
    i = D.add_missue(f.get("project", "solar"), f["lamp"], f.get("round", ""), f.get("state", ""), f.get("problem") or "Repair needed",
                     f.get("owner") or "Field team", user(), visit=int(f["visit"]) if f.get("visit") else None)
    return ok(f"Repair #{i} raised. It is on the Monitoring issues board.")


@app.route("/api/missue/<int:iid>/move", methods=["POST"])
def api_missue_move(iid):
    stage = request.form["stage"]
    if stage not in dbm.BOARD:
        return bad("Unknown stage.")
    D.move_missue(iid, stage, user())
    return ok(f"Issue #{iid} moved to {stage}.")


@app.route("/api/followplan", methods=["POST"])
def api_followplan():
    day = dbm.parse_day(request.form.get("day"))
    if not day:
        return bad("Give a date.")
    D.set_followplan(request.form.get("project", "solar"), request.form["round"], request.form["comm"], day, user())
    return ok(f"Visit planned for {request.form['comm']} on {day:%d %b %Y}.")


@app.route("/api/followup/email", methods=["POST"])
def api_followup_email():
    comm = request.form["comm"]
    items, _ = W.items("solar")
    mon = W.monitoring("solar", items, W.workspace("solar")["comms"])
    fu = next((x for x in mon["fus"] if x["comm"] == comm), None)
    if not fu or not fu["due"]:
        return bad(f"Nothing is still to visit in {comm}.")
    rnd = mon["fround"]
    i = mon["rkeys"].index(rnd["key"])
    prev_key = mon["rkeys"][i - 1] if i > 0 else None
    rows = []
    for L in fu["lamps"]:
        last = mon["hist"][str(L["n"])].get(prev_key) if prev_key else None
        rows.append([L["num"], L.get("farmer") or "", mon_mod.SLABEL.get(last, "Installed") if last else "Installed", fu["date"]])
    subject, plain, rich = mail.followup("Solar Light", user(), fu["fa"], comm, fu["group"], rnd["name"], rows, fu["visited"], fu["inst"],
                                         fu["date"], due_date(5))
    xl = DATA / "exports" / f"Followup_{safe_name(comm)}_{date.today():%Y-%m-%d}.xlsx"
    xl.write_bytes(packs.sheet(["Pole", "Farmer", "State at the last visit", "Planned visit", "Latitude", "Longitude"],
                               [r + [L["lat"], L["lon"]] for r, L in zip(rows, fu["lamps"])], "Follow-up"))
    eid = save_email("solar", "Follow-up", comm, "", "", subject, plain, rich, [str(xl)])
    return ok(f"Follow-up email drafted for {fu['fa']}.", go="emails", email=eid)


@app.route("/download/report/<key>.<ext>")
def report(key, ext):
    items, _ = W.items("solar")
    mon = W.monitoring("solar", items, W.workspace("solar")["comms"])
    rel = [L for L in items if L["released"]]
    if key == "year":
        rnd = {"key": mon["rkeys"][-1] if mon["rkeys"] else "inst", "name": "Year-one summary", "when": ""}
    else:
        rnd = next((r for r in mon["rounds"] if r["key"] == key), None)
        if not rnd:
            abort(404)
    if ext == "xlsx":
        data, mt = packs.round_report("Solar Light", rnd, mon, rel), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif ext == "pdf":
        data, mt = packs.round_report_pdf("Solar Light", rnd, mon, rel), "application/pdf"
    else:
        abort(404)
    D.audit(user(), "report made", f"{rnd['name']} ({ext}) sha256 {packs.sha(data)}")
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"{safe_name(rnd['name'])}.{ext}", mimetype=mt)


# ------------------------------------------------------------------ lamp profiles, install dates, proof packs
@app.route("/api/install", methods=["POST"])
def api_install():
    raw = request.form.get("day", "")
    day = dbm.parse_day(raw)
    if raw and not day:
        return bad("Give the date as day, month and year.")
    if dbm.impossible_install(day):
        return bad(f"That date can't be right: it is still to come, or before {dbm.FIRST_DAY.year}. Nothing was changed.")
    lamps = [x for x in request.form.getlist("lamp") if x]
    for lamp in lamps:
        D.set_install(request.form.get("project", "solar"), lamp, day, user())
    changed()
    if not day:
        return ok("Date installed removed.")
    return ok(f"Date installed set to {day:%d %b %Y}" + (f" for {len(lamps)} lamps." if len(lamps) > 1 else "."))


@app.route("/api/vpack", methods=["POST"])
def api_vpack():
    f = request.form
    comm, who = f["comm"], f.get("who", "Auditor")
    choices = set(f.getlist("inc")) or {"checklist", "map", "kml", "photos", "history", "seal"}
    proj = f.get("project", "solar")
    items, _ = W.items(proj)
    ls = sorted([L for L in items if L["comm"] == comm and L["released"]], key=lambda L: L["n"] or 0)
    if not ls:
        return bad(f"No lamps in {comm} yet.")
    visits = D.visits(proj)

    def visits_of(L):
        return [v for v in visits if v["lamp"] == str(L["n"])]

    def photo_of(L):
        out = []
        for s, p in L["photos"].items():
            b = W.photo(proj, L["id"], s) if p["present"] else None
            if b:
                out.append((f"installation_{s}.jpg", b))
        vs = [v for v in visits_of(L) if v["photo"] and Path(v["photo"]).exists()]
        if vs:
            out.append((f"{vs[-1]['round']}_monitoring.jpg", Path(vs[-1]["photo"]).read_bytes()))
        return out
    comm_obj = next((c for c in W.workspace(proj)["comms"] if c.name == comm), None)
    lga = comm_obj.lga if comm_obj else ""
    pname = D.project(proj)["name"]
    data, fname, manifest = packs.proof_pack(DATA, pname, comm, who, ls, choices, photo_of, visits_of, lga=lga, group=ls[0]["group"], fa=ls[0]["fa"])
    D.run("insert into packs(project,comm,who,file,sha,at,by) values(?,?,?,?,?,?,?)", proj, comm, who, fname, packs.sha(data),
          datetime.now().isoformat(timespec="seconds"), user())
    D.audit(user(), "community proof pack made", f"{fname} for {who}: {once(ls)} lamps, sha256 {packs.sha(data)}")
    if f.get("email"):
        last = {v["lamp"]: v for v in visits}
        rows = [[L["num"], L.get("farmer") or "", mon_mod.SLABEL.get((last.get(str(L["n"])) or {}).get("state"), "Installed")] for L in ls[:5]]
        subject, plain, rich = mail.proofpack(pname, user(), who, comm, lga, ls[0]["group"], rows, once(ls), ls[0]["fa"],
                                              f"{fname}: checklist (PDF), map, offline map file (KML), latest photos")
        eid = save_email(proj, "Proof pack", comm, "", "", subject, plain, rich, [str(DATA / "exports" / fname)])
        return ok(f"{comm} pack made and an email drafted.", go="emails", email=eid)
    return ok(f"{comm} pack made for the {who.lower()}.", download=f"/download/{fname}")


# ------------------------------------------------------------------ before going live, engines
@app.route("/api/golive", methods=["POST"])
def api_golive():
    f = request.form
    if f.get("confirm", "").strip().upper() != "WIPE":
        return bad("Type WIPE in the box to confirm. Nothing was changed.")
    keep = f.get("keep_dbfiles") == "1"
    try:
        zpath = golive.backup(S, DATA)
    except Exception as e:     # noqa: BLE001
        return bad(f"The backup could not be made ({e}), so nothing was wiped.")
    good, why = golive.verify(zpath)
    if not good:
        return bad(f"The backup failed its check ({why}), so nothing was wiped.")
    removed = golive.wipe(S, DATA, keep_dbfiles=keep)
    W.ocr_cache.clear()
    W.nopole_cache.clear()
    changed(full=True)
    summary = ", ".join(f"{n} {k}" for k, n in removed) or "nothing to remove"
    S.audit(user(), "wiped the test run before going live", f"{summary}; backup {zpath.name}" + ("; database files kept" if keep else ""))
    return ok(f"Test run wiped ({summary}). The backup is downloading.", go="golive", download=f"/download/backup/{zpath.name}")


@app.route("/download/backup/<name>")
def download_backup(name):
    if (me() or {}).get("role") != "admin":
        abort(403)
    p = backups.find(S, DATA, name)
    if not p or not p.exists():
        abort(404)
    return send_file(p, as_attachment=True, download_name=p.name)


@app.route("/api/engines", methods=["POST"])
def api_engines():
    f = request.form
    a = f.get("action", "")
    if a == "zip":
        z = request.files.get("file")
        if not z:
            return bad("Choose the zip of the Tesseract-OCR folder first.")
        good, msg = engines.install_zip(DATA, z.read())
    elif a == "folder":
        good, msg = engines.install_folder(DATA, f.get("folder", ""))
    elif a == "remove":
        good, msg = engines.remove_own(DATA), "The app's own Tesseract copy was removed."
    else:
        good, msg = True, ""
    if not good:
        return bad(msg)
    found = engines.find(DATA)
    changed(full=True)
    if a:
        S.audit(user(), "engines: " + a, msg)
    if found:
        return ok((msg + " " if msg else "") + f"Tesseract is ready ({found}). Numbers are read again on the next page load.", go="engines")
    return ok((msg + " " if msg else "") + "Tesseract is still not found.", go="engines", warn=True)


# ------------------------------------------------------------------ team sharing (shared OneDrive folder)
@app.route("/api/team/connect", methods=["POST"])
def api_team_connect():
    good, msg = team.connect(S, request.form.get("folder", ""), request.form.get("device", ""), user())
    if not good:
        return bad(msg)
    S.audit(user(), "connected to the team folder", team.settings(S)["folder"])
    good2, msg2 = team.sync(LIVE_S, LIVE_D, LIVE_W, DATA, user(), VERSION, role(), PUB)
    return ok(msg + " " + msg2, go="team")


@app.route("/api/team/leave", methods=["POST"])
def api_team_leave():
    team.disconnect(S)
    S.audit(user(), "left the team folder", "")
    return ok("This laptop no longer shares. Its work stays here, and what it shared stays with the team.", go="team")


@app.route("/api/team/admins", methods=["POST"])
def api_team_admins():
    """Once, after the update from 1.9: the admin chooses who stays admin. Nobody loses Admin without this."""
    good, msg = team.choose_admins(LIVE_S, U, request.form.getlist("keep"), me()["username"], user())
    if not good:
        return bad(msg)
    LIVE_S.audit(user(), "chose who stays admin", ", ".join(request.form.getlist("keep")) or me()["username"])
    team.KICK.set()
    return ok(msg, go="users")


@app.route("/api/team/clash", methods=["POST"])
def api_team_clash():
    try:
        cid = int(request.form.get("id", "0"))
    except ValueError:
        return bad("Unknown clash.")
    good, msg = team.resolve(S, cid, "mine" if request.form.get("keep") == "mine" else "theirs", user())
    if good:
        S.audit(user(), "chose a version after a team clash", f"clash {cid}: {request.form.get('keep')}")
        changed()
    return ok(msg, go="team") if good else bad(msg)


@app.route("/api/team/sync", methods=["POST"])
def api_team_sync():
    good, msg = team.sync(LIVE_S, LIVE_D, LIVE_W, DATA, user(), VERSION, role(), PUB)
    return ok(msg, go="team") if good else bad(msg)


# ------------------------------------------------------------------ backups
@app.route("/api/backup", methods=["POST"])
def api_backup():
    f = request.form
    a = f.get("action", "now")
    if a == "folder":
        good, msg = backups.set_folder(S, DATA, f.get("folder", ""))
        return ok(msg, go="backups") if good else bad(msg)
    if a == "auto":
        S.put("backup_auto", f.get("auto") == "1")
        try:
            S.put("backup_hour", max(0, min(23, int(f.get("hour") or 12))))
        except ValueError:
            return bad("The hour must be a number from 0 to 23.")
        return ok("Automatic backup " + ("on." if f.get("auto") == "1" else "off."), go="backups")
    try:
        p = backups.make(S, DATA, "manual")
    except Exception as e:     # noqa: BLE001
        return bad(f"The backup could not be made ({e}).")
    S.audit(user(), "made a backup", p.name)
    return ok(f"Backup made and checked: {p.name}.", go="backups", download=f"/download/backup/{p.name}")


@app.route("/api/restore", methods=["POST"])
def api_restore():
    f = request.form
    up = request.files.get("file")
    if up:
        tmp = DATA / "backups" / f"uploaded_{datetime.now():%Y%m%d_%H%M%S}.zip"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(up.read())
        z = tmp
    else:
        z = backups.find(S, DATA, f.get("name", ""))
        if not z:
            return bad("Pick a backup from the list, or choose a backup file.")
    if f.get("confirm", "").strip().upper() != "RESTORE":
        return bad("Type RESTORE to confirm. Nothing was changed.")
    good, msg = backups.stage(S, DATA, z)
    if not good:
        return bad(msg)
    S.audit(user(), "chose a backup to put back", f"{z.name}; safety copy {msg}")
    return ok(f"Ready: a safety copy ({msg}) was made. Close the app and open it again from the desktop icon; {z.name} is put back as it starts.",
              go="backups")


# ------------------------------------------------------------------ field assistant, inactive lamps
@app.route("/api/lampfix", methods=["POST"])
def api_lampfix():
    f = request.form
    a, cap = f.get("action", ""), f.get("cap", "")
    if a == "active":
        L = next((x for p in D.projects() for x in W.inactive(p["key"]) if x["id"] == cap), None)
        if not L:
            return bad("That lamp is not on the inactive list.")
        D.correct(cap, "inactive", "", user(), lamp=L["num"])
        changed()
        return ok(f"Lamp {L['num']} is active again and back in the lists.", go="uploads")
    L, _, _ = item(cap)
    if not L:
        abort(404)
    if a == "fa":
        fa = f.get("fa", "").strip()
        if not fa:
            return bad("Pick or type the right field assistant.")
        D.correct(cap, "fa", fa if fa != L["fa_typed"] else "", user(), lamp=L["num"])
        changed()
        return ok(f"Lamp {L['num']} now counts for {fa}. The SW Maps file is not changed.")
    if a == "inactive":
        why = f.get("why", "").strip()
        if not why:
            return bad("Say why the lamp is inactive (for example a test capture).")
        D.correct(cap, "inactive", why, user(), lamp=L["num"])
        changed()
        return ok(f"Lamp {L['num']} is inactive: it leaves the lists and counts. Make it active again under SW Maps uploads.", go="queue")
    return bad("Unknown action.")


# ------------------------------------------------------------------ repeat mistakes, learning, workload, status export
def all_items():
    out = []
    for p in D.projects():
        items, _ = W.items(p["key"])
        out += [dict(L, pname=p["name"]) for L in items if L["released"]]
    return out


def mistakes_now():
    return insight.mistakes(all_items(), confirmed_only=bool(S.get("mistakes_confirmed")), min_repeat=int(S.get("mistakes_min") or 3))


@app.route("/api/mistakes", methods=["POST"])
def api_mistakes():
    f = request.form
    S.put("mistakes_confirmed", f.get("confirmed") == "1")
    try:
        S.put("mistakes_min", max(2, int(f.get("min") or 3)))
    except ValueError:
        return bad("Repeated after must be a number.")
    return ok("Repeat mistakes worked out again.", go="mistakes")


@app.route("/download/mistakes.xlsx")
def download_mistakes():
    m = mistakes_now()
    data = insight.mistakes_xlsx(m, all_items(), m["confirmed_only"])
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"Repeat_mistakes_{date.today():%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/api/mistakes/email", methods=["POST"])
def api_mistakes_email():
    m = mistakes_now()
    items = all_items()
    xl = DATA / "exports" / f"Repeat_mistakes_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    xl.write_bytes(insight.mistakes_xlsx(m, items, m["confirmed_only"]))
    by_group = {}
    for L in items:
        by_group.setdefault(L["group"], set()).add(L["fa"])
    n = 0
    for g, fas in sorted(by_group.items()):
        rows = [[p["fa"], p["lamps"], p["status"], "; ".join(p["repeat"]) or "None"] for p in m["people"] if p["fa"] in fas]
        if not any(r[2] != "On track" for r in rows):
            continue
        subject = f"Repeat mistakes by field assistant - {g}"
        plain, rich = mail.letter(D.projects()[0]["name"] if D.projects() else "Premium Project", f"Dear {g} coordinator,",
                                  ["These are the mistakes your field assistants keep making on lamp captures.",
                                   "The attached workbook has each lamp, the weekly trend and what to retrain."], user(),
                                  summary=[("Farmer group", g), ("Field assistants", len(rows)),
                                           ("To retrain now", sum(1 for r in rows if r[2] == "Retrain now"))],
                                  sections=[(None, [], (["Field assistant", "Lamps", "Status", "Repeat mistakes"], rows))],
                                  asks=["Retrain the field assistants marked Retrain now before their next captures."],
                                  attachments=["Repeat mistakes (Excel)"])
        save_email("solar", "Repeat mistakes", g, "", "", subject, plain, rich, [str(xl)])
        n += 1
    if not n:
        return ok("Every field assistant is on track, so no email was drafted.")
    return ok(f"{n} email draft{'s' if n != 1 else ''} made, one per farmer group, with the workbook attached.", go="emails")


@app.route("/api/sure/send", methods=["POST"])
def api_sure_send():
    codes = insight.sure_codes(D.learned())
    sure = [L for L in all_items() if insight.is_sure(L, codes)]
    if not sure:
        return bad("No lamps with only sure problems are waiting.")
    send, kept = insight.spot_check([L["id"] for L in sure])
    by_id = {L["id"]: L for L in sure}
    for cid in send:
        L = by_id[cid]
        lines = [a["title"] + ": " + a["action"] for a in L["alerts"] if a["code"] in codes and a["dec"] != "cleared"]
        D.set_stage(cid, "returned", user(), comment="Sure problem, sent for justification", lamp=L["num"],
                    sb_kind="Justification required", sb_text="\n".join(lines))
        for line in lines:
            D.add_sendback(user(), project=L["proj"], export=L["export"], cap=cid, lamp=L["num"], comm=L["comm"], alert="",
                           tone="amber", what="Justification required", detail=line)
        D.set_just(cid, user(), project=L["proj"], lamp=L["num"], grp=L["group"], comm=L["comm"], kind="Justification required",
                   what="\n".join(lines), state="toemail")
    S.audit(user(), "sent sure problems for justification", f"{len(send)} lamps; {len(kept)} kept back for a spot check")
    changed()
    return ok(f"{len(send)} lamps sent for justification together. {len(kept)} kept back in the queue for you to open by hand.", go="just")


@app.route("/api/assign", methods=["POST"])
def api_assign():
    f = request.form
    if f.get("action") == "even":
        reviewers = [u["username"] for u in U.all() if u["active"] and {"reviewer", "admin"} & set(u["roles"])]
        rows, _ = insight.workload(all_items(), insight.assignments(D), U.all())
        moves = insight.even_out(rows, reviewers)
        for p, g, un in moves:
            D.run("insert or replace into assign(project,grp,username,at,by) values(?,?,?,?,?)", p, g, un, insight.now(), user())
        S.audit(user(), "evened out the review work", f"{len(moves)} groups given out")
        return ok(f"{len(moves)} farmer group{'s' if len(moves) != 1 else ''} given out, least work first." if moves else "Every group with work already has a reviewer.", go="workload")
    p, g, un = f.get("project", "solar"), f.get("group", ""), f.get("username", "")
    if un and not U.get(un):
        return bad("That reviewer is not on this laptop.")
    D.run("insert or replace into assign(project,grp,username,at,by) values(?,?,?,?,?)", p, g, un, insight.now(), user())
    S.audit(user(), "assigned review work", f"{g}: {un or 'nobody'}")
    return ok(f"{g} now goes to {un}." if un else f"{g} has no reviewer now.", go="workload")


@app.route("/api/statusnames", methods=["POST"])
def api_statusnames():
    names = {k: request.form.get(k, "").strip() or v for k, v in insight.STATUS_DEFAULT.items()}
    S.put("status_names", names)
    S.audit(user(), "changed the status names", json.dumps(names))
    return ok("Status names saved.", go="reports")


@app.route("/download/status.<ext>")
def download_status(ext):
    if ext not in ("xlsx", "csv", "json"):
        abort(404)
    items, inactive, installed = [], [], {}
    for p in D.projects():
        its, _ = W.items(p["key"])
        items += [dict(L, pname=p["name"]) for L in its if L["released"]]
        inactive += [dict(L, pname=p["name"]) for L in W.inactive(p["key"])]
        for lamp, r in D.install_dates(p["key"]).items():
            installed[(p["key"], str(lamp))] = r["day"]
    names = dict(insight.STATUS_DEFAULT, **(S.get("status_names") or {}))
    data, mt = insight.status_file(insight.status_rows(items, inactive, names, installed), ext, names["approved"])
    S.audit(user(), "made the daily status export", ext)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"Lamp_status_{date.today():%Y-%m-%d}.{ext}", mimetype=mt)


# ------------------------------------------------------------------ field: funder report, reminders, feedback, warranty claims
def solar_mon():
    items, _ = W.items("solar")
    items = [L for L in items if L["released"]]
    w = W.workspace("solar")
    return items, W.monitoring("solar", items, w["comms"])


@app.route("/download/funder.pdf")
def download_funder():
    ym = request.args.get("month") or date.today().strftime("%Y-%m")
    items, mon = solar_mon()
    s = field.month_summary(ym, items, D.visits("solar"), D.missues("solar"), D.install_dates("solar"))
    if not s:
        abort(404)
    pname = next((p["name"] for p in D.projects() if p["key"] == "solar"), "Solar Light")
    data = field.funder_pdf(pname, s, user())
    S.audit(user(), "made the monthly funder report", ym)
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"{pname.replace(' ', '_')}_monthly_report_{ym}.pdf",
                     mimetype="application/pdf")


@app.route("/download/feedback.xlsx")
def download_feedback():
    items, mon = solar_mon()
    visits = D.visits("solar")
    fs = field.feedback_summary(visits, mon["by_num"])
    return send_file(io.BytesIO(field.feedback_xlsx(fs, visits, mon["by_num"])), as_attachment=True,
                     download_name=f"Farmer_feedback_{date.today():%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def claim_photos():
    def inst(r):
        if not r.get("cap"):
            return None
        L, _, _ = item(r["cap"])
        if not L:
            return None
        for slot, p in sorted(L["photos"].items(), key=lambda kv: "full" not in kv[0].lower()):
            if p["present"]:
                return W.photo("solar", L["id"], slot)
        return None

    def now_photo(r):
        v = D.visit(r["visit"]) if r.get("visit") else None
        return Path(v["photo"]).read_bytes() if v and v.get("photo") and Path(v["photo"]).exists() else None
    return inst, now_photo


@app.route("/api/claims", methods=["POST"])
def api_claims():
    f = request.form
    if f.get("action") == "settings":
        try:
            months = max(1, min(60, int(f.get("months") or 12)))
        except ValueError:
            return bad("Warranty months must be a number.")
        S.put("warranty", dict(supplier=f.get("supplier", "").strip(), email=f.get("email", "").strip(), months=months))
        return ok("Warranty settings saved.", go="missues")
    wcfg = S.get("warranty") or {}
    items, mon = solar_mon()
    rows, skipped = field.claims(mon["issues"], D.install_dates("solar"), int(wcfg.get("months") or 12))
    if not rows:
        return bad("No open repair is a warranty claim right now" + (f" ({', '.join(f'{n} {k}' for k, n in skipped.items())})." if skipped else "."))
    inst, now_photo = claim_photos()
    zdata, xdata = field.claim_pack(wcfg.get("supplier"), rows, inst, now_photo)
    stamp = field.now_stamp()
    zname, xname = f"Warranty_claim_{stamp}.zip", f"Warranty_claim_{stamp}.xlsx"
    (DATA / "exports" / zname).write_bytes(zdata)
    (DATA / "exports" / xname).write_bytes(xdata)
    sup = wcfg.get("supplier") or "Supplier"
    subject = f"Warranty claim: {len(rows)} solar lamp{'s' if len(rows) != 1 else ''}"
    plain, rich = mail.letter("Solar Light", f"Dear {sup},",
                              [f"We are claiming warranty for {len(rows)} solar lamps that stopped working properly within the warranty period.",
                               "The attached sheet lists each lamp with its date installed, the problem and the photos we hold."], user(),
                              summary=[("Lamps claimed", len(rows)), ("Warranty", f"{wcfg.get('months') or 12} months from installation")],
                              sections=[(None, [], (["Lamp", "Community", "Installed", "Days in use", "Problem"],
                                                    [[r["lamp"], r["comm"], r["installed"], r["age"], r["problem"]] for r in rows]))],
                              asks=["Confirm the claim and when replacements or repairs will reach the communities."],
                              attachments=["Warranty claim (Excel)", "Photos (in the claim zip, sent separately if large)"])
    eid = save_email("solar", "Warranty claim", "Supplier", wcfg.get("email", ""), "", subject, plain, rich, [str(DATA / "exports" / xname)])
    S.audit(user(), "made a warranty claim", f"{len(rows)} lamps; {zname}")
    return ok(f"Warranty claim made for {len(rows)} lamps: the zip with photos is downloading and an email to {sup} is drafted.",
              go="emails", email=eid, download=f"/download/{zname}")


# ------------------------------------------------------------------ contact directory
@app.route("/api/contacts", methods=["POST"])
def api_contacts():
    f = request.form
    a = f.get("action", "add")
    try:
        if a == "add":
            e = insight.add_contact(D, f.get("name"), f.get("email"), f.get("role"), f.get("groups"), f.get("program"), f.get("phone"))
            S.audit(user(), "added a contact", e)
            return ok(f"{e} added to the contact directory.", go="contacts")
        if a == "remove":
            D.run("update contacts set active=0, at=? where email=?", insight.now(), f.get("email", ""))
            S.audit(user(), "removed a contact", f.get("email", ""))
            return ok("Contact removed.", go="contacts")
        if a == "upload":
            up = request.files.get("file")
            if not up:
                return bad("Choose the filled-in template first.")
            n, problems = insight.read_contacts(D, up.read())
            S.audit(user(), "loaded the contact directory", f"{n} contacts")
            return ok(f"{n} contacts loaded." + (" " + "; ".join(problems[:3]) if problems else ""), go="contacts", warn=bool(problems))
    except ValueError as e:
        return bad(str(e))
    except Exception as e:     # noqa: BLE001
        return bad(f"That file could not be read ({e}). Use the template.")
    return bad("Unknown action.")


@app.route("/download/contacts_template.xlsx")
def download_contacts_template():
    return send_file(io.BytesIO(insight.template_xlsx()), as_attachment=True, download_name="Contact_directory_template.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ------------------------------------------------------------------ troubleshooting and app updates
LOG = DATA / "logs" / "errors.log"


@app.errorhandler(Exception)
def on_error(e):
    """Write the error down for the Troubleshooting page, and answer in plain words."""
    code = getattr(e, "code", None)
    if isinstance(code, int) and code < 500:
        return e
    import traceback
    log.error("error on %s %s: %s", request.method, request.path, e)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} {request.method} {request.path} ({user()})\n{traceback.format_exc()}\n")
    except OSError:
        pass
    if request.path.startswith(("/api/", "/frag/")):
        return jsonify(ok=False, toast="Something went wrong. Nothing was changed. The details are on Settings, Troubleshooting."), 500
    return Response("Something went wrong. The details are on Settings, Troubleshooting.", 500, mimetype="text/plain")


def self_check(force=False):
    """Once a day: the database, the audit trail, the newest backup, free disk space and the team folder."""
    today = date.today().isoformat()
    last = S.get("selfcheck") or {}
    if last.get("day") == today and not force:
        return last
    problems = []
    with S.lock:
        r = S.db.execute("pragma quick_check").fetchone()[0]
    if r != "ok":
        problems.append(f"The database has a problem ({r}). Restore the last backup on Settings, Backups.")
    chain = S.audit_check()
    if not chain[0]:
        problems.append(f"The audit trail chain breaks at entry {chain[1]}.")
    bl = backups.listing(S, DATA)
    if bl:
        newest = bl[0]
        if newest["checked"] and newest["checked"] != "ok":
            problems.append(f"The newest backup ({newest['name']}) failed its check.")
        age = (datetime.now() - datetime.strptime(newest["at"], "%Y-%m-%d %H:%M")).days
        if age > 7 and S.uploads(active=False):
            problems.append(f"The last backup is {age} days old. Make one on Settings, Backups, or turn on automatic backup.")
    elif S.uploads(active=False):
        problems.append("There is no backup yet. Make one on Settings, Backups.")
    import shutil as _sh
    try:
        free = _sh.disk_usage(DATA).free / 1e9
        if free < 1:
            problems.append(f"Only {free:.1f} GB is free on this laptop's disk. Free some space so uploads and backups don't fail.")
    except OSError:
        pass
    tcfg = team.settings(S)
    if tcfg["folder"] and not Path(tcfg["folder"]).exists():
        problems.append("The team folder can't be found. Is OneDrive running?")
    res = dict(day=today, at=datetime.now().strftime("%H:%M"), ok=not problems, problems=problems)
    S.put("selfcheck", res)
    log.info("daily self-check: %s", "all good" if not problems else "; ".join(problems))
    return res


@app.route("/api/selfcheck", methods=["POST"])
def api_selfcheck():
    r = self_check(force=True)
    return ok("Self-check: all good." if r["ok"] else "Self-check found: " + " ".join(r["problems"]), warn=not r["ok"], go="dash")


def trouble_info(hide=False):
    import platform

    def size(p):
        try:
            return sum(f.stat().st_size for f in Path(p).rglob("*") if f.is_file())
        except OSError:
            return 0
    errs = []
    if LOG.exists():
        text = LOG.read_text(encoding="utf-8", errors="replace")
        errs = [b.strip() for b in text.split("--- ") if b.strip()][-10:][::-1]
    t = engines.tesseract_status(DATA)
    tcfg = team.settings(LIVE_S)
    if hide:                                        # a view-only role: no folder, file or error of this laptop
        return dict(version=VERSION, python="", system="", app_dir=HIDDEN, data_dir=HIDDEN, data_mb="", db_mb="", uploads=len(S.uploads(active=False)),
                    tesseract=HIDDEN, team=dict(folder=HIDDEN if tcfg["folder"] else "", error=""), errors=[], audit_ok=True, shared=HIDDEN, shared_version="", note="", hidden=True)
    return dict(version=VERSION, python=platform.python_version(), system=f"{platform.system()} {platform.release()}",
                app_dir=str(ROOT), data_dir=str(DATA), data_mb=f"{size(DATA) / 1e6:.1f}", db_mb=f"{(DATA / 'solar.db').stat().st_size / 1e6:.1f}" if (DATA / 'solar.db').exists() else "0",
                uploads=len(S.uploads(active=False)), tesseract=t["path"] or "not installed", team=tcfg, errors=errs, hidden=False,
                audit_ok=S.audit_check()[0], shared=SHARED_DIR, shared_version=team.shared_version(SHARED_DIR), note=os.environ.get("SOLAR_NOTE") or "")


@app.route("/api/trouble", methods=["POST"])
def api_trouble():
    a = request.form.get("action", "")
    if a == "dbcheck":
        with S.lock:
            r = S.db.execute("pragma integrity_check").fetchone()[0]
        good, chain = r == "ok", S.audit_check()
        return ok(("The database is whole." if good else f"The database has a problem: {r}. Restore a backup.") +
                  (" The audit trail chain is intact." if chain[0] else f" The audit trail chain breaks at entry {chain[1]}."), warn=not (good and chain[0]))
    if a == "clearlog":
        if (me() or {}).get("role") != "admin":
            return bad("Only an admin can clear the error list.")
        if LOG.exists():
            LOG.write_text("", encoding="utf-8")
        return ok("Error list cleared.", go="trouble")
    return bad("Unknown action.")


@app.route("/download/diagnostics.txt")
def download_diagnostics():
    i = trouble_info()
    lines = [f"{APP_NAME} diagnostics, {datetime.now():%Y-%m-%d %H:%M}", ""]
    for k in ("version", "python", "system", "app_dir", "data_dir", "data_mb", "db_mb", "uploads", "tesseract", "audit_ok"):
        lines.append(f"{k}: {i[k]}")
    lines += [f"team folder: {i['team']['folder'] or 'not set'}", f"team error: {i['team']['error'] or 'none'}", "", "Last errors:"]
    lines += i["errors"] or ["none"]
    return send_file(io.BytesIO("\n".join(lines).encode("utf-8")), as_attachment=True, download_name="PremiumProject_diagnostics.txt",
                     mimetype="text/plain")


@app.route("/download/log/<name>")
def download_log(name):
    if (me() or {}).get("role") != "admin" or not name.startswith("app.log"):
        abort(403)
    p = DATA / "logs" / Path(name).name
    if not p.exists():
        abort(404)
    return send_file(p, as_attachment=True, download_name=f"PremiumProject_{p.name}.txt", mimetype="text/plain")


# ------------------------------------------------------------------ setup: settings, templates, projects
@app.route("/api/settings", methods=["POST"])
def api_settings():
    f = request.form
    project = f.get("project", "solar")
    cur = {}
    for k in ("pin_far_m", "weak_accuracy_m", "min_gap_s", "lamp_min", "lamp_max", "ocr_conf", "ocr_digits", "window_days"):
        if f.get(k, "").strip():
            try:
                cur[k] = int(float(f[k]))
            except ValueError:
                return bad(f"{k.replace('_', ' ').capitalize()} must be a number.")
    if f.get("round_months", "").strip():
        months = sorted({int(x) for x in re.findall(r"\d+", f["round_months"])})
        if not months:
            return bad("Round months must be numbers, like 3, 6, 12.")
        cur["round_months"] = months
    if f.get("outlook_form") == "1":
        S.put("open_outlook", f.get("open_outlook") == "1")
    if f.get("switches") == "1":
        on = set(f.getlist("on"))
        for name, key, _ in CHECKS:
            cur[key] = key in on
    W.save_settings(project, cur)
    S.audit(user(), "changed settings", json.dumps(cur))
    return ok("Saved. The checks run again with these settings.")


@app.route("/api/places", methods=["POST"])
def api_places():
    try:
        PLACES.download()
        S.audit(user(), "downloaded place list", f"{len(PLACES.names)} places")
        changed(full=True)
        return ok(f"{len(PLACES.names):,} Nigerian places loaded.")
    except Exception as e:     # noqa: BLE001
        return bad(f"Could not download the place list ({e}). Put NG.zip from geonames.org in {DATA} and restart.")


@app.route("/api/template", methods=["POST"])
def api_template():
    f = request.files.get("file")
    project = request.form.get("project", "solar")
    purpose = request.form.get("purpose", "installation")
    if not f or not f.filename.lower().endswith(".swmt"):
        return bad("Choose an SW Maps template file (.swmt).")
    dest = W.template_dir(project) / Path(f.filename).name
    dest.write_bytes(f.read())
    try:
        t = template.load(dest)
    except Exception as e:     # noqa: BLE001
        dest.unlink()
        return bad(f"That is not a readable SW Maps template ({e}).")
    D.run("insert into templates(project,purpose,name,version,path,at) values(?,?,?,?,?,?)", project, purpose, t.name, t.version, str(dest),
          datetime.now().isoformat(timespec="seconds"))
    D.audit(user(), "template added", f"{project}: {t.name} {t.version} ({purpose})")
    changed()
    return ok(f"{t.name} added: {len(t.fields)} fields. Match them below.", go="template")


@app.route("/api/fieldmap", methods=["POST"])
def api_fieldmap():
    try:
        mapping = json.loads(request.form["mapping"])
    except ValueError:
        return bad("The field matching could not be read.")
    D.set_fieldmap(request.form["project"], request.form["template"], mapping, user())
    changed()
    return ok("Field matching saved. The checks run again with it.")


@app.route("/api/project", methods=["POST"])
def api_project():
    f = request.form
    name = f.get("name", "").strip()
    if not name:
        return bad("Still needed: a name.")
    key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:24] or "project"
    if D.project(key):
        return bad("A project with this name exists already.")
    files = [x for x in request.files.getlist("dbfile") if x and x.filename]
    tpls = [x for x in request.files.getlist("template") if x and x.filename]
    miss = [m for m, ok_ in (("a database file", files), ("an SW Maps template", tpls)) if not ok_]
    if miss:
        return bad("Still needed: " + " and ".join(miss) + ".")
    loaded = []
    for x in tpls:
        data = x.read()
        tmp = W.template_dir(key) / Path(x.filename).name
        tmp.write_bytes(data)
        try:
            loaded.append((template.load(tmp), tmp))
        except Exception:      # noqa: BLE001
            tmp.unlink()
            return bad(f"{x.filename} is not a readable SW Maps template.")
    D.add_project(key, name, (f.get("item") or "Item").lower(), f.get("area", ""), user(), note=f.get("start", ""))
    months = sorted({int(x) for x in f.getlist("rounds") if x.isdigit()}) or [3, 6, 12]
    W.save_settings(key, {"round_months": months, "lamp_min": 0, "lamp_max": 10 ** 9})
    for i, (t, path) in enumerate(loaded):
        purpose = f.get(f"purpose_{i}") or ("installation" if i == 0 else "monitoring")
        D.run("insert into templates(project,purpose,name,version,path,at) values(?,?,?,?,?,?)", key, purpose, t.name, t.version, str(path),
              datetime.now().isoformat(timespec="seconds"))
    for i, x in enumerate(files):
        data = x.read()
        try:
            allocation.load(x.filename, data)
            uid, _ = S.add_upload(x.filename, data, "allocation", user())
            D.set_upx(uid, project=key, purpose="allocation", released=1)
        except Exception:      # noqa: BLE001
            uid, _ = S.add_upload(x.filename, data, "dbfile", user())
            D.set_upx(uid, project=key, purpose="dbfile", released=1)
            read_farmer_list(key, x.filename, data)
        D.run("insert into dbfiles(project,upload,kind) values(?,?,?)", key, uid, f.get(f"kind_{i}") or "Other")
    changed()
    return ok(f"{name} is set up. Match its fields next.", go="template")


@app.route("/api/reread/<cid>", methods=["POST"])
def api_reread(cid):
    for k in [k for k in W.ocr_cache if k and k[0] == cid]:
        W.ocr_cache.pop(k, None)
    changed(full=True)
    L = item(cid)[0]
    o = (L or {}).get("ocr") or {}
    if o.get("status") in (None, "not_run"):
        why = ("Tesseract is not installed on this laptop. An admin can install it on Settings, Engines." if not ocr.available()
               else "The number reader is switched off in Settings, or this capture has no number or photo.")
        return ok("Nothing was read: " + why, warn=True)
    return ok(f"Read again: {o.get('read') or 'not readable'}" + (f", {o.get('conf')}% sure." if o.get("conf") else "."))


@app.route("/download/audit.xlsx")
def audit_export():
    ok_, bad_ = S.audit_check()
    data = packs.audit_xlsx(S.audit_rows(100000), ok_, bad_)
    S.audit(user(), "audit report exported", f"sha256 {packs.sha(data)}")
    return send_file(io.BytesIO(data), as_attachment=True, download_name=f"audit_trail_{date.today():%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.route("/api/job")
def api_job():
    """Progress of the photo and number checks that run after an upload (the progress line at the top)."""
    return jsonify(W.job())


@app.route("/version.js")
def version_js():
    """Read by the start page (opened from the disk), which waits until the version that is starting answers."""
    return Response(f"window.PPRUNNING={json.dumps(VERSION)};", mimetype="application/javascript", headers={"Cache-Control": "no-store"})


@app.route("/health")
def health():
    return jsonify(ok=True, app=APP_NAME, version=VERSION, build=os.environ.get("SOLAR_BUILD") or "")


CLOSING = {"on": False, "steps": [], "now": "", "done": False, "skip": False}


@app.route("/close")
def close_page():
    """As in the card app: the Sign out / Close app page. Only sign out keeps the app running for the next person;
    closing saves everything first, then stops the program."""
    busy = [p for p, j in W.jobs.items() if j.get("running")]
    return render_template("premium/close.html", app_name=APP_NAME, version=VERSION, busy=busy,
                           team=bool(team.settings(S)["folder"]), user=user())


def _close_run(who, quiet=False):
    st = CLOSING
    try:
        st["now"] = "Finishing the photo and number checks"
        for _ in range(240):                       # up to 2 minutes, unless "Close now"
            if st["skip"] or not any(j.get("running") for j in W.jobs.values()):
                break
            threading.Event().wait(0.5)
        st["steps"].append("Checks finished" if not any(j.get("running") for j in W.jobs.values()) else "Checks stopped (Close now)")
        if team.settings(S)["folder"] and not st["skip"]:
            st["now"] = "Sending your work to the team folder"
            try:
                good, msg = team.sync(LIVE_S, LIVE_D, LIVE_W, DATA, "", VERSION, "", PUB)
                team.write_presence(LIVE_S, "", "", VERSION, is_open=False)
                st["steps"].append("Work sent to the team folder" if good else "Team folder: " + str(msg))
            except Exception as e:                 # noqa: BLE001
                st["steps"].append("Team folder not reached: " + str(e))
        st["now"] = "Saving everything on this laptop"
        if not quiet:
            LIVE_S.audit(who, "app closed", "from the browser")
        st["steps"].append("Everything saved on this laptop")
    finally:
        st["now"], st["done"] = "Stopped", True
        if not app.config.get("TESTING"):
            threading.Timer(1.5, lambda: os._exit(0)).start()


@app.route("/app/close", methods=["POST"])
def app_close():
    if not CLOSING["on"]:
        CLOSING.update(on=True, steps=[], now="Starting to close", done=False, skip=False)
        threading.Thread(target=_close_run, args=(user(), role() in users_mod.PUBLISHED), daemon=True).start()
    return render_template("premium/closing.html", app_name=APP_NAME, version=VERSION)


@app.route("/app/close/status")
def app_close_status():
    return jsonify(now=CLOSING["now"], steps=CLOSING["steps"], done=CLOSING["done"])


@app.route("/app/close/now", methods=["POST"])
def app_close_now():
    CLOSING["skip"] = True
    return ("", 204)


@app.route("/api/quit", methods=["POST"])
def api_quit():
    """Asked by a newer copy that is starting: this one stops, so the newer pages are the ones you see."""
    threading.Timer(0.5, lambda: os._exit(0)).start()
    return ok("Closing.")


def running_version(port, build=False):
    """The version of a Premium Project copy already running on this laptop, or None. build=True: (version, build)."""
    import urllib.request
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            j = json.loads(r.read())
    except Exception:          # noqa: BLE001
        return None
    if j.get("app") not in (APP_NAME, "Solar Lamp Verification"):
        return None
    return ((j.get("version") or "?"), j.get("build") or "") if build else (j.get("version") or "?")


def stop_listener(port):
    """Stops an older Premium Project copy that has no /api/quit (only after /health said it is Premium Project)."""
    if os.name != "nt":
        return
    import subprocess
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10).stdout
    except Exception:          # noqa: BLE001
        return
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[1].endswith(f":{port}") and parts[3].upper() == "LISTENING" and parts[4].isdigit() and int(parts[4]) != os.getpid():
            subprocess.run(["taskkill", "/PID", parts[4], "/F"], capture_output=True, timeout=10)


def main():
    port = int(os.environ.get("SOLAR_PORT", "5057"))
    url = f"http://127.0.0.1:{port}/"
    old = running_version(port, build=True)
    if old == (VERSION, os.environ.get("SOLAR_BUILD") or ""):          # already running: just open it
        print(f"{APP_NAME} is already running: {url}")
        if not os.environ.get("SOLAR_NO_BROWSER"):
            webbrowser.open(url)
        return
    if old:                     # an older copy is still running from before an update: stop it first
        import urllib.request
        print(f"Closing the older copy ({old[0]}) that is still running...")
        try:
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"", method="POST"), timeout=3)
        except Exception:      # noqa: BLE001  (copies before 1.2 have no /api/quit)
            stop_listener(port)
        import time
        for _ in range(20):
            time.sleep(0.5)
            if not running_version(port):
                break
        else:
            print("The older copy is still running. Close its black window (or restart the laptop), then start again.")
            return
    print(f"{APP_NAME} {VERSION}: {url}  (data in {DATA})")
    if not os.environ.get("SOLAR_NO_BROWSER"):
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    LIVE_W.missing_once()
    team.start_background(LIVE_S, LIVE_D, LIVE_W, DATA, lambda: LAST_WHO, VERSION, PUB)
    from waitress import serve
    serve(app, host="127.0.0.1", port=port, threads=6)


if __name__ == "__main__":
    main()
