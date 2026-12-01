"""Solar Lamp Verification: a local web app (127.0.0.1 only) that checks SW Maps lamp captures.

Run it with start.bat / start.sh, or:  python app.py
Data (uploads, decisions, audit trail) stays in the data folder on this computer.
"""
import io
import json
import os
import sys
import threading
import webbrowser
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

from flask import (Flask, Response, abort, flash, jsonify, redirect, render_template, request, send_file, url_for)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from solar import allocation, analysis, ingest, ocr, reports, store, template  # noqa: E402
from solar.places import Places  # noqa: E402

APP_NAME = "Solar Lamp Verification"


def data_dir():
    if os.environ.get("SOLAR_DATA"):
        return Path(os.environ["SOLAR_DATA"])
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "SolarLampVerification" / "data"


app = Flask(__name__)
app.secret_key = os.environ.get("SOLAR_SECRET", "solar-local-only")
app.config["MAX_CONTENT_LENGTH"] = 600 * 1024 * 1024
DATA = data_dir()
DATA.mkdir(parents=True, exist_ok=True)
S = store.Store(DATA)
PLACES = Places(DATA)
LOCK = threading.RLock()
CACHE = {"sig": None, "exports": [], "comms": [], "info": None, "result": None, "problems": [], "ocr": {}}
USER = os.environ.get("SOLAR_USER") or "M&E"


# ------------------------------------------------------------------ the analysis, cached until something changes
def settings():
    return dict(analysis.DEFAULTS, **S.get("settings", {}))


def workspace():
    """(exports, communities, result): rebuilt only when an upload or a setting changed."""
    with LOCK:
        ups = S.uploads()
        sig = (tuple((u["id"], u["sha256"]) for u in ups), json.dumps(S.get("settings", {}), sort_keys=True), PLACES.ready, ocr.available())
        if CACHE["sig"] == sig:
            return CACHE["exports"], CACHE["comms"], CACHE["result"]
        templates = template.available()
        comms, info, exports, problems = [], None, [], []
        for u in ups:
            data = Path(u["path"]).read_bytes()
            if u["kind"] == "allocation":
                try:
                    comms, info = allocation.load(u["name"], data)
                except Exception as e:     # noqa: BLE001
                    problems.append(f"{u['name']}: {e}")
            else:
                ex, pr = ingest.read_upload(u["name"], data, templates)
                exports += ex
                problems += pr
        # an export that arrives twice (the same zip inside two uploads) counts once
        seen, uniq = set(), []
        for e in exports:
            key = (e.sha256, e.layer_file)
            if key not in seen:
                seen.add(key)
                uniq.append(e)
        result = analysis.analyse(uniq, comms, templates, PLACES, settings(), CACHE["ocr"]) if templates else {"captures": [], "alerts": [], "progress": [], "settings": settings()}
        CACHE.update(sig=sig, exports=uniq, comms=comms, info=info, result=result, problems=problems)
        return uniq, comms, result


def decisions():
    return S.decisions()


def alert_state(a, dec):
    return dec.get(a["id"], {}).get("state", "open")


@app.context_processor
def inject():
    ex, comms, res = workspace()
    dec = decisions()
    open_n = sum(1 for a in res["alerts"] if a["sev"] in ("High", "Medium") and alert_state(a, dec) in ("open", "returned"))
    ans_n = sum(1 for a in res["alerts"] if alert_state(a, dec) == "answered")
    return {"app_name": APP_NAME, "nav_open": open_n, "nav_answered": ans_n, "user": USER, "ocr_ok": ocr.available(), "places_ok": PLACES.ready,
            "csrf": "", "SEV_CLASS": {"High": "bad", "Medium": "warn", "Low": "low", "Info": "info"}, "ST_LABEL": reports.ST_LABEL, "ST_COLOUR": reports.ST_COLOUR}


@app.template_filter("dt")
def _dt(v, fmt="%d %b %Y %H:%M"):
    return v.strftime(fmt) if v else ""


@app.template_filter("mins")
def _mins(m):
    if m is None:
        return ""
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


