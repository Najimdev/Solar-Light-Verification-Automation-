"""Roles, the published copy, the manager's pages, the Issue box, and what a view-only role can never do."""
import csv
import gzip
import io
import json
import os
import random
import re
import sqlite3
import sys
import time

import pytest

from test_quality import app, edited, survey_form  # noqa: F401  (the app fixture: one admin, "owner", signed in as app.c)

DATES = "5_install_dates_SAMPLE.xlsx"


def post(c, url, code=200, **f):
    r = c.post(url, data=f)
    assert r.status_code == code, (url, f, r.status_code, r.data[:300])
    return r.get_json()


def person(app, un, roles):
    post(app.c, "/api/users", action="add", display_name=un.title(), username=un, roles=roles, password="first-pass-1", password2="first-pass-1")
    c = app.app.test_client()
    c.post("/login", data={"username": un, "password": "first-pass-1"})
    assert c.post("/password", data={"current": "first-pass-1", "new": "own-pass-22", "new2": "own-pass-22"}).status_code == 302
    return c


@pytest.fixture()
def full(app):
    """The sample data with some lamps approved, one returned and one flag cleared."""
    survey_form(app)
    app.up("1_allocation_SAMPLE.xlsx")
    app.up("2_installation_SAMPLE.zip")
    app.up("6_farmer_list_SAMPLE.xlsx")
    app.up(DATES)
    app.up("4_monitoring_3months_SAMPLE.zip", round="r1")
    items = app.LIVE_W.items("solar")[0]
    for k, L in enumerate([x for x in items if x["st"] == "ok"][:9]):
        app.LIVE_D.set_stage(L["id"], "approved" if k < 6 else "submitted" if k < 8 else "returned", "Owner", lamp=L["num"])
    app.LIVE_D.run("insert or replace into contacts(email,name,role,phone,active,at) values('fc@example.com','Field Person','Field coordinator','0803 555 1234',1,'2026-12-01')")
    app.LIVE_D.run("insert or replace into contacts(email,name,role,phone,active,at) values('fd@example.com','Same Phone','Field coordinator','+234 803 555 1234',1,'2026-12-01')")
    return app


def open_copy(app, c):
    for _ in range(200):
        r = c.get("/")
        if r.status_code == 200 and b'id="p-dash"' in r.data:
            return r.get_data(as_text=True)
        time.sleep(0.05)
    raise AssertionError("the published copy never opened: " + repr(app.PUB.state))


def everything(db):
    """Every row of the live database, apart from what a view-only person may write: sign-ins, own password, questions, the role in use."""
    skip = {"sessions", "issues", "issue_msgs", "issue_seen", "rolelog", "users", "settings", "kept"}
    names = [r[0] for r in db.execute("select name from sqlite_master where type='table'") if r[0] not in skip]
    return {n: sorted(map(repr, (tuple(r) for r in db.execute(f'select * from "{n}"')))) for n in names}


# ------------------------------------------------------------------ roles
def test_a_person_uses_one_role_at_a_time(full):
    app = full
    c = person(app, "ada", ["reviewer", "manager"])
    post(app.c, "/api/publish")
    assert 'data-userole="manager"' in c.get("/").get_data(as_text=True)
    post(c, "/api/visit/1", state="dim")                                       # as Reviewer the work can be done
    assert post(c, "/api/role", role="manager")["home"] == "/"
    assert c.get("/").headers["Location"] == "/m/dashboard"
    assert post(c, "/api/visit/1", 403, state="working")["toast"] == "View only. Nothing was changed."
    assert app.LIVE_D.visit(1)["state"] == "dim"
    post(c, "/api/role", role="reviewer")                                      # and back, at once, with no new sign-in
    post(c, "/api/visit/1", state="working")
    assert not c.post("/api/role", data={"role": "admin"}).get_json()["ok"] and app.U.get("ada")["roles"] == ["reviewer", "manager"]
    texts = [x["text"] for x in app.U.role_log("ada")]
    assert "Switched from Reviewer to Manager" in texts and any("given by Owner" in t for t in texts)


