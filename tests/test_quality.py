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
    comms, info = load(["Unity", "Ade", "", "", "", 5, 4], ["", "Unity Total", "", "", "", 5, 4], ["Empire", "Bola", "", "", "", 5, 6],
                       ["", "Empire total:", "", "", "", 5, 6], ["", "Grand Total", "", "", "", 10, 10], ["", "TOTAL", "", "", "", 10, 10])
    assert [c.name for c in comms] == ["Ade", "Bola"] and info["lamps"] == 10
    assert info["total_rows"] == 4 and not info["notes"]                      # the sheet's own grand total agrees


def test_a_total_that_does_not_add_up_is_said():
    _, info = load(["Unity", "Ade", "", "", "", 5, 4], ["Unity", "Bola", "", "", "", 5, 6], ["", "Grand Total", "", "", "", 12, 12])
    assert info["lamps"] == 10 and any("12" in n and "10" in n for n in info["notes"])


def test_rows_left_out_or_unreadable_are_said():
    comms, info = load(["Unity", "Ade", "", "", "", 5, 4], ["Empire", "Ade", "", "", "", 5, 6], ["Unity", "Bola", "", "", "", 5, -3],
                       ["Unity", "Chi", "", "", "", 5, "seven"], ["Unity", "Dayo", "", "", "", 5, None])
    text = " ".join(info["notes"])
    assert info["lamps"] == 4 and all(c.lamps >= 0 for c in comms)
    assert "Ade" in text and "6 lamps" in text                                # the second Ade row and what it held
    assert "Bola" in text and "Chi" in text and "Dayo" in text                # no usable number of lamps


def test_the_lga_is_not_the_buying_agent():
    comms, _ = allocation.load("a.xlsx", sheet(["Farmer Group", "New Assigned Community", "LBA name", "State(LGA)", "Lamps Allocated Based on Total Assigned Premium"],
                                               ["Unity", "Ade", "Agent One Ltd", "Osun(Ilesha East)", 4], ["Unity", "Bola", "Agent Two Ltd", "Ekiti", 4]))
    assert [(c.state_name, c.lga) for c in comms] == [("Osun", "Ilesha East"), ("Ekiti", "")]


# ---------------------------------------------------------------- words read the wrong way round
@pytest.mark.parametrize("text,want", [
    ("Working", "working"), ("Not working", "faulty"), ("No damage", ""), ("Not damaged", ""), ("Working, not broken", "working"),
    ("Not stolen", ""), ("No theft", ""), ("Not good", "faulty"), ("Not ok", "faulty"), ("Works well", "working"), ("In the office", ""),
    ("Unbroken", ""), ("Not dim, working", "working"), ("Damaged", "damaged"), ("Broken panel", "damaged"), ("Stolen", "stolen"),
    ("Removed", "removed"), ("Dim", "dim"), ("Battery weak", "dim"), ("Good - Lights up at night", "working"),
    ("Poor - One day on, one day off", "faulty"), ("Bad - Not working", "faulty"), ("None", ""), ("", ""), ("It does not work", "faulty"),
    ("Not working, panel broken", "damaged")])
def test_lamp_state_words(text, want):
    assert monitor.state_of(text) == want


@pytest.mark.parametrize("text,want", [("Yes", "yes"), ("No - gone", "gone"), ("Moved", "moved"), ("Not moved", "yes"), ("Never moved", "yes"),
                                       ("Not gone", "yes"), ("Still missing", "gone"), ("Yes, moved", "moved"), ("Not there", "gone"), ("", "")])
def test_still_in_place_words(text, want):
    assert monitor.still_of(text) == want


def test_hours_uses_and_feedback_words():
    assert [monitor.hours_of(x) for x in ("6", "6.5 hours", "0", "200", "-3", "6pm to 6am", "")] == [6, 6.5, 0, None, None, None, None]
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
    sys.modules.pop("app", None)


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
    c = next(c for c in x["comms"] if c["comm"] == "Iloko")
    assert (c["alloc"], c["cap"], len(c["pend"])) == (12, 11, 1)


def test_lamps_outside_the_allocation_do_not_raise_coverage(app):
    app.up("1_allocation_SAMPLE.xlsx")
    app.up("elsewhere.zip", edited(app, INSTALL, lambda t: t.replace(",Esa-Oke,", ",Somewhere Else,")))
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
    app.c.post("/api/template", data={"project": "solar", "purpose": "monitoring",
                                      "file": (io.BytesIO((app.demo / "3_monitoring_template_SAMPLE.swmt").read_bytes()), "mon.swmt")},
               content_type="multipart/form-data")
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
    c.post("/api/users", data={"action": "add", "username": "bea", "role": "viewer", "password": "first-pass-1", "password2": "first-pass-1"})
    v = app.app.test_client()
    v.post("/login", data={"username": "bea", "password": "first-pass-1"})
    v.post("/password", data={"current": "first-pass-1", "new": "bea-own-pass", "new2": "bea-own-pass"})
    assert v.get("/").status_code == 200
    for role in ("", "auditor", None):
        app.S.db.execute("update users set role=? where username='bea'", (role,))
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
