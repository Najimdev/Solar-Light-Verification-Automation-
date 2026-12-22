"""The no-pole check (BRD R17): does a lamp photo show a pole at all?

A lamp pole is a long, straight, upright edge. This looks for one in a small copy of the picture: a column
of pixels where the brightness changes sharply from left to right for a long unbroken run (with a little
tilt allowed). It is a hint for a person, never a decision: a photo with no long upright edge is flagged
"check", so the reviewer looks at it. It can be switched off in Settings like every other check.
"""
import io

import numpy as np
from PIL import Image, ImageOps

MIN_RUN = 0.35        # an upright edge at least this share of the picture's height counts as a pole (tuned with gaps and lean, v2)


VERSION = 2           # 2: gaps (a number plate, a branch across the pole) and a slight lean are allowed
MAX_GAP = 0.05        # a break in the edge up to this share of the height still counts as one pole
LEANS = (-0.2, -0.1, 0.0, 0.1, 0.2)   # columns per row: a pole leaning up to about 11 degrees either way


def _longest_run(col, max_gap):
    """Longest run of True in one column, letting short breaks through."""
    best = run = gap = 0
    for v in col:
        if v:
            run += 1 + gap
            gap = 0
            best = max(best, run)
        elif run:
            gap += 1
            if gap > max_gap:
                run = gap = 0
    return best


def longest_upright_edge(data):
    """0..1: the longest upright edge, as a share of the picture's height (None if the photo can't be read)."""
    try:
        im = Image.open(io.BytesIO(data))
        im = ImageOps.exif_transpose(im).convert("L")
    except Exception:          # noqa: BLE001
        return None
    w, h = im.size
    if not w or not h:
        return None
    sh = 160
    sw = max(8, int(sh * w / h))
    a = np.asarray(im.resize((sw, sh)), dtype=np.float32)
    gx = np.abs(a[:, 2:] - a[:, :-2])                    # left-right change
    thr = max(18.0, float(np.percentile(gx, 90)))
    edge = gx > thr
    e = edge.copy()                                      # one pixel either side still counts
    e[:, 1:] |= edge[:, :-1]
    e[:, :-1] |= edge[:, 1:]
    H, Wd = e.shape
    max_gap = max(1, int(MAX_GAP * H))
    best = 0
    for lean in LEANS:
        if lean:
            s2 = np.zeros_like(e)                        # straighten a leaning pole, row by row
            for r in range(H):
                off = int(round(lean * (r - H / 2)))
                if off > 0:
                    s2[r, :Wd - off] = e[r, off:]
                elif off < 0:
                    s2[r, -off:] = e[r, :Wd + off]
                else:
                    s2[r] = e[r]
        else:
            s2 = e
        cols = np.nonzero(s2.sum(axis=0) >= best)[0]     # only columns that could beat the best so far
        for col in cols:
            best = max(best, _longest_run(s2[:, col], max_gap))
    return best / sh


def has_pole(data, threshold=MIN_RUN):
    """True, False, or None when the photo can't be read."""
    r = longest_upright_edge(data)
    return None if r is None else r >= threshold


def learned_threshold(decided, default=MIN_RUN, lo=0.15, hi=0.45):
    """The pole line that best matches reviewers' answers so far.

    decided: [(score, had_pole)] where had_pole is True when a reviewer cleared the no-pole flag (there was a pole)
    and False when they confirmed it. Stays at the default until 5 answers are in."""
    decided = [(s, p) for s, p in decided if s is not None]
    if len(decided) < 5:
        return default
    best_t, best_ok = default, -1
    for k in range(int(lo * 100), int(hi * 100) + 1):
        t = k / 100
        ok = sum((s >= t) == p for s, p in decided)
        if ok > best_ok or (ok == best_ok and abs(t - default) < abs(best_t - default)):
            best_t, best_ok = t, ok
    return best_t
