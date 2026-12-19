"""Everything that leaves the app: Excel packs, GeoJSON, KMZ, a stand-alone HTML map, and email drafts.

The system never sends anything. An email is an unsent .eml draft: summary table and a map picture in
the body, with the Excel pack, the GeoJSON and the KMZ attached; the person opens it and presses Send.
"""
import html
import io
import json
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from email.message import EmailMessage
from email.utils import make_msgid
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ST_COLOUR = {"clean": "#2e9e5b", "check": "#f0a020", "problem": "#d64545", "approved": "#1b6e3f"}
ST_LABEL = {"clean": "No open issue", "check": "Needs a look", "problem": "Needs an answer", "approved": "Approved"}
PURPLE, INK, MUTED = "#851C66", "#2B1B2E", "#7A6676"


def lamp_status(cap, alerts_by_cap, decisions):
    al = [a for a in alerts_by_cap.get(cap["id"], []) if a["sev"] in ("High", "Medium", "Low")]
    open_ = [a for a in al if decisions.get(a["id"], {}).get("state") != "approved"]
    if not al:
        return "clean"
    if not open_:
        return "approved"
    return "problem" if any(a["sev"] == "High" for a in open_) else "check"


def index_alerts(result):
    by = defaultdict(list)
    for a in result["alerts"]:
        if a["capture"]:
            by[a["capture"]].append(a)
    return by


def lamp_rows(result, decisions, group=None):
    by = index_alerts(result)
    rows = []
    for c in result["captures"]:
        if group and c["group"] != group:
            continue
        al = [a for a in by.get(c["id"], []) if a["sev"] != "Info"]
        rows.append({"id": c["id"], "lamp": c["lamp_typed"], "community": c["community"] or c["community_typed"], "group": c["group"],
                     "capturer": c["capturer"], "time": c["time"], "lat": c["lat"], "lon": c["lon"], "accuracy": c["accuracy"],
                     "photos": f"{c['photo_count']}/{c['photo_need']}", "ocr": c.get("ocr", {}).get("status", ""),
                     "tamper": _worst([r["verdict"] for r in c.get("photo_report", {}).values()]),
                     "status": lamp_status(c, by, decisions), "alerts": len(al), "export": c["export_label"]})
    return rows


def _worst(vs):
    for v in ("suspect", "check", "consistent"):
        if v in vs:
            return v
    return ""


# ------------------------------------------------------------------ geo
def geojson(result, decisions, group=None):
    feats = []
    by = index_alerts(result)
    for c in result["captures"]:
        if c["lat"] is None or (group and c["group"] != group):
            continue
        st = lamp_status(c, by, decisions)
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [c["lon"], c["lat"]]},
                      "properties": {"lamp": c["lamp_typed"], "community": c["community"] or c["community_typed"], "farmer_group": c["group"],
                                     "captured_by": c["capturer"], "captured_at": f"{c['time']:%Y-%m-%d %H:%M:%S}" if c["time"] else "",
                                     "gps_accuracy_m": c["accuracy"], "status": ST_LABEL[st], "status_code": st, "photos": f"{c['photo_count']}/{c['photo_need']}",
                                     "alerts": [f"{a['sev']}: {a['text']}" for a in by.get(c["id"], []) if a["sev"] != "Info"],
                                     "marker-color": ST_COLOUR[st], "export": c["export_label"]}})
    return {"type": "FeatureCollection", "name": "Solar lamps" + (f" - {group}" if group else ""), "features": feats}


