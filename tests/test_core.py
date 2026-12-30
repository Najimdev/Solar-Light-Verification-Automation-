"""Tests on synthetic data (no real farmer data is committed). Run: python -m pytest tests -q"""
import io
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from solar import allocation, analysis, ingest, photos, reports, store, template  # noqa: E402

HEAD = ("ID,Remarks,Time,Geometry,Latitude,Longitude,X,Y,Elevation,Ortho Height,Instrument Ht,Fix ID,Speed,Bearing,Horizontal Accuracy,Vertical Accuracy,"
        "PDOP,HDOP,VDOP,Satellites in View,Satellites in Use,Trainer ID,Trainer Name,Farmer Group,Community,Lamp Batch Number,"
        "Lamp current condition - Farmer feedback and self evaluation,Further comment,Lamp Picture - Full Picture (Farmer can be close),Lamp Picture - Up Close")


def jpeg(seed, size=(300, 400), exif=False):
    im = Image.effect_noise(size, 60 + seed * 7).convert("RGB")
    for x in range(0, size[0], 40 + seed):           # a different pattern per seed so fingerprints differ
        for y in range(size[1]):
            im.putpixel((x, y), (seed * 40 % 255, 20, 200))
    b = io.BytesIO()
    if exif:
        e = Image.Exif()
        e[271], e[272] = "samsung", "Galaxy A05"
        e[36867] = "2026:08:20 08:00:00"
        im.save(b, "JPEG", exif=e)
    else:
        im.save(b, "JPEG")
    return b.getvalue()


def layer_csv(rows):
    return "\r\n".join([HEAD] + rows) + "\r\n"


def row(i, lamp, comm, lat, lon, minute, acc="1.5", group="NORTH", full=None, close=None):
    t = f"08/20/2026 10:{minute:02d}:00.000 GMT+01:00"
    f = full or f"X_20260820_10{minute:02d}01000.jpg"
    c = close or f"X_20260820_10{minute:02d}30000.jpg"
    return f"{i}.0,,{t},POINT Z (0 0 0),{lat},{lon},0,0,500,0,0,1.0,0,0,{acc},9,1,1,1,30,25,121233,Ada Okoye,{group},{comm},{lamp},Good - Lights up at night,,{f},{c}"


