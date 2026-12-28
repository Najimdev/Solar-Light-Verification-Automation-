"""Running monitoring in the field: the monthly funder report, visit reminders, the farmer feedback summary and
warranty claims. Each part uses only what the monitoring template collected; a part with no data says so."""
import html
import io
import re
import zipfile
from collections import Counter, defaultdict
from datetime import date, datetime
from urllib.parse import quote

from . import db as dbm
from .monitor import SLABEL, said

PURPLE = "#5E1248"


def month_bounds(ym):
    try:
        y, m = (int(x) for x in ym.split("-"))
        start = date(y, m, 1)
    except ValueError:
        return None, None
    end = date(y + (m == 12), m % 12 + 1, 1)
    return start, end


def _day(v):
    return dbm.parse_day(str(v)[:10]) if v else None


def _in(v, start, end):
    d = _day(v)
    return bool(d and start <= d < end)


def present(visits):
    """Which monitoring fields have any answer at all (the template may not collect them)."""
    return {k: any(v.get(k) not in (None, "", [], "[]") for v in visits) for k in ("state", "damage", "uses", "feedback", "photo")}


# ------------------------------------------------------------------ monthly funder report
def month_summary(ym, items, visits, missues, installed):
    start, end = month_bounds(ym)
    if not start:
        return None
    lamps = {}
    for L in items:                                             # one record per lamp: its approved one, where it has one
        k = str(L.get("n") or L["num"])
        if k not in lamps or (L["stage"] == "approved" and lamps[k]["stage"] != "approved"):
            lamps[k] = L
    visits = [v for v in visits if str(v["lamp"]) in lamps]      # as on the rounds page, which names the ones left out
    have = present(visits)
    inst_by = {lamp: r.get("day") for lamp, r in installed.items()}
    last = {}
    for v in sorted(visits, key=lambda v: v.get("at") or ""):
        d = _day(v.get("at"))
        if d and d < end:
            last[str(v["lamp"])] = v
    in_month = [v for v in visits if _in(v.get("at"), start, end)]
    s = dict(month=start.strftime("%B %Y"), ym=ym, have=have,
             lamps=len(lamps), approved=sum(1 for L in lamps.values() if L["stage"] == "approved"),
             installed_total=sum(1 for k in lamps if inst_by.get(k) and _day(inst_by[k]) and _day(inst_by[k]) < end),
             installed_month=sum(1 for k in lamps if _in(inst_by.get(k), start, end)),
             visits_month=len(in_month), seen=len(last))
    if have["state"]:
        states = Counter((v.get("state") or "").lower() for v in last.values() if v.get("state"))
        s["states"] = [(SLABEL.get(k, k.capitalize()), n) for k, n in states.most_common()]
        s["working"] = states.get("working", 0)
        s["working_share"] = round(100 * s["working"] / sum(states.values())) if states else None
    s["repairs_opened"] = sum(1 for i in missues if _in(i.get("opened"), start, end))
    s["repairs_closed"] = sum(1 for i in missues if i.get("stage") == "Closed" and _in(i.get("updated"), start, end))
    s["repairs_open"] = sum(1 for i in missues if i.get("stage") != "Closed")
    if have["uses"]:
        s["uses"] = Counter(u for v in last.values() for u in (v.get("uses") or [])).most_common(5)
    if have["feedback"]:
        fb = [(v.get("farmer") or "", str(v.get("feedback")).strip()) for v in in_month if str(v.get("feedback") or "").strip()]
        s["feedback_n"] = len(fb)
        s["quotes"] = fb[:5]
    rows = []
    for comm in sorted({L["comm"] for L in lamps.values()}):
        ks = [k for k, L in lamps.items() if L["comm"] == comm]
        seen = [last[k] for k in ks if k in last]
        rows.append([comm, len(ks), sum(1 for k in ks if inst_by.get(k)), len(seen),
                     sum(1 for v in seen if (v.get("state") or "").lower() == "working") if have["state"] else "",
                     sum(1 for i in missues if i.get("stage") != "Closed" and str(i.get("lamp")) in ks)])
    s["rows"] = rows
    left_out = []
    if not have["state"]:
        left_out.append("share working (the monitoring template has no lamp state field)")
    if not have["uses"]:
        left_out.append("use cases (no use case field)")
    if not have["feedback"]:
        left_out.append("farmer feedback (no feedback field)")
    s["left_out"] = left_out
    return s


