"""Draws the Premium Project logo: a solar lamp giving light, on a purple tile.

Writes static/brand/logo.png (512 px), static/brand/favicon.png (64 px) and static/brand/app.ico (16 to 256 px).
Run:  python tools/make_logo.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "static" / "brand"
S = 2048                                    # drawn large, then made smaller so the edges are smooth


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def tile():
    top, bottom = (112, 38, 150), (52, 14, 74)          # violet to deep plum
    g = Image.new("RGBA", (S, S))
    px = g.load()
    for y in range(S):
        for x in range(0, S, 4):
            t = min(1, max(0, (x * 0.35 + y) / (S * 1.35)))
            c = lerp(top, bottom, t) + (255,)
            for k in range(4):
                px[x + k, y] = c
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.22), fill=255)
    out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    out.paste(g, (0, 0), mask)
    return out, mask


def glow(cx, cy, r, color, strength):
    """A soft round light."""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    steps = 60
    for i in range(steps, 0, -1):
        rr = r * i / steps
        a = int(strength * (1 - i / steps) ** 1.6)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=color + (a,))
    return layer.filter(ImageFilter.GaussianBlur(S // 60))


def draw():
    img, mask = tile()
    cx, cy = S // 2, int(S * 0.43)                     # the lamp's light
    img.alpha_composite(glow(cx, cy, S * 0.46, (255, 196, 92), 150))

    # rays round the light, long and short in turn, none where the pole and the panel are
    rays = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(rays)
    for i in range(16):
        ang = -math.pi / 2 + i * math.pi / 8
        deg = (math.degrees(ang) + 180) % 360 - 180
        if abs(deg - 90) < 30 or abs(deg + 90) < 40:      # no rays through the pole, the hood or the panel
            continue
        r0 = S * 0.205
        r1 = S * (0.300 if i % 2 == 0 else 0.262)
        w = int(S * (0.034 if i % 2 == 0 else 0.026))
        x0, y0 = cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)
        x1, y1 = cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)
        d.line([x0, y0, x1, y1], fill=(255, 214, 120, 255), width=w)
        for (x, y) in ((x0, y0), (x1, y1)):
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=(255, 214, 120, 255))
    img.alpha_composite(rays)

    # the pole and its foot (white), under the light
    d = ImageDraw.Draw(img)
    pw = S * 0.052
    d.rounded_rectangle([cx - pw / 2, cy + S * 0.10, cx + pw / 2, S * 0.83], radius=pw / 2, fill=(255, 255, 255, 255))
    d.rounded_rectangle([cx - S * 0.15, S * 0.805, cx + S * 0.15, S * 0.85], radius=S * 0.022, fill=(255, 255, 255, 255))

    # the light itself: a warm orb, bright in the middle
    r = S * 0.14
    orb = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(orb)
    for i in range(80, 0, -1):
        rr = r * i / 80
        od.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=lerp((255, 252, 236), (255, 160, 48), (i / 80) ** 1.4) + (255,))
    img.alpha_composite(orb)

    # the lamp's hood over the light, with a small solar panel on top
    hood_y = cy - r * 0.78
    d.chord([cx - r * 1.18, hood_y - r * 0.55, cx + r * 1.18, hood_y + r * 0.55], 180, 360, fill=(255, 255, 255, 255))
    panel = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    pd = ImageDraw.Draw(panel)
    pw2, ph2 = S * 0.30, S * 0.07
    px0, py0 = cx - pw2 / 2, hood_y - r * 0.55 - ph2 - S * 0.03
    pd.rounded_rectangle([px0, py0, px0 + pw2, py0 + ph2], radius=S * 0.012, fill=(34, 40, 92, 255), outline=(255, 255, 255, 255), width=int(S * 0.010))
    for k in range(1, 4):
        x = px0 + pw2 * k / 4
        pd.line([x, py0 + S * 0.008, x, py0 + ph2 - S * 0.008], fill=(120, 140, 230, 255), width=int(S * 0.006))
    pd.line([px0 + S * 0.01, py0 + ph2 / 2, px0 + pw2 - S * 0.01, py0 + ph2 / 2], fill=(120, 140, 230, 255), width=int(S * 0.006))
    pd.line([cx, py0 + ph2, cx, hood_y - r * 0.55], fill=(255, 255, 255, 255), width=int(S * 0.018))
    img.alpha_composite(panel)

    final = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    final.paste(img, (0, 0), mask)
    return final


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw()
    big.resize((512, 512), Image.LANCZOS).save(OUT / "logo.png")
    big.resize((64, 64), Image.LANCZOS).save(OUT / "favicon.png")
    sizes = [256, 128, 64, 48, 32, 24, 16]
    big.resize((256, 256), Image.LANCZOS).save(OUT / "app.ico", sizes=[(s, s) for s in sizes])
    print("Wrote logo.png, favicon.png and app.ico to", OUT)


if __name__ == "__main__":
    main()
