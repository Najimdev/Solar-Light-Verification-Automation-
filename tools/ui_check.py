"""Layout check in a real browser: no text or card may run over its box, and nothing may sit on top of anything else.

Starts the app on sample data, opens every page (and the open side menu, the log-in page, a lamp page and a survey)
at 1366 x 768 and 1920 x 1080 in headless Chromium, and looks for:

* content sticking out of its box (an element whose content is wider or taller than the box, with overflow visible)
* text cut off without "..." (overflow hidden, content wider than the box)
* anything past the right edge of the window (the page must never scroll sideways)
* boxes inside a row or grid sitting on top of each other (two children of one flex or grid box overlapping)

Tables and anything inside a box that scrolls on purpose (.tblwrap, overflow auto) are left out.
Writes a screenshot of each page to ui_shots/ and ui_shots/report.json, and exits 1 when it finds anything.

Run:  pip install playwright && python -m playwright install chromium && python tools/ui_check.py
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "ui_shots"
SIZES = [(1366, 768), (1920, 1080)]

FIND = r"""
() => {
  const out = [], W = innerWidth, seen = new Set();
  const vis = el => { const s = getComputedStyle(el); if (s.display === "none" || s.visibility === "hidden" || +s.opacity === 0) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const inflow = el => !/(absolute|fixed|sticky)/.test(getComputedStyle(el).position) && !getComputedStyle(el).float.match(/left|right/);
  const scrolls = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) { const s = getComputedStyle(p); if (/(auto|scroll)/.test(s.overflowX)) return true; } return false; };
  const skip = el => el.closest("svg,.leaflet-container,.zoomer,pre,.mapnotes,[aria-hidden=true]");
  const name = el => { let s = el.tagName.toLowerCase(); if (el.id) s += "#" + el.id; if (el.classList.length) s += "." + Array.from(el.classList).slice(0, 3).join("."); const t = (el.innerText || el.getAttribute("aria-label") || "").trim().replace(/\s+/g, " ").slice(0, 60); return s + (t ? ' "' + t + '"' : ""); };
  const add = (kind, el, more) => { const k = kind + name(el); if (seen.has(k)) return; seen.add(k); out.push({ kind, el: name(el), more }); };
  // how far in-flow content (children and own text) reaches past the element's inner box
  const spill = el => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el), right = r.right - parseFloat(s.borderRightWidth), bottom = r.bottom - parseFloat(s.borderBottomWidth);
    let dx = 0, dy = 0;
    for (const n of el.childNodes) {
      let b = null;
      if (n.nodeType === 3 && n.textContent.trim()) { const rg = document.createRange(); rg.selectNodeContents(n); b = rg.getBoundingClientRect(); }
      else if (n.nodeType === 1 && vis(n) && inflow(n) && !skip(n)) b = n.getBoundingClientRect();
      if (b && b.width) { dx = Math.max(dx, b.right - right); dy = Math.max(dy, b.bottom - bottom); }
    }
    return [Math.round(dx), Math.round(dy)];
  };
  const roots = [document.querySelector(".pg.on"), document.querySelector(".side"), document.querySelector(".topbar"), document.querySelector("[data-tabs]:not([hidden])"),
                 document.querySelector("[data-drawer]:not([hidden])"), document.querySelector(".authcard"), document.querySelector(".jobbar"), document.querySelector(".askbox:not([hidden])"), document.querySelector(".viewbar")].filter(Boolean);
  for (const root of roots) {
    for (const el of [root, ...root.querySelectorAll("*")]) {
      if (!vis(el) || skip(el)) continue;
      const s = getComputedStyle(el), r = el.getBoundingClientRect(), inScroll = scrolls(el);
      if (s.position === "fixed" && el !== root) continue;
      if (!inScroll && r.right > W + 1 && !el.closest(".side") && el.tagName !== "TD" && el.tagName !== "TH") add("past the right edge of the window", el, Math.round(r.right - W) + " px");
      if (!el.closest(".side:not(.open):not(.pinned)") && !/(auto|scroll)/.test(s.overflowX) && !inScroll) {
        const [dx, dy] = spill(el);
        if (dx > 2 && s.overflowX === "visible" && !/^(TD|TH|TR|TABLE)$/.test(el.tagName)) { let w = null, wr = 0; for (const c of el.querySelectorAll("*")) { const cr = c.getBoundingClientRect().right; if (cr > wr) { wr = cr; w = c; } }
          add("content runs out of its box", el, dx + " px wider" + (w ? "; widest part: " + name(w) + " " + Math.round(w.getBoundingClientRect().width) + " px" : "")); }
        if (dx > 2 && s.overflowX !== "visible" && s.textOverflow !== "ellipsis" && el.children.length === 0) add("text cut off", el, dx + " px");
        if (s.textOverflow === "ellipsis" && el.scrollWidth > el.clientWidth + 1 && !el.closest(".side,select,option,.brand")) add('text shortened with "..."', el, (el.scrollWidth - el.clientWidth) + " px hidden");
        if (dy > 3 && s.overflowY === "visible" && /px/.test(s.height) && s.height !== "auto" && el.style.height !== "" ) add("content runs below its box", el, dy + " px taller");
        if (dy > 3 && s.overflowY !== "visible" && !el.matches(".lmap,.mapcard,.pinpop,.side-inner,nav,.side,img") && el.scrollHeight > el.clientHeight + 3 && !/(auto|scroll)/.test(s.overflowY)) add("content cut off at the bottom", el, dy + " px");
      }
      if (el.children.length && el.children.length <= 60 && !/^(TR|TBODY|THEAD|TABLE|SELECT|UL\.lpins)$/.test(el.tagName)) {
        const kids = Array.from(el.children).filter(k => vis(k) && inflow(k) && !skip(k) && getComputedStyle(k).display !== "inline");
        const rs = kids.map(k => k.getBoundingClientRect());
        for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
          const a = rs[i], b = rs[j], x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (x > 2 && y > 2) add("sits on top of another box", kids[i], "with " + name(kids[j]));
        }
      }
    }
  }
  const tabs = document.querySelector("[data-tabs]:not([hidden]) ul");
  // a word split across two lines: one word is wider than the box it sits in
  const cv = document.createElement("canvas").getContext("2d");
  for (const el of document.querySelectorAll(".pg.on td, .pg.on th, .pg.on .chip, .pg.on button, .pg.on .tile, .pg.on label, .pg.on h1, .pg.on h2, .pg.on .kpi, .authcard *")) {
    if (!el.offsetParent || el.closest(".side,select,.lmap")) continue;
    const s = getComputedStyle(el); if (s.whiteSpace.startsWith("nowrap") || s.whiteSpace === "pre") continue;
    const own = Array.from(el.childNodes).filter(n => n.nodeType === 3).map(n => n.textContent).join(" ");
    const words = own.split(/\s+/).filter(w => w.length > 2); if (!words.length) continue;
    cv.font = s.fontWeight + " " + s.fontSize + " " + s.fontFamily;
    const room = el.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
    const ls = parseFloat(s.letterSpacing) || 0;
    const t = s.textTransform === "uppercase" ? (w => w.toUpperCase()) : (w => w);
    for (const w of words) { const ww = cv.measureText(t(w)).width + ls * w.length; if (room > 0 && ww > room + 2) { add("a word is split across lines", el, '"' + w + '" needs ' + Math.round(ww) + " px, has " + Math.round(room)); break; } }
  }
  if (tabs && tabs.scrollWidth > tabs.clientWidth + 2) out.push({ kind: "page tabs do not fit in one row", el: "nav.grouptabs", more: (tabs.scrollWidth - tabs.clientWidth) + " px too wide" });
  if (tabs) { const tops = new Set(Array.from(tabs.children).map(li => Math.round(li.getBoundingClientRect().top))); if (tops.size > 1) out.push({ kind: "page tabs wrap onto a second row", el: "nav.grouptabs", more: tops.size + " rows" }); }
  if (document.documentElement.scrollWidth > W + 1) out.push({ kind: "page scrolls sideways", el: "html", more: (document.documentElement.scrollWidth - W) + " px" });
  return out;
}
"""


LOG_PAGES = set(filter(None, os.environ.get("UI_LOG_PAGES", "all").split(",")))


SETTLE = """() => Promise.race([Promise.all(document.getAnimations().filter(a => a.effect && isFinite(a.effect.getTiming().iterations))
  .map(a => a.finished.catch(() => null))), new Promise(r => setTimeout(r, 2500))])"""   # let the opening animations finish first

DEBUG = r"""
() => {
  const t = document.querySelector(".pg.on table"); if (!t) return "no table";
  const d = el => { const s = getComputedStyle(el), r = el.getBoundingClientRect(); return el.tagName.toLowerCase() + "." + Array.from(el.classList).join(".") + " h=" + Math.round(r.height) + " top=" + Math.round(r.top) + " disp=" + s.display + " pos=" + s.position + " ov=" + s.overflow + " cssh=" + s.height + " maxh=" + s.maxHeight + " anim=" + s.animationName + " op=" + s.opacity + " cv=" + s.contentVisibility; };
  const out = []; for (let p = t; p && !p.matches(".pg"); p = p.parentElement) out.push(d(p));
  const rows = t.querySelectorAll("tr"); out.push("rows=" + rows.length); if (rows[1]) out.push("row1 " + d(rows[1])); if (rows[1] && rows[1].cells[0]) out.push("cell " + d(rows[1].cells[0]));
  return out.join("\n");
}
"""


def log_shot(pg, label):
    """A small picture of the screen, printed into the log (the log is easier to reach than the artifact)."""
    import base64
    b = pg.screenshot(type="jpeg", quality=45)
    print(f"\n=== SHOT {label} ===\n{base64.b64encode(b).decode()}\n=== END SHOT ===", flush=True)


def seed():
    data = Path(tempfile.mkdtemp())
    os.environ.update(SOLAR_DATA=str(data), SOLAR_NO_OPEN="1")
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "tools"))
    import make_demo
    demo = Path(tempfile.mkdtemp())
    make_demo.main(demo)
    import app as A
    c = A.app.test_client()
    c.post("/setup", data={"display_name": "Test Reviewer", "username": "tester", "password": "pass-word-1", "password2": "pass-word-1"})

    def up(name, **f):
        f["file"] = (io.BytesIO((demo / name).read_bytes()), name)
        return c.post("/api/upload", data=f, content_type="multipart/form-data").get_json()
    up("1_allocation_SAMPLE.xlsx")
    up("2_installation_SAMPLE.zip")
    for _ in range(600):
        if not A.W.job()["running"]:
            break
        time.sleep(0.1)
    uid = [u for u in A.W.uploads("solar") if u["kind"] == "swmaps"][0]["id"]
    c.post(f"/api/upload/{uid}/release", data={"force": "1"})
    c.post("/api/template", data={"project": "solar", "purpose": "monitoring",
                                  "file": (io.BytesIO((demo / "3_monitoring_template_SAMPLE.swmt").read_bytes()), "mon.swmt")},
           content_type="multipart/form-data")
    up("4_monitoring_3months_SAMPLE.zip", kind="monitoring", round="r1")
    up("5_install_dates_SAMPLE.xlsx", kind="install_dates")
    up("6_farmer_list_SAMPLE.xlsx", kind="dbfile")
    # 2.0: three kinds of people, a published copy, a question with an answer
    items = A.W.items("solar")[0]
    for k, L in enumerate(x for x in items if x["st"] == "ok"):
        A.LIVE_D.set_stage(L["id"], "approved" if k < 12 else "submitted", "Test Reviewer", lamp=L["num"])
    for un, name, roles in (("sue", "Oluwaseun Adebayo-Williams", ["superadmin", "manager"]), ("max", "Max Cole", ["manager"])):
        c.post("/api/users", data={"action": "add", "display_name": name, "username": un, "roles": roles, "password": "pass-word-1", "password2": "pass-word-1"})
        A.U.update(un, must_change=0)
    A.PUB.publish(A.LIVE_D, A.LIVE_W, "Test Reviewer", A.VERSION)
    m = A.U.get("max")
    for kind, title in (("problem", "Same photo on two lamps"), ("question", ""), ("request", "")):
        A.BOX.new(m, "Manager", kind, "Why do lamps 0203 and 0204 share a photo? Were both visited on the same day by the same person?", title=title, page="Errors", filters="December 2026, all groups",
                  numbers="2 lamps, to date", record="Lamp 0204, Riverside", link="/m/errors?year=2026&month=12", figures=A.PUB.info()["at"], copy=A.PUB.info()["id"])
    A.BOX.answer(A.BOX.all()[0]["id"], A.U.get("tester"), "0204 will be captured again. 0203 is right and is settled.")
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 5099, A.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return A


def view_only(ctx, pg, base, tag, report, A):
    """2.0: what a super admin and a manager see, the boxes that open over a page, and the joining page."""
    def look(name):
        pg.wait_for_timeout(200)
        pg.evaluate(SETTLE)
        report.extend(dict(f, page=name, size=tag) for f in pg.evaluate(FIND))
        if tag == "1366x768":                   # before the full-page picture, which folds an open side menu
            log_shot(pg, f"{tag} {name}")
        pg.screenshot(path=str(OUT / f"{tag}_{name.replace(' ', '_')}.png"), full_page=True)

    def sign_in(un):
        ctx.clear_cookies()
        pg.goto(base + "login")
        pg.fill("input[name=username]", un)
        pg.fill("input[name=password]", "pass-word-1")
        pg.click("button.primary")
        pg.wait_for_load_state("networkidle")
    sign_in("tester")
    pg.goto(base + "#users")
    pg.click("[data-useradd] [data-rpopen]")
    look("users roles open")
    pg.click("[data-useredit=sue]")
    look("users edit")
    sign_in("sue")
    pg.wait_for_selector("#p-dash", timeout=60000)
    look("super admin home")
    pg.hover("#side")
    pg.wait_for_timeout(500)
    pg.click("[data-rolebtn]")
    look("super admin roles")
    pg.goto(base + "#issues")
    look("super admin my questions")
    sign_in("max")
    for page, *_ in A.manager.PAGES:
        pg.goto(base + "m/" + page)
        look("manager " + page)
        a = pg.query_selector(".mtable a.mnum")
        if a:
            pg.goto(base.rstrip("/") + a.get_attribute("href"))
            look(f"manager {page} records")
    pg.click("[data-ask]")
    look("ask or flag")
    pg.goto(base + "m/questions")
    look("manager my questions")
    pg.goto(base + "m/find?q=02")
    look("manager find")
    pg.click("a.mnum")
    look("manager lamp")


def main():
    from playwright.sync_api import sync_playwright
    A = seed()
    base = "http://127.0.0.1:5099/"
    OUT.mkdir(exist_ok=True)
    report = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        for w, h in SIZES:
            tag = f"{w}x{h}"
            ctx = b.new_context(viewport={"width": w, "height": h})
            pg = ctx.new_page()
            errors = []
            pg.on("pageerror", lambda e: errors.append(str(e)))
            pg.goto(base + "login")
            pg.wait_for_load_state("networkidle")
            report += [dict(f, page="login", size=tag) for f in pg.evaluate(FIND)]
            pg.screenshot(path=str(OUT / f"{tag}_login.png"), full_page=True)
            if tag == "1366x768":
                log_shot(pg, f"{tag} login")
            pg.fill("input[name=username]", "tester")
            pg.fill("input[name=password]", "pass-word-1")
            pg.click("button.primary")
            pg.wait_for_load_state("networkidle")
            pids = pg.evaluate("Object.keys((window.PAGES||{}).pages||{})")
            items, _ = A.W.items("solar")
            visits = A.D.visits("solar")
            pids = [x for x in pids if x not in ("lamp", "survey")] + [f"lamp/{items[0]['id']}"] + ([f"survey/{visits[0]['id']}"] if visits else [])
            for pid in pids:
                pg.evaluate("pid => window.PremiumApp.go(pid)", pid)
                pg.wait_for_timeout(250)
                try:
                    pg.wait_for_load_state("networkidle", timeout=8000)
                except Exception:      # noqa: BLE001
                    pass
                pg.wait_for_timeout(500 if pid.startswith(("lamp/", "map")) else 150)
                pg.evaluate(SETTLE)
                found = pg.evaluate(FIND)
                report += [dict(f, page=pid, size=tag) for f in found]
                pg.screenshot(path=str(OUT / f"{tag}_{pid.replace('/', '_')[:40]}.png"), full_page=True)
                if tag == "1366x768" and ("all" in LOG_PAGES or pid in LOG_PAGES or pid.startswith(("lamp/", "survey/"))):
                    log_shot(pg, f"{tag} {pid}")
                    if pid in ("dash", "queue", "scorecard"):
                        print(f"--- table on {pid} ---\n" + pg.evaluate(DEBUG), flush=True)
            # the side menu, open
            pg.evaluate("() => window.PremiumApp.go('dash')")
            pg.hover("#side")
            pg.wait_for_timeout(600)
            pg.evaluate(SETTLE)
            report += [dict(f, page="side menu open", size=tag) for f in pg.evaluate(FIND)]
            pg.screenshot(path=str(OUT / f"{tag}_side_open.png"))
            if tag == "1366x768":
                log_shot(pg, f"{tag} side menu open")
            # the Sign out / Close app page, and the start page the desktop icon opens (kept from opening the app)
            pg.goto(base + "close")
            pg.wait_for_load_state("networkidle")
            report += [dict(f, page="close", size=tag) for f in pg.evaluate(FIND)]
            if tag == "1366x768":
                log_shot(pg, f"{tag} close")
            pg.route("**/version.js*", lambda r: r.abort())
            pg.goto(base + "static/premium/loading.html")
            pg.wait_for_timeout(1200)
            report += [dict(f, page="start page", size=tag) for f in pg.evaluate(FIND)]
            if tag == "1366x768":
                log_shot(pg, f"{tag} startpage")
            view_only(ctx, pg, base, tag, report, A)
            report += [dict(kind="script error", el=e, more="", page="any", size=tag) for e in errors]
            ctx.close()
        b.close()
    (OUT / "report.json").write_text(json.dumps(report, indent=1))
    by = {}
    for f in report:
        by.setdefault((f["page"], f["size"]), []).append(f)
    for (page, size), fs in sorted(by.items()):
        print(f"\n{page} at {size}: {len(fs)}")
        for f in fs[:25]:
            print(f"  - {f['kind']}: {f['el']} {f['more']}")
    print(f"\n{len(report)} layout problems found" if report else "\nNo layout problems found")
    return 1 if report else 0


if __name__ == "__main__":
    sys.exit(main())
