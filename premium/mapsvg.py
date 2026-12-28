"""The lamp maps, drawn as SVG from the real pins (no internet needed).

One numbered pin per captured lamp, coloured by the check result; community areas around each
community's pins; faint pins for lamps not captured yet at their community; clusters per community;
and the route data for the route replay. The background is a plain grid: the app works offline, so it
does not load street or satellite tiles.
"""
import math
from html import escape

from .work import once

W, H = 1000, 620
COL = {"flag": "#C8323B", "check": "#F28B2D", "ok": "#1E8E5A", "pending": "#9AA0A6"}


def proj_factory(pts, pad=0.1, w=W, h=H):
    las = [p[0] for p in pts] or [0]
    los = [p[1] for p in pts] or [0]
    la0, la1, lo0, lo1 = min(las), max(las), min(los), max(los)
    dla, dlo = (la1 - la0) or .002, (lo1 - lo0) or .002
    k = math.cos(math.radians((la0 + la1) / 2)) or 1
    s = min(w * (1 - 2 * pad) / (dlo * k), h * (1 - 2 * pad) / dla)
    cx, cy = (lo0 + lo1) / 2, (la0 + la1) / 2
    return (lambda la, lo: (w / 2 + (lo - cx) * k * s, h / 2 - (la - cy) * s)), s


def label(num):
    n = str(num or "?")
    return escape(n[-3:] if len(n) > 3 else n)


def pinsvg(L, x, y, i, small=False):
    c = COL.get(L["st"], "#9AA0A6")
    lid = escape(str(L["id"]))
    if small:
        return (f'<g class="pin st-{L["st"]}" data-i="{lid}" transform="translate({x:.1f},{y:.1f})"><g class="pinb" style="--d:{min(i, 60) * 18}ms">'
                f'<circle r="7" fill="{c}" stroke="#fff" stroke-width="2"/></g></g>')
    ring = f'<circle class="ring" cx="0" cy="-22" r="13" fill="none" stroke="{c}"/>' if L["st"] == "flag" else ""
    return (f'<g class="pin st-{L["st"]}" data-i="{lid}" data-group="{escape(L["group"])}" data-proj="{escape(L.get("proj", "solar"))}" tabindex="0" '
            f'role="button" aria-label="Lamp {escape(str(L["num"]))}" transform="translate({x:.1f},{y:.1f})"><g class="pinb" style="--d:{min(i, 60) * 22}ms">{ring}'
            f'<path d="M0 0C-6-8-14-14-14-23a14 14 0 1 1 28 0C14-14 6-8 0 0z" fill="{c}" stroke="#fff" stroke-width="2"/>'
            f'<text x="0" y="-19.5" text-anchor="middle">{label(L["num"])}</text></g></g>')


def background(ids):
    return [f'<rect width="{W}" height="{H}" fill="#EEF2EA"/>',
            f'<defs><pattern id="g{ids}" width="40" height="40" patternUnits="userSpaceOnUse"><path d="M40 0H0V40" fill="none" stroke="#E2E8DD" stroke-width="1"/></pattern></defs>',
            f'<rect width="{W}" height="{H}" fill="url(#g{ids})"/>']


def areas(pinned, proj):
    out = ['<g class="areas">']
    for comm in sorted({L["comm"] for L in pinned}):
        pts = [proj(L["lat"], L["lon"]) for L in pinned if L["comm"] == comm and not (L.get("far_m") or 0) > 400]
        if not pts:
            pts = [proj(L["lat"], L["lon"]) for L in pinned if L["comm"] == comm]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        rx, ry = max(40, (max(xs) - min(xs)) / 2 + 34), max(34, (max(ys) - min(ys)) / 2 + 34)
        mx, my = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        out.append(f'<g class="area" data-comm="{escape(comm)}"><ellipse cx="{mx:.0f}" cy="{my:.0f}" rx="{rx:.0f}" ry="{ry:.0f}" '
                   f'fill="rgba(133,28,102,.06)" stroke="rgba(133,28,102,.35)" stroke-dasharray="4 4"/>'
                   f'<text class="alabel" x="{mx:.0f}" y="{my - ry - 8:.0f}" text-anchor="middle">{escape(comm)}</text></g>')
    out.append("</g>")
    return out