def test_a_role_taken_away_or_a_login_switched_off_stops_the_next_click(full):
    app = full
    c = person(app, "ada", ["reviewer", "manager"])
    post(app.c, "/api/users", action="save", username="ada", display_name="Ada", roles=["manager"])
    assert c.get("/").headers["Location"] == "/login?why=role"
    c.post("/login", data={"username": "ada", "password": "own-pass-22"})
    assert c.get("/").headers["Location"] == "/m/dashboard"
    post(app.c, "/api/users", action="toggle", username="ada")
    assert c.get("/m/dashboard").headers["Location"] == "/login" and c.post("/api/issues", data={"action": "new"}).status_code == 401
    post(app.c, "/api/users", action="toggle", username="ada")
    post(app.c, "/api/users", action="save", username="ada", display_name="Ada")          # no role ticked
    c.post("/login", data={"username": "ada", "password": "own-pass-22"})
    for url in ("/", "/m/dashboard", "/m/questions", "/frag/page/users", "/download/audit.xlsx"):
        assert c.get(url).status_code == 403, url


def test_the_only_admin_stays_and_unknown_roles_are_refused(app):
    c = app.c
    assert "only admin" in post(c, "/api/users", 400, action="save", username="owner", display_name="Owner", roles=["manager"])["toast"]
    assert not c.post("/api/users", data={"action": "add", "username": "x", "roles": ["manager", "boss"], "password": "first-pass-1", "password2": "first-pass-1"}).get_json()["ok"]
    assert not app.U.get("x")


# ------------------------------------------------------------------ view only
def test_super_admin_opens_every_page_and_changes_nothing(full):
    app = full
    post(app.c, "/api/publish")
    c = person(app, "sue", ["superadmin"])
    html = open_copy(app, c)
    assert "Super admin · view only" in html and "Figures as of" in html and "Ask or flag" in html
    before, files = everything(app.LIVE_S.db), sorted(str(p) for p in app.DATA.rglob("*") if p.is_file() and "logs" not in p.parts and "published" not in p.parts)
    pages = {"/": html}
    for pid in app.LAZY:
        r = c.get("/frag/page/" + pid)
        assert r.status_code == 200, pid
        pages[pid] = r.get_data(as_text=True)
    cap = app.LIVE_W.items("solar")[0][0]["id"]
    for url in (f"/frag/lamp/{cap}", f"/photo/{cap}/full", f"/photo/{cap}/full?s=1", "/frag/survey/1", "/mphoto/1", "/download/status.xlsx", "/download/report/inst.xlsx", "/download/feedback.xlsx",
                "/download/grouppack/NORTH.xlsx", "/m/dashboard", "/m/errors", "/api/job"):
        assert c.get(url).status_code in (200, 404), url
    for url in ("/download/log/app.log", "/download/backup/x.zip", "/download/diagnostics.txt", "/download/audit.xlsx"):
        assert c.get(url).status_code == 403, url
    leaks = [str(app.DATA), os.path.expanduser("~") + "/", "own-pass", "pbkdf2", "0803 555", "555 1234"]
    for name, text in pages.items():
        assert not [x for x in leaks if x in text], (name, [x for x in leaks if x in text])
    # every address that takes a POST, with and without values, is refused, whatever it is called
    n = 0
    for rule in app.app.url_map.iter_rules():
        if not rule.methods & {"POST", "PUT", "DELETE", "PATCH"} or rule.rule in ("/login", "/setup", "/api/quit", *app.VIEW_POST):
            continue
        url = re.sub(r"<(?:\w+:)?(\w+)>", lambda m: {"action": "release", "cid": cap}.get(m[1], "1"), rule.rule)
        for data in ({}, {"cap": cap, "stage": "approved", "action": "now", "confirm": "WIPE", "username": "owner", "project": "solar", "force": "1"}):
            assert c.post(url, data=data).status_code == 403, url
        n += 1
    assert n > 40
    assert everything(app.LIVE_S.db) == before
    assert files == sorted(str(p) for p in app.DATA.rglob("*") if p.is_file() and "logs" not in p.parts and "published" not in p.parts)