def kmz(result, decisions, exports, group=None):
    """A KMZ that opens in SW Maps and Google Earth: one folder per status, each lamp with its photos."""
    by = index_alerts(result)
    ex_by = {e.id: e for e in exports}
    folders = defaultdict(list)
    files = {}
    for c in result["captures"]:
        if c["lat"] is None or (group and c["group"] != group):
            continue
        st = lamp_status(c, by, decisions)
        imgs = ""
        for slot, p in c["photos"].items():
            if p["present"]:
                im = ImageOps.exif_transpose(Image.open(io.BytesIO(ex_by[c["export"]].photos[p["file"].lower()]))).convert("RGB")
                im.thumbnail((480, 480))
                b = io.BytesIO()
                im.save(b, "JPEG", quality=78)
                name = f"files/{c['id']}_{slot.replace(' ', '_')}.jpg"
                files[name] = b.getvalue()
                imgs += f"<p>{html.escape(slot)}<br><img src='{name}' width='240'></p>"
        al = "".join(f"<li>{html.escape(a['sev'])}: {html.escape(a['text'])}</li>" for a in by.get(c["id"], []) if a["sev"] != "Info")
        desc = (f"<b>{html.escape(c['community'] or c['community_typed'])}</b> · {html.escape(c['group'])}<br>Captured by {html.escape(c['capturer'])}"
                f"{' on ' + format(c['time'], '%d %b %Y %H:%M') if c['time'] else ''}<br>Status: {ST_LABEL[st]}"
                f"{'<ul>' + al + '</ul>' if al else ''}{imgs}")
        folders[st].append(f"<Placemark><name>Lamp {html.escape(str(c['lamp_typed'] or c['feature']))}</name><styleUrl>#s_{st}</styleUrl>"
                           f"<description><![CDATA[{desc}]]></description><Point><coordinates>{c['lon']},{c['lat']},0</coordinates></Point></Placemark>")
    def style(k):
        r, g, b = (int(ST_COLOUR[k][i:i + 2], 16) for i in (1, 3, 5))
        return (f"<Style id='s_{k}'><IconStyle><color>ff{b:02x}{g:02x}{r:02x}</color><scale>1.1</scale><Icon><href>http://maps.google.com/mapfiles/kml/shapes/placemark_circle.png</href></Icon></IconStyle>"
                "<LabelStyle><scale>0.9</scale></LabelStyle></Style>")
    kml = ("<?xml version='1.0' encoding='UTF-8'?><kml xmlns='http://www.opengis.net/kml/2.2'><Document><name>Solar lamps</name>"
           + "".join(style(k) for k in ST_COLOUR)
           + "".join(f"<Folder><name>{ST_LABEL[k]} ({len(v)})</name>{''.join(v)}</Folder>" for k, v in folders.items()) + "</Document></kml>")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", kml)
        for n, b in files.items():
            z.writestr(n, b)
    return out.getvalue()


