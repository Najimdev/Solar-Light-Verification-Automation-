"""Premium Project: the engine on the sample files, then every page and action through the app."""
import importlib
import io
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import make_demo  # noqa: E402


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make_demo.main(tmp_path_factory.mktemp("demo"))


# ---------------------------------------------------------------- engine, no web server needed
def test_engine_on_sample_files(demo, tmp_path):
    from solar import allocation, ingest, store, template
    from solar.places import Places
    from premium import db as dbm, view
    from premium.work import Work
    (tmp_path / "exports").mkdir()
    S = store.Store(tmp_path)
    D = dbm.DB(S)
    W = Work(S, D, Places(tmp_path), tmp_path, "Tester")
    d = (demo / "1_allocation_SAMPLE.xlsx").read_bytes()
    comms, info = allocation.load("a.xlsx", d)
    assert info["communities"] == 3 and info["lamps"] == 32
    uid, _ = S.add_upload("a.xlsx", d, "allocation", "T")
    S.set_active(uid, True, "T")
    D.set_upx(uid, project="solar", purpose="allocation", released=1)
    d = (demo / "2_installation_SAMPLE.zip").read_bytes()
    ex, _ = ingest.read_upload("i.zip", d, W.templates("solar"))
    assert [e.accepted for e in ex] == [True]
    uid, _ = S.add_upload("i.zip", d, "swmaps", "T")
    D.set_upx(uid, project="solar", purpose="installation", released=0)
    W.invalidate()
    items, _ = W.items("solar")
    assert len(items) == 33 and not any(L["released"] for L in items)       # held at the upload check until released
    D.set_upx(uid, released=1)
    W.invalidate()
    items, _ = W.items("solar")
    codes = {a["code"] for L in items for a in L["alerts"]}
    assert {"lamp_twice", "pin_far", "photo_same_file", "photo_missing"} <= codes
    assert not codes & {"pin_weak", "capture_too_quick", "travel_impossible", "place_not_near"}   # extra checks are off by default (1.9)
    W.save_settings("solar", {"chk_gps": True})
    W.invalidate()
    assert "pin_weak" in {a["code"] for L in W.items("solar")[0] for a in L["alerts"]}             # and come back when switched on
    W.save_settings("solar", {"chk_gps": False})
    W.invalidate()
    assert "photo_different_style" not in codes                              # sample photos are all alike in format
    dest = W.template_dir("solar") / "m.swmt"
    dest.write_bytes((demo / "3_monitoring_template_SAMPLE.swmt").read_bytes())
    t = template.load(dest)
    D.run("insert into templates(project,purpose,name,version,path,at) values(?,?,?,?,?,?)", "solar", "monitoring", t.name, t.version, str(dest), "2026-12-19")
    d = (demo / "4_monitoring_3months_SAMPLE.zip").read_bytes()
    uid2, _ = S.add_upload("m.zip", d, "swmaps", "T")
    D.set_upx(uid2, project="solar", purpose="monitoring", round="r1", released=1)
    n, problems = W.ingest_monitoring("solar", next(x for x in S.uploads() if x["id"] == uid2), "r1", "T")
    assert n == 14 and not problems
    W.invalidate()
    ctx = view.build(W, "Tester")
    c = ctx["mon"]["counts"]["r1"]
    assert c["seen"] == 14 and c["working"] == 10 and c["stolen"] == 1
    assert any(i["state"] in ("stolen", "damaged", "faulty", "dim") for i in ctx["mon"]["issues"])     # repairs opened by themselves


def test_survey_columns_skip_swmaps_own_columns():
    from premium import monitor
    class Ex:
        headers = ["Satellites in Use", "Lamp Number", "Use case"]
        rows = [{"Satellites in Use": "22", "Lamp Number": "101", "Use case": "Home lighting"}]
    col = monitor.columns(Ex, {})
    assert col["uses"] == "Use case" and col["lamp_number"] == "Lamp Number"


def test_mail_uses_the_premium_design():
    from premium import mail
    subject, plain, rich = mail.followup("Solar Light", "Tester", "Kemi Adebayo", "Iloko", "UNITY", "Round 1: 3 months after",
                                         [["0103", "Ada Bello", "Dim", "3 Mar 2027"]], 5, 12, "3 Mar 2027", "Friday 26 Feb")
    assert "Iloko" in subject and "<table" in rich and "M&amp;E team, Solar Light" in rich and "still needs its visit" in plain


# ---------------------------------------------------------------- the app itself (needs flask)
def has_cookie(c, name):
    """The test client holds this cookie (real Flask's client, or the stand-in used where Flask can't be installed)."""
    if hasattr(c, "get_cookie"):
        return c.get_cookie(name) is not None
    return name in getattr(c, "jar", {})


@pytest.fixture(scope="module")
def client(demo, tmp_path_factory):
    pytest.importorskip("flask")
    os.environ["SOLAR_DATA"] = str(tmp_path_factory.mktemp("data"))
    os.environ["SOLAR_NO_OPEN"] = "1"
    sys.modules.pop("app", None)
    app = importlib.import_module("app")
    c = app.app.test_client()
    assert c.get("/").headers.get("Location") == "/setup"                   # no logins yet: make the first admin
    r = c.post("/setup", data={"display_name": "Test Reviewer", "username": "tester", "password": "pass-word-1", "password2": "pass-word-1"})
    assert r.status_code == 302 and has_cookie(c, "pp_session")

    def up(path, **form):
        data = dict(form)
        data["file"] = (io.BytesIO(Path(path).read_bytes()), Path(path).name)
        r = c.post("/api/upload" if not form.get("_url") else form.pop("_url"), data=data, content_type="multipart/form-data")
        return r
    c.up = up
    c.mod = app
    return c


def ok(r):
    assert r.status_code == 200, r.data[:300]
    j = r.get_json()
    assert j["ok"], j
    return j


