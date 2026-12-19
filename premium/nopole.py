"""The no-pole check (BRD R17): does a lamp photo show a pole at all?

A lamp pole is a long, straight, upright edge. This looks for one in a small copy of the picture: a column
of pixels where the brightness changes sharply from left to right for a long unbroken run (with a little
tilt allowed). It is a hint for a person, never a decision: a photo with no long upright edge is flagged
"check", so the reviewer looks at it. It can be switched off in Settings like every other check.
"""
import io

import numpy as np
from PIL import Image, ImageOps

MIN_RUN = 0.30        # an upright edge at least this share of the picture's height counts as a pole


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
    # allow one pixel of tilt: a column counts as edge if it or a neighbour is
    e = edge.copy()
    e[:, 1:] |= edge[:, :-1]
    e[:, :-1] |= edge[:, 1:]
    best = 0
    for col in range(e.shape[1]):
        run = longest = 0
        for v in e[:, col]:
            run = run + 1 if v else 0
            longest = max(longest, run)
        best = max(best, longest)
    return best / sh


def has_pole(data):
    """True, False, or None when the photo can't be read."""
    r = longest_upright_edge(data)
    return None if r is None else r >= MIN_RUN
