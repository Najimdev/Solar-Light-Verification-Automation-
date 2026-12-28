"""Files the app makes: seals, community proof packs, round reports, the encrypted archive and the audit export.

Every file made here is fingerprinted (SHA-256) and the fingerprint goes in the audit trail, so a later
change to a sealed lamp or a pack shows up when its integrity is checked.
"""
import hashlib
import html
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

from . import monitor as mon_mod
from .work import at_home, lamps, once, safe_name

PURPLE = "#851C66"


def sha(b):
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------ seals (proof archive, R29)
def seal(data_dir, L, photos, history, by):
    """Seals one final-approved lamp: its photos, the record and its history, each fingerprinted.
    Returns (seal sha, manifest)."""
    d = Path(data_dir) / "seals" / safe_name(L["id"])
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    for slot, b in photos:
        n = f"{safe_name(slot).lower()}.jpg"
        (d / n).write_bytes(b)
        files[n] = sha(b)
    rec = {k: L.get(k) for k in ("id", "num", "comm", "group", "fa", "lat", "lon", "acc", "dt", "export", "risk", "stage", "rev", "ocr")}
    rec["checks"] = [{"code": a["code"], "sev": a["sev"], "text": a["text"], "decision": a.get("dec") or "open"} for a in L.get("alerts", [])]
    for n, obj in (("record.json", rec), ("history.json", history)):
        b = json.dumps(obj, indent=1, default=str, sort_keys=True).encode()
        (d / n).write_bytes(b)
        files[n] = sha(b)
    manifest = {"lamp": L["num"], "cap": L["id"], "sealed_at": datetime.now().isoformat(timespec="seconds"), "by": by, "files": files}
    mb = json.dumps(manifest, sort_keys=True).encode()
    (d / "manifest.json").write_bytes(mb)
    return sha(mb), manifest


def check_seal(data_dir, cap, seal_sha):
    """(ok, what is wrong)."""
    d = Path(data_dir) / "seals" / safe_name(cap)
    mp = d / "manifest.json"
    if not mp.exists():
        return False, "the seal's manifest is missing"
    mb = mp.read_bytes()
    if sha(mb) != seal_sha:
        return False, "the manifest was changed after sealing"
    m = json.loads(mb)
    for n, h in m["files"].items():
        p = d / n
        if not p.exists():
            return False, f"{n} is missing"
        if sha(p.read_bytes()) != h:
            return False, f"{n} was changed after sealing"
    return True, ""


def encrypted_archive(data_dir, seals, items_by_cap, password, project_name):
    """One AES-256 encrypted ZIP of the sealed lamps, opening on START_HERE.html."""
    import pyzipper
    out = io.BytesIO()
    rows = []
    with pyzipper.AESZipFile(out, "w", compression=pyzipper.ZIP_DEFLATED, encryption=pyzipper.WZ_AES) as z:
        z.setpassword(password.encode())
        z.setencryption(pyzipper.WZ_AES, nbits=256)
        for cap, s in seals.items():
            d = Path(data_dir) / "seals" / safe_name(cap)
            if not d.is_dir():
                continue
            L = items_by_cap.get(cap, {})
            folder = safe_name(f"lamp_{L.get('num', s['lamp'])}_{cap}")
            for f in sorted(d.iterdir()):
                z.writestr(f"{folder}/{f.name}", f.read_bytes())
            rows.append(f"<tr><td>{html.escape(str(L.get('num', s['lamp'])))}</td><td>{html.escape(L.get('comm', ''))}</td>"
                        f"<td>{html.escape(L.get('group', ''))}</td><td>{html.escape(s['at'][:16])}</td><td><code>{s['sha'][:16]}</code></td>"
                        f"<td><a href='{folder}/record.json'>record</a></td></tr>")
        z.writestr("START_HERE.html", f"""<!doctype html><meta charset="utf-8"><title>{html.escape(project_name)} proof archive</title>
<body style="font-family:'Century Gothic',Arial,sans-serif;color:#2B1B2E;margin:24px"><h1 style="color:{PURPLE}">{html.escape(project_name)}: sealed lamps</h1>
<p>{len(rows)} final-approved lamps. Each folder holds the photos, the record, the history and manifest.json with the SHA-256 of every file.</p>
<table border="1" cellpadding="6" style="border-collapse:collapse"><tr><th>Lamp</th><th>Community</th><th>Farmer group</th><th>Sealed</th><th>Seal</th><th></th></tr>{''.join(rows)}</table>
<p style="color:#7A6676">Made {datetime.now():%d %b %Y %H:%M}.</p></body>""")
    return out.getvalue(), len(rows)


