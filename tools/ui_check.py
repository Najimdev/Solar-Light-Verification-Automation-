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
  const scrolls = el => { for (let p = el; p && p !== document.body; p = p.parentElement) { const s = getComputedStyle(p); if (/(auto|scroll)/.test(s.overflowX + s.overflowY) || p.matches(".tblwrap,table,.leaflet-container,pre,.zoomer,.mapcard svg")) return true; } return false; };
  const name = el => { let s = el.tagName.toLowerCase(); if (el.id) s += "#" + el.id; if (el.classList.length) s += "." + Array.from(el.classList).slice(0, 3).join("."); const t = (el.innerText || el.getAttribute("aria-label") || "").trim().replace(/\s+/g, " ").slice(0, 60); return s + (t ? ' "' + t + '"' : ""); };
  const add = (kind, el, more) => { const k = kind + name(el); if (seen.has(k)) return; seen.add(k); out.push({ kind, el: name(el), more }); };
  const roots = [document.querySelector(".pg.on"), document.querySelector(".side"), document.querySelector(".topbar"), document.querySelector("[data-tabs]:not([hidden])"),
                 document.querySelector("[data-drawer]:not([hidden])"), document.querySelector(".authcard"), document.querySelector(".jobbar")].filter(Boolean);
  for (const root of roots) {
    const all = [root, ...root.querySelectorAll("*")];
    for (const el of all) {
      if (!vis(el) || el.closest("svg") && el.tagName.toLowerCase() !== "svg" || scrolls(el)) continue;
      const s = getComputedStyle(el), r = el.getBoundingClientRect();
      if (s.position === "fixed" && el !== root) continue;
      if (r.right > W + 1 && !el.closest(".side")) add("past the right edge of the window", el, Math.round(r.right - W) + " px");
      const ow = el.scrollWidth - el.clientWidth, oh = el.scrollHeight - el.clientHeight;
      if (el.clientWidth > 0 && ow > 2 && !el.closest(".side:not(.open):not(.pinned)")) {
        if (s.overflowX === "visible") add("content runs out of its box", el, ow + " px wider");
        else if (s.textOverflow !== "ellipsis" && el.children.length === 0) add("text cut off", el, ow + " px");
      }
      if (el.clientHeight > 0 && oh > 3 && s.overflowY === "visible" && s.height !== "auto" && /px/.test(s.height) && el.children.length === 0)
        add("text runs below its box", el, oh + " px taller");
      if ((s.display.includes("flex") || s.display.includes("grid")) && el.children.length <= 40) {
        const kids = Array.from(el.children).filter(k => vis(k) && !/(absolute|fixed)/.test(getComputedStyle(k).position));
        const rs = kids.map(k => k.getBoundingClientRect());
        for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
          const a = rs[i], b = rs[j], x = Math.min(a.right, b.right) - Math.max(a.left, b.left), y = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (x > 2 && y > 2) add("sits on top of another box", kids[i], "with " + name(kids[j]));
        }
      }
    }
  }
  if (document.documentElement.scrollWidth > W + 1) out.push({ kind: "page scrolls sideways", el: "html", more: (document.documentElement.scrollWidth - W) + " px" });
  return out;
}
"""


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
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 5099, A.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return A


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
                found = pg.evaluate(FIND)
                report += [dict(f, page=pid, size=tag) for f in found]
                pg.screenshot(path=str(OUT / f"{tag}_{pid.replace('/', '_')[:40]}.png"), full_page=True)
            # the side menu, open
            pg.evaluate("() => window.PremiumApp.go('dash')")
            pg.hover("#side")
            pg.wait_for_timeout(600)
            report += [dict(f, page="side menu open", size=tag) for f in pg.evaluate(FIND)]
            pg.screenshot(path=str(OUT / f"{tag}_side_open.png"))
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
