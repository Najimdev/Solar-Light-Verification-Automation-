/* Premium Project: page script.
   One page holds every screen; the hash picks which one shows. Lamp and survey
   pages load as fragments from the server. Every action posts to /api/... and
   the page reloads with the result, so what you see is always what is saved.
   Loading cue is the prepaid card app's: a thin bar at the top and a spinner
   on the pressed button. */
(function () {
"use strict";
const P = window.PAGES || {}, PG = P.pages || {}, IC = P.icons || {}, SL = P.slabel || {}, RN = P.rounds || [];
const LAMPS = window.LAMPS || [], ROUTES = (window.ROUTES || {}).routes || {};
const $ = (s, r) => (r || document).querySelector(s), $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
const mq = window.matchMedia ? matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
const RM = () => mq.matches;
const esc = t => String(t == null ? "" : t).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ic = k => IC[k] || "";
const lampById = id => LAMPS.find(x => String(x.id) === String(id));
let cur = null, dirty = false;
const VO = "viewonly" in document.body.dataset;      /* super admin: no "are you sure", the app says at once that nothing was changed */

/* ---------- loading cue (card app) */
const loadBar = $(".loadbar") || (() => { const d = document.createElement("div"); d.className = "loadbar"; document.body.appendChild(d); return d; })();
let busyN = 0;
function busy(btn, ms) {
  busyN++; document.body.classList.add("busy"); loadBar.classList.add("on");
  if (btn && btn.tagName === "BUTTON") btn.classList.add("spin");
  if (ms) setTimeout(() => idle(btn), ms);
}
function idle(btn) {
  busyN = Math.max(0, busyN - 1);
  if (!busyN) { document.body.classList.remove("busy"); loadBar.classList.remove("on"); }
  if (btn && btn.classList) btn.classList.remove("spin");
}
window.addEventListener("pageshow", () => { busyN = 0; document.body.classList.remove("busy"); loadBar.classList.remove("on"); $$("button.spin").forEach(b => b.classList.remove("spin")); });

/* ---------- the checks after an upload run in the background: progress line, then the results (card app) */
(function () {
  const bar = $("[data-job]"); if (!bar) return;
  const timer = setInterval(() => {
    fetch("/api/job").then(r => r.json()).then(j => {
      const p = $("progress", bar), n = $(".jobcount", bar), lab = $(".joblabel", bar);
      if (j.running) { p.max = j.total; p.value = j.done; n.textContent = Math.ceil(j.done / 2) + " / " + Math.floor(j.total / 2) + " lamps"; if (j.label) lab.textContent = j.label + ": the new upload is saved; the photo and number checks run now. This page shows the results when they are done."; return; }
      clearInterval(timer);
      if (!dirty) { lab.textContent = "Checks finished. Showing the results…"; setTimeout(() => location.reload(), 600); }
      else lab.textContent = "Checks finished. Save your answers, then refresh to see the results.";
    }).catch(() => {});
  }, 1500);
})();

/* ---------- toasts */
function toast(t, kind) {
  const box = $("[data-toasts]"); if (!box || !t) return;
  const d = document.createElement("div"); d.className = "toast " + (kind || "ok"); d.textContent = t; box.appendChild(d);
  setTimeout(() => { d.classList.add("out"); setTimeout(() => d.remove(), 400); }, kind === "warn" ? 5200 : 3400);
}

/* ---------- talking to the server */
function reload(go) {
  try { sessionStorage.setItem("pscroll", JSON.stringify([go || location.hash.slice(1), scrollY])); } catch (e) {}
  if (go && location.hash.slice(1) !== go) { location.hash = go; }
  location.reload();
}
function download(url) {
  const f = document.createElement("iframe"); f.hidden = true; f.src = url; document.body.appendChild(f);
  setTimeout(() => f.remove(), 60000);
}
function post(url, data, btn, opts) {
  opts = opts || {};
  busy(btn);
  return fetch(url, { method: "POST", body: data, headers: { "X-Requested-With": "fetch" } })
    .then(r => r.json().catch(() => ({ ok: false, toast: "The app answered with an error (" + r.status + "). Nothing was changed." })))
    .then(j => {
      if (j.login) { location.href = j.go || "/login"; return j; }
      if (!j.ok) { idle(btn); toast(j.toast || "That did not work.", "warn"); return j; }
      if (opts.quiet) { idle(btn); if (j.toast && !opts.silent) toast(j.toast, j.warn ? "warn" : "ok"); return j; }
      try { sessionStorage.setItem("ptoast", JSON.stringify([j.toast || "", j.warn ? "warn" : "ok"])); } catch (e) {}
      if (j.download) { download(j.download); setTimeout(() => reload(j.go || opts.go), 1800); }
      else reload(j.go || opts.go);
      return j;
    })
    .catch(() => { idle(btn); toast("Could not reach the app. Is the black start window still open?", "warn"); return { ok: false }; });
}
function fields(el) {
  const fd = new FormData();
  Object.keys(el.dataset).forEach(k => { if (/^f[A-Z]/.test(k)) fd.append(k.charAt(1).toLowerCase() + k.slice(2), el.dataset[k]); });
  return fd;
}

/* ---------- Before going live: the wipe button works only once WIPE is typed */
document.addEventListener("input", e => {
  const c = e.target.closest && e.target.closest("[data-wipeconfirm]"); if (!c) return;
  const b = $("[data-wipebtn]", c.form); if (b) b.disabled = c.value.trim().toUpperCase() !== "WIPE";
});

/* ---------- page switching */
function base(pid) { return String(pid || "").split("/")[0]; }
function crumbs(pid) {
  /* Solar Light > section > task > page, from the side menu itself, so the breadcrumbs always match it (1.9).
     A detail page (a lamp, a survey) also shows the list it opens from. */
  const b = base(pid), ol = $("[data-crumbs]"); if (!ol || !PG[b]) return;
  let [, label, sect] = PG[b];
  if (sect === "Projects") {
    if (b === "projects") { ol.innerHTML = '<li><span aria-current="page" class="here">' + ic("layers") + " All projects</span></li>"; return; }
    ol.innerHTML = '<li><a href="#projects" data-go="projects">' + ic("layers") + '<span>Projects</span></a></li><li><span aria-current="page" class="here">' + esc(label) + "</span></li>"; return;
  }
  let h = b === "dash" ? '<li><span aria-current="page" class="here">' + ic("home") + " Solar Light</span></li>" : '<li><a href="#dash" data-go="dash">' + ic("home") + "<span>Solar Light</span></a></li>";
  if (b === "dash") { ol.innerHTML = h; return; }
  const g = groupOf(b), here = ALIAS[b] || b;
  if (g && g[4]) h += '<li><span class="sect">' + esc(g[4]) + "</span></li>";
  if (g && g[3].length > 1 && g[1] !== label && !ALIAS[b]) h += '<li><a href="#' + g[5] + '" data-go="' + g[5] + '">' + esc(g[1]) + "</a></li>";
  if (ALIAS[b]) { const t = g && g[3].find(x => x[0] === here); if (t) h += '<li><a href="#' + t[0] + '" data-go="' + t[0] + '">' + esc(t[1]) + "</a></li>"; }
  ol.innerHTML = h + '<li><span aria-current="page" class="here">' + esc(label) + "</span></li>";
}
const GROUPS = P.groups || [], ALIAS = { lamp: "queue", survey: "rounds" };
function groupOf(b) { b = ALIAS[b] || b; return GROUPS.find(g => g[3].some(t => t[0] === b)) || GROUPS.find(g => (g[0] === "home" && b === "dash") || (g[0] === "settings" && b === "settings")); }
function tabs(pid) {
  /* as in the card app: the menu group's pages are tabs at the top of the page */
  const b = base(pid), nav = $("[data-tabs]"); if (!nav || !PG[b]) return;
  const g = groupOf(b);
  $$(".side nav a[data-grp]").forEach(a => { const on = !!g && a.dataset.grp === g[0]; a.classList.toggle("on", on); if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  if (!g || g[3].length < 2) { nav.hidden = true; nav.innerHTML = ""; return; }
  const here = ALIAS[b] || b;
  nav.hidden = false;
  nav.innerHTML = '<span class="gtitle">' + ic(g[2]) + "<b>" + esc(g[1]) + "</b></span><ul>" + g[3].map(t => '<li><a href="#' + t[0] + '" data-go="' + t[0] + '" class="' + (t[0] === here ? "on" : "") + '"' + (t[0] === here ? ' aria-current="page"' : "") + ">" + ic(t[2]) + "<span>" + esc(t[1]) + "</span>" + (t[3] ? '<span class="pill">' + t[3] + "</span>" : "") + "</a></li>").join("") + "</ul>";
  { const ul = $("ul", nav), on = $("a.on", nav); if (ul && on) { const li = on.parentNode; if (li.offsetLeft + li.offsetWidth > ul.scrollLeft + ul.clientWidth || li.offsetLeft < ul.scrollLeft) ul.scrollLeft = li.offsetLeft - 24; } }
}
/* Back on a detail page (a lamp, a survey) returns to the page it was opened from: the queue, the map, a profile, Home */
let BACK = "";
function setBack(scope) {
  $$("[data-back]", scope || document).forEach(a => {
    const d = ALIAS[cur]; const to = BACK && PG[base(BACK)] && base(BACK) !== cur ? BACK : d; if (!to) return;
    a.setAttribute("href", "#" + to); a.dataset.go = to; const l = $("[data-backlabel]", a); if (l) l.textContent = PG[base(to)][1];
  });
}
function pjName(pid) {
  const n = $("[data-pjname]"); if (!n) return; const b = base(pid), sect = PG[b] ? PG[b][2] : "";
  n.textContent = /^p-/.test(b) ? PG[b][1] : sect === "Projects" ? "All projects" : "Solar Light";
  $$("[data-pjmenu] a").forEach(a => a.classList.toggle("on", (a.dataset.go === "dash" && n.textContent === "Solar Light") || a.dataset.go === b));
}
function swap(pid) {
  const b = base(pid), sec = b === "final" ? "queue" : b, el = document.getElementById("p-" + sec);
  if (!el) return;
  $$(".pg").forEach(p => p.classList.remove("on")); void el.offsetWidth; el.classList.add("on");
  $$(".side nav a").forEach(a => { const on = a.dataset.group === PG[b][0] && b !== "whatsnew"; a.classList.toggle("on", on); if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  if (!ALIAS[b]) BACK = pid;              // the list a detail page goes back to
  cur = b; crumbs(pid); tabs(pid); pjName(pid); setBack();
  if (window.onSwap) window.onSwap(b);
  document.title = PG[b][1] + " · Premium Project";
  if (sec === "queue") queueMode(b === "final");
  countUp(el);
  if (b === "map") enterMap();
  if (b === "dash") setTimeout(dashMap, 50);
  if (b === "rounds") applyRounds();
  if (el.dataset.lazy && !el.dataset.loaded) loadPage(el);
  if (b === "lamp") loadLamp(pid.split("/")[1]);
  if (b === "survey") loadSurvey(pid.split("/")[1]);
  tabbar();
}
/* pages made only when opened: fetch once, then they stay until the next reload */
function loadPage(el) {
  el.dataset.loaded = "1";
  return fetch("/frag/page/" + el.dataset.lazy).then(r => { if (r.status === 401) { location.href = "/login"; return Promise.reject(401); } return r.ok ? r.text() : Promise.reject(r.status); }).then(h => {
    const t = document.createElement("div"); t.innerHTML = h;
    const s = t.querySelector("#p-" + el.dataset.lazy); el.innerHTML = s ? s.innerHTML : h; countUp(el);
  }).catch(() => { el.dataset.loaded = ""; el.innerHTML = '<div class="emptystate">' + ic("search") + "<b>Could not load this page.</b></div>"; });
}
function go(pid, push) {
  pid = String(pid || ""); const b = base(pid);
  if (!PG[b]) pid = "dash";
  if (dirty && !/^(lamp|survey)$/.test(base(pid))) { dirty = false; reload(pid); return; }
  if (push !== false && location.hash !== "#" + pid) { try { history.pushState(null, "", "#" + pid); } catch (e) {} }
  if (pid === cur && !/\//.test(pid)) { window.scrollTo({ top: 0, behavior: RM() ? "auto" : "smooth" }); return; }
  const run = () => { swap(pid); window.scrollTo(0, 0); };
  if (document.startViewTransition && !RM() && cur && b !== cur) document.startViewTransition(run); else run();
}
window.addEventListener("popstate", () => go(location.hash.slice(1) || "dash", false));

/* ---------- small things */
function countUp(scope) {
  $$("[data-count]", scope).forEach(b => {
    const n = +b.dataset.count, suf = b.textContent.trim().endsWith("%") ? "%" : "";
    if (RM() || !window.requestAnimationFrame || !n) { b.textContent = n + suf; return; }
    let t0 = null; const step = ts => { t0 = t0 || ts; const k = Math.min(1, (ts - t0) / 900); b.textContent = Math.round(n * (1 - Math.pow(1 - k, 3))) + suf; if (k < 1) requestAnimationFrame(step); };
    requestAnimationFrame(step);
  });
}
function riskTint(scope) { $$(".risk", scope).forEach(s => { const v = +s.dataset.risk; s.classList.add(v >= 60 ? "high" : v >= 30 ? "mid" : "low"); }); }
function openDrawer(title, html) { $("[data-drawtitle]").textContent = title; $("[data-drawbody]").innerHTML = html; $("[data-drawer]").hidden = false; const s = $("[data-scrim]"); if (s) s.hidden = false; const c = $("[data-drawclose]"); if (c) c.focus(); }
function closeDrawer() { const d = $("[data-drawer]"); if (d) d.hidden = true; const s = $("[data-scrim]"); if (s) s.hidden = true; }
function closeLayers() { const p = $("[data-palette]"); if (p) p.hidden = true; closeZoom(); hidePop(); closeDrawer(); endTour(); const b = $("[data-bell-panel]"); if (b) b.hidden = true; projPanel(false); }
function flash(el) { if (!el) return; el.classList.remove("flash"); void el.offsetWidth; el.classList.add("flash"); }

/* ---------- project filter, shared by every list */
let PF = "all";
function setPF(v, quiet) {
  PF = v || "all"; document.body.dataset.pf = PF;
  try { localStorage.setItem("ppf", PF); } catch (e) {}
  $$("[data-pfset]").forEach(b => { const on = b.dataset.pfset === PF; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  $$("[data-proj]").forEach(el => { if (el.closest(".pswitch") || el.hasAttribute("data-pfkeep")) return; el.classList.toggle("pfhide", PF !== "all" && el.dataset.proj !== PF); });
  applyQ(cur === "final"); bcount();
  const un = $("[data-uqn]"); if (un) un.textContent = $$("[data-uq-rows] tr").filter(r => !r.classList.contains("pfhide")).length;
  if (!quiet) { const b = $('[data-pfset="' + PF + '"]'); toast(PF === "all" ? "Every list now shows items from all projects." : "Every list now shows " + (b ? b.textContent.trim() : PF) + " only."); }
}
function bcount() { $$(".bcol").forEach(c => { const n = $("[data-bcount]", c); if (n) n.textContent = $$(".bcard", c).filter(x => !x.classList.contains("pfhide")).length; }); }

/* ---------- review queue */
function queueMode(final) { const t = $("[data-qtitle]"); if (t) t.textContent = final ? "Waiting for final approval" : "Review queue"; applyQ(final, true); }
function val(s) { const e = $(s); return e ? e.value : ""; }
function applyQ(final, skel) {
  const tbl = $("[data-qtable]"); if (!tbl) return;
  const v = val("[data-qverdict]"), g = val("[data-qgroup]"), is = val("[data-qissue]"), fa = val("[data-qfa]"), st = val("[data-qstage]"), q = val("[data-qsearch]").toLowerCase().trim(), sh = val("[data-qshow]"), me = document.body.dataset.me || "";
  let n = 0; const vis = [];
  $$("tr.clickable", tbl).forEach(r => {
    const d = r.dataset;
    const ok = (!v || d.st === v) && (!g || d.group === g) && (!is || d.issue === is) && (!fa || d.fa === fa) && (!st || d.stage === st)
      && (!q || r.textContent.toLowerCase().includes(q)) && (sh !== "mine" || d.who === me) && (sh !== "sure" || d.sure === "1") && (!final || d.stage === "submitted") && (PF === "all" || d.proj === PF);
    r.classList.toggle("hide", !ok); if (ok) { n++; vis.push(r); }
  });
  const c = $("[data-qcount]"); if (c) c.textContent = n;
  const em = $("[data-qempty]"); if (em) em.hidden = n > 0; tbl.classList.toggle("isempty", n === 0);
  const sb = $("[data-samebulk]");
  if (sb) { sb.hidden = !(is && n > 0); $("[data-sbn]").textContent = n; $("[data-sbissue]").textContent = is; }
  if (skel && !RM()) { const s = $("[data-qskel]"); if (s) { s.classList.add("show"); setTimeout(() => s.classList.remove("show"), 380); } }
}
function sortQ() {
  const tbl = $("[data-qtable]"); if (!tbl) return; const how = val("[data-qsort]") || "prio";
  const rows = $$("tr.clickable", tbl), body = rows.length ? rows[0].parentNode : null; if (!body) return;
  const key = { prio: r => -(+r.dataset.risk || 0), high: r => -(+r.dataset.risk || 0), low: r => +r.dataset.risk || 0,
                num: r => r.dataset.num, new: r => r.dataset.dt ? -Date.parse(r.dataset.dt) || 0 : 0 }[how];
  rows.sort((a, b) => { const x = key(a), y = key(b); return x < y ? -1 : x > y ? 1 : 0; }).forEach(r => body.appendChild(r));
}
function clearQ() { ["[data-qverdict]", "[data-qgroup]", "[data-qissue]", "[data-qfa]", "[data-qstage]", "[data-qsearch]", "[data-qshow]"].forEach(s => { const e = $(s); if (e) e.value = ""; }); applyQ(cur === "final"); }
["[data-qverdict]", "[data-qgroup]", "[data-qissue]", "[data-qfa]", "[data-qstage]", "[data-qshow]"].forEach(s => { const e = $(s); if (e) e.addEventListener("change", () => applyQ(cur === "final")); });
const qs = $("[data-qsearch]"); if (qs) qs.addEventListener("input", () => applyQ(cur === "final"));
const qso = $("[data-qsort]"); if (qso) qso.addEventListener("change", sortQ);

/* ---------- lamp page (fragment) */
let lampId = null;
function frag(url, box, after) {
  if (!box) return Promise.resolve();
  busy(null); box.classList.add("loading");
  return fetch(url).then(r => { if (r.status === 401) { location.href = "/login"; return Promise.reject(401); } return r.ok ? r.text() : Promise.reject(r.status); }).then(h => {
    box.innerHTML = h; box.classList.remove("loading"); idle(null); riskTint(box); countUp(box); if (after) after(box);
  }).catch(st => { idle(null); box.classList.remove("loading"); box.innerHTML = '<div class="emptystate">' + ic("search") + "<b>" + (st === 404 ? "This item is not in the data any more." : "Could not load this page.") + '</b><a class="button small" href="#queue" data-go="queue">Back to the list</a></div>'; });
}
function loadLamp(id, force) {
  if (!id) { const f = LAMPS.find(L => L.st === "flag") || LAMPS[0]; if (!f) return Promise.resolve(); id = f.id; }
  if (id === lampId && !force) return Promise.resolve();
  lampId = id;
  return frag("/frag/lamp/" + encodeURIComponent(id), $("[data-lampfrag]"), () => { counts(); spy(); lampMini($("[data-lampfrag]")); setBack($("[data-lampfrag]")); });
}
function stick() { return $("#p-lamp .rvstick") || {}; }
function counts() {
  const page = $("#p-lamp"); if (!page) return;
  const ids = {}; $$(".flag[data-flag]", page).forEach(f => { ids[f.dataset.alert] = ids[f.dataset.alert] || f.classList.contains("decided"); });
  const total = Object.keys(ids).length, d = Object.values(ids).filter(Boolean).length;
  const dc = $("[data-decided]", page); if (dc) dc.textContent = d + " / " + total;
  const ic_ = $(".issuecount", page); if (ic_) ic_.classList.toggle("alldone", d === total);
  const fo = $("[data-fopen]", page); if (fo) fo.textContent = total - d;
  $$('[data-stagebtn][data-gonext]', page).forEach(b => { if (b.dataset.stagebtn === "returned") return; b.classList.toggle("ready", d === total); b.setAttribute("aria-disabled", d === total ? "false" : "true"); });
  $$(".sumtile.hasopen", page).forEach(tl => { const s = $("#sec-" + tl.dataset.tile, page); const open = s ? $$(".flag:not(.decided)", s).length : 0; const c = $(".tilecount", tl); if (c) c.textContent = open ? open + " to decide" : "Decided"; tl.classList.toggle("decided", !open); });
}
function decide(btn) {
  const k = btn.dataset.fact, alert = btn.dataset.alert, cap = btn.closest("[data-wholefile]") ? "" : (stick().dataset ? stick().dataset.cap : "");
  const fd = new FormData(); fd.append("alert", alert); fd.append("cap", cap || ""); fd.append("code", btn.dataset.code || ""); fd.append("state", k);
  const inLamp = !!btn.closest("#p-lamp");
  post("/api/flag", fd, btn, { quiet: inLamp }).then(j => {
    if (!j.ok || !inLamp) return; dirty = true;
    $$('[data-alert="' + CSS.escape(alert) + '"].flag, .fitem[data-alert="' + CSS.escape(alert) + '"]').forEach(x => {
      const st = $("[data-st]", x); x.classList.remove("is-confirmed", "is-cleared", "is-dismissed");
      if (k === "undo") { x.classList.remove("decided"); if (st) st.textContent = "Open"; }
      else { x.classList.add("decided", "is-" + k); if (st) st.textContent = k === "confirmed" ? "Confirmed" : "Cleared"; }
    });
    counts();
  });
}
function nextOpen() {
  const s = $("#p-lamp .flag:not(.decided)"); if (!s) { toast("Every flag is decided. You can submit."); return; }
  const sec = s.closest(".rvsec"); if (sec) sec.classList.remove("folded");
  s.scrollIntoView({ behavior: RM() ? "auto" : "smooth", block: "center" }); s.classList.remove("shake"); void s.offsetWidth; s.classList.add("shake");
}
function stage(btn) {
  const s = stick().dataset || {}, form = btn.closest("form") || $("#p-lamp [data-decide]");
  if (btn.getAttribute("aria-disabled") === "true" && !btn.dataset.force) { toast("Decide each flag first: confirm or clear it.", "warn"); nextOpen(); return; }
  if (btn.dataset.confirm && !VO && !confirm(btn.dataset.confirm)) return;
  const fd = form ? new FormData(form) : new FormData();
  fd.append("cap", s.cap); fd.append("stage", btn.dataset.stagebtn);
  if (btn.dataset.force) fd.append("force", "1");
  const nxt = btn.dataset.gonext && s.next ? "lamp/" + s.next : (btn.dataset.gonext ? "queue" : location.hash.slice(1));
  dirty = false; post("/api/stage", fd, btn, { go: nxt });
}
function lampNav(d) { const s = stick().dataset || {}; const id = d > 0 ? s.next : s.prev; if (id) go("lamp/" + id); else toast(d > 0 ? "This is the last lamp in the list." : "This is the first lamp in the list."); }
function jumpSec(id) {
  const page = $("#p-" + (cur === "final" ? "queue" : cur)) || document;
  const s = $("#sec-" + id, page) || $("#sec-" + id); if (!s) return; s.classList.remove("folded");
  s.scrollIntoView({ behavior: RM() ? "auto" : "smooth", block: "start" }); flash(s);
}
function spy() { if (cur !== "lamp") return; let c2 = null; $$("#p-lamp .rvsec").forEach(s => { if (s.getBoundingClientRect().top < 240) c2 = s.id.replace("sec-", ""); }); $$("#p-lamp [data-tile]").forEach(t => t.classList.toggle("here", t.dataset.tile === c2)); }
function zoom(el) {
  const pic = el.querySelector("img,svg"); if (!pic) return; closeZoom();
  const plate = el.classList.contains("ocrcut");
  const z = document.createElement("div"); z.className = "zoomer"; z.setAttribute("role", "dialog"); z.setAttribute("aria-label", "Zoomed picture");
  z.innerHTML = '<div class="zbox"><div class="zimg"></div><div class="zbar"><span class="small">' + (plate ? "The part of the Up close photo the number reader used" : esc(el.title && el.title !== "Click to zoom" ? el.title : "Photo")) + '</span><label class="small">Zoom <input type="range" min="1" max="4" step="0.1" value="1" data-zrange aria-label="Zoom"></label>' + (plate && el.closest("#p-lamp") ? '<button type="button" class="small" data-zreread>Read again</button>' : "") + '<button type="button" class="small ghost" data-zclose>Close</button></div></div>';
  const cl = pic.cloneNode(true); if (cl.dataset && cl.dataset.full) { cl.src = cl.dataset.full; cl.removeAttribute("loading"); }
  $(".zimg", z).appendChild(cl); document.body.appendChild(z);
  const img = $(".zimg > *", z); $("[data-zrange]", z).addEventListener("input", e => { img.style.transform = "scale(" + e.target.value + ")"; });
  $("[data-zclose]", z).addEventListener("click", closeZoom);
  const rr = $("[data-zreread]", z); if (rr) rr.addEventListener("click", () => { closeZoom(); const b = $("#p-lamp [data-reread]"); if (b) reread(b); });
}
function closeZoom() { const z = $(".zoomer"); if (z) z.remove(); }
function reread(btn) {
  const id = btn.dataset.reread, c = $("#p-lamp .ocrcut"); if (c) c.classList.add("reading");
  post("/api/reread/" + encodeURIComponent(id), new FormData(), btn, { quiet: true }).then(j => { if (c) c.classList.remove("reading"); if (j.ok) { dirty = true; loadLamp(id, true); } });
}
function sbs(btn) { const b = $("#p-lamp [data-sbsbox]"); if (!b) return; b.hidden = !b.hidden; btn.setAttribute("aria-expanded", !b.hidden); btn.classList.toggle("on", !b.hidden); if (!b.hidden) b.scrollIntoView({ behavior: RM() ? "auto" : "smooth", block: "nearest" }); }

/* ---------- monitoring survey (fragment) */
let surveyId = null;
function loadSurvey(vid, force) {
  if (!vid) { const r = $('[data-rtable] tr[data-go^="survey/"]'); if (!r) { const b = $("[data-surveyfrag]"); if (b && !b.innerHTML.trim()) b.innerHTML = '<div class="emptystate">' + ic("search") + '<b>No survey uploaded yet.</b><span class="small muted">Upload a monitoring export under SW Maps uploads, with the round picked.</span></div>'; return Promise.resolve(); } vid = r.dataset.go.split("/")[1]; }
  if (vid === surveyId && !force) return Promise.resolve();
  surveyId = vid;
  return frag("/frag/survey/" + encodeURIComponent(vid), $("[data-surveyfrag]"), box => {
    setBack(box);
    const h = $("[data-hours]", box), o = $("[data-hoursout]", box);
    if (h) { h.addEventListener("input", () => { if (o) o.textContent = h.value + " h"; }); h.addEventListener("change", () => answer(box, "hours", h.value, null)); }
  });
}
function answer(box, field, value, btn) {
  const el = box && box.matches && box.matches("[data-vid]") ? box : $("[data-vid]", box), vid = el && el.dataset; if (!vid) return;
  const fd = new FormData(); fd.append(field, value); dirty = true;
  post("/api/visit/" + vid.vid, fd, btn, { quiet: true, silent: true }).then(j => { if (j.ok) toast("Answer saved."); });
}

/* ---------- uploads and forms */
function chosen(input) {
  const box = input.closest("form") && $("[data-chosen]", input.closest("form"));
  if (box) box.textContent = input.files.length ? Array.from(input.files).map(f => f.name).join(", ") : "";
}
$$("[data-dropin]").forEach(inp => {
  const drop = inp.closest(".drop") || inp.parentNode;
  ["dragenter", "dragover"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach(ev => drop.addEventListener(ev, e => { e.preventDefault(); drop.classList.remove("over"); if (ev === "drop" && e.dataTransfer && e.dataTransfer.files.length) { try { inp.files = e.dataTransfer.files; } catch (x) {} chosen(inp); } }));
});
document.addEventListener("change", e => {
  const t = e.target;
  if (t.matches("[data-dropin]")) chosen(t);
  if (t.matches("[data-autosubmit]") && t.files && t.files.length) { const f = t.closest("form"); if (f) submitForm(f, t.closest("label") || t); }
  if (t.matches("[data-autosave]")) { const f = t.closest("form"); if (f) submitForm(f, t); }
  if (t.matches("[data-kind]")) { const r = $("[data-roundsel]", t.closest("form")); if (r) r.hidden = t.value !== "monitoring"; }
  if (t.matches("[data-check]")) swCount();
  if (t.matches("select[data-tf]")) tplEval(t.closest("[data-tpl]"));
  if (t.matches("[data-apr]")) { const l = t.closest(".achip"); if (l) l.classList.toggle("on", t.checked); }
  if (t.matches("[data-apfiles],[data-aptpls]")) apRender();
  if (t.matches("[data-checkall]")) { const f = t.closest("form") || t.closest("table"); $$('input[type=checkbox][name="cap"]', f).forEach(c => { c.checked = t.checked; }); }
  if (t.matches("[data-rsel]")) stopReplay(true);
});
function pvFile(f) {
  const tone = { green: "Looks fine", amber: "Have a look", red: "Do not import as it is" }[f.verdict] || "";
  let h = '<div class="pvfile ' + esc(f.verdict) + '"><h4>' + esc(f.file) + '</h4><div class="small muted">' + esc(f.kind_label) + " · " + Math.max(1, Math.round(f.size / 1024)) + " KB · <b>" + esc(tone) + "</b></div><ul>";
  if (f.before) h += "<li><b>Uploaded before.</b> The same file is already in the app, so it would not be added again.</li>";
  (f.problems || []).forEach(p => { h += "<li>" + esc(p) + "</li>"; });
  (f.exports || []).forEach(e => {
    if (!e.accepted) { h += "<li><b>" + esc(e.label) + ":</b> not the approved template (" + esc(e.reason) + ", " + e.score + "% match).</li>"; return; }
    h += "</ul><div class=\"small\" style=\"margin-top:6px\"><b>" + esc(e.label) + "</b> · " + esc(e.template) + " · " + e.score + "% template match</div>" +
      '<div class="pvnums"><span><b>' + e.rows + "</b>lamps</span><span><b>" + e.new + "</b>new lamp numbers</span><span><b>" + e.seen + "</b>already in the app</span><span><b>" + e.photos + "</b>photos</span></div><ul>";
    if (e.seen) h += "<li>Lamp numbers already in the app: " + e.seen_list.map(esc).join(", ") + (e.seen > e.seen_list.length ? " and more" : "") + ".</li>";
    if (e.repeated.length) h += "<li>Numbers used twice in this file: " + e.repeated.map(esc).join(", ") + ".</li>";
    if (e.no_num) h += "<li>" + e.no_num + " row" + (e.no_num === 1 ? " has" : "s have") + " no lamp number.</li>";
    if (e.miss_photo) h += "<li>" + e.miss_photo + " lamp" + (e.miss_photo === 1 ? " is" : "s are") + " missing a photo.</li>";
    if (e.unknown.length) h += "<li>Not on the allocation sheet: " + e.unknown.map(esc).join(", ") + ".</li>";
    else if (!e.checked_comms) h += '<li class="muted">No allocation sheet yet, so communities were not checked.</li>';
  });
  return h + "</ul></div>";
}
function preview(form, btn) {
  const b = btn && btn.tagName === "BUTTON" ? btn : $('button[type=submit]', form);
  busy(b);
  fetch("/api/upload/preview", { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" } })
    .then(r => r.json().catch(() => ({ ok: false, toast: "The app answered with an error (" + r.status + "). Nothing was saved." })))
    .then(j => {
      idle(b);
      if (j.login) { location.href = "/login"; return; }
      if (!j.ok) { toast(j.toast || "Could not read the files.", "warn"); return; }
      const fs = j.files || [], red = fs.filter(f => f.verdict === "red").length, amber = fs.filter(f => f.verdict === "amber").length;
      const head = '<p class="small">' + (red ? red + " of " + fs.length + " file" + (fs.length === 1 ? "" : "s") + " should not go in as they are. " : "") + (amber ? amber + " to have a look at. " : "") +
        (!red && !amber ? "Everything looks fine. " : "") + "Nothing is saved until you press Import.</p>";
      openDrawer("Before you import: " + fs.length + " file" + (fs.length === 1 ? "" : "s") + " for " + (j.project || "the project"),
        head + fs.map(pvFile).join("") + '<div class="pvacts"><button type="button" class="ghost" data-pvcancel>Cancel</button><button type="button" class="primary" data-pvimport>' + ic("upload") + " Import</button></div>");
      PVFORM = form;
    })
    .catch(() => { idle(b); toast("Could not reach the app. Is the black start window still open?", "warn"); });
}
let PVFORM = null;
function submitForm(form, btn) {
  const url = form.dataset.apiform || form.getAttribute("action");
  if (!url) return;
  if (form.matches("[data-upform]")) {
    const files = $$("input[type=file]", form).reduce((n, i) => n + i.files.length, 0);
    if (!files) { toast("Choose a file first.", "warn"); return; }
    if (form.matches("[data-preview]") && !form.dataset.pvok) { preview(form, btn); return; }
    delete form.dataset.pvok;
  }
  if (form.matches("[data-addproj]")) { const ok = apCheck(); if (!ok.name) { toast("Give the project a name first.", "warn"); return; } }
  if (form.dataset.confirm && !VO && !confirm(form.dataset.confirm)) return;
  post(url, new FormData(form), btn && btn.tagName === "BUTTON" ? btn : $('button[type=submit],button:not([type])', form), { go: form.dataset.go });
}
document.addEventListener("submit", e => {
  const f = e.target; if (!f.matches("[data-apiform],[data-upform]")) return;
  e.preventDefault(); submitForm(f, e.submitter);
});

/* ---------- monitoring rounds and project overview */
let ROUND = ($("#p-rounds") || { dataset: {} }).dataset.cur || "inst", SF = "";
function applyRounds() {
  const tbl = $("[data-rtable]"); if (!tbl) return;
  $$("[data-rtab]").forEach(b => { const on = b.dataset.rtab === ROUND; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  $$("[data-rsf]").forEach(b => { const on = b.dataset.rsf === SF; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  $$("[data-rcol]", tbl).forEach(c => c.classList.toggle("rcur", c.dataset.rcol === ROUND));
  const rows = $$("tr[data-mi]", tbl); let n = 0; const cnt = {};
  rows.forEach(r => { const s = r.dataset[ROUND] || "none"; cnt[s] = (cnt[s] || 0) + 1; const ok = !SF || s === SF; r.classList.toggle("hide", !ok); if (ok) n++; });
  const em = $("[data-rempty]"); if (em) em.hidden = n > 0;
  const tot = rows.length, seen = tot - (cnt.none || 0), w = cnt.working || 0, miss = (cnt.stolen || 0) + (cnt.removed || 0) + (cnt.missing || 0), prob = (cnt.dim || 0) + (cnt.faulty || 0) + (cnt.damaged || 0);
  const box = $("[data-roundsum]"); if (!box) return;
  if (ROUND === "inst") box.innerHTML = '<div class="rs"><b data-count="' + tot + '">' + tot + '</b><small>lamps installed and checked</small></div>';
  else if (!seen) box.innerHTML = '<div class="rs"><b>0</b><small>visits so far in this round</small></div><div class="rs"><b>' + tot + "</b><small>lamps to visit</small></div>";
  else box.innerHTML = '<div class="rs"><b>' + seen + " of " + tot + '</b><small>lamps visited</small></div><div class="rs good"><b>' + w + "</b><small>working (" + Math.round(100 * w / Math.max(seen, 1)) + '%)</small></div><div class="rs warn"><b>' + prob + '</b><small>dim, faulty or damaged</small></div><div class="rs bad"><b>' + miss + "</b><small>stolen, removed or missing</small></div>";
  countUp(box);
}
function pFilter() {
  const f = {}; $$("[data-pf]").forEach(s => { f[s.dataset.pf] = s.value; }); let n = 0;
  const rows = $$("[data-ptable] tr[data-comm]");
  rows.forEach(r => { const ok = (!f.state || r.dataset.state === f.state) && (!f.lga || r.dataset.lga === f.lga) && (!f.group || r.dataset.group === f.group); r.classList.toggle("hide", !ok); if (ok) n++; });
  const em = $("[data-pempty]"); if (em) em.hidden = n > 0;
  const note = $("[data-pfnote]"); if (note) note.textContent = n === rows.length ? "Showing all " + n + " communities" : "Showing " + n + " of " + rows.length + " communities";
}
$$("[data-pf]").forEach(s => s.addEventListener("change", pFilter));
function reportPreview(b) {
  const d = b.dataset, k = d.rpreview;
  openDrawer(d.rname, '<p class="muted">' + esc(d.rwhat) + '</p><div class="rpvw"><div class="rpage"><b>' + esc(d.rname) + '</b><small>' + esc(d.rwhen) + '</small><i class="rl w80"></i><i class="rl w60"></i><div class="rbars"><i style="height:70%"></i><i style="height:55%"></i><i style="height:82%"></i><i style="height:40%"></i></div><i class="rl w90"></i><i class="rl w70"></i></div></div>' +
    '<p class="small muted">The Excel has one sheet per community. The PDF has the counts and charts.</p><div class="row"><a class="button small primary" href="/download/report/' + encodeURIComponent(k) + '.xlsx" data-dl>' + ic("download") + ' Excel</a><a class="button small" href="/download/report/' + encodeURIComponent(k) + '.pdf" data-dl>PDF</a></div>');
}

/* ---------- archive */
function sealCheck(btn) {
  const marks = $$("[data-sealok]"); marks.forEach(s => { s.hidden = true; });
  busy(btn);
  fetch("/api/seal/check", { method: "POST", body: new FormData() }).then(r => r.json()).then(j => {
    idle(btn); const res = j.results || {};
    marks.forEach((s, i) => setTimeout(() => {
      const r = res[s.dataset.sealok]; s.hidden = false;
      if (r === false) { s.classList.add("bad"); s.innerHTML = ic("alert") + " Changed since sealing"; }
    }, RM() ? 0 : 120 * (i + 1)));
    toast(j.toast || "Checked.", j.warn ? "warn" : "ok");
  }).catch(() => { idle(btn); toast("Could not reach the app.", "warn"); });
}
function openSeal(b) {
  openDrawer("Seal for lamp " + b.dataset.num, '<p class="small muted">Loading…</p>');
  fetch("/frag/seal/" + encodeURIComponent(b.dataset.sealview)).then(r => r.text()).then(h => { $("[data-drawbody]").innerHTML = h; });
}

/* ---------- settings */
function swCount() {
  const all = $$("[data-check]"); if (!all.length) return; const on = all.filter(x => x.checked).length;
  const c = $("[data-swcount]"); if (c) c.textContent = on + " of " + all.length + " on";
  const np = all.find(x => x.value === "chk_nopole"), box = $("[data-nopole]"); if (np && box) box.hidden = !np.checked;
}

/* ---------- maps: real street and satellite pictures, as in the card app (Leaflet with basemap.js).
   The lamp map, the dashboard map and the small map on each lamp page all use them. Pins are coloured by the
   installation check (or by a monitoring round's state) and the view fits the pins. */
const POP = $("[data-pinpop]"), MAPEL = $("[data-lampmap]");
const COLS = { flag: "#C8323B", check: "#F28B2D", ok: "#1E8E5A" };
const MSCOL = { working: "#1E8E5A", dim: "#E3B21B", faulty: "#F28B2D", damaged: "#C8323B", stolen: "#5E1248", removed: "#80868B", missing: "#9A5C86", none: "#BDC1C6" };
const PINNED = LAMPS.filter(x => x.lat != null && x.lon != null);
let LMAP = null, MARK = {}, AREAS = null, GHOSTS = null, mapRound = "", RLINE = null, RDOT = null, SELID = null;
const LF = () => window.L;
function lampCol(L) { return mapRound ? MSCOL[(L.m && L.m[mapRound]) || "none"] : (COLS[L.st] || "#80868B"); }
function shortNum(L) { const s = String(L.num == null ? "" : L.num); return s.replace(/^0+(?=\d)/, "") || "?"; }
function pinIcon(L, sel) {
  const pulse = !mapRound && L.st === "flag" ? " pulse" : "";
  return LF().divIcon({ className: "lpin" + pulse + (sel ? " sel" : ""), iconSize: [30, 40], iconAnchor: [15, 38],
    html: '<span class="lpinb" style="--c:' + lampCol(L) + '"><b>' + esc(shortNum(L)) + "</b></span>" });
}
function newMap(el, first) {
  const m = LF().map(el, { scrollWheelZoom: false, preferCanvas: false });
  m.on("click focus", () => m.scrollWheelZoom.enable());
  el.addEventListener("mouseleave", () => m.scrollWheelZoom.disable());
  const base = window.SWMapBase.add(m, first || "street");
  LF().control.layers({ "Street map": base.street, "Satellite": base.sat }).addTo(m);
  LF().control.scale({ imperial: false }).addTo(m);
  return m;
}
function centreOf(ls) { return [ls.reduce((a, L) => a + L.lat, 0) / ls.length, ls.reduce((a, L) => a + L.lon, 0) / ls.length]; }
function metres(a, b) { const r = Math.PI / 180, dl = (b[0] - a[0]) * r, dn = (b[1] - a[1]) * r, x = Math.sin(dl / 2) ** 2 + Math.cos(a[0] * r) * Math.cos(b[0] * r) * Math.sin(dn / 2) ** 2; return 2 * 6371000 * Math.asin(Math.sqrt(x)); }
function communities() {
  const by = {}; PINNED.forEach(L => { (by[L.comm] = by[L.comm] || []).push(L); });
  return Object.keys(by).map(c => { const ls = by[c], ctr = centreOf(ls); return { comm: c, n: ls.length, centre: ctr, r: Math.max(...ls.map(L => metres(ctr, [L.lat, L.lon]))) }; });
}
function lampMap() {
  if (LMAP || !MAPEL) return LMAP;
  if (!window.L || !window.SWMapBase) { MAPEL.innerHTML = '<div class="mapnotes" role="status"><div class="mapnote">The map could not start: its program file did not load. Close the app and start it again with start.bat.</div></div>'; return null; }
  LMAP = newMap(MAPEL, "street");
  PINNED.forEach(L => {
    const mk = LF().marker([L.lat, L.lon], { icon: pinIcon(L), title: "Lamp " + L.num + " · " + L.comm, riseOnHover: true }).addTo(LMAP);
    mk.on("click", () => showPop(L.id)); MARK[L.id] = mk;
  });
  AREAS = LF().layerGroup();
  communities().forEach(c => LF().circle(c.centre, { radius: Math.max(80, c.r + 40), color: "#851C66", weight: 1.5, dashArray: "5 5", fillColor: "#851C66", fillOpacity: .05, interactive: true })
    .bindTooltip(esc(c.comm) + " · " + c.n + " lamp" + (c.n === 1 ? "" : "s"), { sticky: true }).on("click", () => zoomComm(c.comm)).addTo(AREAS));
  if (!$("[data-areas]") || $("[data-areas]").checked) AREAS.addTo(LMAP);
  GHOSTS = LF().layerGroup();
  const ctr = {}; communities().forEach(c => { ctr[c.comm] = c; });
  (window.PENDING || []).forEach(P => { const c = ctr[P.comm]; if (!c) return; const k = (P.k || 1) - 1, d = 0.00018;
    LF().marker([c.centre[0] - d * (1 + Math.floor(k / 4)), c.centre[1] + d * ((k % 4) - 1.5)], { icon: LF().divIcon({ className: "lpin ghost", iconSize: [26, 34], iconAnchor: [13, 32], html: '<span class="lpinb"><b>?</b></span>' }), title: "Not captured yet · " + P.comm, interactive: false }).addTo(GHOSTS); });
  if ($("[data-ghost]") && $("[data-ghost]").checked) GHOSTS.addTo(LMAP);
  LMAP.on("click", hidePop); LMAP.on("movestart", hidePop);
  if (!PINNED.length) window.SWMapBase.note(LMAP, "No lamp has a GPS pin yet. Pins appear here once an upload is sent to the review queue.");
  return LMAP;
}
function visiblePins() { return PINNED.filter(L => MARK[L.id] && LMAP.hasLayer(MARK[L.id])); }
function fitMap(animate) {
  if (!lampMap()) return; LMAP.invalidateSize();
  const pts = (visiblePins().length ? visiblePins() : PINNED).map(L => [L.lat, L.lon]);
  if (pts.length) LMAP.fitBounds(pts, { padding: [40, 40], maxZoom: 17, animate: !!animate && !RM() }); else LMAP.setView([7.4, 4.8], 7);
}
function zoomBy(f) { if (lampMap()) { if (f < 1) LMAP.zoomIn(); else LMAP.zoomOut(); } }
function zoomTo(ids) { if (!lampMap()) return; const pts = PINNED.filter(L => ids.includes(L.id)).map(L => [L.lat, L.lon]); if (pts.length) LMAP.fitBounds(pts, { padding: [70, 70], maxZoom: 18, animate: !RM() }); }
function zoomComm(c) { zoomTo(PINNED.filter(L => L.comm === c).map(L => L.id)); hidePop(); $$(".commlist li").forEach(li => li.classList.toggle("on", li.dataset.comm === c)); }
function setChip(kind, btn) { if (!btn) return; $$("[data-" + kind + "]").forEach(b => { const on = b === btn; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); }); mapFilter(); }
function mapFilter() {
  if (!lampMap()) return; const f = ($("[data-mf].on") || { dataset: {} }).dataset.mf || "", g = ($("[data-mg].on") || { dataset: {} }).dataset.mg || ""; let n = 0;
  const pf = document.body.dataset.pf || "all";
  PINNED.forEach(L => { const off = (f && L.st !== f) || (g && L.group !== g) || (pf !== "all" && L.proj !== pf); const mk = MARK[L.id]; if (off) mk.remove(); else { if (!LMAP.hasLayer(mk)) mk.addTo(LMAP); n++; } });
  const em = $("[data-mapempty]"); if (em) em.hidden = n > 0 || !PINNED.length; hidePop();
}
let mapFitted = false;
function enterMap() {
  if (!MAPEL) return; lampMap();
  /* the page may still be laid out: fit once the map box has its size (as the card app does) */
  const tryFit = (n) => { if (!LMAP) return; if (MAPEL.clientWidth > 0 && MAPEL.clientHeight > 0) { LMAP.invalidateSize(); if (!mapFitted) { mapFitted = true; fitMap(false); } } else if (n < 40) setTimeout(() => tryFit(n + 1), 50); };
  tryFit(0);
}
function photo(L, slot, label) { const u = "/photo/" + encodeURIComponent(L.id) + "/" + encodeURIComponent(slot); return '<figure class="thumb" data-zoomable><img loading="lazy" decoding="async" src="' + u + '?s=1" data-full="' + u + '" alt="' + esc(label || slot) + " photo of lamp " + esc(L.num) + '"><figcaption>' + esc(label || slot) + "</figcaption></figure>"; }
function noPhoto(label) { return '<figure class="thumb nophoto"><span>' + ic("camera") + "</span><figcaption>" + esc(label) + ": no photo</figcaption></figure>"; }
function schip(s, h) { return s ? '<span class="stchip s-' + esc(s) + '">' + esc(SL[s] || s) + (h ? " · " + h + " h" : "") + "</span>" : '<span class="stchip s-none">Not visited</span>'; }
function histRow(L) {
  if (!L.m) return "";
  return '<div class="pophist"><span><small>Installed</small><span class="stchip s-working">Yes</span></span>' + RN.filter(r => r[0] !== "inst").map(r => "<span><small>" + esc(r[1]) + "</small>" + schip(L.m[r[0]], L.m["h" + r[0].slice(1)]) + "</span>").join("") + "</div>";
}
function showPop(id) {
  const L = lampById(id); if (!L || !POP || !LMAP) return;
  if (SELID && MARK[SELID]) MARK[SELID].setIcon(pinIcon(lampById(SELID)));
  SELID = L.id; MARK[L.id].setIcon(pinIcon(L, true));
  const st = { flag: ["Critical", "Flagged"], check: ["Check", "To check"], ok: ["Clean", "Verified"] }[L.st] || ["Check", L.st];
  const pics = (L.photos || []).slice(0, 2).map(s => photo(L, s)).join("") || noPhoto("Photos");
  POP.innerHTML = '<div class="pophead"><h3>Lamp ' + esc(L.num) + '</h3><span class="badge ' + st[0] + '">' + st[1] + '</span><button type="button" class="iconbtn small" data-closepop aria-label="Close">' + ic("x") + "</button></div>" +
    '<div class="small muted">' + esc(L.comm) + " · " + esc(L.group) + (L.held ? ' · <b>At the upload check</b>' : "") + '</div><div class="poppics">' + pics + "</div>" +
    '<dl class="popfacts"><div><dt>Captured</dt><dd>' + esc(L.date) + ", " + esc(L.time) + "</dd></div><div><dt>By</dt><dd>" + esc(L.fa) + "</dd></div><div><dt>GPS</dt><dd>" + (L.acc != null ? "±" + esc(L.acc) + " m" : "No accuracy") + "</dd></div><div><dt>Risk</dt><dd>" + esc(L.risk) + "</dd></div></dl>" +
    histRow(L) + (L.issue ? '<p class="popissue sev-' + esc(L.issue[0]) + '"><b>' + esc(L.issue[1]) + ".</b> " + esc(L.issue[2] || "") + "</p>" : '<p class="popok">No open issue.</p>') +
    '<div class="row"><a class="button small primary" href="#lamp/' + esc(L.id) + '" data-go="lamp/' + esc(L.id) + '">Open the lamp</a><button type="button" class="small ghost" data-popzoom="' + esc(L.id) + '">Zoom here</button><button type="button" class="small ghost" data-lpopen="' + esc(L.id) + '">Profile</button></div>';
  POP.hidden = false; placePop(L);
}
function placePop(L) {
  const p = LMAP.latLngToContainerPoint([L.lat, L.lon]), c = MAPEL.getBoundingClientRect(), box = POP.parentNode.getBoundingClientRect();
  const ox = c.left - box.left, oy = c.top - box.top, pw = POP.offsetWidth || 280, ph = POP.offsetHeight || 330;
  let x = ox + p.x - pw / 2, y = oy + p.y - ph - 48, below = false;
  x = Math.max(8, Math.min(box.width - pw - 8, x)); if (y < 8) { y = oy + p.y + 10; below = true; }
  POP.style.left = x + "px"; POP.style.top = y + "px"; POP.classList.toggle("below", below); POP.style.setProperty("--ax", Math.max(16, Math.min(pw - 16, ox + p.x - x)) + "px");
}
function hidePop() { if (POP && !POP.hidden) { POP.hidden = true; if (SELID && MARK[SELID]) MARK[SELID].setIcon(pinIcon(lampById(SELID))); SELID = null; } }
function openOnMap(id) {
  go("map");
  setTimeout(() => { if (!lampMap()) return; const L = lampById(id); if (!L || L.lat == null) { toast("This lamp has no GPS pin.", "warn"); return; }
    setChip("mf", $('[data-mf=""]')); setChip("mg", $('[data-mg=""]')); LMAP.setView([L.lat, L.lon], 18, { animate: !RM() }); setTimeout(() => showPop(L.id), RM() ? 0 : 450); }, 120);
}
if (MAPEL) {
  const ar = $("[data-areas]"); if (ar) ar.addEventListener("change", e => { if (!lampMap()) return; if (e.target.checked) AREAS.addTo(LMAP); else AREAS.remove(); });
  const gh = $("[data-ghost]"); if (gh) gh.addEventListener("change", e => { if (!lampMap()) return; if (e.target.checked) { GHOSTS.addTo(LMAP); toast("Faint pins: allocated lamps with no capture yet, placed at their community."); } else GHOSTS.remove(); });
  const mf = $("[data-mfind]"); if (mf) mf.addEventListener("keydown", e => {
    if (e.key !== "Enter") return; const q = e.target.value.trim(), d = q.replace(/\D/g, "");
    const L = LAMPS.find(x => String(x.num) === q) || LAMPS.find(x => d && String(x.num).replace(/\D/g, "").replace(/^0+/, "") === d.replace(/^0+/, ""));
    if (!L) { toast("No lamp " + q + " on this map.", "warn"); return; }
    openOnMap(L.id);
  });
  if (window.ResizeObserver) new ResizeObserver(() => { if (LMAP) LMAP.invalidateSize(); }).observe(MAPEL);
}
const LEG0 = $(".maplegend") ? $(".maplegend").innerHTML : "";
function setMapRound(r) {
  if (!lampMap()) return; mapRound = r;
  $$("[data-mround]").forEach(b => { const on = b.dataset.mround === r; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
  PINNED.forEach(L => MARK[L.id].setIcon(pinIcon(L, L.id === SELID)));
  const ch = $(".maptools .chips"); if (ch) ch.hidden = !!r;
  if (r) { $$("[data-mf]").forEach(b => b.classList.toggle("on", b.dataset.mf === "")); mapFilter(); }
  const name = (RN.find(x => x[0] === r) || [r, r])[1];
  const lg = $(".maplegend"); if (lg) lg.innerHTML = r ? "<b>Legend · " + esc(name) + "</b>" + ["working", "dim", "faulty", "damaged", "stolen", "removed", "missing", "none"].map(k => '<span><i class="lg dot" style="background:' + MSCOL[k] + '"></i>' + (k === "none" ? "Not visited yet" : esc(SL[k] || k)) + "</span>").join("") : LEG0;
  hidePop(); toast(r ? "Pins now show each lamp's state at " + name + "." : "Pins show the installation check again.");
}
/* route replay: the line grows from lamp to lamp in the order they were captured that day */
let rTimer = null;
function replay() {
  stopReplay(false); if (!lampMap()) return;
  const key = val("[data-rsel]"), R = ROUTES[key] || [];
  if (R.length < 2) { toast("No day with two or more pinned lamps to replay.", "warn"); return; }
  const bar = $("[data-replay]"); bar.hidden = false;
  const head = $("[data-rhead]"); if (head) head.textContent = key.replace("|", ", ");
  LMAP.fitBounds(R.map(r => [r.lat, r.lon]), { padding: [60, 60], maxZoom: 18, animate: !RM() });
  if (RLINE) RLINE.remove(); if (RDOT) RDOT.remove();
  RLINE = LF().polyline([], { color: "#851C66", weight: 4, opacity: .85, dashArray: "8 6" }).addTo(LMAP);
  RDOT = LF().circleMarker([R[0].lat, R[0].lon], { radius: 8, color: "#fff", weight: 3, fillColor: "#851C66", fillOpacity: 1 }).addTo(LMAP);
  let i = 0;
  const stepf = () => {
    const r = R[i]; RLINE.addLatLng([r.lat, r.lon]); RDOT.setLatLng([r.lat, r.lon]);
    let cap = "Lamp " + r.num + " · " + r.comm + " · " + r.time, warn = false;
    if (r.km != null && r.min != null) { cap += " · " + r.km + " km in " + r.min + " min"; if (r.min > 0 && r.km / (r.min / 60) > 6) { warn = true; cap += " · fast for walking"; } if (r.min === 0 && r.km > 0.05) { warn = true; cap += " · same minute"; } }
    if (r.far && r.far > 500) { warn = true; cap += " · " + Math.round(r.far) + " m from the other " + r.comm + " lamps"; }
    const c = $("[data-rcap]"); c.textContent = cap; c.classList.toggle("warn", warn); $("[data-rprog]").value = Math.round(100 * (i + 1) / R.length);
    i++; if (i >= R.length) { clearInterval(rTimer); rTimer = null; c.textContent += " · end of the day"; }
  };
  if (RM()) { R.forEach((r, k) => { i = k; stepf(); }); return; } stepf(); rTimer = setInterval(stepf, 900);
}
function stopReplay(hide) {
  if (rTimer) { clearInterval(rTimer); rTimer = null; }
  if (hide) { const b = $("[data-replay]"); if (b) b.hidden = true; if (RLINE) { RLINE.remove(); RLINE = null; } if (RDOT) { RDOT.remove(); RDOT = null; } }
}
/* the dashboard's map, and the small map on a lamp page */
function dashMap() {
  const el = $("[data-dashmap]"); if (!el || el.dataset.ready || !window.L || !window.SWMapBase || !el.clientWidth) return; el.dataset.ready = "1";
  const m = newMap(el, "street"), pts = [];
  PINNED.filter(L => L.proj === "solar").forEach(L => { pts.push([L.lat, L.lon]); LF().circleMarker([L.lat, L.lon], { radius: 6, color: "#fff", weight: 1.5, fillColor: COLS[L.st] || "#80868B", fillOpacity: .95 })
    .bindTooltip("Lamp " + esc(L.num) + " · " + esc(L.comm)).on("click", () => openOnMap(L.id)).addTo(m); });
  if (pts.length) m.fitBounds(pts, { padding: [30, 30], maxZoom: 15 }); else { m.setView([7.4, 4.8], 7); window.SWMapBase.note(m, "No lamp has a GPS pin yet."); }
}
function lampMini(scope) {
  const el = $("[data-lampmini]", scope); if (!el || el.dataset.ready || !window.L || !window.SWMapBase) return; el.dataset.ready = "1";
  const lat = +el.dataset.lat, lon = +el.dataset.lon, others = JSON.parse(el.dataset.others || "[]");
  const m = newMap(el, "sat"), core = [[lat, lon]];
  others.forEach(o => { LF().circleMarker([o.lat, o.lon], { radius: 6, color: "#fff", weight: 1.5, fillColor: COLS[o.st] || "#80868B", fillOpacity: .9 })
    .bindTooltip("Lamp " + esc(o.num) + (o.m != null ? " · " + o.m + " m away" : "")).on("click", () => go("lamp/" + o.id)).addTo(m); if (o.m == null || o.m < 1500) core.push([o.lat, o.lon]); });
  const me = LF().marker([lat, lon], { icon: LF().divIcon({ className: "lpin sel", iconSize: [30, 40], iconAnchor: [15, 38], html: '<span class="lpinb" style="--c:#851C66"><b>' + esc(el.dataset.num || "") + "</b></span>" }), zIndexOffset: 1000 }).addTo(m);
  me.bindTooltip("Lamp " + esc(el.dataset.num) + ": this pin", { direction: "top", offset: [0, -36] });
  const route = JSON.parse(el.dataset.route || "[]");
  if (route.length > 1) {      /* the enumerator's journey that day, in capture order, as on the lamp map's route replay */
    LF().polyline(route.map(r => [r.lat, r.lon]), { color: "#F28B2D", weight: 3, opacity: .85 }).addTo(m);
    route.forEach((r, i) => { if (r.id === el.dataset.id) return; LF().marker([r.lat, r.lon], { icon: LF().divIcon({ className: "rstep", iconSize: [20, 20], iconAnchor: [10, 10], html: "<b>" + (i + 1) + "</b>" }) })
      .bindTooltip("Stop " + (i + 1) + ": lamp " + esc(r.num) + " at " + esc(r.time || "")).on("click", () => go("lamp/" + r.id)).addTo(m); core.push([r.lat, r.lon]); });
  }
  if (el.dataset.near) { const n = JSON.parse(el.dataset.near); LF().polyline([[lat, lon], [n.lat, n.lon]], { color: "#C8323B", weight: 2.5, dashArray: "7 6" }).addTo(m)
    .bindTooltip(Math.round(n.m) + " m to lamp " + esc(n.num), { permanent: true, direction: "center", className: "maplbl" }); }
  const fit = () => { if (!el.clientWidth) return; m.invalidateSize(); if (core.length > 1) m.fitBounds(core, { padding: [40, 40], maxZoom: 18 }); else m.setView([lat, lon], 17); };
  fit(); if (window.ResizeObserver) { let was = el.clientWidth > 0; new ResizeObserver(() => { const now = el.clientWidth > 0; if (now && !was) fit(); was = now; }).observe(el); }
}

/* ---------- lamp profile */
const MN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const TODAY = new Date(); TODAY.setHours(0, 0, 0, 0);
const parseIso = s => { if (!s) return null; const a = String(s).slice(0, 10).split("-"); return a.length === 3 ? new Date(+a[0], +a[1] - 1, +a[2]) : null; };
const fmtD = d => d.getDate() + " " + MN[d.getMonth()] + " " + d.getFullYear();
const isoD = d => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
const addM = (d, n) => { const x = new Date(d); x.setMonth(x.getMonth() + n); return x; };
function ageTxt(d) { const days = Math.max(0, Math.round((TODAY - d) / 864e5)), mo = Math.floor(days / 30.44); return days + " day" + (days === 1 ? "" : "s") + ", about " + mo + " month" + (mo === 1 ? "" : "s"); }
function nextDue(L, d) {
  for (const r of RN) { if (r[0] === "inst") continue; const m = parseInt(r[1], 10) || 0, due = addM(d, m); if (L.m && L.m[r[0]]) continue;
    return due < TODAY ? '<b class="late">' + esc(r[1]) + " visit overdue since " + fmtD(due) + "</b>" : esc(r[1]) + " visit due " + fmtD(due); }
  return "All first-year visits done";
}
let LP = null;
function renderProfile(id) {
  const L = lampById(id), box = $("[data-lprof]"); if (!L || !box) return; LP = L.id;
  try { sessionStorage.setItem("plp", L.id); } catch (e) {}
  const m = L.m, d = parseIso(L.inst_day), now = m ? (RN.slice().reverse().map(r => m[r[0]]).find(Boolean) || "working") : null;
  let h = '<section class="card lphead rise"><div class="lptop"><span class="lpicon">' + ic("lamp") + "</span><div><h2>Lamp " + esc(L.num) + '</h2><div class="small muted">Pole number ' + esc(L.num) + " · " + esc(L.comm) + " · " + esc(L.group) + (L.pname ? " · " + esc(L.pname) : "") + "</div></div>" + (now ? schip(now) : "") + "</div>" +
    '<dl class="lpfacts"><div><dt>Farmer</dt><dd>' + (L.farmer ? esc(L.farmer) : '<span class="muted">Not known. Upload a farmer list under Projects.</span>') + "</dd></div><div><dt>Field assistant</dt><dd>" + esc(L.fa) + "</dd></div><div><dt>GPS</dt><dd>" + (L.lat != null ? esc(L.lat) + ", " + esc(L.lon) : "Not captured") + "</dd></div><div><dt>Captured in SW Maps</dt><dd>" + esc(L.date) + ", " + esc(L.time) + "</dd></div></dl>";
  h += '<div class="lpinst">';
  if (d && !L.inst_assumed) h += '<div class="lpd"><div><small>Date installed</small><b>' + fmtD(d) + '</b></div><div><small>Age</small><b>' + ageTxt(d) + "</b></div><div><small>Next round</small><b>" + nextDue(L, d) + '</b></div><button type="button" class="small ghost" data-lpchange>Change</button></div>';
  h += '<form class="lpset" data-apiform="/api/install" data-go="lprof"' + (d && !L.inst_assumed ? " hidden" : "") + '><input type="hidden" name="project" value="' + esc(L.proj) + '"><input type="hidden" name="lamp" value="' + esc(L.num) + '">' +
       '<p class="small"><b>' + (d && !L.inst_assumed ? "Change the date installed." : "Date installed is not set.") + "</b> It is not in the SW Maps file. Rounds count from the SW Maps capture date until you set it.</p>" +
       '<div class="row"><input type="date" name="day" value="' + esc(L.inst_day ? String(L.inst_day).slice(0, 10) : isoD(parseIso(L.dt) || TODAY)) + '" aria-label="Date installed" required><button type="submit" class="button small primary">Save date</button><a class="button small" href="#lprof" data-jump="lpbulk">Upload dates for many lamps</a></div></form>';
  h += "</div>";
  h += '<div class="row lpacts"><button type="button" class="button small" data-lpnav="-1">' + ic("left") + ' Previous lamp</button><button type="button" class="button small" data-lpnav="1">Next lamp ' + ic("right") + '</button><button type="button" class="button small" data-mapto="' + esc(L.id) + '">' + ic("map") + ' Show on map</button><a class="button small" href="#lamp/' + esc(L.id) + '" data-go="lamp/' + esc(L.id) + '">Open the review page</a></div></section>';
  const rows = [["Installation", L.date, "working", null, null]].concat(RN.filter(r => r[0] !== "inst").map(r => [r[1], d ? fmtD(addM(d, parseInt(r[1], 10) || 0)).replace(/^\d+ /, "") : "", m ? m[r[0]] : null, m ? m["h" + r[0].slice(1)] : null, (L.visits || {})[r[0]]]));
  h += '<div class="lpgrid"><section class="card rise"><div class="cardhead"><h2>' + ic("refresh") + ' Condition, in order</h2></div><ol class="htl lphtl">' +
    rows.map(r => "<li" + (r[2] ? "" : ' class="planned"') + "><b>" + esc(r[0]) + "</b><small>" + esc(r[1]) + "</small>" + (r[2] ? schip(r[2], r[3]) : '<span class="stchip s-none">Not visited</span>') + (r[4] ? '<a class="small" href="#survey/' + r[4] + '" data-go="survey/' + r[4] + '">Open the survey</a>' : "") + "</li>").join("") + "</ol></section>";
  const pics = (L.photos || []).map(s => photo(L, s, "Installation: " + s)).join("") + Object.keys(L.visits || {}).map(k => { const nm = (RN.find(r => r[0] === k) || [k, k])[1]; return '<figure class="thumb"><img loading="lazy" src="/mphoto/' + L.visits[k] + '" alt="' + esc(nm) + ' photo"><figcaption>' + esc(nm) + "</figcaption></figure>"; }).join("");
  h += '<section class="card rise"><div class="cardhead"><h2>' + ic("camera") + ' Photos by round</h2></div><div class="lppics">' + (pics || '<p class="small muted">No photo yet.</p>') + "</div></section>";
  h += '<section class="card rise"><div class="cardhead"><h2>' + ic("list") + ' Use</h2></div>' + (m && m.uses && m.uses.length ? '<div class="chips">' + m.uses.map(u => '<span class="achip on">' + esc(u) + "</span>").join("") + "</div>" : '<p class="small muted">No survey answer about use yet.</p>') + "</section>";
  h += '<section class="card rise"><div class="cardhead"><h2>' + ic("flag") + " Issues</h2></div>" + (L.issue ? '<p class="small"><b>' + esc(L.issue[1]) + ".</b> " + esc(L.issue[2] || "") + "</p>" : '<p class="small muted">No issue raised at installation.</p>') + '<a class="small" href="#missues" data-go="missues">Monitoring issues board</a></section>';
  h += '<section class="card rise"><div class="cardhead"><h2>' + ic("archive") + ' Proof</h2></div><p class="small">' + (L.stage === "approved" ? "Approved. Its photos and history are sealed in the proof archive." : "Not approved yet, so not sealed.") + '</p><button type="button" class="button small" data-lppack="' + esc(L.comm) + '">' + ic("download") + " " + esc(L.comm) + " proof pack</button></section></div>";
  box.innerHTML = h; const res = $("[data-lpres]"); if (res) res.hidden = true;
}
function lpSearch(q) {
  q = q.trim().toLowerCase(); const ul = $("[data-lpres]"); if (!ul) return; if (!q) { ul.hidden = true; return; }
  const r = LAMPS.filter(L => (L.num + " " + (L.farmer || "") + " " + L.comm + " " + L.group).toLowerCase().includes(q)).slice(0, 8);
  ul.innerHTML = r.length ? r.map(L => '<li><button type="button" data-lpid="' + esc(L.id) + '"><b>Lamp ' + esc(L.num) + "</b><small>" + esc(L.farmer || "Farmer not known") + " · " + esc(L.comm) + "</small></button></li>").join("") : '<li class="small muted">No lamp, farmer or community matches.</li>';
  ul.hidden = false;
}
const lpq = $("[data-lpq]"); if (lpq) lpq.addEventListener("input", e => lpSearch(e.target.value));

/* ---------- community proof packs */
let VPC = ($("[data-vpc].on") || $("[data-vpc]") || { dataset: {} }).dataset.vpc || "", VPP = ($("[data-vpc].on") || $("[data-vpc]") || { dataset: {} }).dataset.vproj || "solar";
function vpRows() {
  const ls = LAMPS.filter(L => L.comm === VPC && L.proj === VPP).map(L => ({ num: L.num, farmer: L.farmer || "", gps: L.lat != null ? L.lat + ", " + L.lon : "No GPS", st: L.m ? (RN.slice().reverse().map(r => L.m[r[0]]).find(Boolean) || "working") : "working", when: L.m ? ((RN.slice().reverse().find(r => L.m[r[0]]) || ["inst", "Installation"])[1]) : "Installation" }));
  return ls;
}
function vpRender() {
  const t = $("[data-vptable]"); if (!t) return; const ls = vpRows();
  $("[data-vptitle]").textContent = VPC; const cm = $("[data-vpcomm]"); if (cm) cm.value = VPC; const pj = $("[data-vpproj]"); if (pj) pj.value = VPP;
  $$("[data-vpc]").forEach(b => b.classList.toggle("on", b.dataset.vpc === VPC && b.dataset.vproj === VPP));
  $("[data-vpsum]").textContent = ls.length + " approved lamp" + (ls.length === 1 ? "" : "s") + " in the pack";
  t.innerHTML = "<tr><th>Pole</th><th>Farmer</th><th>GPS</th><th>Condition now</th><th>Latest photo</th></tr>" + (ls.length ? ls.map(L => "<tr><td><b>" + esc(L.num) + "</b></td><td>" + esc(L.farmer || "—") + '</td><td class="small">' + esc(L.gps) + "</td><td>" + schip(L.st) + '</td><td class="small">' + esc(L.when) + "</td></tr>").join("") : '<tr><td colspan="5" class="small muted">No lamp in this community yet.</td></tr>');
}
function vpPreview() {
  const ls = vpRows(), who = val("[data-vpfor]");
  openDrawer(VPC + " checklist for the " + who.toLowerCase(), '<p class="small">Tick each lamp when you see it on its pole. Compare the number and the farmer.</p><table class="tbl compact"><tr><th>Pole</th><th>Farmer</th><th>Condition on file</th><th>Seen</th></tr>' + ls.map(L => "<tr><td>" + esc(L.num) + "</td><td>" + esc(L.farmer || "—") + "</td><td>" + esc(SL[L.st] || L.st) + "</td><td>☐</td></tr>").join("") + "</table><p class=\"small\">Checked by: ____________ Date: ________</p>");
}

/* ---------- templates and fields */
function tplEval(body) {
  if (!body) return; const have = new Set($$("select[data-tf]", body).map(s => s.value).filter(Boolean));
  $$("[data-needs]", body).forEach(li => { const need = li.dataset.needs.split("|"), miss = need.filter(n => !have.has(n)); li.classList.toggle("off", miss.length > 0); const t = $("[data-tneed]", li); if (t) t.textContent = miss.length ? "Off: no field is matched to " + miss.join(" and ") : "On · uses " + need.join(" and "); });
}
function tsave(btn) {
  const body = btn.closest("[data-tpl]"), mp = {};
  $$("select[data-tf]", body).forEach(s => { mp[s.dataset.tf] = s.value; });
  const fd = new FormData(); fd.append("project", body.dataset.tproject); fd.append("template", body.dataset.tname); fd.append("mapping", JSON.stringify(mp));
  post("/api/fieldmap", fd, btn, { go: "template" });
}

/* ---------- add project */
function apCheck() {
  const f = $("[data-addproj]"); if (!f) return {};
  const ok = { name: !!$("[data-apname]", f).value.trim(), files: $("[data-apfiles]", f).files.length > 0, tpls: $("[data-aptpls]", f).files.length > 0 };
  $$("[data-apc]", f).forEach(li => li.classList.toggle("ok", !!ok[li.dataset.apc])); return ok;
}
function apRender() {
  const f = $("[data-addproj]"); if (!f) return;
  const list = (inp, ul, em) => { const fs = Array.from($(inp, f).files); $(ul, f).innerHTML = fs.map(x => '<li><span class="tplic">' + ic("upload") + "</span><div><b>" + esc(x.name) + "</b><small>" + Math.max(1, Math.round(x.size / 1024)) + " KB</small></div></li>").join(""); $(em, f).hidden = fs.length > 0; };
  list("[data-apfiles]", "[data-apflist]", "[data-apfempty]"); list("[data-aptpls]", "[data-aptlist]", "[data-aptempty]"); apCheck();
}
const apn = $("[data-apname]"); if (apn) apn.addEventListener("input", apCheck);

/* ---------- emails */
let MAILK = null;
function mailShow(id) {
  const r = $('[data-mailrow="' + id + '"]'); if (!r) return; MAILK = id;
  $$("[data-mailrow]").forEach(x => x.classList.toggle("sel", x === r));
  const d = r.dataset; $("[data-mto]").value = d.to || ""; $("[data-mcc]").value = d.cc || ""; $("[data-msubj]").textContent = d.subj || ""; $("[data-matt]").textContent = d.att || "Nothing"; $("[data-mfile]").textContent = d.file || "";
  const dl = $("[data-mdl]"); if (dl) dl.href = d.file ? "/download/" + encodeURIComponent(d.file) : "#";
  $("[data-mframe]").src = "/frag/email/" + encodeURIComponent(id);
}
function mailSave(btn, then) {
  if (!MAILK) return; const f = $("[data-mailto]"), fd = new FormData(f);
  return post("/api/email/" + MAILK + "/to", fd, btn, { quiet: true, silent: !!then }).then(j => { if (j.ok && then) then(); else if (j.ok) { dirty = true; } });
}

/* ---------- side menu, bell, palette */
const SIDE = $("#side"), SCRIM = $(".sidescrim"), DQ = window.matchMedia ? matchMedia("(max-width:900px), (hover:none)") : { matches: false };
function drawer(on) {
  if (!SIDE) return; SIDE.classList.toggle("drawer", on); if (SCRIM) SCRIM.hidden = !on; document.body.style.overflow = on ? "hidden" : "";
  $$("[data-side-open]").forEach(b => b.setAttribute("aria-expanded", on));
  if (on) { const f = $("nav a.on", SIDE) || $("nav a", SIDE); if (f) f.focus({ preventScroll: true }); }
}
if (DQ.addEventListener) DQ.addEventListener("change", () => drawer(false));
function tabbar() { $$(".tabbar [data-tb]").forEach(a => { const on = a.dataset.go === cur || (a.dataset.tb === "review" && /^(queue|final|just|lamp)$/.test(cur)) || (a.dataset.tb === "uploads" && /^(uploads|ucheck|sendback)$/.test(cur)); a.classList.toggle("on", on); if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); }); }
function projPanel(open) { const p = $("[data-projpanel]"), b = $("[data-projsw]"); if (!p) return; p.hidden = !open; if (b) b.setAttribute("aria-expanded", open ? "true" : "false"); }
function openPal() { const p = $("[data-palette]"); if (!p) return; p.hidden = false; const i = $("[data-pal-input]"); i.value = ""; i.focus(); pal(""); }
function pal(q) {
  q = q.toLowerCase().trim(); const items = [];
  Object.keys(PG).forEach(k => { if (k === "lamp" || k === "survey") return; if (!q || PG[k][1].toLowerCase().includes(q)) items.push(["page", k, PG[k][1], PG[k][2] || "Page"]); });
  if (q) LAMPS.forEach(L => { if (("lamp " + L.num + " " + L.comm + " " + L.group + " " + L.fa + " " + (L.farmer || "")).toLowerCase().includes(q)) items.push(["lamp", "lamp/" + L.id, "Lamp " + L.num, L.comm + " · " + L.group + " · " + L.fa]); });
  const ul = $("[data-pal-list]");
  ul.innerHTML = items.length ? items.slice(0, 9).map((x, i) => '<li role="option" class="' + (i ? "" : "on") + '" data-go="' + esc(x[1]) + '">' + (x[0] === "lamp" ? ic("flag") : ic("list")) + "<b>" + esc(x[2]) + '</b> <small class="muted">' + esc(x[3]) + "</small></li>").join("") : '<li class="palempty">' + ic("search") + "<span>No lamp or page matches “" + esc(q) + "”. Try a lamp number.</span></li>";
}
const pin = $("[data-pal-input]"); if (pin) pin.addEventListener("input", e => pal(e.target.value));
const palEl = $("[data-palette]"); if (palEl) palEl.addEventListener("click", e => { if (e.target === e.currentTarget || e.target.closest("[data-go]")) palEl.hidden = true; });

/* ---------- tour of the new features */
const firstFlag = () => { const L = LAMPS.find(x => x.st === "flag") || LAMPS[0]; return L ? "lamp/" + L.id : "queue"; };
const TOUR = [
  { f: "F1", page: firstFlag, sel: '#p-lamp [data-feat="F1"]', t: "Zoomable number cut-out", x: "The part of the Up close photo the number reader used. Click it to zoom." },
  { f: "F2", page: firstFlag, sel: '#p-lamp [data-feat="F2"]', t: "Side-by-side photos", x: "Puts this lamp's photos next to the nearest lamp's, so a reused photo shows by eye.", act: () => { const b = $('#p-lamp [data-sbs]'); if (b) sbs(b); } },
  { f: "F3", page: firstFlag, sel: '#p-lamp [data-feat="F3"]', t: "Photo timeline", x: "When each photo was taken, saved and changed, from the photo's own details." },
  { f: "F4", page: () => "map", sel: '[data-feat="F4"]', t: "Pins for lamps not captured yet", x: "Faint pins show allocated lamps with no capture yet, at their community.", act: () => { const c = $("[data-ghost]"); if (c && !c.checked) { c.checked = true; c.dispatchEvent(new Event("change")); } } },
  { f: "F5", page: () => "map", sel: '[data-feat="F5"]', t: "Route replay", x: "Plays a field assistant's day pin by pin, with the distance and time of each step. Odd jumps are marked.", act: replay },
  { f: "F6", page: () => "dash", sel: '[data-feat="F6"]', t: "Lamps captured per day", x: "Captures per day at a glance. Point at a bar for the detail." },
  { f: "F7", page: () => "settings", sel: '[data-feat="F7"]', t: "A switch for every check, and a no-pole check", x: "Every check can be turned off here, and the no-pole check shows which lamps it flags." },
  { f: "F8", page: () => "archive", sel: '[data-feat="F8"]', t: "Sealed proof archive", x: "Each approved lamp is sealed with its photos and history. Check integrity confirms nothing changed.", act: () => { const b = $("[data-seal]"); if (b) sealCheck(b); } }];
let ti = -1; const coachEl = $("[data-coach]");
function tour(i) {
  if (!coachEl) return; ti = i; const s = TOUR[i]; closeZoom(); closeDrawer(); hidePop();
  const pg = s.page(); if (location.hash.slice(1) !== pg) go(pg);
  const wait = base(pg) === "lamp" ? loadLamp(pg.split("/")[1]) : Promise.resolve();
  wait.then(() => setTimeout(() => {
    $$(".spot").forEach(x => x.classList.remove("spot")); const el = $(s.sel); if (!el) { toast("This part shows once there is data for it.", "warn"); }
    if (el) { const sec = el.closest(".rvsec"); if (sec) sec.classList.remove("folded"); el.classList.add("spot"); el.scrollIntoView({ behavior: RM() ? "auto" : "smooth", block: "center" }); }
    $("[data-coachstep]").textContent = (i + 1) + " of " + TOUR.length + " · " + s.f; $("[data-coachtitle]").textContent = s.t; $("[data-coachtext]").textContent = s.x;
    $("[data-coachprev]").disabled = i === 0; $("[data-coachnext]").textContent = i === TOUR.length - 1 ? "Finish" : "Next"; $("[data-coachtry]").hidden = !s.act;
    coachEl.hidden = false; setTimeout(placeCoach, RM() ? 0 : 420);
  }, RM() ? 0 : 150));
}
function placeCoach() { const el = $(".spot"); if (!coachEl || coachEl.hidden) return; const cw = coachEl.offsetWidth || 320, ch = coachEl.offsetHeight || 170, W = innerWidth, H = innerHeight; if (!el) { coachEl.style.left = Math.max(12, (W - cw) / 2) + "px"; coachEl.style.top = "90px"; return; } const r = el.getBoundingClientRect(); let x = Math.max(12, Math.min(W - cw - 12, r.left)), y = r.bottom + 12; if (y + ch > H - 12) y = Math.max(12, r.top - ch - 12); coachEl.style.left = x + "px"; coachEl.style.top = y + "px"; }
function coachClick(e) { const t = e.target; if (t.closest("[data-coachnext]")) { if (ti >= TOUR.length - 1) { endTour(); toast("That's the tour."); } else tour(ti + 1); } else if (t.closest("[data-coachprev]")) { if (ti > 0) tour(ti - 1); } else if (t.closest("[data-coachtry]")) { const s = TOUR[ti]; if (s && s.act) s.act(); } else if (t.closest("[data-coachclose]")) endTour(); }
function endTour() { if (coachEl) coachEl.hidden = true; $$(".spot").forEach(x => x.classList.remove("spot")); ti = -1; }
window.addEventListener("resize", () => { if (coachEl && !coachEl.hidden) placeCoach(); });

/* ---------- one click handler for everything */
document.addEventListener("click", e => {
  const t = e.target;
  if (!t.closest) return;
  if (t.closest("[data-coach]")) { coachClick(e); return; }
  if (t.closest("[data-side-open]")) { e.preventDefault(); drawer(true); return; }
  if (t.closest("[data-side-close]")) { drawer(false); return; }
  if (SIDE && SIDE.classList.contains("drawer") && t.closest("#side nav a, #side .brand")) drawer(false);
  if (t.closest("[data-projsw]")) { projPanel($("[data-projpanel]").hidden); return; }
  if (!t.closest("[data-projpanel]") || t.closest("a")) projPanel(false);
  const ps = t.closest("[data-pfset]"); if (ps) { e.preventDefault(); setPF(ps.dataset.pfset); return; }
  const pg = t.closest("[data-pfgo]"); if (pg) { e.preventDefault(); setPF(pg.dataset.pfkey || "all", true); go(pg.dataset.pfgo); return; }
  const qp = t.closest("[data-qpreset]"); if (qp) { clearQ(); const v = $("[data-qverdict]"); if (v) v.value = qp.dataset.qpreset; }
  const qg = t.closest("[data-qgroupset]"); if (qg) { clearQ(); const v = $("[data-qgroup]"); if (v) v.value = qg.dataset.qgroupset; }
  const dl = t.closest("a[data-dl]"); if (dl) { if (dl.getAttribute("href") === "#") { e.preventDefault(); toast("Pick an item first.", "warn"); return; } busy(dl, 6000); return; }
  if (t.closest("[data-pvcancel]")) { closeDrawer(); $("[data-drawbody]").innerHTML = ""; PVFORM = null; toast("Nothing was imported."); return; }
  const pvi = t.closest("[data-pvimport]"); if (pvi && PVFORM) { const f = PVFORM; PVFORM = null; f.dataset.pvok = "1"; submitForm(f, pvi); return; }
  const tmt = t.closest("[data-teamtab]"); if (tmt) { const k = tmt.dataset.teamtab, box = tmt.closest(".pg"); $$("[data-teamtab]", box).forEach(x => { const on = x === tmt; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); }); $$("[data-teampane]", box).forEach(p => { p.hidden = p.dataset.teampane !== k; }); return; }
  const cp = t.closest("[data-copy]"); if (cp) { e.preventDefault(); const box = cp.closest(".remind"); const tx = box && $("[data-copytext]", box); if (tx && navigator.clipboard) navigator.clipboard.writeText(tx.textContent).then(() => toast("Message copied. Paste it in WhatsApp or a text.")); return; }
  /* actions that post */
  const api = t.closest("[data-api]");
  if (api && !api.disabled) { e.preventDefault(); if (api.dataset.confirm && !VO && !confirm(api.dataset.confirm)) return; post(api.dataset.api, fields(api), api); return; }
  const fa = t.closest("[data-fact]"); if (fa) { e.preventDefault(); decide(fa); return; }
  const sbt = t.closest("[data-stagebtn]"); if (sbt) { e.preventDefault(); stage(sbt); return; }
  const bf = t.closest("[data-bulkflag]"); if (bf) {
    const is = val("[data-qissue]"); if (!is) return; const ids = $$("[data-qtable] tr.clickable:not(.hide)").map(r => r.dataset.id);
    if (!confirm((bf.dataset.bulkflag === "confirmed" ? "Confirm" : "Clear") + " “" + is + "” on all " + ids.length + " listed lamps?")) return;
    const fd = new FormData(); fd.append("title", is); fd.append("state", bf.dataset.bulkflag); ids.forEach(i => fd.append("cap", i)); post("/api/flags/bulk", fd, bf); return;
  }
  const adv = t.closest("[data-advance]"); if (adv) { const fd = new FormData(); fd.append("stage", adv.dataset.next); post("/api/missue/" + adv.dataset.advance + "/move", fd, adv, { go: "missues" }); return; }
  const rr = t.closest("[data-reread]"); if (rr) { reread(rr); return; }
  const prr = t.closest("[data-prread]"); if (prr) { const box = $("[data-surveyfrag]"), ph = $(".survphoto", box); if (ph) ph.classList.add("reading"); post("/api/visit/" + prr.dataset.prread + "/reread", new FormData(), prr, { quiet: true }).then(j => { if (j.ok) { dirty = true; loadSurvey(prr.dataset.prread, true); } else if (ph) ph.classList.remove("reading"); }); return; }
  const ac = t.closest(".achip[data-ans]"); if (ac) {
    const box = ac.closest("[data-vid]") || $("[data-surveyfrag]");
    if (ac.classList.contains("multi")) { ac.classList.toggle("on"); answer(box, "uses", $$('.achip.multi[data-ans="uses"].on', box).map(x => x.dataset.val).join("|"), null); }
    else { $$('.achip[data-ans="' + ac.dataset.ans + '"]', box).forEach(b => b.classList.toggle("on", b === ac)); answer(box, ac.dataset.ans, ac.dataset.val, null); }
    return;
  }
  if (t.closest("[data-seal]")) { sealCheck(t.closest("[data-seal]")); return; }
  const sv = t.closest("[data-sealview]"); if (sv) { openSeal(sv); return; }
  if (t.closest("[data-tsave]")) { tsave(t.closest("[data-tsave]")); return; }
  const tt = t.closest("[data-ttab]"); if (tt) { $$("[data-ttab]").forEach(b => b.classList.toggle("on", b === tt)); $$("[data-tpl]").forEach(b => { b.hidden = b.dataset.tpl !== tt.dataset.ttab; }); return; }
  /* navigation */
  const g = t.closest("[data-go]"); if (g && !t.closest("input,select,textarea,label")) {
    e.preventDefault(); if (!g.dataset.go) return; closeLayers();
    if (g.closest("[data-palette]")) { const p = $("[data-palette]"); if (p) p.hidden = true; }
    go(g.dataset.go); return;
  }
  const lo = t.closest("[data-lpopen]"); if (lo) { renderProfile(lo.dataset.lpopen); closeLayers(); go("lprof"); return; }
  const lid = t.closest("[data-lpid]"); if (lid) { if (lpq) lpq.value = ""; renderProfile(lid.dataset.lpid); return; }
  const lpn = t.closest("[data-lpnav]"); if (lpn) { const i = LAMPS.findIndex(x => x.id === LP); if (i >= 0) renderProfile(LAMPS[(i + +lpn.dataset.lpnav + LAMPS.length) % LAMPS.length].id); return; }
  if (t.closest("[data-lpchange]")) { const f = $("[data-lprof] .lpset"); if (f) { f.hidden = false; flash(f); } return; }
  const lk = t.closest("[data-lppack]"); if (lk) { const L = lampById(LP); VPC = lk.dataset.lppack; VPP = L ? L.proj : VPP; vpRender(); go("vpack"); return; }
  const vc = t.closest("[data-vpc]"); if (vc) { VPC = vc.dataset.vpc; VPP = vc.dataset.vproj || "solar"; vpRender(); return; }
  if (t.closest("[data-vpprint]")) { vpPreview(); return; }
  const mt = t.closest("[data-mapto]"); if (mt) { e.preventDefault(); openOnMap(mt.dataset.mapto); return; }
  const mr = t.closest("[data-mailrow]"); if (mr) { mailShow(mr.dataset.mailrow); if (innerWidth < 901) { const pv = $(".mailprev"); if (pv && pv.scrollIntoView) pv.scrollIntoView({ behavior: RM() ? "auto" : "smooth" }); } return; }
  const md = t.closest("[data-mdraft]"); if (md) { if (!MAILK) { toast("Pick an email first.", "warn"); return; } mailSave(md, () => post("/api/email/" + MAILK + "/open", new FormData(), md, { go: "emails" })); return; }
  const sj = t.closest("[data-jump]"); if (sj) { e.preventDefault(); const s = document.getElementById("p-" + sj.dataset.jump) || document.getElementById(sj.dataset.jump); if (s) { s.scrollIntoView({ behavior: RM() ? "auto" : "smooth", block: "start" }); flash(s); } return; }
  /* lamp page */
  const tile = t.closest("[data-tile]"); if (tile) { e.preventDefault(); jumpSec(tile.dataset.tile); return; }
  const fsg = t.closest(".fsgo"); if (fsg) { e.preventDefault(); jumpSec(fsg.getAttribute("href").replace("#sec-", "")); return; }
  if (t.closest("[data-foldbtn]")) { const s = t.closest(".rvsec"); if (s) s.classList.toggle("folded"); }
  const fs = t.closest("[data-fstoggle]"); if (fs) { const s = fs.closest(".fsum"); s.classList.toggle("open"); fs.setAttribute("aria-expanded", s.classList.contains("open")); }
  if (t.closest("[data-nextopen]")) nextOpen();
  if (t.closest("[data-sbs]")) sbs(t.closest("[data-sbs]"));
  if (t.closest(".zoomer") && !t.closest(".zoomer .zbar")) { closeZoom(); return; }
  const z = t.closest("[data-zoomable]"); if (z) { zoom(z); return; }
  /* shell */
  if (t.closest("[data-showaside]")) { e.preventDefault(); const a = $("[data-aside]"); if (a) { a.open = true; a.scrollIntoView({ behavior: RM() ? "auto" : "smooth", block: "center" }); flash(a); } return; }
  if (t.closest("[data-bell]")) { const p = $("[data-bell-panel]"); p.hidden = !p.hidden; $("[data-bell]").setAttribute("aria-expanded", !p.hidden); } else if (!t.closest("[data-bell-panel]")) { const p = $("[data-bell-panel]"); if (p) p.hidden = true; }
  if (t.closest("[data-markread]")) { const l = $(".nplist"); if (l) l.hidden = true; const em = $("[data-npempty]"); if (em) em.hidden = false; t.closest("[data-markread]").hidden = true; const pill = $(".bell .pill"); if (pill) pill.remove(); }
  if (t.closest("[data-find]")) openPal();
  if (t.closest("[data-drawclose]") || t.closest("[data-scrim]")) closeDrawer();
  if (t.closest("[data-totop]")) window.scrollTo({ top: 0, behavior: RM() ? "auto" : "smooth" });
  if (t.closest("[data-qclear]")) clearQ();
  if (t.closest("[data-qapply]")) applyQ(cur === "final", true);
  if (t.closest("[data-tour]")) { e.preventDefault(); tour(0); }
  const tr = t.closest("[data-try]"); if (tr) tour(+tr.dataset.try);
  /* monitoring */
  const rt = t.closest("[data-rtab]"); if (rt) { ROUND = rt.dataset.rtab; applyRounds(); return; }
  const rs = t.closest("[data-rsf]"); if (rs) { SF = rs.dataset.rsf; applyRounds(); return; }
  if (t.closest("[data-rclear]")) { SF = ""; applyRounds(); return; }
  if (t.closest("[data-pclear]")) { $$("[data-pf]").forEach(s => { s.value = ""; }); pFilter(); return; }
  const pr = t.closest("[data-ptable] tr[data-comm]"); if (pr) { const c = pr.dataset.comm; go("map"); setTimeout(() => zoomComm(c), RM() ? 50 : 500); return; }
  const rp = t.closest("[data-rpreview]"); if (rp) { reportPreview(rp); return; }
  /* map */
  const mf = t.closest("[data-mf]"); if (mf) setChip("mf", mf);
  const mg = t.closest("[data-mg]"); if (mg) setChip("mg", mg);
  if (t.closest("[data-mclear]")) { setChip("mf", $('[data-mf=""]')); setChip("mg", $('[data-mg=""]')); }
  const mro = t.closest("[data-mround]"); if (mro) { setMapRound(mro.dataset.mround); return; }
  if (t.closest("[data-fit]")) fitMap(true);
  if (t.closest("[data-zin]")) zoomBy(0.7);
  if (t.closest("[data-zout]")) zoomBy(1 / 0.7);
  if (t.closest("[data-route]")) replay();
  if (t.closest("[data-rstop]")) stopReplay(true);
  const cm = t.closest(".commlist li[data-comm]"); if (cm) zoomComm(cm.dataset.comm);
  if (t.closest("[data-closepop]")) { hidePop(); return; }
  const pz = t.closest("[data-popzoom]"); if (pz) { const L = lampById(pz.dataset.popzoom); if (L && LMAP) { LMAP.setView([L.lat, L.lon], 18, { animate: !RM() }); setTimeout(() => showPop(L.id), 400); } return; }
  if (!t.closest(".pinpop")) hidePop();
});
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPal(); return; }
  if (e.key === "Escape") { closeLayers(); drawer(false); return; }
  const p = $("[data-palette]");
  if (p && !p.hidden) {
    const items = $$("[data-pal-list] li[data-go]"); let i = items.findIndex(x => x.classList.contains("on"));
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); if (!items.length) return; if (items[i]) items[i].classList.remove("on"); i = (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length; items[i].classList.add("on"); items[i].scrollIntoView({ block: "nearest" }); }
    if (e.key === "Enter" && items[i]) { e.preventDefault(); p.hidden = true; go(items[i].dataset.go); }
    return;
  }
  if ((e.key === "Enter" || e.key === " ") && e.target.matches && e.target.matches(".lampmap .pin,.lampmap .cluster,.commlist li,.sbar,tr.clickable")) { e.preventDefault(); e.target.click(); return; }
  if (cur === "lamp" && !e.altKey && !/input|select|textarea/i.test(e.target.tagName)) {
    if (!e.ctrlKey && !e.metaKey && e.key === "j") lampNav(1);
    if (!e.ctrlKey && !e.metaKey && e.key === "k") lampNav(-1);
  }
  if (cur === "lamp" && (e.ctrlKey || e.metaKey) && e.key === "Enter") { const b = $("#p-lamp [data-stagebtn][data-gonext]"); if (b) { e.preventDefault(); stage(b); } }
});
window.addEventListener("scroll", () => {
  document.body.classList.toggle("scrolled", scrollY > 8); const tt = $("[data-totop]"); if (tt) tt.classList.toggle("show", scrollY > 500);
  if (cur === "lamp") spy(); if (coachEl && !coachEl.hidden) placeCoach();
}, { passive: true });

/* ---------- start */
riskTint(document); swCount(); pFilter(); $$("[data-tpl]").forEach(tplEval); apRender(); vpRender();
try { const v = localStorage.getItem("ppf"); if (v && $('[data-pfset="' + v + '"]')) setPF(v, true); else setPF("all", true); } catch (e) { setPF("all", true); }
const plp = (() => { try { return sessionStorage.getItem("plp"); } catch (e) { return null; } })();
if (LAMPS.length) renderProfile(lampById(plp) ? plp : LAMPS[0].id);
const firstMail = $("[data-mailrow]"); if (firstMail) mailShow(firstMail.dataset.mailrow);
go(location.hash.slice(1) || "dash", false);
try {
  const t = JSON.parse(sessionStorage.getItem("ptoast") || "null"); sessionStorage.removeItem("ptoast"); if (t && t[0]) toast(t[0], t[1]);
  const sc = JSON.parse(sessionStorage.getItem("pscroll") || "null"); sessionStorage.removeItem("pscroll");
  if (sc && sc[0] === location.hash.slice(1) && !/^lamp\//.test(sc[0])) setTimeout(() => window.scrollTo(0, sc[1]), 60);
} catch (e) {}
window.PremiumApp = { go: go, toast: toast, busy: busy, idle: idle };
})();