def test_manager_opens_only_the_report_pages(full):
    app = full
    post(app.c, "/api/publish")
    c = person(app, "max", ["manager"])
    for page, *_ in app.manager.PAGES:
        assert c.get(f"/m/{page}").status_code == 200 and c.get(f"/m/{page}.xlsx").data[:2] == b"PK"
    assert c.get("/m/questions").status_code == 200 and c.get("/m/nothing").status_code == 404
    cap = app.LIVE_W.items("solar")[0][0]["id"]
    opened = {str(r) for r in app.app.url_map.iter_rules() if "GET" in r.methods and not str(r).startswith("/m/")} - {"/static/<path:filename>", "/health", "/version.js", "/login", "/setup", "/logout", "/password",
                                                                                                                      "/close", "/app/close/status"}
    for rule in opened:
        r = c.get(re.sub(r"<(?:\w+:)?\w+>", lambda m: "1" if "int" in m[0] else cap, rule))
        assert r.status_code in (403, 302), rule
        assert r.status_code == 403 or r.headers["Location"] == "/m/dashboard", rule


def test_reviewers_and_viewers_do_not_get_the_manager_pages_or_the_issue_box(full):
    app = full
    post(app.c, "/api/publish")
    for un, role in (("rev", "reviewer"), ("vie", "viewer")):
        c = person(app, un, [role])
        assert c.get("/m/dashboard").headers["Location"] == "/"
        html = c.get("/").get_data(as_text=True)
        assert 'data-go="issues"' not in html and "data-ask" not in html and "/api/publish" not in html and "data-lazy=\"issues\"" not in html
        assert "Only the admin answers here" in c.get("/frag/page/issues").get_data(as_text=True)
        assert c.post("/api/publish").status_code == 403 and c.post("/api/issues", data={"action": "new", "text": "x", "kind": "question"}).status_code == 403


# ------------------------------------------------------------------ the published copy
def test_figures_stay_until_the_next_publish_and_match_right_after(full):
    app, m = full, None
    m = person(app, "max", ["manager"])
    assert "No figures published yet" in m.get("/m/dashboard").get_data(as_text=True)
    post(app.c, "/api/publish")
    s = person(app, "sue", ["superadmin"])
    open_copy(app, s)
    first, sup = m.get("/m/installation").data, open_copy(app, s)
    L = next(x for x in app.LIVE_W.items("solar")[0] if x["stage"] == "none" and x["st"] == "ok")
    post(app.c, "/api/stage", cap=L["id"], stage="submitted", force="1")
    post(app.c, "/api/stage", cap=L["id"], stage="approved", force="1")
    assert m.get("/m/installation").data == first
    ap = re.search(r"Final approved</span>\s*<b>(\d+)", sup)[1]
    assert re.search(r"Final approved</span>\s*<b>(\d+)", open_copy(app, s))[1] == ap
    live = re.search(r"Final approved</span>\s*<b>(\d+)", app.c.get("/").get_data(as_text=True))[1]
    assert int(live) == int(ap) + 1
    time.sleep(1.1)                                                            # copies are named to the second
    post(app.c, "/api/publish")
    assert m.get("/m/installation").data != first
    s.get("/")
    for _ in range(100):
        got = re.search(r"Final approved</span>\s*<b>(\d+)", s.get("/").get_data(as_text=True))
        if got and got[1] == live:
            break
        time.sleep(0.05)
    assert got[1] == live
    assert len(app.PUB.all()) == 2


