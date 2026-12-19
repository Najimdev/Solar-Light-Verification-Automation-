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
    assert {"lamp_twice", "pin_far", "photo_same_file", "photo_missing", "pin_weak"} <= codes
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
@pytest.fixture(scope="module")
def client(demo, tmp_path_factory):
    pytest.importorskip("flask")
    os.environ["SOLAR_DATA"] = str(tmp_path_factory.mktemp("data"))
    os.environ["SOLAR_NO_OPEN"] = "1"
    sys.modules.pop("app", None)
    app = importlib.import_module("app")
    c = app.app.test_client()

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
    ok(c.post("/api/settings", data={"user_name": "Test Reviewer", "on": ["chk_ocr", "chk_far", "chk_gps"]}))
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
    bad = re.compile(r"built-in method|bound method|object at 0x|Undefined|>\s*None\s*<|\{\{|\{%")
    for url, html in pages.items():
        text = re.sub(r"<script.*?</script>", "", html, flags=re.S)
        m = bad.search(text)
        assert not m, (url, text[max(0, m.start() - 120):m.end() + 40])
