"""Quality check, 28 Dec 2026: one test for each mistake found when the figures were counted again from the source files.

Everything here is made up (tools/make_demo.py and rows typed below). No project data.
"""
import csv
import gzip
import importlib
import io
import json
import os
import re
import sys
import time
import zipfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import openpyxl
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_demo  # noqa: E402
from premium import field, monitor  # noqa: E402
from solar import allocation  # noqa: E402

HEAD = ["Farmer Group", "New Assigned Community", "Old Assigned Community", "State(LGA)", "Status",
        "Lamps Allocated Based on Total farmer", "Lamps Allocated Based on Total Assigned Premium"]
INSTALL, SURVEY = "2_installation_SAMPLE.zip", "4_monitoring_3months_SAMPLE.zip"


def sheet(*rows):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(list(r))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def load(*rows):
    return allocation.load("a.xlsx", sheet(HEAD, *rows))


# ---------------------------------------------------------------- the allocation sheet
def test_total_rows_are_not_communities():
    comms, info = load(["North", "Ade", "", "", "", 5, 4], ["", "North Total", "", "", "", 5, 4], ["South", "Bola", "", "", "", 5, 6],
                       ["", "South total:", "", "", "", 5, 6], ["", "Grand Total", "", "", "", 10, 10], ["", "TOTAL", "", "", "", 10, 10])
    assert [c.name for c in comms] == ["Ade", "Bola"] and info["lamps"] == 10
    assert info["total_rows"] == 4 and not info["notes"]                      # the sheet's own grand total agrees


def test_total_rows_in_other_words_and_a_place_called_total():
    A, B = ["North", "Ade", "", "Kano", "Active", 5, 4], ["North", "Ajegunle Total", "", "Kano", "Active", 5, 6]
    for word in ("TOTAL LAMPS", "Total North", "Grand-Total", "TOTAL:-", "Total = 10", "Total (North)", "Sum", "Subtotal"):
        comms, info = load(A, B, ["", word, "", "", "", 10, 10])
        assert [c.name for c in comms] == ["Ade", "Ajegunle Total"] and info["total_rows"] == 1 and not info["notes"], word
    comms, info = load(["", "Total", "", "", "", 10, 10], A, B)                 # a total on top of the list
    assert info["lamps"] == 10 and not info["notes"]
    assert load(["North", "Ade", "", "Kano", "Active", 5, float("inf")])[1]["lamps"] == 0


def test_a_total_that_does_not_add_up_is_said():
    _, info = load(["North", "Ade", "", "", "", 5, 4], ["North", "Bola", "", "", "", 5, 6], ["", "Grand Total", "", "", "", 12, 12])
    assert info["lamps"] == 10 and any("12" in n and "10" in n for n in info["notes"])


def test_rows_left_out_or_unreadable_are_said():
    comms, info = load(["North", "Ade", "", "", "", 5, 4], ["South", "Ade", "", "", "", 5, 6], ["North", "Bola", "", "", "", 5, -3],
                       ["North", "Chi", "", "", "", 5, "seven"], ["North", "Dayo", "", "", "", 5, None])
    text = " ".join(info["notes"])
    assert info["lamps"] == 4 and all(c.lamps >= 0 for c in comms)
    assert "Ade" in text and "6 lamps" in text                                # the second Ade row and what it held
    assert "Bola" in text and "Chi" in text and "Dayo" in text                # no usable number of lamps


def test_the_lga_is_not_the_buying_agent():
    comms, _ = allocation.load("a.xlsx", sheet(["Farmer Group", "New Assigned Community", "LBA name", "State(LGA)", "Lamps Allocated Based on Total Assigned Premium"],
                                               ["North", "Ade", "Agent One Ltd", "Kano(Sample East)", 4], ["North", "Bola", "Agent Two Ltd", "Ekiti", 4]))
    assert [(c.state_name, c.lga) for c in comms] == [("Kano", "Sample East"), ("Ekiti", "")]