def full(items, pending):
    """The big map, plus the route replay data: {(fa, day): [steps]}."""
    pinned = [L for L in items if L["lat"] is not None]
    if not pinned:
        return (f'<svg class="lampmap full" viewBox="0 0 {W} {H}" data-vb="0 0 {W} {H}" role="img" aria-label="Map of lamp pins">'
                + "".join(background("full")) + "</svg>"), {}
    proj, _ = proj_factory([(L["lat"], L["lon"]) for L in pinned], pad=0.09)
    o = [f'<svg class="lampmap full" viewBox="0 0 {W} {H}" data-vb="0 0 {W} {H}" role="img" aria-label="Map of lamp pins">']
    o += background("full")
    o += areas(pinned, proj)
    centre = {}
    for comm in {L["comm"] for L in pinned}:
        ps = [proj(L["lat"], L["lon"]) for L in pinned if L["comm"] == comm]
        centre[comm] = (sum(p[0] for p in ps) / len(ps), sum(p[1] for p in ps) / len(ps))
    o.append('<g class="ghosts">')
    for i, P in enumerate(pending):
        c = centre.get(P["comm"])
        if not c:
            continue
        k = P["k"] - 1
        x, y = c[0] + ((k % 4) - 1.5) * 26, c[1] + 40 + (k // 4) * 26
        o.append(f'<g class="ghost" transform="translate({x:.0f},{y:.0f})"><path d="M0 0C-6-8-14-14-14-23a14 14 0 1 1 28 0C14-14 6-8 0 0z" '
                 f'fill="#fff" stroke="#9AA0A6" stroke-dasharray="3 2" stroke-width="1.6"/><text x="0" y="-19.5" text-anchor="middle">?</text></g>')
    o.append("</g>")
    o.append('<g class="pins">')
    for i, L in enumerate(sorted(pinned, key=lambda L: L["lat"], reverse=True)):
        x, y = proj(L["lat"], L["lon"])
        o.append(pinsvg(L, x, y, i))
    o.append("</g>")
    o.append('<g class="clusters">')
    for comm, (cx, cy) in centre.items():
        ls = [L for L in pinned if L["comm"] == comm]
        n = {k: sum(L["st"] == k for L in ls) for k in ("flag", "check", "ok")}
        tot = len(ls)                        # the ring shows every record; the number is lamps, each once
        circ, off, segs = 2 * math.pi * 24, 0, ""
        for k in ("flag", "check", "ok"):
            if n[k]:
                ln = circ * n[k] / tot
                segs += (f'<circle r="24" fill="none" stroke="{COL[k]}" stroke-width="7" stroke-dasharray="{ln:.1f} {circ - ln:.1f}" '
                         f'stroke-dashoffset="{-off:.1f}" transform="rotate(-90)"/>')
                off += ln
        o.append(f'<g class="cluster" data-comm="{escape(comm)}" tabindex="0" role="button" aria-label="{escape(comm)}: {once(ls)} lamps, {n["flag"]} flagged. Zoom in" '
                 f'transform="translate({cx:.0f},{cy:.0f})"><g class="cb"><circle r="27" fill="#fff"/>{segs}<text y="1" text-anchor="middle" '
                 f'dominant-baseline="middle">{once(ls)}</text><text class="cn" y="44" text-anchor="middle">{escape(comm)}</text></g></g>')
    o.append("</g></svg>")
    routes = {}
    for L in sorted(pinned, key=lambda L: L["dt"]):
        routes.setdefault(f'{L["fa"]}|{L["day"]}', []).append(L)
    out = {}
    for key, ls in routes.items():
        if len(ls) < 2:
            continue
        steps, prev = [], None
        for L in ls:
            x, y = proj(L["lat"], L["lon"])
            r = {"id": L["id"], "num": L["num"], "comm": L["comm"], "date": L["date"], "time": L["time"], "x": round(x, 1), "y": round(y, 1),
                 "lat": L["lat"], "lon": L["lon"],
                 "km": None, "min": None, "far": L.get("far_m")}
            if prev:
                d = 2 * 6371 * math.asin(math.sqrt(math.sin(math.radians(L["lat"] - prev["lat"]) / 2) ** 2 + math.cos(math.radians(L["lat"]))
                                                   * math.cos(math.radians(prev["lat"])) * math.sin(math.radians(L["lon"] - prev["lon"]) / 2) ** 2))
                r["km"] = round(d, 2)
                if prev["dt"] and L["dt"]:
                    from datetime import datetime
                    r["min"] = max(0, round((datetime.fromisoformat(L["dt"]) - datetime.fromisoformat(prev["dt"])).total_seconds() / 60))
            steps.append(r)
            prev = L
        out[key] = steps
    return "".join(o), out


def mini(items):
    pinned = [L for L in items if L["lat"] is not None]
    o = [f'<svg class="lampmap mini" viewBox="0 0 {W} {H}" data-vb="0 0 {W} {H}" role="img" aria-label="Map of lamp pins">']
    o += background("mini")
    if pinned:
        proj, _ = proj_factory([(L["lat"], L["lon"]) for L in pinned], pad=0.09)
        o.append('<g class="pins">')
        for i, L in enumerate(pinned):
            x, y = proj(L["lat"], L["lon"])
            o.append(pinsvg(L, x, y, i, small=True))
        o.append("</g>")
    o.append("</svg>")
    return "".join(o)


def lamp(L, items):
    """The small map on a lamp page: this lamp among its community's others, with the distance line."""
    same = [o for o in items if o["comm"] == L["comm"] and o["lat"] is not None]
    if L["lat"] is None or not same:
        return ""
    proj, _ = proj_factory([(o["lat"], o["lon"]) for o in same], pad=0.16)
    o = [f'<svg class="lampmap lamp" viewBox="0 0 {W} {H}" data-vb="0 0 {W} {H}" role="img" aria-label="Lamp {escape(str(L["num"]))} among the other {escape(L["comm"])} lamps">']
    o += background("lamp")
    o += areas(same, proj)
    others = [x for x in same if x is not L]
    if others and L.get("far_m"):
        mx = sum(x["lat"] for x in others) / len(others)
        my = sum(x["lon"] for x in others) / len(others)
        x0, y0 = proj(mx, my)
        x1, y1 = proj(L["lat"], L["lon"])
        o.append(f'<line x1="{x0:.0f}" y1="{y0:.0f}" x2="{x1:.0f}" y2="{y1 - 22:.0f}" class="distline"/><g class="distlbl" '
                 f'transform="translate({(x0 + x1) / 2:.0f},{(y0 + y1) / 2 - 14:.0f})"><rect x="-38" y="-14" width="76" height="24" rx="12"/>'
                 f'<text text-anchor="middle" y="3">{L["far_m"]} m</text></g>')
    o.append('<g class="pins">')
    for i, x in enumerate(sorted(same, key=lambda v: v["lat"], reverse=True)):
        px, py = proj(x["lat"], x["lon"])
        s = pinsvg(x, px, py, i)
        if x is not L:
            s = s.replace('class="pin ', 'class="pin dim ', 1)
        o.append(s)
    o.append("</g></svg>")
    return "".join(o)