# ------------------------------------------------------------------ pages
@app.route("/")
def dashboard():
    ex, comms, res = workspace()
    dec = decisions()
    prog = res["progress"]
    groups = defaultdict(lambda: {"allocated": 0, "captured": 0, "pending": 0, "clean": 0, "communities": 0, "alerts": 0})
    for p in prog:
        g = groups[p["group"] or "Unassigned"]
        g["allocated"] += p["allocated"]
        g["captured"] += p["captured"]
        g["pending"] += p["pending"]
        g["clean"] += p["clean"]
        g["communities"] += 1
    for a in res["alerts"]:
        if a["sev"] in ("High", "Medium") and alert_state(a, dec) in ("open", "returned"):
            groups[a["group"]]["alerts"] += 1
    tot = {k: sum(g[k] for g in groups.values()) for k in ("allocated", "captured", "pending", "clean", "alerts")}
    times = [c["time"] for c in res["captures"] if c["time"]]
    return render_template("dashboard.html", groups=dict(sorted(groups.items())), tot=tot, prog=[p for p in prog], exports=ex, info=CACHE["info"], problems=CACHE["problems"],
                           ups=S.uploads(), first=min(times) if times else None, last=max(times) if times else None, has_alloc=bool(comms),
                           templates=template.available(), nrec=len(res["captures"]))


@app.route("/upload", methods=["POST"])
def upload():
    kind = request.form.get("kind", "swmaps")
    files = [f for f in request.files.getlist("file") if f and f.filename]
    if not files:
        flash("Choose a file first.", "bad")
        return redirect(url_for("dashboard"))
    for f in files:
        data = f.read()
        if kind == "allocation":
            try:
                comms, info = allocation.load(f.filename, data)
            except Exception as e:     # noqa: BLE001
                flash(f"{f.filename}: {e}", "bad")
                continue
            for u in S.uploads("allocation"):
                S.set_active(u["id"], False, USER)           # one allocation at a time: the newest replaces the old
            S.add_upload(f.filename, data, "allocation", USER)
            flash(f"✓ Allocation read: {info['communities']} communities, {info['lamps']} lamps, groups {', '.join(info['groups'])}. Target column: {info['columns']['lamps']}.", "good")
        else:
            ex, problems = ingest.read_upload(f.filename, data, template.available())
            if not ex:
                flash(f"{f.filename}: no SW Maps export found inside" + (f" ({'; '.join(problems[:2])})" if problems else "") + ".", "bad")
                continue
            S.add_upload(f.filename, data, "swmaps", USER)
            ok = [e for e in ex if e.accepted]
            flash(f"✓ {f.filename}: {len(ok)} export(s) accepted" + (f", {len(ex) - len(ok)} rejected (see the list below)" if len(ok) != len(ex) else "") + ".",
                  "good" if ok else "warn")
    return redirect(url_for("dashboard"))


@app.route("/upload/<int:uid>/remove", methods=["POST"])
def remove_upload(uid):
    S.set_active(uid, False, USER)
    flash("Removed from the checks. The file is kept; Restore brings it back.", "good")
    return redirect(url_for("dashboard"))


@app.route("/upload/<int:uid>/restore", methods=["POST"])
def restore_upload(uid):
    S.set_active(uid, True, USER)
    return redirect(url_for("dashboard"))


@app.route("/map")
def map_page():
    ex, comms, res = workspace()
    dec = decisions()
    gj = reports.geojson(res, dec)
    for f in gj["features"]:
        pass
    ids = {}
    by = reports.index_alerts(res)
    for c in res["captures"]:
        ids[f"{c['lamp_typed']}|{c['export_label']}"] = c["id"]
    for f, c in zip(gj["features"], [c for c in res["captures"] if c["lat"] is not None]):
        f["properties"]["id"] = c["id"]
    return render_template("map.html", gj=gj, groups=sorted({c["group"] for c in res["captures"] if c["group"]}),
                           pending=[p for p in res["progress"] if p["pending"]])


@app.route("/alerts")
def alerts():
    ex, comms, res = workspace()
    dec = decisions()
    q = {k: request.args.get(k, "") for k in ("group", "sev", "state", "code", "q")}
    rows = []
    for a in res["alerts"]:
        a = dict(a, state=alert_state(a, dec), answer=dec.get(a["id"], {}).get("answer", ""), note=dec.get(a["id"], {}).get("note", ""), by=dec.get(a["id"], {}).get("by", ""))
        if q["group"] and a["group"] != q["group"]:
            continue
        if q["sev"] and a["sev"] != q["sev"]:
            continue
        if q["state"] and a["state"] != q["state"]:
            continue
        if q["code"] and not a["code"].startswith(q["code"]):
            continue
        if q["q"] and q["q"].lower() not in (a["text"] + a["community"] + str(a["lamp"]) + a["capturer"]).lower():
            continue
        rows.append(a)
    kinds = Counter(a["code"].split("_")[0] for a in res["alerts"])
    return render_template("alerts.html", rows=rows, q=q, groups=sorted({a["group"] for a in res["alerts"]}), total=len(res["alerts"]), kinds=kinds)