def test_the_copy_holds_nothing_private(full):
    app = full
    app.LIVE_S.put("backup_folder", r"E:\private\backups")
    app.LIVE_S.put("team_folder", "")
    post(app.c, "/api/publish")
    i = app.PUB.info()
    raw = gzip.open(app.PUB.dir / i["id"] / "copy.db.gz").read()
    fig = gzip.open(app.PUB.dir / i["id"] / "figures.json.gz").read()
    for blob in (raw, fig):
        for x in ("pbkdf2", "private", str(app.DATA), "0803", "555 1234", "publish_salt", "signed in", os.path.expanduser("~") + "/"):
            assert x.encode() not in blob, x
    p = app.DATA / "look.db"
    p.write_bytes(raw)
    db = sqlite3.connect(p)
    tables = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
    assert not tables & {"users", "sessions", "rolelog", "issues", "issue_msgs", "clashes"}
    assert db.execute("select count(*) from audit").fetchone()[0] == 0 and db.execute("select count(*) from emails").fetchone()[0] == 0
    phones = {r[0] for r in db.execute("select phone from contacts")}
    assert len(phones) == 1 and re.fullmatch(r"P-[0-9A-F]{6} …1234", phones.pop())          # the same number, the same code
    db.close()
    names = json.loads(fig)
    assert all("lat" not in x and "photos" not in x for x in names["lamps"]) and any(x["farmer"] for x in names["lamps"])


def total(app, what, **a):
    i, fig = app.PUB.figures()
    f = app.manager.Filter(fig, {"year": "", "month": "", **a})
    return app.manager.count(fig, f, what, True)


def test_manager_totals_equal_the_working_pages(full):
    app = full
    post(app.c, "/api/publish")
    x = app.view_ctx()
    kp, mon = x["kp"], x["mon"]
    assert total(app, "cap") == kp["lamps"] and total(app, "app") == kp["ap"] and total(app, "alloc") == kp["alloc"] and total(app, "covered") == kp["covered"]
    assert total(app, "sub") == len({L["n"] for L in x["qrows"] if L["stage"] == "submitted"})
    assert total(app, "inst") == mon["counts"]["installed"]
    for s, *_ in app.mon_mod.STATES:
        assert total(app, f"st:r1:{s}") == mon["counts"]["r1"][s], s
    assert total(app, "seen:r1") == mon["counts"]["r1"]["seen"] and total(app, "rep") == len(mon["issues"])
    assert total(app, "rep:open") == sum(1 for i in mon["issues"] if i["stage"] != "Closed")
    for g in x["groups"]:
        assert total(app, "cap", group=g["group"]) == g["cap"] and total(app, "app", group=g["group"]) == g["ap"]
    for c in x["comms"]:
        assert total(app, "cap", comm=c["comm"]) == c["cap"]


def test_every_number_opens_exactly_the_records_it_counts(full):
    """Every link on every manager page, with several filters: the number, the heading and the rows below it agree, and so does the Excel."""
    import openpyxl
    app = full
    post(app.c, "/api/publish")
    c = person(app, "max", ["manager"])
    seen = 0
    for page, *_ in app.manager.PAGES:
        for q in ("", "?year=&month=", "?year=2026&month=11", "?year=&month=&group=South", "?year=2027&month="):
            html = c.get(f"/m/{page}{q}").get_data(as_text=True)
            for url, n in re.findall(r'<a class="mnum[^"]*" href="([^"]+)">(\d+)</a>', html):
                url = url.replace("&amp;", "&")
                got = c.get(url.replace("#records", "")).get_data(as_text=True)
                head, rows = re.search(r'id="records".*?<h2>.*?<span>(.*?)</span></h2>', got, re.S)[1], got[got.index('id="records"'):]
                assert re.search(rf": {n} (?:lamp|error|repair)", head), (page, q, url, n, head)
                trs = rows.count("<tr>") - 1
                if "Allocated</th>" not in rows:
                    assert trs == int(n), (url, n, trs)
                seen += 1
            assert html.count("None</") == 0
    assert seen > 250
    b = c.get("/m/errors.xlsx?year=&month=&open=err::Missing+photo&todate=1").data
    ws = openpyxl.load_workbook(io.BytesIO(b)).active
    assert ws.max_row == 5 + total(app, "err::Missing photo")


