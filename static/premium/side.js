/* Premium Project: the side panel. It folds to a rail of icons (each laptop remembers), its groups open and
   close in place, and the pages follow the work: installation, monitoring, then proof. A step bar at the top of
   each page shows where you are in its section. On a phone the panel slides in, and a tab bar sits at the bottom. */
(function () {
"use strict";
/* ---------- icons: one family, 24 px grid, rounded 1.8 px strokes ---------- */
const P = {
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1V9.5"/>',
  install: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><rect x="3" y="17" width="18" height="4" rx="1.5"/>',
  lamp: '<path d="M9 18h6"/><path d="M10 21h4"/><path d="M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z"/>',
  pulse: '<path d="M3 12h4l2.5-6 4 12 2.5-6H21"/>',
  shield: '<path d="M12 3 4 6v6c0 4.5 3.4 8.3 8 9 4.6-.7 8-4.5 8-9V6l-8-3z"/><path d="m9 12 2 2 4-4"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7v.5"/><path d="M12 17h.01"/>',
  chev: '<path d="m9 6 6 6-6 6"/>',
  fold: '<path d="m14 7-5 5 5 5"/><path d="M19 7v10" opacity=".5"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  map: '<path d="M9 4 3 6.5v13.5l6-2.5 6 2.5 6-2.5V4l-6 2.5L9 4z"/><path d="M9 4v13.5M15 6.5V20"/>'
};
const svg = (k, cls) => '<svg class="' + (cls || "ic2") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + P[k] + "</svg>";

/* ---------- the menu, in the order of the work ---------- */
const TREE = [
  { sec: "Solar Light" },
  { k: "home", icon: "home", label: "Home", go: "dash" },
  { sec: "1 · Installation report" },
  { k: "install", icon: "install", label: "Installation", steps: true, pages: [["alloc", "Allocation"], ["uploads", "Upload exports"], ["ucheck", "Upload check", "held"], ["sendback", "Send back"], ["queue", "Review", "review"], ["just", "Justifications"], ["final", "Final approval"]] },
  { k: "lamps", icon: "lamp", label: "Lamps", pages: [["map", "Lamp map"], ["lprof", "Lamp profiles"]] },
  { sec: "2 · First-year monitoring" },
  { k: "monitor", icon: "pulse", label: "Monitoring", steps: true, pages: [["project", "Overview"], ["rounds", "Rounds and surveys"], ["follow", "Follow-up visits", "follow"], ["missues", "Repairs", "missues"]] },
  { sec: "3 · Proof and reports" },
  { k: "proof", icon: "shield", label: "Proof and reports", pages: [["reports", "Reports"], ["vpack", "Community proof packs"], ["packs", "Group packs"], ["emails", "Emails", "emails"], ["archive", "Proof archive"], ["audit", "Audit trail"]] },
  { sec: "Setup" },
  { k: "projects", icon: "folder", label: "Projects", pages: [["projects", "All projects"], ["addproj", "Add project"], ["template", "Templates and fields"]] },
  { k: "settings", icon: "gear", label: "Settings", go: "settings" },
  { k: "help", icon: "help", label: "Help", pages: [["whatsnew", "What's new"], ["arch", "How the app works"]] }
];
const ALIAS = { lamp: "queue", survey: "rounds" };
const COUNTS = {};
Object.entries((window.PAGES && window.PAGES.counts) || {}).forEach(([k, v]) => { if (v) COUNTS[k] = String(v); });
const groupOf = pid => TREE.find(g => g.pages && g.pages.some(p => p[0] === pid)) || TREE.find(g => g.go === pid);
const user = (window.PAGES && window.PAGES.user) || "M&E";
let html = '<aside class="side2" aria-label="Main menu"><div class="s2top"><span class="s2logo"><img src="/static/brand/logo.png" alt="ofi"></span>' +
  '<span class="s2name lbl2"><b>Premium Project</b><small>Farmer projects, checked and monitored</small></span>' +
  '<button type="button" class="s2fold" data-s2fold title="Fold the menu to icons" aria-label="Fold the menu to icons">' + svg("fold") + "</button></div>" +
  '<a class="s2proj" href="#projects" data-go="projects" title="All projects"><span class="pjdot">' + svg("lamp") + '</span><span class="lbl2"><b>Solar Light</b><small>Opens first · other projects under Projects</small></span><span class="chev lbl2">' + svg("chev") + "</span></a><nav>";
TREE.forEach(g => {
  if (g.sec) { html += '<div class="s2sec lbl2">' + g.sec + "</div>"; return; }
  const cnt = g.pages ? g.pages.map(p => p[2] && COUNTS[p[2]] ? +COUNTS[p[2]] : 0).reduce((a, b) => a + b, 0) : 0;
  if (g.go) { html += '<div class="s2grp" data-g="' + g.k + '"><a class="s2row" href="#' + g.go + '" data-go="' + g.go + '"><span class="tile">' + svg(g.icon) + '</span><span class="lbl2">' + g.label + "</span></a></div>"; return; }
  html += '<div class="s2grp" data-g="' + g.k + '"><button type="button" class="s2row" data-s2grp="' + g.k + '" aria-expanded="false"><span class="tile">' + svg(g.icon) + '</span><span class="lbl2">' + g.label + "</span>" +
    (cnt ? '<span class="cnt">' + cnt + "</span>" : "") + '<span class="chev lbl2">' + svg("chev") + '</span></button><div class="s2sub"><div>' +
    g.pages.map((p, i) => '<a href="#' + p[0] + '" data-go="' + p[0] + '">' + (g.steps ? '<span class="stepno">' + (i + 1) + "</span>" : "") + "<span>" + p[1] + "</span>" + (p[2] && COUNTS[p[2]] ? '<span class="cnt">' + COUNTS[p[2]] + "</span>" : "") + "</a>").join("") + "</div></div></div>";
});
html += '</nav><div class="s2foot"><span class="av">' + user.slice(0, 2).toUpperCase() + '</span><span class="lbl2"><b>' + user + '</b><small>On this laptop · Version ' + ((window.PAGES && window.PAGES.version) || '') + '</small></span></div></aside><div class="s2scrim" data-s2close></div><div class="s2fly" data-s2fly></div>';
document.body.insertAdjacentHTML("afterbegin", html);
document.body.classList.remove("side-pinned");
document.body.insertAdjacentHTML("beforeend", '<nav class="tabbar2" aria-label="Main pages"><a href="#dash" data-go="dash" data-tb2="home">' + svg("home") + 'Home</a><a href="#queue" data-go="queue" data-tb2="install">' + svg("install") + 'Install</a><a href="#rounds" data-go="rounds" data-tb2="monitor">' + svg("pulse") + 'Monitor</a><a href="#map" data-go="map" data-tb2="lamps">' + svg("map") + 'Lamps</a><button type="button" data-s2open>' + svg("menu") + "Menu</button></nav>" +
  '<div class="decbar" data-decbar><div class="dbinfo"><b data-dbname></b><small data-dbsub></small></div><button type="button" class="ghost" data-dbprev>Previous</button><button type="button" class="ghost" data-dbdraft>Save draft</button><button type="button" class="primary" data-dbgo>Submit and open next</button></div>');
const fb = document.createElement("div"); fb.className = "flowbar"; fb.hidden = true; fb.setAttribute("data-flowbar", "");
const tabsEl = document.querySelector("[data-tabs]"); (tabsEl ? tabsEl.parentNode : document.querySelector("main") || document.body).insertBefore(fb, tabsEl || null);
try { if (localStorage.getItem("prail") === "1") document.body.classList.add("rail"); } catch (e) {}

function mark(pid) {
  const b = ALIAS[pid] || pid, g = groupOf(b);
  document.querySelectorAll(".s2grp").forEach(x => { const here = g && x.dataset.g === g.k; x.classList.toggle("here", here); if (!document.body.classList.contains("rail")) open(x, !!here); });   // only the current section stays open, so the menu never needs scrolling
  document.querySelectorAll(".side2 .s2sub a, .side2 a.s2row").forEach(a => a.classList.toggle("on", a.dataset.go === b));
  document.querySelectorAll(".tabbar2 [data-tb2]").forEach(a => a.classList.toggle("on", g && a.dataset.tb2 === g.k));
  if (g && g.pages) {
    const i = g.pages.findIndex(p => p[0] === b);
    fb.innerHTML = '<div class="fbtitle">' + svg(g.icon) + "<span>" + g.label + (g.steps ? " · step " + (i + 1) + " of " + g.pages.length : "") + "</span></div><ol>" +
      g.pages.map((p, j) => '<li class="' + (j === i ? "cur" : "") + '"><a href="#' + p[0] + '" data-go="' + p[0] + '" class="' + (j === i ? "on" : (g.steps && j < i ? "done" : "")) + '">' + (g.steps ? '<span class="stepno">' + (j + 1) + "</span>" : "") + "<span>" + p[1] + "</span>" + (p[2] && COUNTS[p[2]] ? '<span class="cnt">' + COUNTS[p[2]] + "</span>" : "") + "</a></li>").join("") + "</ol>" +
      '<div class="fbphone">' + (i > 0 ? '<a href="#' + g.pages[i - 1][0] + '" data-go="' + g.pages[i - 1][0] + '">‹ ' + g.pages[i - 1][1] + "</a>" : "") + (i < g.pages.length - 1 ? '<a href="#' + g.pages[i + 1][0] + '" data-go="' + g.pages[i + 1][0] + '">' + g.pages[i + 1][1] + " ›</a>" : "") + "</div>";
    fb.hidden = false;
  } else fb.hidden = true;
  document.body.classList.toggle("onlamp", pid === "lamp");
  drawer(false);
}
function open(grp, on) { grp.classList.toggle("open", on); const b = grp.querySelector("[data-s2grp]"); if (b) b.setAttribute("aria-expanded", on); }
function drawer(on) { document.body.classList.toggle("drawer2", on); }
const fly = document.querySelector("[data-s2fly]"); let flyT = null;
function showFly(row) {
  const g = TREE.find(x => x.k === row.dataset.s2grp || x.k === (row.closest(".s2grp") || {}).dataset && row.closest(".s2grp").dataset.g);
  if (!g) return; const r = row.getBoundingClientRect();
  fly.innerHTML = "<b>" + g.label + "</b>" + (g.pages ? g.pages.map((p, i) => '<a href="#' + p[0] + '" data-go="' + p[0] + '" class="' + (document.querySelector('.side2 a[data-go="' + p[0] + '"].on') ? "on" : "") + '">' + (g.steps ? '<span class="stepno">' + (i + 1) + "</span>" : "") + p[1] + "</a>").join("") : '<a href="#' + g.go + '" data-go="' + g.go + '">' + g.label + "</a>");
  fly.style.left = (r.right + 10) + "px"; fly.style.top = Math.min(r.top - 6, innerHeight - (fly.offsetHeight || 200) - 12) + "px"; fly.classList.add("show");
}
document.addEventListener("mouseover", e => {
  if (!document.body.classList.contains("rail") || innerWidth <= 900) return;
  const row = e.target.closest && e.target.closest(".side2 .s2row");
  if (row) { clearTimeout(flyT); showFly(row); return; }
  if (e.target.closest && e.target.closest("[data-s2fly]")) { clearTimeout(flyT); return; }
  clearTimeout(flyT); flyT = setTimeout(() => fly.classList.remove("show"), 220);
});
document.addEventListener("click", e => {
  const t = e.target; if (!t.closest) return;
  if (t.closest("[data-s2fold]")) { const r = !document.body.classList.contains("rail"); document.body.classList.toggle("rail", r); fly.classList.remove("show"); try { localStorage.setItem("prail", r ? "1" : "0"); } catch (x) {} if (!r) mark(location.hash.slice(1).split("/")[0] || "dash"); return; }
  const gb = t.closest("[data-s2grp]");
  if (gb) { e.preventDefault(); e.stopPropagation(); const grp = gb.closest(".s2grp"); if (document.body.classList.contains("rail") && innerWidth > 900) { const g = TREE.find(x => x.k === gb.dataset.s2grp); window.PremiumApp.go(g.pages[0][0]); return; } open(grp, !grp.classList.contains("open")); return; }
  if (t.closest("[data-s2open]") || t.closest("[data-side-open]")) { drawer(true); return; }
  if (t.closest("[data-s2close]")) { drawer(false); return; }
  if (t.closest("[data-s2fly] a")) fly.classList.remove("show");
  const lampBtn = sel => { const b = document.querySelector("#p-lamp " + sel); if (b) b.click(); };
  if (t.closest("[data-dbgo]")) lampBtn('[data-stagebtn][data-gonext]:not([data-stagebtn="returned"])');
  if (t.closest("[data-dbdraft]")) lampBtn('[data-stagebtn="draft"]');
  if (t.closest("[data-dbprev]")) document.dispatchEvent(new KeyboardEvent("keydown", { key: "k", bubbles: true }));
}, true);
document.addEventListener("keydown", e => { if (e.key === "Escape") drawer(false); });

/* tables: each cell knows its column name, so a phone can show rows as small cards */
function labels(root) {
  (root || document).querySelectorAll("table.tbl").forEach(t => {
    const head = t.querySelector("tr"); if (!head || !head.querySelector("th")) return;
    const names = Array.from(head.children).map(c => c.textContent.trim());
    t.querySelectorAll("tr").forEach(r => { if (r === head) return; let i = 0; Array.from(r.children).forEach(c => { if (c.tagName === "TD") { c.setAttribute("data-label", names[i] || ""); } i += +(c.getAttribute("colspan") || 1); }); });
    t.classList.add("stack");
  });
}
labels();
new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => { if (n.nodeType === 1 && n.querySelector && n.querySelector("table.tbl")) labels(n); }))).observe(document.body, { childList: true, subtree: true });
/* lamp page: the bar at the bottom names the lamp */
new MutationObserver(() => {
  const s = document.querySelector("#p-lamp .rvstick"); if (!s) return;
  const h = document.querySelector("#p-lamp h1"), n = document.querySelector("[data-dbname]");
  if (n && h && n.textContent !== h.textContent.trim()) { n.textContent = h.textContent.trim(); document.querySelector("[data-dbsub]").textContent = (document.querySelector("#p-lamp [data-decided]") || {}).textContent ? "Flags decided: " + document.querySelector("#p-lamp [data-decided]").textContent : ""; }
}).observe(document.querySelector("[data-lampfrag]") || document.body, { childList: true, subtree: true });
window.onSwap = mark;
window.addEventListener("resize", () => { if (innerWidth > 900) drawer(false); });
})();