def test_empty_app_shows_every_page(client):
    r = client.get("/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    for pid in client.mod.view.PAGES:
        if pid in ("final", "whatsnew"):
            continue
        assert f'id="p-{pid}"' in html, pid


def test_full_flow(client, demo):
    c = client
    ok(c.up(demo / "1_allocation_SAMPLE.xlsx"))
    j = ok(c.up(demo / "2_installation_SAMPLE.zip"))
    assert "upload check" in j["toast"]
    up = [u for u in c.mod.W.uploads("solar") if u["kind"] == "swmaps"][0]
    ok(c.post(f"/api/upload/{up['id']}/release", data={"force": "1"}))
    r = c.post("/api/template", data={"project": "solar", "purpose": "monitoring",
                                      "file": (io.BytesIO((demo / "3_monitoring_template_SAMPLE.swmt").read_bytes()), "mon.swmt")},
               content_type="multipart/form-data")
    ok(r)
    j = ok(c.up(demo / "4_monitoring_3months_SAMPLE.zip", kind="monitoring", round="r1"))
    assert "14 monitoring visits" in j["toast"]
    ok(c.up(demo / "5_install_dates_SAMPLE.xlsx", kind="install_dates"))
    ok(c.up(demo / "6_farmer_list_SAMPLE.xlsx", kind="dbfile"))
    html = c.get("/").get_data(as_text=True)
    lamps = json.loads(html.split("window.LAMPS=")[1].split(";window.ROUTES")[0])
    assert len(lamps) == 33 and any(L["farmer"] for L in lamps), lamps[0]
    assert all(L["inst_day"] for L in lamps), [(L["num"], L["inst_day"], L["inst_assumed"]) for L in lamps if not L["inst_day"]]
    items, _ = c.mod.W.items("solar")
    flagged = [L for L in items if L["st"] == "flag"]
    assert flagged
    L = flagged[0]
    # lamp page, flags, stages
    assert c.get(f"/frag/lamp/{L['id']}").status_code == 200
    r = c.post("/api/stage", data={"cap": L["id"], "stage": "submitted"})
    assert r.status_code == 400                                               # open flags block submit
    for a in L["alerts"]:
        ok(c.post("/api/flag", data={"cap": L["id"], "alert": a["id"], "code": a["code"], "state": "confirmed"}))
    ok(c.post("/api/stage", data={"cap": L["id"], "stage": "returned", "sb_kind": "Recapture", "sb_text": "Recapture at the pole"}))
    clean = next(x for x in items if x["st"] == "ok")
    ok(c.post("/api/stage", data={"cap": clean["id"], "stage": "submitted"}))
    j = ok(c.post("/api/stage", data={"cap": clean["id"], "stage": "approved"}))
    assert "sealed" in j["toast"]
    j = ok(c.post("/api/seal/check"))
    assert j["results"] and all(j["results"].values())
    assert c.get(f"/frag/seal/{clean['id']}").status_code == 200
    # send back and justification emails
    ok(c.post("/api/sendback/email", data={"export": L["export"]}))
    ok(c.post("/api/just/email", data={"cap": [L["id"]]}))
    emails = c.mod.D.emails()
    assert len(emails) >= 2
    e = emails[0]
    assert c.get(f"/frag/email/{e['id']}").status_code == 200
    ok(c.post(f"/api/email/{e['id']}/to", data={"to": "coordinator@example.com", "cc": ""}))
    ok(c.post(f"/api/email/{e['id']}/open"))
    assert c.get("/download/" + e["file"]).status_code == 200
    # survey page and answers
    v = c.mod.D.visits("solar")[0]
    assert c.get(f"/frag/survey/{v['id']}").status_code == 200
    ok(c.post(f"/api/visit/{v['id']}", data={"state": "dim"}))
    ok(c.post(f"/api/visit/{v['id']}", data={"accept": "1"}))
    # issues board, follow-ups, reports
    iss = [i for i in c.mod.D.missues("solar")]
    assert iss
    ok(c.post(f"/api/missue/{iss[0]['id']}/move", data={"stage": "Repair booked"}))
    ok(c.post("/api/followplan", data={"project": "solar", "round": "r1", "comm": "Iloko", "day": "2027-03-03"}))
    ok(c.post("/api/followup/email", data={"comm": "Iloko", "round": "r1"}))
    for k in ("inst", "r1"):
        for ext in ("xlsx", "pdf"):
            r = c.get(f"/download/report/{k}.{ext}")
            assert r.status_code == 200 and len(r.data) > 500, (k, ext)
    # proof packs, group packs, audit
    j = ok(c.post("/api/vpack", data={"comm": "Iloko", "project": "solar", "who": "Auditor"}))
    assert j.get("download")
    assert c.get("/download/grouppack/UNITY.xlsx").status_code == 200
    assert c.get("/download/audit.xlsx").status_code == 200
    # settings, profile date, add project, field map
    ok(c.post("/api/settings", data={"switches": "1", "on": ["chk_ocr", "chk_far", "chk_gps"]}))
    ok(c.post("/api/install", data={"project": "solar", "lamp": L["num"], "day": "2026-11-25"}))
    r = c.post("/api/project", data={"name": "Clean cookstoves", "item": "Cookstove", "area": "Osun", "rounds": ["3", "6"]})
    assert r.status_code == 400                                                # a database file and a template are needed
    ok(c.post("/api/project", data={"name": "Clean cookstoves", "item": "Cookstove", "area": "Osun", "rounds": ["3", "6"],
                                    "dbfile": (io.BytesIO((demo / "1_allocation_SAMPLE.xlsx").read_bytes()), "stoves.xlsx"),
                                    "template": (io.BytesIO((demo / "3_monitoring_template_SAMPLE.swmt").read_bytes()), "stoves.swmt")}))
    ok(c.post("/api/fieldmap", data={"project": "solar", "template": "Solar Light first-year monitoring SAMPLE", "mapping": json.dumps({"Damage": "Damage or theft"})}))
    html = c.get("/").get_data(as_text=True)
    assert "Clean cookstoves" in html and "Test Reviewer" in html
    assert c.get("/health").status_code == 200


def test_every_get_route_answers(client):
    c = client
    items, _ = c.mod.W.items("solar")
    for L in items[:5]:
        assert c.get(f"/frag/lamp/{L['id']}").status_code == 200
        for slot, p in L["photos"].items():
            if p["present"]:
                r = c.get(f"/photo/{L['id']}/{slot}")
                assert r.status_code == 200 and r.mimetype.startswith("image/")
    assert c.get("/frag/lamp/does-not-exist").status_code == 404


def test_no_python_leaks_on_any_page(client):
    """No page shows a Python value by mistake (a method, an object, None or a template tag)."""
    import re
    c = client
    pages = {"/": c.get("/").get_data(as_text=True)}
    items, _ = c.mod.W.items("solar")
    for L in items:
        pages[f"/frag/lamp/{L['id']}"] = c.get(f"/frag/lamp/{L['id']}").get_data(as_text=True)
    for v in c.mod.D.visits("solar"):
        pages[f"/frag/survey/{v['id']}"] = c.get(f"/frag/survey/{v['id']}").get_data(as_text=True)
    for pid in c.mod.LAZY:
        r = c.get(f"/frag/page/{pid}")
        assert r.status_code == 200, pid
        pages[f"/frag/page/{pid}"] = r.get_data(as_text=True)
    bad = re.compile(r"built-in method|bound method|object at 0x|Undefined|>\s*None\s*<|\{\{|\{%")
    for url, html in pages.items():
        text = re.sub(r"<script.*?</script>", "", html, flags=re.S)
        m = bad.search(text)
        assert not m, (url, text[max(0, m.start() - 120):m.end() + 40])


def test_logins_and_roles(client):
    from flask import Flask  # noqa: F401  (the app's own Flask, or the test stand-in)
    c, app = client, client.mod
    j = ok(c.post("/api/users", data={"action": "add", "display_name": "Ada Viewer", "username": "ada", "role": "viewer",
                                      "password": "first-pass-1", "password2": "first-pass-1"}))
    assert "ada" in j["toast"]
    assert c.post("/api/users", data={"action": "add", "username": "ada", "role": "viewer", "password": "x" * 9, "password2": "x" * 9}).get_json()["ok"] is False
    assert c.post("/api/users", data={"action": "add", "username": "bo", "role": "reviewer", "password": "short", "password2": "short"}).get_json()["ok"] is False
    v = app.app.test_client()
    assert v.get("/").headers.get("Location") == "/login"
    assert v.post("/api/flag", data={}).status_code == 401
    r = v.post("/login", data={"username": "ada", "password": "wrong-pass"})
    assert r.status_code == 200 and "or the login is switched off" in r.get_data(as_text=True)
    r = v.post("/login", data={"username": "ADA", "password": "first-pass-1"})
    assert r.headers.get("Location") == "/password"                         # the admin's password must be changed first
    assert v.get("/").headers.get("Location") == "/password"
    r = v.post("/password", data={"current": "first-pass-1", "new": "ada-own-pass", "new2": "ada-own-pass"})
    assert r.headers.get("Location") == "/"
    html = v.get("/").get_data(as_text=True) + v.get("/frag/page/users").get_data(as_text=True)
    assert "Ada Viewer" in html and "Only an admin can add or change users" in html
    r = v.post("/api/settings", data={"lamp_min": "1"})
    assert r.status_code == 403 and not r.get_json()["ok"]
    assert v.post("/api/golive", data={"confirm": "WIPE"}).status_code == 403
    ok(c.post("/api/users", data={"action": "role", "username": "ada", "role": "reviewer"}))
    assert v.post("/api/settings", data={"lamp_min": "1"}).status_code == 403   # a reviewer can't change settings either
    ok(c.post("/api/users", data={"action": "toggle", "username": "ada"}))
    assert v.get("/").headers.get("Location") == "/login"                   # switched off: signed out at once
    assert not c.post("/api/users", data={"action": "toggle", "username": "tester"}).get_json()["ok"]   # not your own
    assert not c.post("/api/users", data={"action": "role", "username": "tester", "role": "viewer"}).get_json()["ok"]  # the only admin
    row = app.U.get("ada")
    assert row["password_hash"].startswith("pbkdf2:sha256:") and "ada-own-pass" not in row["password_hash"]
    assert any(a["action"] == "added a login" for a in app.S.audit_rows(50))


def test_engines_page(client, tmp_path):
    import zipfile
    c, app = client, client.mod
    html = c.get("/").get_data(as_text=True)
    assert 'id="p-engines"' in html and 'data-lazy="engines"' in html                      # made only when opened
    html = c.get("/frag/page/engines").get_data(as_text=True)
    assert "Tesseract OCR" in html and "UB-Mannheim" in html
    r = c.post("/api/engines", data={"action": "zip", "file": (io.BytesIO(b"not a zip"), "t.zip")})
    assert not r.get_json()["ok"]
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        z.writestr("Tesseract-OCR/readme.txt", "no program here")
    r = c.post("/api/engines", data={"action": "zip", "file": (io.BytesIO(bio.getvalue()), "t.zip")})
    assert "no tesseract.exe" in r.get_json()["toast"]
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        z.writestr("Tesseract-OCR/tesseract.exe", b"MZ")
        z.writestr("Tesseract-OCR/tessdata/eng.traineddata", b"x")
        z.writestr("Tesseract-OCR/../../evil.txt", b"x")
    r = c.post("/api/engines", data={"action": "zip", "file": (io.BytesIO(bio.getvalue()), "t.zip")})
    assert not r.get_json()["ok"] and "outside" in r.get_json()["toast"]
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as z:
        z.writestr("Tesseract-OCR/tesseract.exe", b"MZ")
        z.writestr("Tesseract-OCR/tessdata/eng.traineddata", b"x")
    ok(c.post("/api/engines", data={"action": "zip", "file": (io.BytesIO(bio.getvalue()), "t.zip")}))
    assert (app.DATA / "engines" / "Tesseract-OCR" / "tessdata" / "eng.traineddata").exists()
    ok(c.post("/api/engines", data={"action": "remove"}))
    assert not (app.DATA / "engines" / "Tesseract-OCR").exists()
    app.engines.find(app.DATA)
    assert not c.post("/api/engines", data={"action": "folder", "folder": str(tmp_path / "nope")}).get_json()["ok"]


def test_lamp_page_says_why_no_number(client):
    c, app = client, client.mod
    items, _ = app.W.items("solar")
    html = c.get(f"/frag/lamp/{items[0]['id']}").get_data(as_text=True)
    assert "Number read from the photo" in html
    if not app.ocr.available():
        assert "Tesseract, the program that reads numbers, is not installed" in html


def test_card_features_on_the_sample(client):
    """Repeat mistakes, learning, workload, status export, contacts and lamp fixes, on the sample data (before the wipe)."""
    import zipfile
    c, app = client, client.mod
    items = app.all_items()
    assert items
    m = app.mistakes_now()
    assert m["people"] and all(p["status"] in ("Retrain now", "Coach", "Watch", "On track") for p in m["people"])
    r = c.get("/download/mistakes.xlsx")
    assert r.status_code == 200 and zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    ok(c.post("/api/mistakes", data={"confirmed": "1", "min": "2"}))
    assert app.mistakes_now()["min_repeat"] == 2
    # contacts: To and Cc are filled from the directory
    g = items[0]["group"]
    ok(c.post("/api/contacts", data={"action": "add", "name": "Field Coord", "email": "fc@example.com", "role": "Field coordinator", "groups": g}))
    ok(c.post("/api/contacts", data={"action": "add", "name": "Prog Coord", "email": "pc@example.com", "role": "Program coordinator", "groups": g}))
    assert not c.post("/api/contacts", data={"action": "add", "name": "x", "email": "not-an-email", "role": "Manager"}).get_json()["ok"]
    assert app.insight.recipients(app.D, g) == ("fc@example.com", "pc@example.com")
    r = c.get("/download/contacts_template.xlsx")
    assert r.status_code == 200
    ok(c.post("/api/contacts", data={"action": "upload", "file": (io.BytesIO(r.data), "t.xlsx")}))
    assert app.D.one("select * from contacts where email='name@example.com'")
    ok(c.post("/api/mistakes/email"))
    e = app.D.q("select * from emails where kind='Repeat mistakes'")
    assert not e or any(x["recipient"] == "fc@example.com" for x in e)
    # workload
    ok(c.post("/api/assign", data={"project": "solar", "group": g, "username": "tester"}))
    assert app.insight.assignments(app.D)[("solar", g)] == "tester"
    ok(c.post("/api/assign", data={"action": "even"}))
    html = c.get("/").get_data(as_text=True)
    assert 'data-who="tester"' in html and 'id="p-workload"' in html and 'id="p-mistakes"' in html
    # status export in three formats
    for ext in ("xlsx", "csv", "json"):
        r = c.get(f"/download/status.{ext}")
        assert r.status_code == 200, ext
    doc = json.loads(c.get("/download/status.json").data)
    assert doc["lamps"] == len({L["n"] for L in items}) == sum(doc["by_status"].values())      # one row a lamp, not a record
    ok(c.post("/api/statusnames", data={"approved": "Lamp verified"}))
    # learning
    codes = app.insight.sure_codes({"pin_far": (40, 1), "pin_weak": (5, 5)})
    assert "pin_far" in codes and "pin_weak" not in codes and "photo_missing" in codes
    send, kept = app.insight.spot_check(range(40), seed=1)
    assert len(kept) == 2 and len(send) == 38
    # move a lamp to another field assistant, mark one inactive and back
    L = items[1]
    ok(c.post("/api/lampfix", data={"action": "fa", "cap": L["id"], "fa": "Someone Else"}))
    assert app.item(L["id"])[0]["fa"] == "Someone Else"
    ok(c.post("/api/lampfix", data={"action": "inactive", "cap": L["id"], "why": "test capture"}))
    assert app.item(L["id"])[0] is None and any(x["id"] == L["id"] for x in app.W.inactive("solar"))
    assert json.loads(c.get("/download/status.json").data)["by_status"].get("Inactive") == 1
    ok(c.post("/api/lampfix", data={"action": "active", "cap": L["id"]}))
    assert app.item(L["id"])[0]


def test_field_features(client):
    """Monthly funder report, visit reminders, farmer feedback and warranty claims (on the sample, before the wipe)."""
    from datetime import date, timedelta
    import zipfile
    c, app = client, client.mod
    from premium import field
    visits = app.D.visits("solar")
    assert visits
    ym = str(visits[0]["at"])[:7]
    r = c.get(f"/download/funder.pdf?month={ym}")
    assert r.status_code == 200 and r.data[:4] == b"%PDF"
    items, mon = app.solar_mon()
    s = field.month_summary(ym, items, visits, app.D.missues("solar"), app.D.install_dates("solar"))
    assert s["visits_month"] >= 1 and s["lamps"] == len({str(L["n"]) for L in items}) and s["left_out"] == []
    assert field.month_summary("nonsense", items, visits, [], {}) is None
    # reminders: one message per field assistant, WhatsApp link with the phone from the directory
    today = date.today()
    fus = [dict(fa="Ade Musa", comm="Odo", due=3, date="Mon 23 Dec", iso=(today + timedelta(days=2)).isoformat(), late=0),
           dict(fa="Ade Musa", comm="Oke", due=1, date="Fri 13 Dec", iso=(today - timedelta(days=5)).isoformat(), late=5),
           dict(fa="Bola Ojo", comm="Far", due=2, date="", iso=(today + timedelta(days=30)).isoformat(), late=0)]
    rem = field.reminders(fus, [dict(name="Ade Musa", role="Field assistant", phone="0803 123 4567", active=1)], today)
    assert len(rem) == 1 and rem[0]["lamps"] == 4 and "late since" in rem[0]["text"]
    assert rem[0]["phone"] == "2348031234567" and rem[0]["wa"].startswith("https://wa.me/2348031234567?text=")
    # feedback
    fs = field.feedback_summary(visits, mon["by_num"])
    assert fs["rows"] and fs["visits"] == len(visits)
    assert field.themes("The children study at night, thank you") == ["Children's study", "Safety", "Thanks"]
    r = c.get("/download/feedback.xlsx")
    assert r.status_code == 200 and zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    assert 'id="p-feedback"' in c.get("/").get_data(as_text=True)
    # warranty claims
    inst = {"1": {"day": (today - timedelta(days=100)).isoformat()}, "2": {"day": (today - timedelta(days=100)).isoformat()},
            "4": {"day": (today - timedelta(days=500)).isoformat()}}
    issues = [dict(id=1, lamp="1", state="faulty", stage="Open", problem="Not working", lampobj={"comm": "Odo"}),
              dict(id=2, lamp="2", state="stolen", stage="Open"), dict(id=3, lamp="3", state="dim", stage="Open"),
              dict(id=4, lamp="4", state="damaged", stage="Open"), dict(id=5, lamp="1", state="faulty", stage="Closed")]
    rows, skipped = field.claims(issues, inst, 12, today)
    assert [x["lamp"] for x in rows] == ["1"] and skipped == {"not a fault (removed or stolen)": 1, "date installed not known": 1, "out of warranty": 1}
    zb, xb = field.claim_pack("Acme Solar", rows, lambda r: b"jpg", lambda r: None)
    assert "lamp_1_installed.jpg" in zipfile.ZipFile(io.BytesIO(zb)).namelist()
    ok(c.post("/api/claims", data={"action": "settings", "supplier": "Acme Solar", "email": "claims@example.com", "months": "12"}))
    j = c.post("/api/claims", data={"action": "make"}).get_json()
    assert j["ok"] or "No open repair" in j["toast"]


def test_upload_preview_scorecard_teams_and_small_photos(client, demo):
    """1.7: upload preview saves nothing, enumerator scorecard, trainers and groups, small photo copies."""
    import zipfile
    from datetime import date, timedelta
    from types import SimpleNamespace
    from premium import people
    c, app = client, client.mod
    n_up = len(app.S.uploads())
    # the same file again: shown as uploaded before, and nothing is saved
    j = ok(c.up(demo / "2_installation_SAMPLE.zip", _url="/api/upload/preview"))
    f = j["files"][0]
    assert f["before"] and f["verdict"] == "red" and f["kind_label"] == "SW Maps export"
    e = f["exports"][0]
    assert e["accepted"] and e["seen"] + e["new"] <= e["rows"]
    assert e["seen"] > 0                                                     # the allocation sits in another project by now
    from premium import preview
    assert preview.verdict(dict(accepted=True, seen=0, repeated=[], no_num=0, miss_photo=0, unknown=[])) == "green"
    assert preview.verdict(dict(accepted=True, seen=0, repeated=[], no_num=0, miss_photo=0, unknown=["Odo"])) == "amber"
    assert preview.verdict(dict(accepted=False)) == "red"
    # a changed copy: not uploaded before, every lamp number already in the app, so "have a look"
    raw = (demo / "2_installation_SAMPLE.zip").read_bytes()
    buf = io.BytesIO(raw)
    with zipfile.ZipFile(buf, "a") as z:
        z.writestr("note.txt", "copy")
    tmp = demo / "2b_copy.zip"
    tmp.write_bytes(buf.getvalue())
    j = ok(c.up(tmp, _url="/api/upload/preview"))
    f = j["files"][0]
    assert not f["before"] and f["verdict"] == "amber" and f["exports"][0]["new"] == 0
    j = ok(c.up(demo / "1_allocation_SAMPLE.xlsx", _url="/api/upload/preview"))
    assert j["files"][0]["kind_label"] == "Allocation sheet"
    assert len(app.S.uploads()) == n_up                                      # preview saved nothing
    assert c.post("/api/upload/preview", data={}).status_code == 400
    # small photo copies: made once, then read from disk
    items, _ = app.W.items("solar")
    L = next(x for x in items if any(ph.get("present") for ph in x["photos"].values()))
    slot = next(k for k, ph in L["photos"].items() if ph.get("present"))
    full = c.get(f"/photo/{L['id']}/{slot}")
    small = c.get(f"/photo/{L['id']}/{slot}?s=1")
    assert small.status_code == 200 and small.data[:2] == b"\xff\xd8"
    assert app.thumb_path(L["id"], slot).exists() and len(small.data) <= len(full.data)
    again = c.get(f"/photo/{L['id']}/{slot}?s=1")
    assert again.status_code == 200 and again.data == small.data
    assert c.get("/photo/nope/Full picture?s=1").status_code == 404
    # scorecard: weekly counts, share sent back, top mistakes and a WhatsApp link
    today = date.today()
    d0, d1 = (today - timedelta(days=today.weekday())).isoformat(), (today - timedelta(days=today.weekday() + 7)).isoformat()
    its = [dict(fa="Ade Musa", day=d0, stage="returned"), dict(fa="Ade Musa", day=d0, stage="approved"),
           dict(fa="Ade Musa", day=d1, stage="returned"), dict(fa="Bola Ojo", day=d0, stage="approved")]
    m = dict(people=[dict(fa="Ade Musa", per={"Wrong number": 2, "Blurred photo": 1}, status="Coach", trend="worse", retrain=["Read the number twice."])])
    sc = people.scorecard(its, m, [dict(name="Ade Musa", phone="0803 123 4567", active=1)], weeks=4, today=today)
    a = sc["cards"][0]
    assert a["fa"] == "Ade Musa" and a["lamps"] == 3 and a["back"] == 2 and a["share"] == 67
    assert a["weekly"][-1] == dict(start=a["weekly"][-1]["start"], captured=2, back=1, share=50) and a["weekly"][-2]["captured"] == 1
    assert a["top"][0] == ("Wrong number", 2) and "Tip: Read the number twice." in a["text"]
    assert a["wa"].startswith("https://wa.me/2348031234567?text=") and sc["cards"][1]["wa"] == ""
    # groups and trainers
    its2 = [dict(fa="Ade Musa", group="G1", comm="Odo", stage="approved", released=True, st="ok", trainer_id="T7", day=d0),
            dict(fa="Ade Musa", group="G1", comm="Oke", stage="none", released=True, st="flag", trainer_id="T7", day=d1),
            dict(fa="Bola Ojo", group="G2", comm="Far", stage="none", released=False, st="check", trainer_id="", day=d0)]
    comms = [SimpleNamespace(group="G1", lamps=4, name="Odo"), SimpleNamespace(group="G3", lamps=2, name="Ise")]
    g = {r["group"]: r for r in people.groups(its2, comms)}
    assert g["G1"]["target"] == 4 and g["G1"]["approved"] == 1 and g["G1"]["progress"] == 25 and g["G1"]["must"] == 1
    assert g["G2"]["held"] == 1 and g["G2"]["progress"] == 0 and g["G3"]["lamps"] == 0 and g["G3"]["target"] == 2
    t = {r["fa"]: r for r in people.trainers(its2)}
    assert t["Ade Musa"]["ids"] == ["T7"] and t["Ade Musa"]["progress"] == 50 and t["Ade Musa"]["last"] == d0
    # the two pages load
    for pid, mark in (("scorecard", "data-scoretable"), ("teams", "data-grouptable")):
        h = c.get(f"/frag/page/{pid}").get_data(as_text=True)
        assert f'id="p-{pid}"' in h and mark in h and "Traceback" not in h
    html = c.get("/").get_data(as_text=True)
    assert 'data-lazy="scorecard"' in html and 'data-lazy="teams"' in html and "data-preview" in html


def test_before_going_live_wipe(client):
    c, app = client, client.mod
    assert app.S.uploads(active=False) and app.D.q("select * from emails")
    j = c.post("/api/golive", data={"confirm": "nope"}).get_json()
    assert not j["ok"] and app.S.uploads(active=False)
    j = ok(c.post("/api/golive", data={"confirm": "wipe"}))
    assert j["download"].startswith("/download/backup/before_wipe_")
    r = c.get(j["download"])
    assert r.status_code == 200 and r.data[:2] == b"PK"
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
    assert "solar.db" in names and any(n.startswith("uploads/") for n in names)
    assert not app.S.uploads(active=False) and not app.D.q("select * from emails") and not app.D.q("select * from visits")
    assert not list((app.DATA / "uploads").iterdir())
    assert app.U.get("tester") and app.D.projects()                        # logins and projects stay
    assert any(a["action"] == "wiped the test run before going live" for a in app.S.audit_rows(5))
    assert app.S.audit_check()[0]
    items, _ = app.W.items("solar")
    assert not items
    assert c.get("/").status_code == 200


def test_reset_password_tool(client, monkeypatch):
    import builtins
    import getpass
    import reset_password
    answers = iter(["new-admin-pass", "new-admin-pass"])
    monkeypatch.setattr(builtins, "input", lambda *a: "tester")
    monkeypatch.setattr(getpass, "getpass", lambda *a: next(answers))
    assert reset_password.main() == 0
    from premium import users as users_mod
    assert users_mod.check_password(client.mod.U.get("tester")["password_hash"], "new-admin-pass")


def _laptop(root, demo, name):
    from solar import store
    from solar.places import Places
    from premium import db as dbm, users as users_mod
    from premium.work import Work
    d = root / name
    (d / "exports").mkdir(parents=True)
    S = store.Store(d)
    D = dbm.DB(S)
    W = Work(S, D, Places(d), d, name)
    users_mod.Users(S)
    return S, D, W, d


def test_team_sharing_between_two_laptops(demo, tmp_path):
    from premium import team, users as users_mod
    shared = tmp_path / "OneDrive"
    shared.mkdir()
    A = _laptop(tmp_path, demo, "a")
    B = _laptop(tmp_path, demo, "b")
    SA, DA, WA, da = A
    SB, DB_, WB, db_ = B
    assert team.connect(SA, str(shared), "laptop-a", "Ada")[0]
    assert team.connect(SB, str(shared), "laptop-b", "Bo")[0]
    data = (demo / "2_installation_SAMPLE.zip").read_bytes()
    uid, _ = SA.add_upload("i.zip", data, "swmaps", "Ada")
    DA.set_upx(uid, project="solar", purpose="installation", released=1)
    WA.invalidate()
    items, _ = WA.items("solar")
    cap = items[0]["id"]
    DA.set_stage(cap, "submitted", "Ada", comment="looks right", lamp=items[0]["num"])
    users_mod.Users(SA).add("ada", "Ada", "admin", "pass-word-1", must_change=0)
    assert team.sync(SA, DA, WA, da, "Ada", "1.4")[0]
    ok_, msg = team.sync(SB, DB_, WB, db_, "Bo", "1.4")
    assert ok_ and "laptop-a" in msg
    WB.invalidate()
    itemsB, _ = WB.items("solar")
    assert len(itemsB) == len(items)
    assert DB_.one("select stage from review where cap=?", cap)["stage"] == "submitted"
    assert users_mod.Users(SB).get("ada")
    # a later change on B wins back on A (times are kept to the second)
    import time
    time.sleep(1.1)
    DB_.set_stage(cap, "approved", "Bo", lamp=items[0]["num"])
    team.sync(SB, DB_, WB, db_, "Bo", "1.4")
    team.sync(SA, DA, WA, da, "Ada", "1.4")
    assert DA.one("select stage from review where cap=?", cap)["stage"] == "approved"
    names = {d["name"] for d in team.devices(SA)}
    assert names == {"laptop-a", "laptop-b"}


def test_backup_and_restore(demo, tmp_path):
    from premium import backups
    S, D, W, d = _laptop(tmp_path, demo, "c")
    S.add_upload("i.zip", (demo / "2_installation_SAMPLE.zip").read_bytes(), "swmaps", "T")
    z = backups.make(S, d, "manual")
    assert backups.check(z)[0] and backups.listing(S, d)[0]["kind"] == "By hand"
    assert not backups.set_folder(S, d, str(d / "inside"))[0]
    S.put("team_device", "keep-me")
    good, safety = backups.stage(S, d, z)
    assert good and (d / backups.PENDING).exists()
    S.db.execute("delete from uploads")
    S.db.commit()
    S.db.close()
    assert backups.apply_pending(d) == "A backup was put back."
    import sqlite3
    con = sqlite3.connect(str(d / "solar.db"))
    assert con.execute("select count(*) from uploads").fetchone()[0] == 1
    assert '"keep-me"' in con.execute("select value from settings where key='team_device'").fetchone()[0]


def test_updates_are_signed(tmp_path, demo):
    from premium import team, updates
    a = _laptop(tmp_path, demo, "pub")
    b = _laptop(tmp_path, demo, "sub")
    shared = tmp_path / "share"
    shared.mkdir()
    team.connect(a[0], str(shared), "admin-pc", "A")
    team.connect(b[0], str(shared), "other-pc", "B")
    appdir = tmp_path / "app"
    (appdir / "premium").mkdir(parents=True)
    (appdir / "VERSION").write_text("1.5")
    (appdir / "premium" / "x.py").write_text("X = 2")
    good, msg = updates.publish(a[0], team.settings(a[0])["folder"], appdir, "1.5", "A")
    assert good, msg
    updates.trust_on_join(b[0], team.settings(b[0])["folder"])
    target = tmp_path / "old"
    (target / "premium").mkdir(parents=True)
    (target / "premium" / "x.py").write_text("X = 1")
    assert updates.check(b[0], team.settings(b[0])["folder"], "1.4")["state"] == "newer"
    good, msg = updates.install(b[0], team.settings(b[0])["folder"], target, "1.4")
    assert good and (target / "premium" / "x.py").read_text() == "X = 2"
    assert not updates.publish(b[0], team.settings(b[0])["folder"], appdir, "1.6", "B")[0]   # only the signing laptop
    rel = shared / team.TEAM_DIR / "app" / updates.RELEASE
    info = json.loads(rel.read_text())
    info["version"] = "9.9"                                                                    # a changed release is refused
    rel.write_text(json.dumps(info))
    assert updates.check(b[0], team.settings(b[0])["folder"], "1.4")["state"] == "bad"


def test_troubleshooting_page(client):
    c = client
    c.post("/login", data={"username": "tester", "password": "new-admin-pass"})      # the password tool test changed it
    html = c.get("/frag/page/trouble").get_data(as_text=True)
    assert 'id="p-trouble"' in html and "Download details for support" in html
    assert c.get("/frag/page/nope").status_code == 404
    assert c.get("/download/diagnostics.txt").status_code == 200
    j = ok(c.post("/api/trouble", data={"action": "dbcheck"}))
    assert "database is whole" in j["toast"]


def test_team_clash_is_kept_for_a_person(demo, tmp_path):
    import time
    from premium import team
    shared = tmp_path / "OD"
    shared.mkdir()
    SA, DA, WA, da = _laptop(tmp_path, demo, "ca")
    SB, DB_, WB, db_ = _laptop(tmp_path, demo, "cb")
    team.connect(SA, str(shared), "pc-a", "A")
    team.connect(SB, str(shared), "pc-b", "B")
    data = (demo / "2_installation_SAMPLE.zip").read_bytes()
    uid, _ = SA.add_upload("i.zip", data, "swmaps", "A")
    DA.set_upx(uid, project="solar", purpose="installation", released=1)
    WA.invalidate()
    cap = WA.items("solar")[0][0]["id"]
    team.sync(SA, DA, WA, da, "A")
    team.sync(SB, DB_, WB, db_, "B")
    time.sleep(1.1)
    DA.set_stage(cap, "draft", "A", comment="mine")
    time.sleep(1.1)
    DB_.set_stage(cap, "returned", "B", comment="theirs")
    team.sync(SB, DB_, WB, db_, "B")
    team.sync(SA, DA, WA, da, "A")
    assert DA.one("select stage from review where cap=?", cap)["stage"] == "returned"     # the later change, everywhere
    cl = team.clashes(SA)
    assert len(cl) == 1 and "draft" in cl[0]["mine"] and "returned" in cl[0]["theirs"]
    assert team.resolve(SA, cl[0]["id"], "mine", "A")[0]
    assert DA.one("select stage from review where cap=?", cap)["stage"] == "draft" and not team.clashes(SA)


def test_self_check_backup_check_and_log(client):
    c, app = client, client.mod
    c.post("/login", data={"username": "tester", "password": "new-admin-pass"})
    r = app.self_check(force=True)
    assert "day" in r and isinstance(r["problems"], list)
    j = c.post("/api/backup", data={"action": "now"}).get_json()
    assert j["ok"] and "checked" in j["toast"]
    from premium import golive
    newest = app.backups.listing(app.S, app.DATA)[0]
    assert newest["checked"] == "ok" and golive.verify(newest["path"])[0]
    bad = app.DATA / "backups" / "broken.zip"
    bad.write_bytes(b"not a zip")
    assert not golive.verify(bad)[0]
    logs = list((app.DATA / "logs").glob("app.log*"))
    assert logs and "api/backup" in logs[0].read_text()


def test_no_pole_check_is_tuned_and_learns(demo):
    import zipfile
    from premium import nopole
    z = zipfile.ZipFile(demo / "2_installation_SAMPLE.zip")
    scores = [nopole.longest_upright_edge(z.read(n)) for n in z.namelist() if n.lower().endswith(".jpg")]
    assert sum(s < nopole.MIN_RUN for s in scores) <= 3          # was 5 of 65 sample photos before the tuning
    # learning: reviewers cleared flags on photos scoring 0.30 to 0.34 (there was a pole) and confirmed one at 0.20
    decided = [(0.30, True), (0.31, True), (0.33, True), (0.34, True), (0.20, False), (0.60, True)]
    t = nopole.learned_threshold(decided)
    assert 0.20 < t <= 0.30
    assert nopole.learned_threshold(decided[:3]) == nopole.MIN_RUN      # too few answers: stays at the default


def test_import_is_quick_and_checks_run_in_the_background(client, demo, monkeypatch):
    """Upload and the page after it come back in seconds even when number reading is slow; a progress line shows,
    then the results (as in the card app)."""
    import time
    from solar import ocr
    c, app = client, client.mod
    calls = []

    def slow_read(images, expected=None):
        calls.append(expected)
        time.sleep(0.15)                       # a slow laptop: each lamp's number takes a while to read
        return {"status": "unreadable", "read": "", "conf": 0, "slot": "", "box": None, "crop": None, "tried": []}
    monkeypatch.setattr(ocr, "available", lambda: True)
    monkeypatch.setattr(ocr, "read_number", slow_read)
    for u in app.S.uploads():                 # a fresh upload of the sample (33 lamps, 65 photos)
        app.S.set_active(u["id"], False, "test")
    for p in app.D.projects():                # every project's checks are up to date before the new upload
        app.W.workspace(p["key"])
    t = time.time()
    j = ok(c.up(demo / "2b_copy.zip" if (demo / "2b_copy.zip").exists() else demo / "2_installation_SAMPLE.zip"))
    html = c.get("/").get_data(as_text=True)
    took = time.time() - t
    assert took < 3, f"upload and the page took {took:.1f}s"
    assert "upload check" in j["toast"]
    job = c.get("/api/job").get_json()
    assert job["running"] or calls, (job, app.W.jobs.get("solar"))
    if job["running"]:
        assert "data-job" in html
    for _ in range(300):                      # the checks finish in the background
        if not c.get("/api/job").get_json()["running"]:
            break
        time.sleep(0.1)
    assert not c.get("/api/job").get_json()["running"]
    assert len(calls) >= 30
    items, _ = app.W.items("solar")
    assert len(items) >= 30
    assert "data-job" not in c.get("/").get_data(as_text=True)


def test_sign_out_and_close_the_app(client):
    """1.9: as in the card app, Sign out leads to a page with Only sign out, Save and close the app, and Cancel;
    closing waits for the checks, saves, says when it has stopped (the test keeps the program running)."""
    c, app = client, client.mod
    c.post("/login", data={"username": "tester", "password": "new-admin-pass"})
    page = c.get("/").get_data(as_text=True)
    assert 'href="/close"' in page and "Close app" in page
    r = c.get("/close")
    body = r.get_data(as_text=True)
    assert r.status_code == 200 and "Save and close the app" in body and "Only sign out" in body
    app.app.config["TESTING"] = True
    try:
        r = c.post("/app/close")
        assert r.status_code == 200 and "has stopped" in r.get_data(as_text=True)
        import time
        for _ in range(50):
            s = c.get("/app/close/status").get_json()
            if s["done"]:
                break
            time.sleep(0.1)
        assert s["done"] and "Everything saved on this laptop" in s["steps"]
        assert any(a["action"] == "app closed" for a in app.S.audit_rows(20))
    finally:
        app.CLOSING.update(on=False, done=False, steps=[])
        app.app.config["TESTING"] = False
    assert (Path(app.__file__).parent / "static" / "premium" / "loading.html").exists()     # the card app's start page
    r = c.get("/version.js")                                                    # the start page waits for this version
    assert r.status_code == 200 and app.VERSION in r.get_data(as_text=True) and "no-store" in r.headers["Cache-Control"]


def test_home_counts_lamps_still_at_the_upload_check(demo, tmp_path):
    """1.9: lamps at the upload check show on Home, the map and the lamp page's map, with the enumerator's route."""
    from solar import store
    from solar.places import Places
    from premium import db as dbm, view
    from premium.work import Work
    (tmp_path / "exports").mkdir()
    S = store.Store(tmp_path)
    D = dbm.DB(S)
    W = Work(S, D, Places(tmp_path), tmp_path, "Tester")
    for name, kind, purpose in (("1_allocation_SAMPLE.xlsx", "allocation", "allocation"), ("2_installation_SAMPLE.zip", "swmaps", "installation")):
        uid, _ = S.add_upload(name, (demo / name).read_bytes(), kind, "T")
        if kind == "allocation":
            S.set_active(uid, True, "T")
        D.set_upx(uid, project="solar", purpose=purpose, released=1 if kind == "allocation" else 0)
    W.invalidate()
    items, _ = W.items("solar")
    assert items and not any(L["released"] for L in items)
    ctx = view.build(W, "Test Reviewer")
    assert ctx["kp"]["held"] == len(items) and ctx["kp"]["lamps"] > 0 and ctx["kp"]["torev"] == 0
    lamps = json.loads(ctx["lamps_json"])
    assert len(lamps) == len(items) and all(x["held"] for x in lamps)
    assert ctx["route_keys"]                                                 # the enumerators' journeys are back