@app.route("/alerts/<aid>/decide", methods=["POST"])
def decide(aid):
    state = request.form.get("state", "answered")
    S.decide(aid, state, USER, answer=request.form.get("answer"), note=request.form.get("note"))
    nxt = request.form.get("next") or url_for("alerts")
    return redirect(nxt)


@app.route("/lamp/<cid>")
def lamp(cid):
    ex, comms, res = workspace()
    dec = decisions()
    c = next((x for x in res["captures"] if x["id"] == cid), None)
    if not c:
        abort(404)
    al = [dict(a, state=alert_state(a, dec), answer=dec.get(a["id"], {}).get("answer", "")) for a in res["alerts"] if a["capture"] == cid]
    sib = [x for x in res["captures"] if x["comm_obj"] and c["comm_obj"] and x["comm_obj"].key == c["comm_obj"].key and x["id"] != cid and x["lat"] is not None]
    return render_template("lamp.html", c=c, alerts=al, sibs=sib, status=reports.lamp_status(c, reports.index_alerts(res), dec))


@app.route("/photo/<cid>/<slot>")
def photo(cid, slot):
    ex, comms, res = workspace()
    c = next((x for x in res["captures"] if x["id"] == cid), None)
    if not c or slot not in c["photos"] or not c["photos"][slot]["present"]:
        abort(404)
    e = next(x for x in ex if x.id == c["export"])
    return Response(e.photos[c["photos"][slot]["file"].lower()], mimetype="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@app.route("/ocrcrop/<cid>")
def ocrcrop(cid):
    ex, comms, res = workspace()
    c = next((x for x in res["captures"] if x["id"] == cid), None)
    if not c or not c.get("ocr_crop"):
        abort(404)
    return Response(c["ocr_crop"], mimetype="image/jpeg")


@app.route("/groups")
def groups_page():
    ex, comms, res = workspace()
    dec = decisions()
    names = sorted({p["group"] for p in res["progress"] if p["group"]})
    cards = []
    for g in names:
        s = reports.summary_table(res, g)
        al = [a for a in res["alerts"] if a["group"] == g and a["sev"] in ("High", "Medium")]
        s["answered"] = sum(1 for a in al if alert_state(a, dec) == "answered")
        s["approved"] = sum(1 for a in al if alert_state(a, dec) == "approved")
        s["returned"] = sum(1 for a in al if alert_state(a, dec) == "returned")
        s["open"] = len(al) - s["answered"] - s["approved"]
        cards.append((g, s, reports.progress_rows(res, g)))
    due = (date.today() + timedelta(days=5)).strftime("%A %d %B %Y")
    return render_template("groups.html", cards=cards, due=due)


def _group_or_404(g):
    ex, comms, res = workspace()
    if g not in {p["group"] for p in res["progress"]}:
        abort(404)
    return ex, res


@app.route("/groups/<g>/pack.xlsx")
def pack_xlsx(g):
    ex, res = _group_or_404(g)
    S.audit(USER, "downloaded group pack", g)
    return Response(reports.excel_pack(res, decisions(), g, ex), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{g}_solar_lamps.xlsx"'})


@app.route("/groups/<g>/lamps.geojson")
def pack_geojson(g):
    ex, res = _group_or_404(g)
    return Response(json.dumps(reports.geojson(res, decisions(), g)), mimetype="application/geo+json", headers={"Content-Disposition": f'attachment; filename="{g}_lamps.geojson"'})


@app.route("/groups/<g>/lamps.kmz")
def pack_kmz(g):
    ex, res = _group_or_404(g)
    return Response(reports.kmz(res, decisions(), ex, g), mimetype="application/vnd.google-earth.kmz", headers={"Content-Disposition": f'attachment; filename="{g}_lamps.kmz"'})


def _leaflet():
    return (ROOT / "static/leaflet/leaflet.js").read_text("utf-8"), (ROOT / "static/leaflet/leaflet.css").read_text("utf-8")


@app.route("/groups/<g>/map.html")
def pack_html(g):
    ex, res = _group_or_404(g)
    js, css = _leaflet()
    return Response(reports.html_map(res, decisions(), js, css, g, f"{g} solar lamps"), mimetype="text/html", headers={"Content-Disposition": f'attachment; filename="{g}_lamp_map.html"'})


@app.route("/groups/<g>/mapimage.png")
def pack_png(g):
    ex, res = _group_or_404(g)
    return Response(reports.map_png(res, decisions(), g), mimetype="image/png")


@app.route("/groups/<g>/email.eml")
def pack_eml(g):
    ex, res = _group_or_404(g)
    due = request.args.get("due") or (date.today() + timedelta(days=5)).strftime("%A %d %B %Y")
    msg = reports.eml(res, decisions(), g, ex, due, leaflet=_leaflet())
    S.audit(USER, "made email draft", f"{g}, due {due}")
    return Response(bytes(msg), mimetype="message/rfc822", headers={"Content-Disposition": f'attachment; filename="{g}_solar_lamps_draft.eml"'})


@app.route("/all/lamps.geojson")
def all_geojson():
    ex, comms, res = workspace()
    return Response(json.dumps(reports.geojson(res, decisions())), mimetype="application/geo+json", headers={"Content-Disposition": 'attachment; filename="solar_lamps.geojson"'})


@app.route("/all/pack.xlsx")
def all_xlsx():
    ex, comms, res = workspace()
    return Response(reports.excel_pack(res, decisions(), None, ex), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="solar_lamps_all_groups.xlsx"'})


@app.route("/answers", methods=["POST"])
def answers():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose the filled workbook first.", "bad")
        return redirect(url_for("groups_page"))
    ex, comms, res = workspace()
    known = {a["id"] for a in res["alerts"]}
    n = miss = 0
    for r in reports.read_answers(f.read()):
        if r["alert_id"] in known:
            S.decide(r["alert_id"], "answered", USER, answer=r["answer"])
            n += 1
        else:
            miss += 1
    flash(f"✓ {n} answer(s) read from {f.filename}" + (f"; {miss} row(s) did not match any current alert (the data may have changed since the pack was made)" if miss else "") + ".", "good" if n else "warn")
    return redirect(url_for("alerts", state="answered"))


@app.route("/audit")
def audit_page():
    ok, bad = S.audit_check()
    return render_template("audit.html", rows=S.audit_rows(), ok=ok, bad=bad)


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    if request.method == "POST":
        cur = S.get("settings", {})
        for k, v in analysis.DEFAULTS.items():
            if k in request.form:
                try:
                    cur[k] = type(v)(float(request.form[k])) if not isinstance(v, bool) else bool(request.form[k])
                except ValueError:
                    pass
        cur["run_ocr"] = "run_ocr" in request.form
        S.put("settings", cur)
        S.audit(USER, "changed settings", json.dumps(cur))
        flash("✓ Settings saved. The checks are running again with them.", "good")
        return redirect(url_for("settings_page"))
    return render_template("settings.html", s=settings(), templates=template.available(), tess=ocr.TESSERACT)


@app.route("/settings/places", methods=["POST"])
def get_places():
    try:
        PLACES.download()
        S.audit(USER, "downloaded place list", f"{len(PLACES.names)} places")
        flash(f"✓ {len(PLACES.names):,} Nigerian places loaded.", "good")
    except Exception as e:     # noqa: BLE001
        flash(f"Could not download the place list ({e}). Put NG.zip from geonames.org in {DATA} and restart.", "bad")
    return redirect(url_for("settings_page"))


@app.route("/settings/template", methods=["POST"])
def add_template():
    f = request.files.get("file")
    if f and f.filename.lower().endswith(".swmt"):
        data = f.read()
        dest = template.TEMPLATE_DIR / Path(f.filename).name
        dest.write_bytes(data)
        try:
            template.load(dest)
        except Exception as e:     # noqa: BLE001
            dest.unlink()
            flash(f"That is not a readable SW Maps template ({e}).", "bad")
            return redirect(url_for("settings_page"))
        S.audit(USER, "added template", f.filename)
        flash("✓ Template added. Exports are accepted only when they match an approved template.", "good")
    else:
        flash("Choose a .swmt file.", "bad")
    return redirect(url_for("settings_page"))


@app.route("/health")
def health():
    return jsonify(ok=True, app=APP_NAME)


def main():
    port = int(os.environ.get("SOLAR_PORT", "5057"))
    url = f"http://127.0.0.1:{port}/"
    print(f"{APP_NAME}: {url}  (data in {DATA})")
    if not os.environ.get("SOLAR_NO_BROWSER"):
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    from waitress import serve
    serve(app, host="127.0.0.1", port=port, threads=6)


if __name__ == "__main__":
    main()