def funder_pdf(project_name, s, by):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    b = io.BytesIO()
    doc = SimpleDocTemplate(b, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"{project_name} monthly report {s['month']}")
    ss = getSampleStyleSheet()
    h = ss["Heading1"]
    h.textColor = colors.HexColor(PURPLE)
    small = ss["Normal"].clone("small", fontSize=8.5, leading=11)
    el = [Paragraph(html.escape(f"{project_name}: monthly report, {s['month']}"), h),
          Paragraph(html.escape(f"Prepared by {by} on {date.today():%d %b %Y}."), small), Spacer(1, 4 * mm)]
    kpis = [["Lamps captured", "Final approved", "Installed (to date)", "Installed this month", "Monitoring visits this month"],
            [s["lamps"], s["approved"], s["installed_total"], s["installed_month"], s["visits_month"]]]
    if s.get("working_share") is not None:
        kpis[0].append("Working (last visit)")
        kpis[1].append(f"{s['working_share']}%")
    t = Table(kpis)
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, 0), 7.5), ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#76697A")),
                           ("FONTSIZE", (0, 1), (-1, 1), 16), ("TEXTCOLOR", (0, 1), (-1, 1), colors.HexColor(PURPLE)),
                           ("BOTTOMPADDING", (0, 1), (-1, 1), 8), ("BOX", (0, 0), (-1, -1), .5, colors.HexColor("#E3D7E0"))]))
    el += [t, Spacer(1, 4 * mm)]
    lines = [f"Repairs: {s['repairs_opened']} reported and {s['repairs_closed']} closed this month; {s['repairs_open']} open now."]
    if s.get("states"):
        lines.append("Lamp state at the last visit: " + ", ".join(f"{k} {n}" for k, n in s["states"]) + ".")
    if s.get("uses"):
        lines.append("How lamps are used: " + ", ".join(f"{k} ({n})" for k, n in s["uses"]) + ".")
    for ln in lines:
        el.append(Paragraph(html.escape(ln), ss["Normal"]))
    el.append(Spacer(1, 3 * mm))
    data = [["Community", "Lamps", "Date installed known", "Visited", "Working", "Repairs open"]] + s["rows"]
    if not s["have"]["state"]:
        data = [r[:4] + r[5:] for r in data]
    tb = Table(data, repeatRows=1)
    tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(PURPLE)), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), .4, colors.HexColor("#E3D7E0"))]))
    el.append(tb)
    if s.get("quotes"):
        el += [Spacer(1, 4 * mm), Paragraph(f"What farmers said this month ({s['feedback_n']} answers)", ss["Heading3"])]
        for who, text in s["quotes"]:
            el.append(Paragraph(html.escape(f"\u201c{text[:220]}\u201d" + (f" ({who})" if who else "")), small))
    if s["left_out"]:
        el += [Spacer(1, 4 * mm), Paragraph(html.escape("Not in this report: " + "; ".join(s["left_out"]) + "."), small)]
    doc.build(el)
    return b.getvalue()


# ------------------------------------------------------------------ visit reminders for field assistants
def phone_digits(p):
    d = re.sub(r"\D", "", str(p or ""))
    if d.startswith("0") and len(d) == 11:          # Nigerian local number, 080... -> 23480...
        d = "234" + d[1:]
    return d


def reminders(fus, contacts, today=None, days=7):
    """One message per field assistant for follow-up visits due in the next week or already late."""
    today = today or date.today()
    by_fa = defaultdict(list)
    for f in fus:
        d = _day(f.get("iso"))
        if f["due"] and (not d or (d - today).days <= days):
            by_fa[f["fa"] or "(no name)"].append(f)
    phones = {c["name"].strip().lower(): c.get("phone") for c in contacts if c.get("active", 1) and c.get("role") == "Field assistant"}
    out = []
    for fa, fs in sorted(by_fa.items()):
        lines = []
        for f in sorted(fs, key=lambda f: f.get("iso") or ""):
            when = f"late since {f['date']}" if f.get("late") else (f"due {f['date']}" if f.get("date") else "due now")
            lines.append(f"- {f['comm']}: {f['due']} lamp{'s' if f['due'] != 1 else ''}, {when}")
        first = fa.split()[0] if fa and fa != "(no name)" else "there"
        text = (f"Hello {first}, these Solar Light monitoring visits are due this week:\n" + "\n".join(lines) +
                "\nPlease capture each lamp in SW Maps with the monitoring template and send the export. Thank you.")
        ph = phone_digits(phones.get(fa.strip().lower()))
        out.append(dict(fa=fa, text=text, lamps=sum(f["due"] for f in fs), phone=ph,
                        wa=f"https://wa.me/{ph}?text={quote(text)}" if ph else "", sms=f"sms:+{ph}?body={quote(text)}" if ph else ""))
    return out


# ------------------------------------------------------------------ farmer feedback summary
THEMES = [("Light and brightness", ("bright", "light", "dim", "dark")), ("Battery and charging", ("battery", "charge", "charging", "sun")),
          ("Faults and damage", ("broken", "fault", "spoil", "not working", "damage", "stopped")),
          ("Children's study", ("child", "children", "study", "school", "read")), ("Home and cooking", ("cook", "kitchen", "home", "house")),
          ("Business and trade", ("shop", "sell", "trade", "business", "market")), ("Safety", ("safe", "security", "thief", "snake", "night")),
          ("Thanks", ("thank", "happy", "grateful", "good"))]


def themes(text):
    t = (text or "").lower()
    glad = said(r"\b(?:good|happy)\b", t)[0]                  # "not good" is not a thank you
    return [name for name, words in THEMES if any(w in t and (glad or w not in ("good", "happy")) for w in words)]


