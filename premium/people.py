"""Who captured what: the enumerator scorecard and the trainer and farmer group view.

Both read only what the SW Maps template already holds (the enumerator or trainer name, the trainer ID,
the farmer group and community) and what reviewers decided in the app (approved, sent back, open flags).

* scorecard(): for each enumerator, lamps captured and the share sent back week by week, their top
  mistakes (from insight.mistakes) and a short message to send them by WhatsApp or text.
* groups() and trainers(): progress and open issues for each farmer group and each trainer.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from urllib.parse import quote

from .field import phone_digits
from .work import once

WAITING = ("none", "draft", "submitted")


def _weeks(today, n):
    return [today - timedelta(days=today.weekday() + 7 * k) for k in range(n - 1, -1, -1)]


def _week_of(day, starts):
    if not day:
        return None
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return None
    for i, s in enumerate(starts):
        if s <= d < s + timedelta(days=7):
            return i
    return None


def _share(a, b):
    return round(100 * a / b) if b else 0


def scorecard(items, mistakes, contacts, weeks=6, today=None):
    """One card per enumerator. `mistakes` is insight.mistakes(...)."""
    today = today or date.today()
    starts = _weeks(today, weeks)
    by_fa = defaultdict(list)
    for L in items:
        by_fa[L.get("fa") or "(no name)"].append(L)
    mp = {p["fa"]: p for p in (mistakes or {}).get("people", [])}
    phones = {c["name"].strip().lower(): c.get("phone") for c in contacts or [] if c.get("active", 1) and c.get("phone")}
    out = []
    for fa, ls in sorted(by_fa.items()):
        wk = [[] for _ in starts]
        for L in ls:
            i = _week_of(L.get("day"), starts)
            if i is not None:
                wk[i].append(L)
        wk = [(once(x), once(L for L in x if L.get("stage") == "returned")) for x in wk]     # a lamp captured twice counts once
        back, n = once(L for L in ls if L.get("stage") == "returned"), once(ls)
        m = mp.get(fa) or {}
        top = sorted((m.get("per") or {}).items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        weekly = [dict(start=s.strftime("%d %b"), captured=a, back=b, share=_share(b, a)) for s, (a, b) in zip(starts, wk)]
        last = next((w for w in reversed(weekly) if w["captured"]), None)
        first = fa.split()[0] if fa and fa != "(no name)" else "there"
        lines = [f"Hello {first}, here is your Solar Light capture scorecard."]
        if last:
            lines.append(f"Week of {last['start']}: {last['captured']} lamp{'s' if last['captured'] != 1 else ''} captured, "
                         f"{last['back']} sent back ({last['share']}%).")
        lines.append(f"All together: {n} lamps, {back} sent back ({_share(back, n)}%).")
        if top:
            lines.append("Most common mistakes: " + ", ".join(f"{k} ({x})" for k, x in top) + ".")
        if m.get("retrain"):
            lines.append("Tip: " + m["retrain"][0])
        lines.append("Thank you for your work.")
        text = "\n".join(lines)
        ph = phone_digits(phones.get(fa.strip().lower()))
        out.append(dict(fa=fa, lamps=n, back=back, share=_share(back, n), weekly=weekly, top=top,
                        status=m.get("status") or "On track", trend=m.get("trend") or "", text=text, phone=ph,
                        wa=f"https://wa.me/{ph}?text={quote(text)}" if ph else "",
                        sms=f"sms:+{ph}?body={quote(text)}" if ph else ""))
    out.sort(key=lambda c: (-c["share"], -c["lamps"], c["fa"]))
    return dict(cards=out, weeks=[s.strftime("%d %b") for s in starts])


def _counts(ls):
    approved = once(L for L in ls if L.get("stage") == "approved")
    back = sum(1 for L in ls if L.get("stage") == "returned")
    waiting = sum(1 for L in ls if L.get("released") and L.get("stage") in WAITING)
    held = sum(1 for L in ls if not L.get("released"))
    must = sum(1 for L in ls if L.get("st") == "flag" and L.get("stage") != "approved")
    look = sum(1 for L in ls if L.get("st") == "check" and L.get("stage") != "approved")
    return dict(lamps=once(ls), approved=approved, back=back, waiting=waiting, held=held, must=must, look=look)


def groups(items, comms=None):
    """Progress per farmer group. `comms` are the allocation communities (for the target), if loaded."""
    target = Counter()
    ncomm = defaultdict(set)
    for c in comms or []:
        g = c.group or "Unassigned"
        target[g] += c.lamps or 0
        ncomm[g].add(c.name)
    by = defaultdict(list)
    for L in items:
        by[L.get("group") or "Unassigned"].append(L)
        ncomm[L.get("group") or "Unassigned"].add(L.get("comm"))
    rows = []
    for g in sorted(set(by) | set(target)):
        ls = by.get(g, [])
        r = dict(_counts(ls), group=g, communities=len(ncomm[g]), target=target.get(g, 0),
                 trainers=sorted({L.get("fa") for L in ls if L.get("fa")}))
        base = r["target"] or r["lamps"]
        r["progress"] = min(100, _share(r["approved"], base))
        rows.append(r)
    return rows


def trainers(items):
    """Progress per trainer (the enumerator or trainer name in the template), with the trainer IDs typed."""
    by = defaultdict(list)
    for L in items:
        by[L.get("fa") or "(no name)"].append(L)
    rows = []
    for fa, ls in sorted(by.items()):
        r = dict(_counts(ls), fa=fa, ids=sorted({str(L.get("trainer_id")).strip() for L in ls if str(L.get("trainer_id") or "").strip()}),
                 groups=sorted({L.get("group") for L in ls if L.get("group")}),
                 communities=len({L.get("comm") for L in ls}),
                 last=max((L.get("day") or "" for L in ls), default=""))
        r["progress"] = _share(r["approved"], r["lamps"])
        rows.append(r)
    return rows
