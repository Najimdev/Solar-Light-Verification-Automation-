/* Premium Project 2.0: the role switch under the name, Ask or flag, the Issue box, and the filters of the report pages.
   Loaded on the working pages and on the manager's pages, so both behave the same. */
(function () {
"use strict";
const $ = (s, r) => (r || document).querySelector(s), $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
function toast(t, kind) {
  const box = $("[data-toasts]"); if (!box || !t) return;
  const d = document.createElement("div"); d.className = "toast " + (kind || "ok"); d.textContent = t; box.appendChild(d);
  setTimeout(() => { d.classList.add("out"); setTimeout(() => d.remove(), 400); }, kind === "warn" ? 5200 : 3400);
}
function send(url, data, btn, done) {
  if (btn) btn.disabled = true;
  fetch(url, { method: "POST", body: data, headers: { "X-Requested-With": "fetch" } })
    .then(r => r.json().catch(() => ({ ok: false, toast: "The app answered with an error (" + r.status + "). Nothing was changed." })))
    .then(j => { if (j.login) { location.href = j.go || "/login"; return; } if (btn) btn.disabled = false; if (!j.ok) { toast(j.toast, "warn"); return; } done(j); })
    .catch(() => { if (btn) btn.disabled = false; toast("Could not reach the app. Is it still open?", "warn"); });
}
function keep(t) { try { sessionStorage.setItem("ptoast", JSON.stringify([t, "ok"])); } catch (e) {} }

/* ---------- use the app as another of your roles */
document.addEventListener("click", e => {
  const t = e.target; if (!t.closest) return;
  const m = $("[data-rolemenu]"), rb = t.closest("[data-rolebtn]");
  if (rb && m) { m.hidden = !m.hidden; rb.setAttribute("aria-expanded", !m.hidden); return; }
  const u = t.closest("[data-userole]");
  if (u) { if (u.classList.contains("on")) { m.hidden = true; return; } const fd = new FormData(); fd.append("role", u.dataset.userole); send("/api/role", fd, u, j => { keep(j.toast); location.href = j.home || "/"; }); return; }
  if (m && !t.closest("[data-rolemenu]")) m.hidden = true;
  const mb = t.closest("[data-mbell]"), mp = $("[data-mbell-panel]");
  if (mb && mp) { mp.hidden = !mp.hidden; mb.setAttribute("aria-expanded", !mp.hidden); } else if (mp && !t.closest("[data-mbell-panel]")) mp.hidden = true;
});

/* ---------- Ask or flag */
const box = $("[data-askbox]"), scrim = $("[data-askscrim]"); let about = {};
function where(fromRecord) {
  const pg = $("[data-askpage]"), txt = s => (s || "").replace(/\s+/g, " ").trim();
  if (pg) {                                     /* a report page */
    const rec = $("[data-askrecord]"), a = { page: pg.dataset.askpage, filters: pg.dataset.askfilters || "", numbers: "", record: "", title: "", link: location.pathname + location.search };
    if (rec && (fromRecord || rec.id !== "records")) { a.record = rec.dataset.askrecord; a.numbers = rec.dataset.asknumbers || ""; a.title = rec.dataset.askrecord; }
    return a;
  }
  const on = $(".pg.on"), id = location.hash.slice(1) || "dash", page = on ? on.dataset.title : "Dashboard";   /* a working page, as the super admin sees it */
  const lamp = /^lamp\//.test(id) && on ? txt(($("h1", on) || {}).textContent) : "";
  return { page: page || "", filters: "", numbers: "", record: lamp, title: lamp, link: "/#" + id };
}
function ask(on, fromRecord) {
  if (!box) return; box.hidden = !on; scrim.hidden = !on; if (!on) return;
  about = where(fromRecord);
  ["page", "filters", "numbers", "record"].forEach(k => { const d = $('[data-a="' + k + '"]', box); d.textContent = about[k]; d.hidden = d.previousElementSibling.hidden = !about[k]; });
  setTimeout(() => $("textarea", box).focus(), 30);
}
document.addEventListener("click", e => {
  const t = e.target; if (!t.closest) return;
  const a = t.closest("[data-ask]"); if (a) { e.preventDefault(); ask(true, a.dataset.ask === "record"); return; }
  if (t.closest("[data-askclose]") || t.closest("[data-askscrim]")) ask(false);
});
document.addEventListener("keydown", e => {
  if (!box || box.hidden) return;
  if (e.key === "Escape") { ask(false); return; }
  if (e.key === "Tab") {                         /* the keyboard stays in the box while it is open */
    const f = $$("button,input,textarea", box).filter(x => !x.disabled), a = f[0], z = f[f.length - 1];
    if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); } else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
  }
});
if (box) {
  box.addEventListener("change", e => { if (e.target.name === "kind") $$(".askkinds label", box).forEach(l => l.classList.toggle("on", $("input", l).checked)); });
  box.addEventListener("submit", e => {
    e.preventDefault(); const fd = new FormData(box); fd.append("action", "new"); Object.keys(about).forEach(k => fd.append(k, about[k]));
    send("/api/issues", fd, $("button[type=submit]", box), j => { box.reset(); $$(".askkinds label", box).forEach((l, i) => l.classList.toggle("on", !i)); ask(false); toast(j.toast); });
  });
}