# ---------------------------------------------------------------- words read the wrong way round
@pytest.mark.parametrize("text,want", [
    ("Working", "working"), ("Not working", "faulty"), ("No damage", ""), ("Not damaged", ""), ("Working, not broken", "working"),
    ("Not stolen", ""), ("No theft", ""), ("Not good", "faulty"), ("Not ok", "faulty"), ("Works well", "working"), ("In the office", ""),
    ("Unbroken", ""), ("Not dim, working", "working"), ("Damaged", "damaged"), ("Broken panel", "damaged"), ("Stolen", "stolen"),
    ("Removed", "removed"), ("Dim", "dim"), ("Battery weak", "dim"), ("Good - Lights up at night", "working"),
    ("Poor - One day on, one day off", "faulty"), ("Bad - Not working", "faulty"), ("None", ""), ("", ""), ("It does not work", "faulty"),
    ("Not working, panel broken", "damaged"), ("doesnt work", "faulty"), ("It doesn\u2019t work", "faulty"), ("dont work at all", "faulty"),
    ("It has refused to work", "faulty"), ("hardly works", "faulty"), ("Needs repair work", "faulty"), ("Not working stolen", "stolen"),
    ("Not working damaged", "damaged"), ("not working and stolen", "stolen"), ("No light damaged panel", "damaged"), ("no light bad battery", "faulty"),
    ("No light", "faulty"), ("Dims after midnight", "dim"), ("dimly lit", "dim"), ("battery is getting weaker", "dim"),
    ("No sign of damage", ""), ("Nothing is broken", ""), ("Nobody removed it", ""), ("They stole it", "stolen"), ("No damage or theft", ""),
    ("goes off in the morning, working well", "working"), ("It works but not well", "faulty"), ("Was not working, now it is good", "working"),
    ("Was good, now broken", "damaged"), ("It is not working now", "faulty"), ("Not faulty", ""), ("Stopped working", "faulty"),
    ("The work was done last week", ""), ("not in good condition", "faulty"), ("in good condition", "working"), ("never worked", "faulty"),
    ("It is not coming on", "faulty"), ("Lamp no dey work", "faulty"), ("battery is dead", "faulty"), ("sometimes it works, sometimes not", "faulty")])
def test_lamp_state_words(text, want):
    assert monitor.state_of(text) == want


@pytest.mark.parametrize("text,want", [("Yes", "yes"), ("No - gone", "gone"), ("Moved", "moved"), ("Not moved", "yes"), ("Never moved", "yes"),
                                       ("Not gone", "yes"), ("Still missing", "gone"), ("Yes, moved", "moved"), ("Not there", "gone"), ("", ""),
                                       ("Yes but battery missing", "yes"), ("Yes, but the panel was stolen", "yes"), ("Yes, nothing missing", "yes"),
                                       ("Yes but it was stolen", "gone"), ("Yeah", "yes"), ("Yep", "yes"), ("None", "gone"), ("Nope", "gone"),
                                       ("Not removed", "yes"), ("No problem, it is there", "yes"), ("No, stolen", "gone"), ("No it was stolen", "gone"),
                                       ("No, moved to the school", "moved"), ("It is no longer there", "gone"), ("Still there", "yes"), ("No", "gone")])
def test_still_in_place_words(text, want):
    assert monitor.still_of(text) == want


def test_hours_uses_and_feedback_words():
    assert [monitor.hours_of(x) for x in ("6", "6.5 hours", "0", "200", "-3", "6pm to 6am", "")] == [6, 6.5, 0, None, None, None, None]
    assert [monitor.hours_of(x) for x in ("12hrs (7pm-7am)", "10 hours, from 7pm", "19:00 to 06:00", "about 8", "30 hours")] == [12, 10, None, 8, None]
    assert monitor.uses_of("Already used for light at home") == ["Home lighting"]
    assert monitor.uses_of("Children read at night") == ["Children studying"]
    assert monitor.uses_of("No security") == []
    assert "Thanks" not in field.themes("The light is not good") and "Thanks" in field.themes("Very good, thank you")