def test_a_lamp_without_a_date_counts_to_date_only(app):
    def blank(t):
        lines = t.split("\r\n")
        lines[1] = re.sub(r"^(1\.0,,)[^,]*", r"\1", lines[1])
        return "\r\n".join(lines)
    app.up("nodate.zip", edited(app, "2_installation_SAMPLE.zip", blank))
    post(app.c, "/api/publish")
    i, fig = app.PUB.figures()
    M = app.manager
    months = sum(M.count(fig, M.Filter(fig, {"year": "2026", "month": str(m)}), "cap") for m in range(1, 13))
    assert total(app, "nodate") == 1 and months == total(app, "cap") - 1
    c = person(app, "max", ["manager"])
    assert "1 lamp has no capture date" in c.get("/m/installation").get_data(as_text=True)


def test_excel_never_runs_what_someone_typed(app):
    assert app.manager.plain("=1+1") == "'=1+1" and app.manager.plain("@x")[0] == "'" and app.manager.plain(5) == 5


# ------------------------------------------------------------------ questions
def test_ask_answer_reply_and_reopen(full):
    app = full
    post(app.c, "/api/publish")
    c = person(app, "max", ["manager"])
    ask = dict(action="new", kind="problem", text="Why do 0203 and 0204 share a photo?", page="Errors", title="Same photo on two lamps", filters="December 2026, all groups",
               numbers="2 lamps", record="Lamp 0204", link="/m/errors?year=2026&month=12&open=err%3A%3ASame+photo+on+two+lamps")
    post(c, "/api/issues", **ask)
    i = app.BOX.all()[0]
    assert (i["state"], i["title"], i["name"], i["role"], i["copy"]) == ("Open", ask["title"], "Max", "Manager", app.PUB.info()["id"])
    html = app.c.get("/").get_data(as_text=True)
    assert "Issue box" in html and "<b>1 question</b>" in html
    box = app.c.get("/frag/page/issues").get_data(as_text=True)
    assert "Open (1)" in box and "Lamp 0204" in box and "copy=" + i["copy"] in box
    back = re.search(r'href="(/m/errors[^"]+)"', box)[1].replace("&amp;", "&")
    assert app.c.get(back).status_code == 200 and "Same photo on two lamps" in app.c.get(back).get_data(as_text=True)
    post(app.c, "/api/issues", action="answer", id=i["id"], text="0204 is captured again.")
    assert app.BOX.get(i["id"])["state"] == "Answered" and app.BOX.news("max") == 1
    assert "0204 is captured again." in c.get("/m/questions").get_data(as_text=True) and app.BOX.news("max") == 0
    post(c, "/api/issues", action="reply", id=i["id"], text="Thank you. And 0203?")
    assert app.BOX.get(i["id"])["state"] == "Open"
    post(app.c, "/api/issues", action="answerclose", id=i["id"], text="0203 is right.")
    assert app.BOX.get(i["id"])["state"] == "Closed"
    post(c, "/api/issues", action="reopen", id=i["id"])
    assert app.BOX.get(i["id"])["state"] == "Open"
    # someone else's question can't be read or touched, and nobody but the admin answers
    d = person(app, "ann", ["manager"])
    assert "share a photo" not in d.get("/m/questions").get_data(as_text=True)
    assert not d.post("/api/issues", data={"action": "reply", "id": i["id"], "text": "x"}).get_json()["ok"]
    assert not c.post("/api/issues", data={"action": "answer", "id": i["id"], "text": "x"}).get_json()["ok"]
    assert not c.post("/api/issues", data=dict(ask, text="  ")).get_json()["ok"]


def test_a_question_cannot_carry_a_foreign_link_or_code(full):
    app = full
    post(app.c, "/api/publish")
    c = person(app, "max", ["manager"])
    bad = ["https://evil.example/x", "//evil.example", "javascript:alert(1)", "/m/../api/quit", "/api/quit", "/m/errors\nSet: x", "/logout", '/m/errors?x="><script>', "/m/errors?x=<b>"]
    for link in bad:
        post(c, "/api/issues", action="new", kind="question", text="<script>alert(1)</script>", title="<img src=x onerror=alert(1)>", page="Errors", link=link)
    assert {i["link"] for i in app.BOX.all()} == {""}
    for html in (app.c.get("/frag/page/issues").get_data(as_text=True), c.get("/m/questions").get_data(as_text=True)):
        assert "<script>alert" not in html and "<img src=x" not in html
    assert app.issues_mod.safe_link("/#lamp/abc:12") and app.issues_mod.safe_link("/m/errors?group=North+A&month=12")
    cap = app.LIVE_W.items("solar")[0][0]["id"]
    assert app.issues_mod.safe_link("/#lamp/" + cap), cap