def export_zip(rows, photos_by_name, name="X", layer="MALP_-_Solar_Light_Project_-_23_24", extra=None, mtimes=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        def put(n, data, t=(2026, 8, 20, 12, 0, 0)):
            zi = zipfile.ZipInfo(n, date_time=(mtimes or {}).get(n, t))
            z.writestr(zi, data)
        put(f"{name}_{layer}.csv", layer_csv(rows))
        put(f"{name}_FEATURE_POINTS.csv", "Layer,Time,Lat,Lon\r\n")
        for n, d in photos_by_name.items():
            put(f"Media/{n}", d)
        for n, d in (extra or {}).items():
            put(n, d)
    return b.getvalue()


@pytest.fixture(scope="module")
def tpls():
    t = template.available()
    assert t, "the approved template must ship with the app"
    return t


def alloc_bytes():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Premium allocation"
    ws.append([None])
    ws.append(["Farmer group", "New Assigned Community", "Old Assigned Community", "State(LGA)", "Status", "Lamps Allocated Based on Total farmer", "Lamps Allocated Based on Total Assigned Premium"])
    ws.append(["North", "Riverside", " Old riverside ", "Kano", "Casted", 8, 4])
    ws.append(["South", "Hilltop", "Hilltop", "Kaduna", "Casted", 6, 6])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def test_template_roles(tpls):
    t = tpls[0]
    assert t.role("community").name == "Community" and t.role("lamp_number").name == "Lamp Batch Number"
    assert [t.photo_slot(f) for f in t.photo_fields] == ["Up close", "Full picture"] or sorted(t.photo_slot(f) for f in t.photo_fields) == ["Full picture", "Up close"]


def test_allocation_picks_premium_column():
    comms, info = allocation.load("a.xlsx", alloc_bytes())
    assert {c.name: c.lamps for c in comms} == {"Riverside": 4, "Hilltop": 6}
    assert "Premium" in info["columns"]["lamps"] and comms[0].aliases == ["Old riverside"]


def test_nested_zip_wrong_template_and_names_do_not_matter(tpls):
    good = export_zip([row(1, "151", "Riverside", 7.6, 5.0, 1)], {"X_20260820_100101000.jpg": jpeg(1), "X_20260820_100130000.jpg": jpeg(2)}, name="whatever name")
    other = io.BytesIO()
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("Y_SOME_OTHER_FORM.csv", "ID,Time,Latitude,Longitude,Pole Colour,Remarks\r\n1.0,08/20/2026 10:00:00.000 GMT+01:00,7.6,5.0,red,\r\n")
    other = other.getvalue()
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w") as z:
        z.writestr("a/b/one.zip", good)
        z.writestr("c/two.zip", other)
    ex, problems = ingest.read_upload("share.zip", outer.getvalue(), tpls)
    assert sorted(e.accepted for e in ex) == [False, True]
    rejected = next(e for e in ex if not e.accepted)
    assert "not the approved template" in rejected.reason


def build(rows, photos_by_name, comms, tpls, **kw):
    z = export_zip(rows, photos_by_name, **kw)
    ex, _ = ingest.read_upload("x.zip", z, tpls)
    return ex, analysis.analyse(ex, comms, tpls, None, {"run_ocr": False})


def codes(res, **where):
    return [a["code"] for a in res["alerts"] if all(a.get(k) == v for k, v in where.items())]


def test_duplicate_lamp_far_pin_missing_photo_and_community(tpls):
    comms, _ = allocation.load("a.xlsx", alloc_bytes())
    p = {f"X_20260820_10{m:02d}01000.jpg": jpeg(m) for m in range(1, 8)}
    p.update({f"X_20260820_10{m:02d}30000.jpg": jpeg(m + 20) for m in range(1, 8)})
    rows = [row(1, "151", "Riverside", 7.6500, 5.0700, 1), row(2, "152", "Riverside", 7.6501, 5.0701, 3), row(3, "153", "Old Riverside", 7.6502, 5.0702, 5),
            row(4, "151", "Riverside", 7.6510, 5.0700, 7),                                           # same lamp twice, 110 m away
            row(5, "154", "Riverside", 7.9000, 5.4000, 40), row(6, "155", "Nowhereville", 7.6, 5.0, 45)]
    ex, res = build(rows, p, comms, tpls)
    all_codes = codes(res)
    assert "lamp_twice" in all_codes and "community_unknown" in all_codes and "pin_far" in all_codes
    assert "photo_missing" in all_codes                   # rows 5 and 6 have photos that are not in the export
    assert "community_old_name" in all_codes              # "Old Riverside" is read as Riverside
    row3 = next(c for c in res["captures"] if c["lamp_typed"] == "153")
    assert row3["community"] == "Riverside"
    prog = {p["community"]: p for p in res["progress"]}
    assert prog["Riverside"]["allocated"] == 4 and prog["Hilltop"]["captured"] == 0 and prog["Hilltop"]["pending"] == 6
    assert prog["Riverside"]["captured"] == 4 and prog["Riverside"]["records"] == 5   # lamp 151 twice counts once


def test_group_mismatch_and_weak_gps(tpls):
    comms, _ = allocation.load("a.xlsx", alloc_bytes())
    p = {"X_20260820_100101000.jpg": jpeg(1), "X_20260820_100130000.jpg": jpeg(2)}
    _, res = build([row(1, "151", "Riverside", 7.65, 5.07, 1, acc="14.2", group="SOUTH")], p, comms, tpls)
    assert "group_mismatch" in codes(res) and "pin_weak" in codes(res)


def test_tamper_photo_with_camera_details_and_reused_photo(tpls):
    comms, _ = allocation.load("a.xlsx", alloc_bytes())
    same = jpeg(5)
    p = {f"X_20260820_10{m:02d}01000.jpg": jpeg(m) for m in range(1, 5)}
    p.update({f"X_20260820_10{m:02d}30000.jpg": jpeg(m + 20) for m in range(1, 5)})
    p["X_20260820_100301000.jpg"] = jpeg(3, exif=True)        # carries camera details SW Maps' own camera does not keep
    p["X_20260820_100501000.jpg"] = same                      # the same file for two lamps
    p["X_20260820_100330000.jpg"] = same
    rows = [row(i, str(150 + i), "Riverside", 7.65 + i * 1e-5, 5.07, i * 2 - 1) for i in range(1, 4)] + [row(4, "154", "Riverside", 7.6504, 5.07, 5, full="X_20260820_100501000.jpg", close="X_20260820_100430000.jpg")]
    rows[2] = row(3, "153", "Riverside", 7.65003, 5.07, 5, full="X_20260820_100501000.jpg", close="X_20260820_100330000.jpg")
    _, res = build(rows, p, comms, tpls)
    c = codes(res)
    assert "photo_camera_details" in c
    assert "photo_same_file" in c or "photo_same_picture" in c
    cap = next(x for x in res["captures"] if x["lamp_typed"] == "152")
    assert cap["photo_report"]["Full picture"]["verdict"] in ("check", "suspect")


def test_export_edited_after_sharing(tpls):
    comms, _ = allocation.load("a.xlsx", alloc_bytes())
    p = {"X_20260820_100101000.jpg": jpeg(1), "X_20260820_100130000.jpg": jpeg(2), "X_20260820_100301000.jpg": jpeg(3), "X_20260820_100330000.jpg": jpeg(4)}
    rows = [row(1, "151", "Riverside", 7.65, 5.07, 1), row(2, "152", "Riverside", 7.6501, 5.07, 3)]
    csvname = "X_MALP_-_Solar_Light_Project_-_23_24.csv"
    _, res = build(rows, p, comms, tpls, mtimes={csvname: (2026, 8, 22, 9, 30, 0)})
    assert "export_csv_changed_after_export" in codes(res)
    # a file whose times were rewritten the way a spreadsheet writes them
    bad = [r.replace("08/20/2026 10:01:00.000 GMT+01:00", "20/08/2026 10:01") for r in rows]
    _, res2 = build(bad, p, comms, tpls)
    assert "export_time_format_changed" in codes(res2) or analysis.parse_time("20/08/2026 10:01") is None


def test_photo_measure_reads_exif_and_name_time():
    m = photos.measure(jpeg(3, exif=True), "Proj_20260820_100301123.jpg")
    assert m["make"] == "samsung" and m["model"] == "Galaxy A05" and m["exif"]
    assert m["name_time"] == datetime(2026, 8, 20, 10, 3, 1, 123000)
    assert photos.measure(b"not a jpeg", "x.jpg")["error"]


def test_reports_round_trip(tpls):
    comms, _ = allocation.load("a.xlsx", alloc_bytes())
    p = {"X_20260820_100101000.jpg": jpeg(1), "X_20260820_100130000.jpg": jpeg(2)}
    ex, res = build([row(1, "151", "Riverside", 7.65, 5.07, 1, acc="14")], p, comms, tpls)
    x = reports.excel_pack(res, {}, "North", ex)
    wb = openpyxl.load_workbook(io.BytesIO(x))
    assert {"Summary", "Pending lamps", "Alerts to answer", "Lamps", "Photo tamper check"} <= set(wb.sheetnames)
    ws = wb["Alerts to answer"]
    ws.cell(2, 10).value = "Recaptured on site"
    b = io.BytesIO()
    wb.save(b)
    ans = reports.read_answers(b.getvalue())
    assert len(ans) == 1 and ans[0]["alert_id"] == ws.cell(2, 1).value
    gj = reports.geojson(res, {})
    assert gj["features"][0]["geometry"]["coordinates"] == [5.07, 7.65]
    assert zipfile.ZipFile(io.BytesIO(reports.kmz(res, {}, ex))).namelist()[0] == "doc.kml"
    msg = reports.eml(res, {}, "North", ex, "Friday 4 December 2026")
    assert msg["X-Unsent"] == "1" and len(list(msg.iter_attachments())) >= 3
    assert reports.map_png(res, {}, "North")[:4] == b"\x89PNG"


def test_audit_chain_detects_edit(tmp_path):
    s = store.Store(tmp_path)
    s.audit("me", "one")
    s.audit("me", "two")
    assert s.audit_check() == (True, None)
    s.db.execute("update audit set detail='tampered' where id=1")
    s.db.commit()
    assert s.audit_check()[0] is False