# ---------------------------------------------------------------- the same number on every page
@pytest.fixture()
def app(tmp_path_factory, monkeypatch):
    pytest.importorskip("flask")
    monkeypatch.setenv("SOLAR_DATA", str(tmp_path_factory.mktemp("quality")))
    monkeypatch.setenv("SOLAR_NO_OPEN", "1")
    sys.modules.pop("app", None)
    A = importlib.import_module("app")
    A.demo = make_demo.main(tmp_path_factory.mktemp("demo"))
    c = A.c = A.app.test_client()
    c.post("/setup", data={"display_name": "Owner", "username": "owner", "password": "pass-word-1", "password2": "pass-word-1"})

    def up(name, data=None, release=True, **form):
        form["file"] = (io.BytesIO(data if data is not None else (A.demo / name).read_bytes()), name)
        j = c.post("/api/upload", data=form, content_type="multipart/form-data").get_json()
        assert j["ok"], j
        while A.W.job()["running"]:
            time.sleep(0.05)
        u = max(A.S.uploads(active=False), key=lambda x: x["id"])
        if release and not A.D.upx(u["id"])["released"]:
            c.post(f"/api/upload/{u['id']}/release", data={"force": "1"})
        return j["toast"], u["id"]
    A.up = up
    A.view_ctx = lambda: A.view.build(A.W, "x")
    yield A
    A.S.db.close()
    for h in list(A.log.handlers):                  # the next app started in this run writes its own log
        A.log.removeHandler(h)
        h.close()
    sys.modules.pop("app", None)


def survey_form(app):
    app.c.post("/api/template", data={"project": "solar", "purpose": "monitoring",
                                      "file": (io.BytesIO((app.demo / "3_monitoring_template_SAMPLE.swmt").read_bytes()), "mon.swmt")},
               content_type="multipart/form-data")


def edited(app, name, fn):
    """A sample zip with its layer CSV changed by fn(text)."""
    z = zipfile.ZipFile(app.demo / name)
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as out:
        for n in z.namelist():
            d = z.read(n)
            out.writestr(n, fn(d.decode()).encode() if n.endswith(".csv") and "POINTS" not in n else d)
    return b.getvalue()