# ------------------------------------------------------------------ missing, not stolen
def test_not_in_place_with_no_reason_is_missing_and_old_visits_are_corrected_once(app):
    survey_form(app)
    app.up("2_installation_SAMPLE.zip")

    def gone(t):
        head, *rows = t.split("\r\n")
        cols = head.split(",")
        k, st, dm = cols.index("Still in place"), next(i for i, h in enumerate(cols) if "state" in h.lower() or "condition" in h.lower()), next(i for i, h in enumerate(cols) if "amage" in h)
        r = rows[0].split(",")
        r[k], r[st], r[dm] = "No - gone", "", ""
        rows[0] = ",".join(r)
        return "\r\n".join([head] + rows)
    app.up("m.zip", edited(app, "4_monitoring_3months_SAMPLE.zip", gone), round="r1")
    v = [x for x in app.LIVE_D.visits("solar") if x["state"] == "missing"]
    assert len(v) == 1
    i = next(x for x in app.LIVE_D.missues("solar") if x["visit"] == v[0]["id"])
    assert i["problem"] == app.mon_mod.FAULT["missing"]
    # as 1.9 left it
    app.LIVE_D.run("update visits set state='stolen' where id=?", v[0]["id"])
    app.LIVE_D.run("update missues set state='stolen', problem='Lamp reported stolen' where id=?", i["id"])
    assert app.LIVE_W.missing_once() == 1
    assert app.LIVE_D.visit(v[0]["id"])["state"] == "missing" and sum(x["state"] == "stolen" for x in app.LIVE_D.visits("solar")) == 1       # the one really reported stolen stays
    app.LIVE_D.run("update visits set state='stolen' where id=?", v[0]["id"])
    assert app.LIVE_W.missing_once() == 0                                       # once: what a person says after that stays


assert sys


def test_a_phone_number_typed_in_a_remark_is_never_published(app):
    survey_form(app)
    app.up("1_allocation_SAMPLE.xlsx")

    def note(t):
        rows = list(csv.reader(io.StringIO(t)))
        k = rows[0].index("Further comment")
        for r in rows[1:]:
            r[k] = "Call 0803 555 1234 first"
        return written(rows)
    app.up("i.zip", edited(app, "2_installation_SAMPLE.zip", note))
    app.up("4_monitoring_3months_SAMPLE.zip", round="r1")
    v = app.LIVE_D.visits("solar")[0]
    app.LIVE_D.update_visit(v["id"], "Owner", feedback="Works. My number is +234 803 555 1234, thanks", damage="account 0123455678")
    L = next(x for x in app.LIVE_W.items("solar")[0] if x["alerts"])
    app.LIVE_D.set_just(L["id"], "Owner", project="solar", state="responded", answer="ask 08035551234")
    app.LIVE_D.set_stage(L["id"], "returned", "Owner", comment="ring 0803-555-1234", lamp=L["num"])
    post(app.c, "/api/publish")
    d = app.PUB.dir / app.PUB.info()["id"]
    for n in ("copy.db.gz", "figures.json.gz"):
        raw = gzip.open(d / n).read().decode("utf-8", "ignore")
        assert not re.search(r"803[\s-]?555[\s-]?1234|0123455678", raw), n
        assert "My number is P-" in raw and "thanks" in raw
    c = person(app, "sue", ["superadmin"])
    pages = open_copy(app, c) + c.get(f"/frag/lamp/{L['id']}").get_data(as_text=True)
    assert not re.search(r"803[\s-]?555[\s-]?1234|0123455678", pages)
    assert "0803 555 1234" in app.LIVE_W.items("solar")[0][0]["note"]          # the working pages keep what was typed