/* ---------- the Issue box and My questions */
document.addEventListener("submit", e => {
  const f = e.target; if (!f.matches || !f.matches("[data-issform]")) return;
  e.preventDefault(); e.stopPropagation(); const b = e.submitter || $("button", f), fd = new FormData(f); fd.set("action", b.value);
  if (/^(reply|answer)/.test(b.value) && !String(fd.get("text")).trim()) { toast("Write a few words first.", "warn"); $("[name=text]", f).focus(); return; }
  send("/api/issues", fd, b, j => { keep(j.toast); location.reload(); });
});
document.addEventListener("click", e => {
  const t = e.target; if (!t.closest) return;
  const tb = t.closest("[data-isstab]");
  if (tb) { $$("[data-isstab]").forEach(b => { b.classList.toggle("on", b === tb); b.setAttribute("aria-selected", b === tb); }); $$("[data-isspane]").forEach(p => { p.hidden = p.dataset.isspane !== tb.dataset.isstab; }); return; }
  const pk = t.closest("[data-isspick]");
  if (pk) { const p = pk.closest("[data-isspane]"); $$("[data-isspick]", p).forEach(b => b.classList.toggle("on", b === pk)); $$("[data-issview]", p).forEach(v => { v.hidden = v.dataset.issview !== pk.dataset.isspick; }); }
});

/* ---------- several roles for one person: ticks behind a drop-down that shows what is ticked */
function rolePick(p) {
  const on = $$("input:checked", p), face = $("[data-rpface]", p);
  face.innerHTML = ""; on.forEach(i => { const c = document.createElement("span"); c.className = "rpchip"; c.textContent = i.dataset.name; const x = document.createElement("i"); x.dataset.rpoff = i.value; x.textContent = "×"; x.title = "Take off " + i.dataset.name; c.appendChild(x); face.appendChild(c); });
  if (!on.length) { const s = document.createElement("span"); s.className = "muted"; s.textContent = "No role: this login opens nothing"; face.appendChild(s); }
  $$("label", p).forEach(l => l.classList.toggle("on", $("input", l).checked));
}
document.addEventListener("click", e => {
  const t = e.target; if (!t.closest) return;
  const off = t.closest("[data-rpoff]"), pick = t.closest("[data-rolepick]");
  if (off && pick) { e.preventDefault(); const i = $('input[value="' + off.dataset.rpoff + '"]', pick); i.checked = false; rolePick(pick); return; }
  const op = t.closest("[data-rpopen]"); if (op) { const l = $("[data-rplist]", pick); l.hidden = !l.hidden; op.setAttribute("aria-expanded", !l.hidden); return; }
  $$("[data-rolepick]").forEach(p => { if (p !== pick) $("[data-rplist]", p).hidden = true; });
  const ed = t.closest("[data-useredit]"); if (ed) { $$("[data-useredits]").forEach(x => { x.hidden = x.dataset.useredits !== ed.dataset.useredit; }); const a = $("[data-useradd]"); if (a) a.hidden = !!ed.dataset.useredit; const s = $("#p-users"); if (s) s.scrollIntoView({ block: "start" }); }
});
document.addEventListener("change", e => { const p = e.target.closest && e.target.closest("[data-rolepick]"); if (p) rolePick(p); });

/* ---------- the filters of the report pages: a choice shows at once */
const mf = $("[data-mfilters]");
if (mf) mf.addEventListener("change", e => { const y = $("[name=year]", mf), m = $("[name=month]", mf); if (e.target === y && !y.value) m.value = ""; m.disabled = !y.value; if (e.target.name === "group") $("[name=comm]", mf).value = ""; if (m.disabled) { const h = document.createElement("input"); h.type = "hidden"; h.name = "month"; mf.appendChild(h); } mf.submit(); });
if (document.body.classList.contains("mapp")) {
  try { const t = JSON.parse(sessionStorage.getItem("ptoast") || "null"); sessionStorage.removeItem("ptoast"); if (t && t[0]) toast(t[0], t[1]); } catch (e) {}
}
})();