def records(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    n = next(n for n in z.namelist() if n.endswith(".csv") and "POINTS" not in n)
    return list(csv.DictReader(io.StringIO(z.read(n).decode())))


def test_captured_is_the_same_on_every_page_and_matches_the_files(app):
    app.up("1_allocation_SAMPLE.xlsx")
    _, uid = app.up(INSTALL, release=False)
    rows = records((app.demo / INSTALL).read_bytes())                          # counted without the app's own reader
    want = {k: len({int(r["Lamp Batch Number"]) for r in rows if r["Community"] == k}) for k in {r["Community"] for r in rows}}
    assert len(rows) == 33 and sum(want.values()) == 32                        # one lamp was captured twice
    for released in (False, True):
        if released:
            app.c.post(f"/api/upload/{uid}/release", data={"force": "1"})
        x = app.view_ctx()
        assert x["kp"]["lamps"] == 32
        assert {c["comm"]: c["cap"] for c in x["comms"]} == want
        assert sum(g["cap"] for g in x["groups"]) == 32
        assert x["pending"] == []                                              # nothing is "not captured yet"
        if released:
            assert dict((label, n) for label, n, _ in x["funnel"])["Sent to review"] == 32
            ws = openpyxl.load_workbook(io.BytesIO(app.c.get("/download/report/inst.xlsx").data))["Summary"]
            assert {r[0]: r[2] for r in ws.iter_rows(min_row=5, values_only=True)} == want                      # the Excel report too
            assert sum(r["lamps"] for r in app.people.groups(app.W.items("solar")[0], app.W.workspace("solar")["comms"])) == 32


def test_a_lamp_captured_twice_does_not_hide_a_missing_one(app):
    """As in the requirements document: 7 allocated, 7 records, 6 lamps, so 1 is still pending."""
    app.up("1_allocation_SAMPLE.xlsx")
    app.up("one_missing.zip", edited(app, INSTALL, lambda t: "\r\n".join(ln for ln in t.split("\r\n") if ",0112," not in ln)))
    x = app.view_ctx()
    c = next(c for c in x["comms"] if c["comm"] == "Riverside")
    assert (c["alloc"], c["cap"], len(c["pend"])) == (12, 11, 1)


def test_lamps_outside_the_allocation_do_not_raise_coverage(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up("elsewhere.zip", edited(app, INSTALL, lambda t: t.replace(",Palm Grove,", ",Somewhere Else,")))
    x = app.view_ctx()
    assert x["kp"]["alloc"] == 32 == sum(g["alloc"] for g in x["groups"]) == sum(c["alloc"] for c in x["comms"])
    assert x["kp"]["covered"] == 22 and x["kp"]["cov"] == 69 and x["kp"]["extra"] == 10 and len(x["pending"]) == 10


def test_an_approved_lamp_counts_once(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    two = [L for L in app.W.items("solar")[0] if L["n"] == 105]
    assert len(two) == 2

    def shown():
        items, _ = app.solar_mon()
        s = field.month_summary("2027-02", items, app.D.visits("solar"), [], {})
        return app.view_ctx()["kp"]["ap"], s["approved"]
    for L in two:
        app.c.post("/api/stage", data={"cap": L["id"], "stage": "approved", "force": "1"})
    assert shown() == (1, 1)
    app.c.post("/api/stage", data={"cap": two[0]["id"], "stage": "returned", "force": "1"})
    assert shown() == (1, 1)                                                   # its second record is still approved


# ---------------------------------------------------------------- monitoring visits
def test_visits_count_once_and_leave_with_their_file(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    survey_form(app)
    _, uid = app.up(SURVEY, kind="monitoring", round="r1")

    def counts():
        items, mon = app.solar_mon()
        s = field.month_summary("2027-02", items, app.D.visits("solar"), [], {})
        return mon["counts"]["r1"]["seen"], s["visits_month"], field.feedback_summary(app.D.visits("solar"), mon["by_num"])["visits"]
    n = len(records((app.demo / SURVEY).read_bytes()))
    assert counts() == (n, n, n) == (14, 14, 14)
    toast, _ = app.up("again.zip", edited(app, SURVEY, lambda t: t + "\r\n"), kind="monitoring", round="r1")     # the same export, zipped again
    assert counts() == (n, n, n) and "already" in toast
    app.c.post(f"/api/upload/{uid}/aside")
    assert counts() == (n, n, n)                                               # the second copy still holds them
    for u in app.W.uploads("solar"):
        if u.get("purpose") == "monitoring":
            app.c.post(f"/api/upload/{u['id']}/aside")
    assert counts() == (0, 0, 0)
    app.up(SURVEY, kind="monitoring", round="r1")
    assert counts() == (n, n, n)
    # a visit to a lamp nobody installed is left out of every count, and the page says so
    app.up("unknown.zip", edited(app, SURVEY, lambda t: t.replace(",0101,", ",0319,")), kind="monitoring", round="r2")
    items, mon = app.solar_mon()
    assert [v["lamp"] for v in mon["unknown"]] == ["319"]
    assert "319" in re.sub(r"<script.*?</script>", "", app.c.get("/").get_data(as_text=True), flags=re.S)


def test_impossible_install_dates_are_refused(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    soon = (date.today() + timedelta(days=30)).isoformat()
    toast, _ = app.up("dates.xlsx", sheet(["Lamp number", "Date installed"], ["0101", "2206-01-01"], ["0102", "01/01/1900"], ["0103", 5],
                                          ["0104", "31/02/2026"], ["0105", soon], ["0106", "2026-11-25"], ["Total", 6]), kind="install_dates")
    assert set(app.D.install_dates("solar")) == {"106"} and "Date installed set for 1 lamps" in toast and "4 impossible" in toast
    r = app.c.post("/api/install", data={"project": "solar", "lamp": "101", "day": soon})
    assert r.status_code == 400 and "101" not in app.D.install_dates("solar")


# ---------------------------------------------------------------- safety
def test_a_blank_or_unknown_role_opens_nothing(app):
    c = app.c
    c.post("/api/users", data={"action": "add", "username": "bea", "roles": "viewer", "password": "first-pass-1", "password2": "first-pass-1"})
    v = app.app.test_client()
    v.post("/login", data={"username": "bea", "password": "first-pass-1"})
    v.post("/password", data={"current": "first-pass-1", "new": "bea-own-pass", "new2": "bea-own-pass"})
    assert v.get("/").status_code == 200
    for role in ("", "auditor", None):
        app.S.db.execute("update users set role=?, roles=? where username='bea'", (role, json.dumps([role])))
        app.S.db.commit()
        assert v.get("/").status_code == 403 and v.get("/frag/page/users").status_code == 403 and v.get("/download/status.csv").status_code == 403
        assert v.post("/api/missue", data={"lamp": "1"}).status_code == 403
        assert not app.D.missues("solar")
        assert v.get("/close").status_code == 200                              # signing out still works
    assert c.get("/").status_code == 200


def test_file_names_are_shown_as_text(app):
    app.up("<img src=x onerror=alert(1)>.zip", (app.demo / INSTALL).read_bytes(), release=False)
    html = re.sub(r"<script.*?</script>", "", app.c.get("/").get_data(as_text=True), flags=re.S)
    assert "<img src=x" not in html and "&lt;img src=x" in html
    from pathlib import PureWindowsPath
    from solar.store import disk_name
    assert not set(PureWindowsPath(app.S.uploads()[0]["path"]).name) & set('<>:"|?*') and disk_name("North_Hilltop_2026-11-25.zip") == "North_Hilltop_2026-11-25.zip"


def test_the_team_folder_cannot_write_outside_the_templates_folder(app, tmp_path):
    from premium import team
    shared = tmp_path / "OneDrive"
    shared.mkdir()
    assert app.c.post("/api/team/connect", data={"folder": str(shared), "device": "owner-pc"}).get_json()["ok"]
    d = shared / team.TEAM_DIR / "devices" / "other"
    (d / "templates" / "x").mkdir(parents=True)
    (d / "templates" / "x" / "planted.py").write_text("x = 1")
    (d / "templates" / "x" / "planted.swmt").write_text("x")
    (d / "outside.swmt").write_text("x")
    target = tmp_path / "program"
    target.mkdir()
    rel = os.path.relpath(target, app.DATA / "templates")
    base = dict(name="n", purpose="installation", at="x")
    pay = dict(device="other", at="x", uploads=[], tables={}, templates=[
        dict(base, project=rel, version="1", file="x/planted.py"), dict(base, project=rel, version="2", file="x/planted.swmt"),
        dict(base, project="solar", version="3", file="x/planted.py"), dict(base, project="solar", version="4", file="../outside.swmt")])
    with gzip.open(d / "work.json.gz", "wt", encoding="utf-8") as f:
        json.dump(pay, f)
    app.c.post("/api/team/sync")
    assert not list(target.iterdir()) and not list((app.DATA / "templates").rglob("planted.py")) and not list((app.DATA / "templates").rglob("outside*"))
    assert Counter(t["version"] for t in app.D.templates("solar")) == Counter()


# ---------------------------------------------------------------- found by the second check of these fixes
def test_repairs_leave_with_their_file_and_do_not_come_back_closed(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    survey_form(app)
    _, uid = app.up(SURVEY, kind="monitoring")
    first = app.D.missues("solar")
    assert first
    app.D.run("update uploads set active=0 where id=?", uid)
    assert app.D.missues("solar") == [] and app.D.visits("solar") == []
    app.D.run("update uploads set active=1 where id=?", uid)
    for i in first:
        app.D.move_missue(i["id"], "Closed", "x")
    app.up("again_" + SURVEY, edited(app, SURVEY, lambda t: t + "\n"), kind="monitoring")
    assert [i["stage"] for i in app.D.missues("solar")] == ["Closed"] * len(first)


def test_visits_with_no_time_count_once_and_keep_their_repairs(app):
    app.up(INSTALL)
    survey_form(app)

    def no_time(text):
        rows = list(csv.DictReader(io.StringIO(text)))
        b = io.StringIO()
        w = csv.DictWriter(b, list(rows[0]))
        w.writeheader()
        w.writerows([{k: "" if k in ("Time", "Start Time") else v for k, v in r.items()} for r in rows])
        return b.getvalue()
    app.up("a.zip", edited(app, SURVEY, no_time), kind="monitoring", round="r1")
    n = len(app.D.missues("solar"))
    app.up("b.zip", edited(app, SURVEY, lambda t: no_time(t) + "\n"), kind="monitoring", round="r1")
    assert len(app.D.visits("solar")) == 14 and len(app.D.missues("solar")) == n == 4


def test_a_file_sent_again_under_another_round_corrects_the_round(app):
    app.up(INSTALL)
    survey_form(app)
    app.up(SURVEY, kind="monitoring", round="r1")
    n = len(app.D.visits("solar"))
    app.up("again_" + SURVEY, edited(app, SURVEY, lambda t: t + "\n"), kind="monitoring", round="r2")
    vs = app.D.visits("solar")
    assert len(vs) == n == 14 and {v["round"] for v in vs} == {"r2"}


def test_a_lamp_captured_twice_counts_once_on_the_other_pages_too(app):
    from premium import insight, people
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    items, _ = app.W.items("solar")
    twice = [L for L in items if sum(x["n"] == L["n"] for x in items) > 1]
    for L in twice:
        app.D.set_stage(L["id"], "approved", "x")
    items, _ = app.W.items("solar")
    assert len(twice) == 2 and app.view_ctx()["kp"]["ap"] == 1
    rows = insight.status_rows(items, [], None, {})
    assert len(rows) == 32 and sum(r[8] == insight.STATUS_DEFAULT["approved"] for r in rows) == 1
    cards = people.scorecard(items, {}, [])["cards"]
    assert {c["fa"]: c["lamps"] for c in cards} == {t["fa"]: t["lamps"] for t in people.trainers(items)}
    page = app.c.get(f"/frag/lamp/{twice[0]['id']}").get_data(as_text=True)
    assert "12 of 12" in page and "13 of 12" not in page


def test_home_agrees_with_itself_while_a_file_is_at_the_upload_check(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL, release=False)
    V = app.view_ctx()
    assert V["kp"]["flag"] == 0 and sum(g["flag"] for g in V["groups"]) == 0 and sum(c["flag"] for c in V["comms"]) == 0
    assert sum(g["cap"] for g in V["groups"]) == V["kp"]["lamps"] == 32
    survey_form(app)
    app.up(SURVEY, kind="monitoring")
    page = app.c.get("/").get_data(as_text=True)
    assert "14 visits are not in these counts yet" in page and "no installation record" not in page


def test_a_number_typed_in_two_communities_counts_in_one(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    items, _ = app.W.items("solar")
    a = next(L for L in items if L["comm"] == "Riverside" and L["num"].endswith("101"))
    b = next(L for L in items if L["comm"] != "Riverside")
    app.D.run("insert or replace into corrections(cap,field,value,by,at) values(?,?,?,?,?)", b["id"], "lamp", a["num"], "x", "2026-12-01T10:00")
    V = app.view_ctx()
    assert V["kp"]["lamps"] == 31 == sum(c["cap"] for c in V["comms"]) == sum(g["cap"] for g in V["groups"])
    assert V["kp"]["covered"] == 31 and len(V["pending"]) == 1
    ws = openpyxl.load_workbook(io.BytesIO(app.c.get("/download/report/inst.xlsx").data))["Summary"]
    assert sum(r[2] for r in ws.iter_rows(min_row=5, values_only=True)) == 31


def test_an_impossible_date_saved_before_is_not_used(app):
    app.D.set_install("solar", "101", date(2206, 1, 1), "x")
    app.D.set_install("solar", "102", date(2026, 11, 24), "x")
    assert set(app.D.install_dates("solar")) == {"102"}


def test_a_role_in_capitals_still_works(app):
    app.S.db.execute("update users set roles=null, role=' Admin '")
    app.S.db.commit()
    assert app.c.get("/").status_code == 200 and app.U.count(active_admins=True) == 1


def test_two_lamps_on_one_spot_and_a_lamp_that_never_worked_are_flagged(app):
    app.up("1_allocation_SAMPLE.xlsx")

    def same(t):
        rows = list(csv.reader(io.StringIO(t)))
        h = rows[0]
        la, lo, cond = h.index("Latitude"), h.index("Longitude"), h.index("Lamp current condition - Farmer feedback and self evaluation")
        rows[2][la], rows[2][lo] = rows[1][la], rows[1][lo]
        rows[3][cond] = "Bad - Not working"
        b = io.StringIO()
        csv.writer(b, lineterminator="\r\n").writerows(rows)
        return b.getvalue()
    app.up("s.zip", edited(app, INSTALL, same))
    codes = Counter(a["code"] for L in app.W.items("solar")[0] for a in L["alerts"])
    assert codes["pin_same_spot"] >= 2 and codes["lamp_condition_bad"] >= 1


def test_final_approval_needs_the_flags_decided_and_the_lamp_submitted(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up(INSTALL)
    items = app.W.items("solar")[0]
    flagged, clean = next(L for L in items if L["alerts"]), next(L for L in items if not L["alerts"])
    for L, stage in ((flagged, "submitted"), (flagged, "approved"), (clean, "approved")):
        r = app.c.post("/api/stage", data={"cap": L["id"], "stage": stage}).get_json()
        assert not r["ok"], (L["num"], stage)
    assert not app.D.stages()
    assert app.c.post("/api/stage", data={"cap": clean["id"], "stage": "submitted"}).get_json()["ok"]
    assert app.c.post("/api/stage", data={"cap": clean["id"], "stage": "approved"}).get_json()["ok"]
