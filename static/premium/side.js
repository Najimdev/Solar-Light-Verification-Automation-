/* Premium Project: the side menu, as in the prepaid card app.
   It is a slim rail of icons that opens while the mouse is over it; the pin at its top keeps it open on this
   laptop. On a phone or touch screen it slides in from the menu button. The pages of the group you are in
   show as tabs at the top of the page (drawn by premium.js). */
(function () {
  "use strict";
  var body = document.body, side = document.getElementById("side");
  function store(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }

  if (side) {
    var drawerQ = window.matchMedia ? window.matchMedia("(max-width:900px), (hover:none)") : { matches: false };
    var openT, closeT, scrim = document.querySelector(".sidescrim"), pin = side.querySelector("[data-side-pin]");
    side.querySelectorAll("nav a").forEach(function (a) { if (!a.title) a.title = a.textContent.replace(/\s+/g, " ").trim(); });
    var isDrawer = function () { return drawerQ.matches; };
    var setOpen = function (on) { if (!isDrawer()) side.classList.toggle("open", on); };
    side.addEventListener("mouseenter", function () { clearTimeout(closeT); openT = setTimeout(function () { setOpen(true); }, 90); });
    side.addEventListener("mouseleave", function () { clearTimeout(openT); closeT = setTimeout(function () { setOpen(false); }, 220); });
    side.addEventListener("focusin", function () { clearTimeout(closeT); setOpen(true); });
    side.addEventListener("focusout", function (e) { if (!side.contains(e.relatedTarget)) setOpen(false); });
    // a click on a menu link closes the hover panel straight away, so the next page starts with the rail
    side.addEventListener("click", function (e) { if (e.target.closest("nav a")) { clearTimeout(openT); side.classList.remove("open"); } });
    var showPin = function () { var p = side.classList.contains("pinned"); if (pin) { pin.setAttribute("aria-pressed", p); pin.title = p ? "Let the menu fold away" : "Keep the menu open"; } };
    if (pin) pin.addEventListener("click", function () {
      var on = !side.classList.contains("pinned");
      side.classList.toggle("pinned", on); body.classList.toggle("side-pinned", on); store("pp-side-pin", on ? "1" : "0"); showPin();
      if (!on) side.classList.remove("open");
      setTimeout(function () { window.dispatchEvent(new Event("resize")); }, 260);   // the map re-measures the new width
    });
    showPin();
    var drawer = function (on) {
      side.classList.toggle("drawer", on); if (scrim) scrim.hidden = !on;
      body.style.overflow = on ? "hidden" : "";
      if (on) { var f = side.querySelector("nav a.on") || side.querySelector("nav a"); if (f) f.focus({ preventScroll: true }); }
    };
    document.addEventListener("click", function (e) {
      if (!e.target.closest) return;
      if (e.target.closest("[data-side-open]")) drawer(true);
      else if (e.target.closest("[data-side-close]") || (side.classList.contains("drawer") && e.target.closest("#side nav a, #side .brand"))) drawer(false);
    });
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && side.classList.contains("drawer")) drawer(false); });
    var onQ = function () { drawer(false); side.classList.remove("open"); };
    if (drawerQ.addEventListener) drawerQ.addEventListener("change", onQ); else if (drawerQ.addListener) drawerQ.addListener(onQ);
    // the mouse wheel over the menu never scrolls the page behind it
    side.addEventListener("wheel", function (e) {
      for (var n = e.target; n && n !== side; n = n.parentElement) {
        if (n.scrollHeight > n.clientHeight + 1) { var cs = getComputedStyle(n).overflowY; if (cs === "auto" || cs === "scroll") return; }
      }
      e.preventDefault();
    }, { passive: false });
  }

  /* tables: each cell knows its column name, so a phone can show each row as a small card */
  function labels(root) {
    (root || document).querySelectorAll("table.tbl").forEach(function (t) {
      var head = t.querySelector("tr"); if (!head || !head.querySelector("th")) return;
      var names = Array.prototype.map.call(head.children, function (c) { return c.textContent.trim(); });
      t.querySelectorAll("tr").forEach(function (r) {
        if (r === head) return; var i = 0;
        Array.prototype.forEach.call(r.children, function (c) { if (c.tagName === "TD") c.setAttribute("data-label", names[i] || ""); i += +(c.getAttribute("colspan") || 1); });
      });
      t.classList.add("tstack");          /* not "stack": that name is the coloured bar, which would cut the table to one row */
    });
  }
  labels();
  new MutationObserver(function (ms) { ms.forEach(function (m) { m.addedNodes.forEach(function (n) { if (n.nodeType === 1 && n.querySelector && n.querySelector("table.tbl")) labels(n); }); }); })
    .observe(body, { childList: true, subtree: true });

  /* an email preview grows to the height of the email, so the page scrolls as one */
  document.querySelectorAll("iframe[data-mframe]").forEach(function (f) {
    f.addEventListener("load", function () { try { f.style.height = (f.contentDocument.documentElement.scrollHeight + 4) + "px"; } catch (e) {} });
  });

  /* lamp page: its main buttons sit in a bar at the bottom of the screen, so the decision panel never scrolls */
  body.insertAdjacentHTML("beforeend", '<div class="decbar" data-decbar><div class="dbinfo"><b data-dbname></b><small data-dbsub></small></div>' +
    '<button type="button" class="ghost" data-dbprev>Previous lamp</button><button type="button" class="ghost" data-dbdraft>Save draft</button>' +
    '<button type="button" class="primary" data-dbgo>Submit and open next</button></div>');
  document.addEventListener("click", function (e) {
    var t = e.target; if (!t.closest) return;
    var lampBtn = function (sel) { var b = document.querySelector("#p-lamp " + sel); if (b) b.click(); };
    if (t.closest("[data-dbgo]")) lampBtn('[data-stagebtn][data-gonext]:not([data-stagebtn="returned"])');
    if (t.closest("[data-dbdraft]")) lampBtn('[data-stagebtn="draft"]');
    if (t.closest("[data-dbprev]")) document.dispatchEvent(new KeyboardEvent("keydown", { key: "k", bubbles: true }));
  });
  var frag = document.querySelector("[data-lampfrag]");
  if (frag) new MutationObserver(function () {
    var h = document.querySelector("#p-lamp h1"), n = document.querySelector("[data-dbname]"), d = document.querySelector("#p-lamp [data-decided]");
    if (n && h) { n.textContent = h.textContent.trim(); document.querySelector("[data-dbsub]").textContent = d ? "Flags decided: " + d.textContent : ""; }
  }).observe(frag, { childList: true, subtree: true });
  window.onSwap = function (b) { body.classList.toggle("onlamp", b === "lamp"); };
})();
