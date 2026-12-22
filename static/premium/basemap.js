// Background (street map / satellite) for every map in the app, shared by dash.js, wheremap.js and map.js.
// - The street map falls back to OpenStreetMap when the Esri server can't be reached from this laptop.
// - When no background loads at all (offline, or the map sites are blocked on this network), a note says so
//   inside the map, so an empty grey box never looks like "no data". The dots are drawn either way.
// - The map redraws itself when its box changes size (side panel pinned, window resized, page laid out late).
// - Past the closest zoom a map server has real pictures for, it sends a grey "Map data not yet available" tile.
//   Each background therefore has a "native" zoom: closer than that, the last real pictures are enlarged instead,
//   and a note says so. Rural areas often have satellite pictures only to about zoom 16 or 17, so the satellite
//   detail can be set (16 to 18, kept per PC) from the small control under the zoom buttons.
(function () {
  var ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/";
  var SAT_KEY = "swm-sat-native";
  function satNative() {
    try { var v = +localStorage.getItem(SAT_KEY); if (v >= 15 && v <= 19) return v; } catch (e) {}
    return 17;
  }
  var SOURCES = {
    street: [
      { url: ESRI + "World_Street_Map/MapServer/tile/{z}/{y}/{x}", attribution: "Map © Esri", native: 17 },
      // OpenStreetMap asks for the site's address with each tile; the app otherwise sends none.
      { url: "https://tile.openstreetmap.org/{z}/{x}/{y}.png", attribution: "© OpenStreetMap contributors",
        referrerPolicy: "strict-origin-when-cross-origin", native: 19 }
    ],
    sat: [
      { url: ESRI + "World_Imagery/MapServer/tile/{z}/{y}/{x}", attribution: "Imagery © Esri", sat: true }
    ]
  };

  // One note per kind, stacked at the bottom left. "tiles" is about the background and goes away once a
  // tile loads; "info" (no data yet) stays.
  function note(map, text, kind) {
    kind = kind || "info";
    var el = map.getContainer(), wrap = el.querySelector(".mapnotes");
    var box = wrap && wrap.querySelector('[data-kind="' + kind + '"]');
    if (!text) { if (box) box.remove(); return; }
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.className = "mapnotes";
      wrap.setAttribute("role", "status");
      el.appendChild(wrap);
    }
    if (!box) {
      box = document.createElement("div");
      box.className = "mapnote";
      box.dataset.kind = kind;
      wrap.appendChild(box);
    }
    box.textContent = text;
  }

  function nativeOf(src) { return src.sat ? satNative() : src.native || 18; }

  // "Enlarged" note while the map is closer than the pictures go; the satellite detail control.
  function zoomWatch(map, layers) {
    function check() {
      var on = layers.filter(function (t) { return map.hasLayer(t); })[0];
      var over = on && map.getZoom() > on.nativeZoom();
      note(map, over ? "Closer than the " + (on === layers[1] ? "satellite" : "map") + " pictures go here, so the picture " +
        "is enlarged (not sharper)." + (on === layers[1] ? " Satellite detail (top left) can be changed." : "") : "", "zoom");
    }
    map.on("zoomend baselayerchange", check);
    check();
    var C = L.Control.extend({
      options: { position: "topleft" },
      onAdd: function () {
        var box = L.DomUtil.create("div", "leaflet-bar satdetail");
        box.title = "How close the satellite pictures go before they are enlarged. Lower it if you see grey tiles saying " +
          "'Map data not yet available'.";
        var cur = satNative();
        var cap = L.DomUtil.create("span", "", box);
        cap.textContent = "Satellite detail";
        cap.style.cssText = "display:block;width:30px;font-size:8px;line-height:9px;text-align:center;padding:3px 0;background:#fff;color:#555";
        [["16", 16], ["17", 17], ["18", 18]].forEach(function (o) {
          var a = L.DomUtil.create("a", "", box);
          a.href = "#"; a.textContent = o[0]; a.setAttribute("role", "button");
          a.style.cssText = "width:30px;height:26px;line-height:26px;font-size:12px;text-align:center";
          if (o[1] === cur) a.style.fontWeight = "700", a.style.background = "#f1e4ed";
          L.DomEvent.on(a, "click", function (e) {
            L.DomEvent.stop(e);
            try { localStorage.setItem(SAT_KEY, String(o[1])); } catch (x) {}
            layers[1].options.maxNativeZoom = o[1];
            layers[1].redraw();
            Array.prototype.forEach.call(box.children, function (b) { b.style.fontWeight = ""; b.style.background = ""; });
            a.style.fontWeight = "700"; a.style.background = "#f1e4ed";
            check();
          });
        });
        L.DomEvent.disableClickPropagation(box);
        return box;
      }
    });
    new C().addTo(map);
  }

  // One background that tries its sources in turn while none of its tiles has loaded.
  function layer(map, kind) {
    var list = SOURCES[kind], i = 0, ok = 0, bad = 0;
    var src = list[0];
    var t = L.tileLayer(src.url, { maxZoom: 20, maxNativeZoom: nativeOf(src), attribution: src.attribution,
                                    referrerPolicy: src.referrerPolicy });
    t.nativeZoom = function () { return t.options.maxNativeZoom; };
    t.on("tileload", function () {
      ok++;
      note(map, "", "tiles");
    });
    t.on("tileerror", function () {
      bad++;
      if (ok || bad < 4) return;
      if (i + 1 < list.length) {
        i++; bad = 0; src = list[i];
        if (map.attributionControl) {
          map.attributionControl.removeAttribution(list[i - 1].attribution);
          map.attributionControl.addAttribution(src.attribution);
        }
        t.options.maxNativeZoom = nativeOf(src);
        t.options.attribution = src.attribution;
        t.options.referrerPolicy = src.referrerPolicy;
        t.setUrl(src.url);
        return;
      }
      if (map.hasLayer(t)) {
        note(map, "The " + (kind === "sat" ? "satellite picture" : "street map") +
          " can't load on this computer right now (no internet, or the map site is blocked on this network). " +
          "The dots are still in the right place." + (kind === "sat" ? " Try Street map (top right)." : ""), "tiles");
      }
    });
    t.on("remove", function () { note(map, "", "tiles"); });
    return t;
  }

  window.SWMapBase = {
    // Adds the background to the map and returns {street, sat} for the layer switcher.
    add: function (map, first) {
      var street = layer(map, "street"), sat = layer(map, "sat");
      (first === "sat" ? sat : street).addTo(map);
      zoomWatch(map, [street, sat]);
      var el = map.getContainer();
      if (window.ResizeObserver) {
        var last = el.clientWidth + "x" + el.clientHeight;
        new ResizeObserver(function () {
          var now = el.clientWidth + "x" + el.clientHeight;
          if (now !== last) { last = now; map.invalidateSize(); }
        }).observe(el);
      }
      return { street: street, sat: sat };
    },
    note: note
  };

  // Leaflet itself did not load (blocked file, half-copied app folder): say so instead of an empty box.
  if (!window.L) {
    document.addEventListener("DOMContentLoaded", function () {
      document.querySelectorAll("#dashmap, #wheremap, #mapbox").forEach(function (el) {
        el.innerHTML = '<div class="mapnotes" role="status"><div class="mapnote">The map could not start: its program file ' +
          "did not load. Close the app and start it again with start.bat.</div></div>";
        el.style.position = "relative";
      });
    });
  }
})();