# ------------------------------------------------------------------ community proof pack
def _pdf_checklist(project_name, comm, who, rows, pins, lga, group, fa, item="lamp"):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.graphics.shapes import Circle, Drawing, String
    b = io.BytesIO()
    doc = SimpleDocTemplate(b, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"{comm} verification checklist")
    ss = getSampleStyleSheet()
    h = ss["Heading1"]
    h.textColor = colors.HexColor(PURPLE)
    el = [Paragraph(f"{html.escape(comm)}: verification checklist", h),
          Paragraph(html.escape(f"{project_name} · {group} · {lga} · field assistant {fa} · for the {who.lower()} · made {datetime.now():%d %b %Y}"), ss["Normal"]),
          Spacer(1, 6 * mm)]
    data = [["Pole", "Farmer", "GPS", "Condition on file", "Seen", "Note"]] + [[r[0], r[1], r[2], r[3], "", ""] for r in rows]
    t = Table(data, colWidths=[18 * mm, 42 * mm, 38 * mm, 34 * mm, 14 * mm, 36 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PURPLE)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#E3D7E0")),
                           ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FBF7FA")])]))
    el += [t, Spacer(1, 8 * mm), Paragraph("Checked by: ______________________   Date: ____________   Signature: ______________", ss["Normal"])]
    if pins:
        el.append(PageBreak())
        el.append(Paragraph(f"{html.escape(comm)}: map of the pins", h))
        dw, dh = 180 * mm, 200 * mm
        d = Drawing(dw, dh)
        las, los = [p[1] for p in pins], [p[2] for p in pins]
        la0, la1, lo0, lo1 = min(las), max(las), min(los), max(los)
        sx = (dw - 20 * mm) / ((lo1 - lo0) or .001)
        sy = (dh - 20 * mm) / ((la1 - la0) or .001)
        s = min(sx, sy)
        for num, la, lo, col in pins:
            x, y = 10 * mm + (lo - lo0) * s, 10 * mm + (la - la0) * s
            d.add(Circle(x, y, 2.4 * mm, fillColor=colors.HexColor(col), strokeColor=colors.white))
            d.add(String(x + 3 * mm, y - 1 * mm, str(num), fontSize=7))
        el.append(d)
        el.append(Paragraph("North is up. No map tiles: the pins are placed by their GPS points. Use the KML file for an offline map on a phone.", ss["Normal"]))
    doc.build(el)
    return b.getvalue()


def _kml(comm, lamps):
    pm = "".join(f"<Placemark><name>{html.escape(str(L['num']))}</name><description>{html.escape(L.get('farmer') or '')}</description>"
                 f"<Point><coordinates>{L['lon']},{L['lat']},0</coordinates></Point></Placemark>" for L in lamps if L["lat"] is not None)
    return (f"<?xml version='1.0' encoding='UTF-8'?><kml xmlns='http://www.opengis.net/kml/2.2'><Document><name>{html.escape(comm)} lamps</name>"
            f"{pm}</Document></kml>").encode()


def proof_pack(data_dir, project_name, comm, who, lamps, choices, photo_of, visits_of, lga="", group="", fa=""):
    """A ZIP for an auditor or customer to verify one community on site. choices: set of what to include.
    photo_of(L) -> [(name, bytes)]; visits_of(L) -> [visits]. Returns (zip bytes, file name, manifest)."""
    files = {}
    rows, pins = [], []
    for L in lamps:
        last = visits_of(L)
        cond = mon_mod.SLABEL.get(last[-1]["state"], "Installed") if last and last[-1].get("state") else "Installed"
        gps = f"{L['lat']:.5f}, {L['lon']:.5f}" if L["lat"] is not None else "no pin"
        rows.append([str(L["num"]), L.get("farmer") or "", gps, cond])
        if L["lat"] is not None:
            pins.append((L["num"], L["lat"], L["lon"], {"flag": "#C8323B", "check": "#F28B2D"}.get(L["st"], "#1E8E5A")))
    if "checklist" in choices or "map" in choices:
        files["checklist_and_map.pdf"] = _pdf_checklist(project_name, comm, who, rows, pins if "map" in choices else [], lga, group, fa)
    if "kml" in choices:
        files[f"{safe_name(comm)}_lamps.kml"] = _kml(comm, lamps)
    if "photos" in choices:
        for L in lamps:
            for name, b in photo_of(L):
                files[f"photos/{safe_name(L['num'])}_{safe_name(name)}"] = b
    if "history" in choices:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Condition history"
        ws.append(["Pole", "Farmer", "Captured", "Round", "Visited", "State", "Hours a night", "Uses", "Field assistant"])
        for L in lamps:
            ws.append([L["num"], L.get("farmer") or "", L["dt"][:16], "Installation", L["dt"][:10], "Installed", None, "", L["fa"]])
            for v in visits_of(L):
                ws.append([L["num"], L.get("farmer") or "", "", v["round"], (v["at"] or "")[:16], mon_mod.SLABEL.get(v["state"], v["state"] or ""),
                           v["hours"], "; ".join(v["uses"]), v["fa"]])
        b = io.BytesIO()
        wb.save(b)
        files["condition_history.xlsx"] = b.getvalue()
    manifest = {"community": comm, "for": who, "made": datetime.now().isoformat(timespec="seconds"), "lamps": len(lamps),
                "files": {n: sha(b) for n, b in files.items()}}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items():
            z.writestr(n, b)
        if "seal" in choices:
            z.writestr("manifest.json", json.dumps(manifest, indent=1, sort_keys=True))
    fname = f"{safe_name(comm)}_verification_pack_{datetime.now():%Y-%m-%d}.zip"
    d = Path(data_dir) / "exports"
    d.mkdir(parents=True, exist_ok=True)
    (d / fname).write_bytes(out.getvalue())
    return out.getvalue(), fname, manifest


# ------------------------------------------------------------------ round reports
def round_report(project_name, rnd, mon, items):
    """Excel: a summary sheet and one sheet per community, for the installation report or one round."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="851C66")

    def header(w, cols):
        w.append(cols)
        for c in w[w.max_row]:
            c.font, c.fill = head, fill
    ws.append([f"{project_name}: {rnd['name']}"])
    ws["A1"].font = Font(bold=True, size=14, color="851C66")
    ws.append([rnd["when"]])
    ws.append([])
    if rnd["key"] == "inst":
        header(ws, ["Community", "Farmer group", "Lamps captured", "Final approved", "Flagged", "To check", "Clean"])
        homed = at_home(items)
        for comm in sorted({L["comm"] for L in items}):
            ls = [L for L in items if L["comm"] == comm]
            ws.append([comm, ls[0]["group"], lamps(L for L in homed if L["comm"] == comm), once(L for L in ls if L["stage"] == "approved"), sum(L["st"] == "flag" for L in ls),
                       sum(L["st"] == "check" for L in ls), sum(L["st"] == "ok" for L in ls)])
    else:
        header(ws, ["Community", "Installed", "Visited", "Working", "Dim", "Faulty", "Damaged", "Removed", "Stolen", "Not visited"])
        for c in mon["comm"]:
            ks = [str(L["n"]) for L in mon["inst"] if L["comm"] == c["comm"]]
            st = [mon["hist"][k].get(rnd["key"]) for k in ks]
            ws.append([c["comm"], len(ks), sum(s is not None for s in st)] + [sum(s == k for s in st) for k, *_ in mon_mod.STATES]
                      + [sum(s is None for s in st)])
    for comm in sorted({L["comm"] for L in items}):
        w2 = wb.create_sheet(safe_name(comm)[:30])
        header(w2, ["Pole", "Farmer", "Captured", "Field assistant", "Latitude", "Longitude", "Check result", "Stage"]
               + ([] if rnd["key"] == "inst" else ["State", "Hours a night", "Uses"]))
        for L in [L for L in items if L["comm"] == comm]:
            row = [L["num"], L.get("farmer") or "", L["dt"][:16], L["fa"], L["lat"], L["lon"], {"flag": "Flagged", "check": "To check", "ok": "Clean"}[L["st"]],
                   L["stage"]]
            if rnd["key"] != "inst":
                h = mon["hist"].get(str(L["n"])) or {}
                v = (h.get("visits") or {}).get(rnd["key"])
                row += [mon_mod.SLABEL.get(v["state"], "") if v else "Not visited", v["hours"] if v else None, "; ".join(v["uses"]) if v else ""]
            w2.append(row)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def round_report_pdf(project_name, rnd, mon, items):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    b = io.BytesIO()
    doc = SimpleDocTemplate(b, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, title=rnd["name"])
    ss = getSampleStyleSheet()
    h = ss["Heading1"]
    h.textColor = colors.HexColor(PURPLE)
    el = [Paragraph(html.escape(f"{project_name}: {rnd['name']}"), h), Paragraph(html.escape(rnd["when"]), ss["Normal"]), Spacer(1, 5 * mm)]
    if rnd["key"] == "inst":
        data = [["Community", "Group", "Captured", "Approved", "Flagged", "Clean"]]
        homed = at_home(items)
        for comm in sorted({L["comm"] for L in items}):
            ls = [L for L in items if L["comm"] == comm]
            data.append([comm, ls[0]["group"], lamps(L for L in homed if L["comm"] == comm), once(L for L in ls if L["stage"] == "approved"), sum(L["st"] == "flag" for L in ls),
                         sum(L["st"] == "ok" for L in ls)])
    else:
        data = [["Community", "Installed", "Visited", "Working", "Dim/faulty/damaged", "Missing"]]
        for c in mon["comm"]:
            ks = [str(L["n"]) for L in mon["inst"] if L["comm"] == c["comm"]]
            st = [mon["hist"][k].get(rnd["key"]) for k in ks]
            data.append([c["comm"], len(ks), sum(s is not None for s in st), sum(s == "working" for s in st),
                         sum(s in ("dim", "faulty", "damaged") for s in st), sum(s in ("stolen", "removed") for s in st)])
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PURPLE)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                           ("FONTSIZE", (0, 0), (-1, -1), 9), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#E3D7E0"))]))
    el.append(t)
    doc.build(el)
    return b.getvalue()


def audit_xlsx(rows, ok, bad):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Audit trail"
    ws.append(["Chain check", "Intact" if ok else f"Broken from entry {bad}"])
    ws.append([])
    ws.append(["#", "When", "Who", "Action", "Detail", "Fingerprint (SHA-256)", "Previous fingerprint"])
    for r in rows:
        ws.append([r["id"], r["at"], r["by"], r["action"], r["detail"], r["hash"], r["prev"]])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def sheet(header, rows, title="Sheet"):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:30]
    ws.append(header)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