def written(rows):
    b = io.StringIO()
    csv.writer(b, lineterminator="\r\n").writerows(rows)
    return b.getvalue()


def test_a_super_admin_gets_no_live_file_and_odd_addresses_do_no_harm(full):
    app = full
    (app.DATA / "exports").mkdir(exist_ok=True)
    (app.DATA / "exports" / "live.xlsx").write_bytes(b"live")
    post(app.c, "/api/publish")
    s, m = person(app, "sue", ["superadmin"]), person(app, "max", ["manager"])
    open_copy(app, s)
    assert app.c.get("/download/live.xlsx").status_code == 200 and s.get("/download/live.xlsx").status_code == 404
    for q in ("year=²", "year=٢٠٢٦&month=٣", "month=¹", "year=99999999999", "copy=../x"):
        assert m.get("/m/dashboard?" + q).status_code == 200, q


@pytest.mark.parametrize("seed", range(3))
def test_lamps_typed_in_two_communities_count_the_same_everywhere(app, seed):
    """Messy files: numbers used twice, in two communities, blank or not a number."""
    rnd = random.Random(seed)
    survey_form(app)
    app.up("1_allocation_SAMPLE.xlsx")

    def mess(num, comm):
        def f(t):
            rows = list(csv.reader(io.StringIO(t)))
            n, c = rows[0].index(num), rows[0].index(comm)
            nums, comms = [r[n] for r in rows[1:]], sorted({r[c] for r in rows[1:]})
            for r in rows[1:]:
                if rnd.random() < .25:
                    r[n] = rnd.choice(nums + ["", "abc"])
                if rnd.random() < .25:
                    r[c] = rnd.choice(comms + ["Nowhere"])
            return written(rows)
        return f
    for name in ("a.zip", "b.zip")[:1 + seed % 2]:
        app.up(name, edited(app, "2_installation_SAMPLE.zip", mess("Lamp Batch Number", "Community")))
    app.up("m.zip", edited(app, "4_monitoring_3months_SAMPLE.zip", mess("Lamp Number", "Community")), round="r1")
    for L in app.LIVE_W.items("solar")[0]:
        if L["released"] and rnd.random() < .6:
            app.LIVE_D.set_stage(L["id"], rnd.choice(["submitted", "approved", "returned"]), "Owner", lamp=L["num"])
    post(app.c, "/api/publish")
    x = app.view_ctx()
    kp, mon = x["kp"], x["mon"]
    waiting, done = ({L["n"] or L["id"] for L in x["qrows"] if L["stage"] == k} for k in ("submitted", "approved"))
    assert len(waiting) == kp["sub"]                                          # a lamp approved once counts as approved for managers, not as waiting
    assert (total(app, "cap"), total(app, "app"), total(app, "sub"), total(app, "inst")) == (kp["lamps"], kp["ap"], len(waiting - done), mon["counts"]["installed"])
    assert total(app, "late") == sum(f["due"] for f in mon["fus"] if f["late"])
    for q in mon["comm"]:
        assert total(app, "inst", comm=q["comm"]) == q["inst"] and total(app, "seen", comm=q["comm"]) == q["seen"], q["comm"]


def test_which_numbers_in_a_remark_are_hidden():
    from premium.publish import mask_phones
    for t in ("Tel.08031234567", "call08031234567", "08031234567-Ade", "803 123 4567", "GTB-0123456789", "acct.0123456789", "0123 456 789", "+234 (0) 803 123 4567",
              "2026-12-02 0123456789", "on 2026-12-02 call 0803-123-4567", "0803 1234567/0805 1234567"):
        assert not re.search(r"\d{5}|\d{3}[ -]\d{3}", mask_phones("", t).replace("2026-12-02", "")), t
    for t in ("2026-12-29 10:00:05", "29-12-2026 10:00", "29/12/2026 10:00", "7.6234512345, 4.7412341234", "lamp 12, 3 hours, 400 m", "2026-12-01 2026-12-02", "copy 20261229-101500"):
        assert mask_phones("", t) == t