def feedback_summary(visits, by_num):
    have = present(visits)
    comm = defaultdict(lambda: dict(visits=0, answered=0, uses=Counter(), themes=Counter(), quotes=[]))
    for v in visits:
        L = by_num.get(str(v["lamp"])) or {}
        c = comm[L.get("comm") or "(unknown community)"]
        c["visits"] += 1
        for u in v.get("uses") or []:
            c["uses"][u] += 1
        fb = str(v.get("feedback") or "").strip()
        if fb:
            c["answered"] += 1
            for th in themes(fb):
                c["themes"][th] += 1
            if len(c["quotes"]) < 3:
                c["quotes"].append((v.get("farmer") or L.get("farmer") or "", fb[:200]))
    rows = [dict(v, comm=k, uses=v["uses"].most_common(), themes=v["themes"].most_common()) for k, v in sorted(comm.items())]
    total = Counter()
    for r in rows:
        total.update(dict(r["themes"]))
    return dict(have=have, rows=rows, themes=total.most_common(), answered=sum(r["answered"] for r in rows), visits=len(visits))


def feedback_xlsx(fs, visits, by_num):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "By community"
    ws.append(["Community", "Visits", "With feedback", "Use cases", "Themes"])
    for r in fs["rows"]:
        ws.append([r["comm"], r["visits"], r["answered"], "; ".join(f"{u} ({n})" for u, n in r["uses"]),
                   "; ".join(f"{t} ({n})" for t, n in r["themes"])])
    w2 = wb.create_sheet("All feedback")
    w2.append(["Lamp", "Community", "Farmer", "Round", "Date", "Feedback", "Themes"])
    for v in visits:
        fb = str(v.get("feedback") or "").strip()
        if fb:
            L = by_num.get(str(v["lamp"])) or {}
            w2.append([v["lamp"], L.get("comm", ""), v.get("farmer") or L.get("farmer", ""), v.get("round", ""), str(v.get("at") or "")[:10],
                       fb, "; ".join(themes(fb))])
    for s in wb.worksheets:
        for c in s[1]:
            c.font = Font(bold=True)
        for col in s.columns:
            s.column_dimensions[col[0].column_letter].width = 24
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


# ------------------------------------------------------------------ warranty claims
CLAIMABLE = {"dim", "faulty", "damaged"}        # not removed or stolen: those are not the lamp's fault


def claims(issues, installed, months=12, today=None):
    """Open repairs on lamps still under warranty: one claim line each."""
    today = today or date.today()
    out, skipped = [], Counter()
    for i in issues:
        if i.get("stage") == "Closed":
            continue
        if (i.get("state") or "").lower() not in CLAIMABLE:
            skipped["not a fault (removed or stolen)"] += 1
            continue
        L = i.get("lampobj") or {}
        inst = _day((installed.get(str(i["lamp"])) or {}).get("day"))
        if not inst:
            skipped["date installed not known"] += 1
            continue
        age = (today - inst).days
        if age > months * 30.4:
            skipped["out of warranty"] += 1
            continue
        out.append(dict(id=i["id"], lamp=i["lamp"], comm=L.get("comm", ""), farmer=L.get("farmer", ""), cap=L.get("id"),
                        installed=inst.isoformat(), age=age, problem=i.get("problem") or SLABEL.get(i.get("state"), i.get("state")),
                        state=SLABEL.get(i.get("state"), i.get("state")), opened=str(i.get("opened") or "")[:10], visit=i.get("visit"),
                        rshort=i.get("rshort", "")))
    return out, dict(skipped)


def claim_pack(supplier, rows, photo_of, visit_photo):
    """(zip bytes, xlsx bytes): the claim sheet and, per lamp, its installation photo and the monitoring photo."""
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = "Warranty claim"
    ws.append([f"Warranty claim to {supplier or 'the supplier'}", f"{len(rows)} lamps", f"Made {date.today():%d %b %Y}"])
    ws.append([])
    ws.append(["Lamp", "Community", "Farmer", "Date installed", "Days in use", "Problem", "Lamp state", "Reported", "Photos in the zip"])
    zb = io.BytesIO()
    with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
        for r in rows:
            names = []
            ip = photo_of(r)
            if ip:
                n = f"lamp_{r['lamp']}_installed.jpg"
                z.writestr(n, ip)
                names.append(n)
            mp = visit_photo(r)
            if mp:
                n = f"lamp_{r['lamp']}_now.jpg"
                z.writestr(n, mp)
                names.append(n)
            ws.append([r["lamp"], r["comm"], r["farmer"], r["installed"], r["age"], r["problem"], r["state"], r["opened"], ", ".join(names)])
        for c in ws[3]:
            c.font = Font(bold=True)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 20
        xb = io.BytesIO()
        wb.save(xb)
        z.writestr("Warranty_claim.xlsx", xb.getvalue())
    return zb.getvalue(), xb.getvalue()


def now_stamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")
