"""Draws Mochi's app icon (assets/icon.png, 1024x1024). Run: python tools/make_icon.py"""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

SS = 4                     # supersampling for smooth edges
SIZE = 1024
C = SIZE * SS
INSET, TILE = 100, 824     # macOS icon grid: 824px tile inside 1024 canvas
K = TILE / 130             # design was sketched on a 130px tile


def P(x, y):
    return ((INSET + x * K) * SS, (INSET + y * K) * SS)


def bez(p0, p1, p2, p3, n=60):
    out = []
    for i in range(n + 1):
        t = i / n
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t ** 2, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def quad(p0, p1, p2, n=40):
    out = []
    for i in range(n + 1):
        t = i / n
        out.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t ** 2 * p2[0],
                    (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t ** 2 * p2[1]))
    return out


def ellipse_pts(cx, cy, rx, ry, rot=0, n=80):
    r = math.radians(rot)
    return [P(cx + rx * math.cos(a) * math.cos(r) - ry * math.sin(a) * math.sin(r),
              cy + rx * math.cos(a) * math.sin(r) + ry * math.sin(a) * math.cos(r))
            for a in (2 * math.pi * i / n for i in range(n))]


def circle(d, cx, cy, r, fill):
    x, y = P(cx, cy)
    rr = r * K * SS
    d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=fill)


def main():
    img = Image.new("RGBA", (C, C), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # tile
    d.rounded_rectangle([INSET * SS, INSET * SS, (INSET + TILE) * SS, (INSET + TILE) * SS],
                        radius=int(185 * SS), fill="#FFC9D6")
    # soft floor shadow
    sh = Image.new("RGBA", (C, C), (0, 0, 0, 0))
    ImageDraw.Draw(sh).polygon(ellipse_pts(65, 110, 40, 5), fill=(200, 110, 140, 70))
    img = Image.alpha_composite(img, sh)
    d = ImageDraw.Draw(img)
    # dumpling body: flat bottom, round top
    body = (bez(P(22, 108), P(18, 62), P(40, 40), P(65, 40))
            + bez(P(65, 40), P(90, 40), P(112, 62), P(108, 108))[1:])
    d.polygon(body, fill="#FFF1F4")
    edge = int(2.6 * K * SS)
    d.line(body + [body[0]], fill="#E9A9BC", width=edge, joint="curve")
    for pt in (body[0], body[-1]):
        r = edge / 2
        d.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill="#E9A9BC")
    # sprout
    d.line(quad(P(65, 41), P(63, 30), P(66, 23)), fill="#6FA86A", width=int(3.2 * K * SS), joint="curve")
    d.polygon(ellipse_pts(75, 22, 10, 5.5, rot=-25), fill="#8CC97F")
    # blush (semi-transparent)
    bl = Image.new("RGBA", (C, C), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bl)
    bd.polygon(ellipse_pts(37, 87, 8.5, 4.8), fill=(255, 140, 160, 140))
    bd.polygon(ellipse_pts(93, 87, 8.5, 4.8), fill=(255, 140, 160, 140))
    img = Image.alpha_composite(img, bl)
    d = ImageDraw.Draw(img)
    # eyes with highlights
    for x in (50, 80):
        d.polygon(ellipse_pts(x, 74, 5.2, 5.8), fill="#4A3B40")
        circle(d, x + 1.9, 71.8, 1.7, "#FFFFFF")
    # smile
    d.line(quad(P(58.5, 84), P(65, 91.5), P(71.5, 84)), fill="#4A3B40", width=int(2.7 * K * SS), joint="curve")
    for pt in (P(58.5, 84), P(71.5, 84)):
        r = 2.7 * K * SS / 2
        d.ellipse([pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r], fill="#4A3B40")

    out = Path(__file__).resolve().parents[1] / "assets" / "icon.png"
    out.parent.mkdir(exist_ok=True)
    img.resize((SIZE, SIZE), Image.LANCZOS).save(out)
    print("saved", out)


if __name__ == "__main__":
    main()