def html_map(result, decisions, leaflet_js, leaflet_css, group=None, title="Solar lamps"):
    """One .html file that opens in any browser: the pins coloured by status, filters, and a popup per lamp."""
    gj = geojson(result, decisions, group)
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{leaflet_css}
html,body{{margin:0;height:100%;font:14px/1.4 'Segoe UI',Arial,sans-serif;color:{INK}}}#map{{height:100%}}
.panel{{position:absolute;z-index:1000;top:10px;left:56px;background:#fff;border-radius:10px;box-shadow:0 2px 12px #0003;padding:10px 14px;max-width:300px}}
.panel h1{{font-size:15px;margin:0 0 6px;color:{PURPLE}}}.panel label{{display:block;cursor:pointer}}.dot{{display:inline-block;width:11px;height:11px;border-radius:50%;margin-right:6px;vertical-align:-1px}}
.panel small{{color:{MUTED}}}</style></head><body><div id="map"></div>
<div class="panel"><h1>{html.escape(title)}</h1><div id="filters"></div><small id="count"></small></div>
<script>{leaflet_js}</script><script>
var DATA={json.dumps(gj)};var COL={json.dumps(ST_COLOUR)};var LAB={json.dumps(ST_LABEL)};
var map=L.map('map');var street=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{{z}}/{{y}}/{{x}}',{{maxZoom:19,attribution:'Map &copy; Esri'}});
var sat=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}',{{maxZoom:19,maxNativeZoom:17,attribution:'Imagery &copy; Esri'}});
sat.addTo(map);L.control.layers({{'Satellite':sat,'Street map':street}}).addTo(map);
var layers={{}},shown={{}};for(var k in COL)shown[k]=true;
function esc(s){{return String(s==null?'':s).replace(/[&<>]/g,function(c){{return{{'&':'&amp;','<':'&lt;','>':'&gt;'}}[c]}})}}
DATA.features.forEach(function(f){{var p=f.properties,c=f.geometry.coordinates;
 var m=L.circleMarker([c[1],c[0]],{{radius:9,color:'#fff',weight:2,fillColor:COL[p.status_code],fillOpacity:.95}});
 m.bindTooltip(String(p.lamp),{{permanent:true,direction:'center',className:'lt',opacity:1}});
 m.bindPopup('<b>Lamp '+esc(p.lamp)+'</b> &middot; '+esc(p.community)+'<br>'+esc(p.farmer_group)+' &middot; captured by '+esc(p.captured_by)+'<br>'+esc(p.captured_at)+'<br>Photos '+esc(p.photos)+' &middot; <b>'+esc(p.status)+'</b>'+(p.alerts.length?'<ul style="padding-left:16px;margin:4px 0">'+p.alerts.map(function(a){{return'<li>'+esc(a)+'</li>'}}).join('')+'</ul>':''));
 (layers[p.status_code]=layers[p.status_code]||[]).push(m);m.addTo(map)}});
var all=DATA.features.map(function(f){{return[f.geometry.coordinates[1],f.geometry.coordinates[0]]}});
if(all.length)map.fitBounds(all,{{padding:[40,40]}});else map.setView([7.4,5.2],8);
var fd=document.getElementById('filters');
for(var k in COL){{(function(k){{var n=(layers[k]||[]).length;var l=document.createElement('label');l.innerHTML='<input type=checkbox checked> <span class=dot style="background:'+COL[k]+'"></span>'+LAB[k]+' ('+n+')';
 l.firstChild.onchange=function(e){{(layers[k]||[]).forEach(function(m){{e.target.checked?m.addTo(map):map.removeLayer(m)}})}};fd.appendChild(l)}})(k)}}
document.getElementById('count').textContent=DATA.features.length+' lamps with a pin';
var st=document.createElement('style');st.textContent='.lt{{background:none;border:0;box-shadow:none;color:#fff;font-weight:700;font-size:10px;padding:0}}.lt:before{{display:none}}';document.head.appendChild(st);
</script></body></html>"""
    return page


def map_png(result, decisions, group=None, width=900):
    """A picture of the pins for the email body: one panel per community, each at its own scale (communities
    are tens of kilometres apart, so one shared map would squash every community into a dot). No map tiles,
    so it works offline and in Outlook: pins coloured by status, lamp numbers, and a scale bar."""
    import math
    by = index_alerts(result)
    groups = defaultdict(list)
    for c in result["captures"]:
        if c["lat"] is not None and (not group or c["group"] == group):
            groups[c["community"] or c["community_typed"] or "?"].append((c, lamp_status(c, by, decisions)))
    try:
        f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
        fb = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 13)
    except OSError:
        f = fb = ImageFont.load_default()
    cols = 2 if len(groups) > 1 else 1
    pw, ph_ = (width - 12 * (cols + 1)) // cols, 300
    rows_n = max(1, math.ceil(len(groups) / cols))
    H = 12 + rows_n * (ph_ + 12) + 34
    im = Image.new("RGB", (width, H), "#ffffff")
    d = ImageDraw.Draw(im)
    if not groups:
        d.text((24, 24), "No lamp has a pin yet.", fill=INK, font=fb)
    for n, (name, items) in enumerate(sorted(groups.items())):
        x0, y0 = 12 + (n % cols) * (pw + 12), 12 + (n // cols) * (ph_ + 12)
        d.rounded_rectangle([x0, y0, x0 + pw, y0 + ph_], 8, fill="#f6f1f5", outline="#e3d7df")
        lats, lons = [c["lat"] for c, _ in items], [c["lon"] for c, _ in items]
        la0, la1, lo0, lo1 = min(lats), max(lats), min(lons), max(lons)
        k = math.cos(math.radians((la0 + la1) / 2))
        # at least 150 m across, so a single lamp is not blown up to the whole panel
        spanx, spany = max((lo1 - lo0) * k, 150 / 111320), max(la1 - la0, 150 / 111320)
        m = 44
        sc = min((pw - 2 * m) / spanx, (ph_ - 2 * m - 20) / spany)
        ox, oy = x0 + (pw - spanx * sc) / 2, y0 + 30 + (ph_ - 30 - 20 - spany * sc) / 2
        X = lambda lon: ox + (lon - lo0) * k * sc        # noqa: E731
        Y = lambda lat: oy + (la1 - lat) * sc            # noqa: E731
        d.text((x0 + 12, y0 + 8), f"{name} - {len(items)} pin(s)", fill=PURPLE, font=fb)
        for c, st in items:
            x, y = X(c["lon"]), Y(c["lat"])
            d.ellipse([x - 15, y - 15, x + 15, y + 15], fill=ST_COLOUR[st], outline="white", width=2)
            t = str(c["lamp_typed"] or "?")
            d.text((x - d.textlength(t, font=fb) / 2, y - 8), t, fill="white", font=fb)
        metres = spanx * 111320 * 1.0
        bar = 10 ** math.floor(math.log10(max(10, metres / 3)))
        bar = bar * (5 if metres / 3 / bar >= 5 else 2 if metres / 3 / bar >= 2 else 1)
        bw = bar / 111320 * sc
        by0 = y0 + ph_ - 16
        d.line([(x0 + 12, by0), (x0 + 12 + bw, by0)], fill=INK, width=2)
        d.text((x0 + 18 + bw, by0 - 7), f"{bar:.0f} m" if bar < 1000 else f"{bar / 1000:g} km", fill=INK, font=f)
    lx = 16
    for kk, lab in ST_LABEL.items():
        d.ellipse([lx, H - 26, lx + 12, H - 14], fill=ST_COLOUR[kk])
        d.text((lx + 18, H - 27), lab, fill=INK, font=f)
        lx += 24 + d.textlength(lab, font=f) + 14
    d.text((width - 290, H - 27), "north is up, each panel its own scale", fill=MUTED, font=f)
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


# ------------------------------------------------------------------ Excel
def _wb():
    import openpyxl
    return openpyxl.Workbook()


def _sheet(wb, title, header, rows, widths=None, first=False):
    from openpyxl.styles import Alignment, Font, PatternFill
    ws = wb.active if first else wb.create_sheet()
    ws.title = title[:31]
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="851C66")
        c.alignment = Alignment(vertical="center", wrap_text=True)
    for r in rows:
        ws.append([(v.replace(tzinfo=None) if isinstance(v, datetime) and v.tzinfo else v) for v in r])
    ws.freeze_panes = "A2"
    for i, w in enumerate(widths or [], 1):
        ws.column_dimensions[chr(64 + i) if i < 27 else "A"].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.auto_filter.ref = ws.dimensions
    return ws


def progress_rows(result, group=None):
    return [p for p in result["progress"] if not group or p["group"] == group]


def excel_pack(result, decisions, group=None, exports=()):
    """The workbook: Summary, Pending lamps, Alerts to answer (with the FC's answer columns), Lamps and Photos."""
    wb = _wb()
    prog = progress_rows(result, group)
    alerts = [a for a in result["alerts"] if (not group or a["group"] == group) and a["sev"] != "Info"]
    _sheet(wb, "Summary", ["Community", "Farmer group", "State", "Allocated", "Captured", "Pending", "Extra", "Without open issue", "First capture", "Last capture", "Minutes in field", "Captured by", "Status"],
           [[p["community"], p["group"], p["state"], p["allocated"], p["captured"], p["pending"], p["extra"], p["clean"], p["first"], p["last"], p["field_minutes"], ", ".join(p["capturers"]), p["state_of"]] for p in prog],
           [24, 12, 10, 10, 10, 9, 7, 12, 18, 18, 10, 32, 13], first=True)
    pend = [[p["community"], p["group"], p["state"], p["pending"], p["allocated"], p["captured"]] for p in prog if p["pending"]]
    _sheet(wb, "Pending lamps", ["Community", "Farmer group", "State", "Lamps still to capture", "Allocated", "Captured"], pend, [26, 13, 10, 14, 10, 10])
    rows = [[a["id"], a["sev"], a["group"], a["community"], a["lamp"], a["capturer"], a["text"], a["action"], decisions.get(a["id"], {}).get("state", "open"),
             decisions.get(a["id"], {}).get("answer", ""), "", ""] for a in alerts]
    _sheet(wb, "Alerts to answer", ["Alert ID (do not change)", "Severity", "Farmer group", "Community", "Lamp", "Captured by", "What was found", "What the field coordinator must do",
                                    "State", "FIELD COORDINATOR'S ANSWER (justification)", "Recaptured? (Yes/No)", "Date answered"], rows, [14, 9, 11, 18, 7, 22, 60, 50, 10, 45, 12, 12])
    lr = lamp_rows(result, decisions, group)
    _sheet(wb, "Lamps", ["Lamp", "Community", "Farmer group", "Captured by", "Captured at", "Latitude", "Longitude", "GPS accuracy (m)", "Photos", "Number on pole (OCR)", "Photo tamper check", "Status", "Open alerts", "Export"],
           [[r["lamp"], r["community"], r["group"], r["capturer"], r["time"], r["lat"], r["lon"], r["accuracy"], r["photos"], r["ocr"], r["tamper"], ST_LABEL[r["status"]], r["alerts"], r["export"]] for r in lr],
           [7, 20, 11, 22, 18, 11, 11, 9, 8, 13, 12, 16, 8, 40])
    prow = []
    for c in result["captures"]:
        if group and c["group"] != group:
            continue
        for slot, rep in c.get("photo_report", {}).items():
            prow.append([c["lamp_typed"], c["community"] or c["community_typed"], slot, rep["file"], rep["verdict"], "; ".join(f["text"] for f in rep["flags"]) or "no sign found (this does not prove it is genuine)",
                         rep["facts"].get("taken") or "", rep["facts"].get("model") or "", rep["facts"].get("width", ""), rep["facts"].get("height", "")])
    _sheet(wb, "Photo tamper check", ["Lamp", "Community", "Photo", "File", "Verdict", "Findings", "Camera date taken", "Camera model", "Width", "Height"], prow, [7, 20, 12, 44, 11, 70, 18, 14, 8, 8])
    from openpyxl.styles import Alignment, Font
    ws = wb.create_sheet("Read me")
    for line in ("How to answer", "1. Open the sheet 'Alerts to answer'.", "2. For every row write your justification in column J, or recapture the lamp and write Yes in column K.",
                 "3. Do not change column A (Alert ID): it is how your answer is matched.", "4. Send the file back to M&E, who will approve or return each answer.", "",
                 "About the photo tamper check", "A result of 'check' or 'suspect' means the photo's own details do not fit a photo taken inside SW Maps at that lamp.",
                 "It is a reason to ask, not proof of wrongdoing. 'consistent' means no sign was found; it does not prove the photo is genuine."):
        ws.append([line])
    ws["A1"].font = ws["A7"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 110
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def read_answers(data):
    """Rows of a filled 'Alerts to answer' sheet: [{alert_id, answer, recaptured}]."""
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb["Alerts to answer"] if "Alerts to answer" in wb.sheetnames else wb.worksheets[0]
    out = []
    for r in list(ws.iter_rows(values_only=True))[1:]:
        if not r or not r[0]:
            continue
        ans = str(r[9] or "").strip() if len(r) > 9 else ""
        rec = str(r[10] or "").strip() if len(r) > 10 else ""
        if ans or rec:
            out.append({"alert_id": str(r[0]).strip(), "answer": ans + (f" [Recaptured: {rec}]" if rec else ""), "recaptured": rec.lower().startswith("y")})
    return out


# ------------------------------------------------------------------ email
def summary_table(result, group):
    p = progress_rows(result, group)
    al = [a for a in result["alerts"] if a["group"] == group and a["sev"] != "Info"]
    cnt = Counter(a["sev"] for a in al)
    return {"communities": len(p), "allocated": sum(x["allocated"] for x in p), "captured": sum(x["captured"] for x in p), "pending": sum(x["pending"] for x in p),
            "high": cnt["High"], "medium": cnt["Medium"], "low": cnt["Low"], "alerts": len(al)}


def eml(result, decisions, group, exports, due_text, sender="", to="", leaflet=None):
    s = summary_table(result, group)
    al = [a for a in result["alerts"] if a["group"] == group and a["sev"] in ("High", "Medium")]
    msg = EmailMessage()
    msg["Subject"] = f"{group}: {s['alerts']} solar lamp item(s) to answer by {due_text}" if s["alerts"] else f"{group}: solar lamp capture status"
    if to:
        msg["To"] = to
    if sender:
        msg["From"] = sender
    msg["X-Unsent"] = "1"
    cid = make_msgid(domain="solar.local")
    rows = "".join(f"<tr><td style='padding:5px 8px;border:1px solid #e3d7df'>{html.escape(a['sev'])}</td><td style='padding:5px 8px;border:1px solid #e3d7df'>{html.escape(a['community'])}</td>"
                   f"<td style='padding:5px 8px;border:1px solid #e3d7df'>{html.escape(str(a['lamp']))}</td><td style='padding:5px 8px;border:1px solid #e3d7df'>{html.escape(a['capturer'])}</td>"
                   f"<td style='padding:5px 8px;border:1px solid #e3d7df'>{html.escape(a['text'])}</td></tr>" for a in al[:40])
    more = f"<p style='color:{MUTED}'>The first 40 of {len(al)} items are shown here; the attached workbook lists all of them.</p>" if len(al) > 40 else ""
    td = "padding:6px 10px;border:1px solid #e3d7df"
    body = f"""<div style="font-family:'Segoe UI',Arial,sans-serif;color:{INK};max-width:680px">
<p>Dear {html.escape(group)} field coordinator,</p>
<p>Please find the status of the solar lamp captures for your farmer group and the items that need your answer by <b>{html.escape(due_text)}</b>. You are responsible for the answers: the name of whoever captured each lamp is given so you can follow it up.</p>
<table style="border-collapse:collapse;margin:8px 0"><tr style="background:#851C66;color:#fff"><th style="{td}">Communities</th><th style="{td}">Lamps allocated</th><th style="{td}">Captured</th><th style="{td}">Still to capture</th><th style="{td}">To answer (high / medium)</th></tr>
<tr><td style="{td};text-align:right">{s['communities']}</td><td style="{td};text-align:right">{s['allocated']}</td><td style="{td};text-align:right">{s['captured']}</td><td style="{td};text-align:right"><b>{s['pending']}</b></td><td style="{td};text-align:right"><b>{s['high']}</b> / {s['medium']}</td></tr></table>
<p><img src="cid:{cid[1:-1]}" alt="Map of captured lamps" width="680" style="max-width:100%;border:1px solid #e3d7df;border-radius:6px"></p>
{'<p><b>Items to answer</b></p><table style="border-collapse:collapse;font-size:13px"><tr style="background:#f3e9f0"><th style="' + td + '">Severity</th><th style="' + td + '">Community</th><th style="' + td + '">Lamp</th><th style="' + td + '">Captured by</th><th style="' + td + '">What was found</th></tr>' + rows + '</table>' + more if al else '<p>No item needs your answer.</p>'}
<p><b>What to do</b></p><ol><li>Open the attached workbook, sheet <i>Alerts to answer</i>.</li><li>Write your justification in the green column for each row, or recapture the lamp and say so.</li><li>Return the workbook to M&amp;E by {html.escape(due_text)}.</li></ol>
<p style="color:{MUTED};font-size:12px">Attached: the workbook (summary, pending lamps, items to answer, photo checks), the lamp map as GeoJSON and KMZ (opens in SW Maps and Google Earth), and a map that opens in any browser. A photo check of "check" or "suspect" is a reason to ask, not a finding of wrongdoing.<br>This email contains project data: please share it only with the field team involved.</p>
<p>Thank you,<br>M&amp;E team</p></div>"""
    msg.set_content(f"{group}: {s['allocated']} lamps allocated, {s['captured']} captured, {s['pending']} still to capture, {s['high']} high and {s['medium']} medium items to answer by {due_text}. See the attached workbook.")
    msg.add_alternative(body, subtype="html")
    msg.get_payload()[1].add_related(map_png(result, decisions, group), "image", "png", cid=cid)
    pack = excel_pack(result, decisions, group, exports)
    slug = "".join(ch if ch.isalnum() else "_" for ch in group)
    msg.add_attachment(pack, maintype="application", subtype="vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=f"{slug}_solar_lamps.xlsx")
    msg.add_attachment(json.dumps(geojson(result, decisions, group)).encode(), maintype="application", subtype="geo+json", filename=f"{slug}_lamps.geojson")
    msg.add_attachment(kmz(result, decisions, exports, group), maintype="application", subtype="vnd.google-earth.kmz", filename=f"{slug}_lamps.kmz")
    if leaflet:
        msg.add_attachment(html_map(result, decisions, leaflet[0], leaflet[1], group, f"{group} solar lamps").encode(), maintype="text", subtype="html", filename=f"{slug}_lamp_map.html")
    return msg
