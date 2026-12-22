"""Upload preview: what a file holds before anything is saved.

The reviewer drops files on Upload files and first sees, for each one: what kind of file the app takes it
for, whether it was uploaded before, and for a SW Maps export its template match, lamps, new lamp numbers,
lamp numbers already in the app, numbers repeated inside the file, rows with a missing photo and communities
that are not on the allocation sheet. Import saves it as before; Cancel saves nothing.

Nothing here writes to disk or to the database.
"""
from collections import Counter
from hashlib import sha256

from solar import analysis
from solar import template as tpl_mod


def _cols(ex, templates):
    t = next((x for x in templates if f"{x.name} {x.version}".strip() == ex.template), templates[0] if templates else None)
    if not t:
        return None, None, []
    hdr = {tpl_mod.norm(h): h for h in ex.headers}
    col = lambda f: hdr.get(tpl_mod.norm(f.name)) if f else None     # noqa: E731
    return col(t.role("lamp_number")), col(t.role("community")), [col(f) for f in t.photo_fields]


def export_summary(ex, templates, known_nums, comms, name_match=0.82):
    """What one accepted SW Maps export holds, held against the lamps already in the app."""
    c_lamp, c_comm, c_photos = _cols(ex, templates)
    nums, no_num, miss_photo, unknown = [], 0, 0, Counter()
    for r in ex.rows:
        n = analysis.lamp_int(r.get(c_lamp, "")) if c_lamp else None
        if n is None:
            no_num += 1
        else:
            nums.append(n)
        for h in c_photos:
            f = (r.get(h, "") if h else "").strip()
            if not f or f.lower() not in ex.photos:
                miss_photo += 1
                break
        typed = (r.get(c_comm, "") if c_comm else "").strip()
        if comms and typed:
            c, _, _ = analysis.match_community(typed, comms, name_match)
            if not c:
                unknown[typed] += 1
    cnt = Counter(nums)
    seen = sorted({n for n in cnt if str(n) in known_nums})
    return dict(label=ex.label, template=ex.template, score=round(ex.score * 100), rows=len(ex.rows), photos=len(ex.photos),
                new=len([n for n in cnt if str(n) not in known_nums]), seen=len(seen), seen_list=seen[:12],
                repeated=sorted(n for n, k in cnt.items() if k > 1)[:12], no_num=no_num, miss_photo=miss_photo,
                unknown=[k for k, _ in unknown.most_common(8)], checked_comms=bool(comms))


def verdict(s):
    """red: do not import as it is; amber: have a look; green: looks fine."""
    if not s.get("accepted", True) or s.get("before"):
        return "red"
    if s.get("seen") or s.get("repeated") or s.get("no_num") or s.get("miss_photo") or s.get("unknown"):
        return "amber"
    return "green"


def file_summary(name, data, kind, uploaded_shas, read_exports, known_nums, comms, name_match=0.82):
    """One uploaded file. `read_exports(name, data)` returns (exports, problems, purpose, templates)."""
    out = dict(file=name, size=len(data), kind=kind, before=sha256(data).hexdigest() in uploaded_shas, exports=[], problems=[])
    if kind not in ("export", "monitoring"):
        out["verdict"] = "red" if out["before"] else "green"
        return out
    ex, problems, purpose, templates = read_exports(name, data)
    out["purpose"] = purpose
    out["problems"] = problems[:4]
    if not templates:
        out["problems"] = ["This project has no SW Maps template yet. Add one on Templates and fields first."]
        out["verdict"] = "red"
        return out
    for e in ex:
        if e.accepted:
            s = export_summary(e, templates, known_nums, comms, name_match)
            s["accepted"] = True
        else:
            s = dict(label=e.label, accepted=False, reason=e.reason or "does not match the template", score=round(e.score * 100))
        s["verdict"] = verdict(s)
        out["exports"].append(s)
    if not ex:
        out["problems"] = out["problems"] or ["No SW Maps export found inside."]
    vs = [s["verdict"] for s in out["exports"]]
    if out["before"] or not vs or all(v == "red" for v in vs):
        out["verdict"] = "red"
    else:
        out["verdict"] = "green" if all(v == "green" for v in vs) else "amber"
    return out
