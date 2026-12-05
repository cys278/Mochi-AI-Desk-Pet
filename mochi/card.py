"""Shareable weekly card: a 1200x1200 PNG made for LinkedIn / socials.

Shows only totals (no app names, sites or window titles), so it's safe to post.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import progress, report

CREAM, PINK, PINK_DEEP, COCOA, MUTED, WHITE = "#FFF8F3", "#FFE1EA", "#FF8FAB", "#4A3B40", "#A08A90", "#FFFFFF"
SIZE = 1200
_FONTS_BOLD = ["/System/Library/Fonts/Supplemental/Arial Rounded Bold.ttf",
               "/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/Helvetica.ttc",
               "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
_FONTS = ["/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc",
          "/System/Library/Fonts/Supplemental/Arial.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def _font(size: int, bold=False):
    for path in (_FONTS_BOLD if bold else _FONTS):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _hours(sec: float) -> str:
    m = int(round(sec / 60))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m}m"


def make_card(week: dict, xp_min: float, out_dir: Path, icon_path: Path | None = None,
              end: datetime | None = None, footer: str = "") -> Path:
    end = end or datetime.now()
    start = end - timedelta(days=6)
    img = Image.new("RGB", (SIZE, SIZE), CREAM)
    d = ImageDraw.Draw(img)

    # soft decorative circles
    d.ellipse([820, -180, 1380, 380], fill="#FFEAF0")
    d.ellipse([-200, 900, 300, 1400], fill="#FFEFF3")

    # header
    if icon_path and Path(icon_path).exists():
        icon = Image.open(icon_path).convert("RGBA").resize((170, 170), Image.LANCZOS)
        img.paste(icon, (70, 60), icon)
    d.text((265, 85), "My week with Mochi", font=_font(64, True), fill=COCOA)
    d.text((268, 168), f"{start:%b %d} – {end:%b %d, %Y}", font=_font(34), fill=MUTED)

    # stat tiles
    lvl, name, *_ = progress.progress(xp_min)
    tiles = [("Focused", _hours(week["focus"])),
             ("Goal streak", f"{week['goal_streak']} day{'s' if week['goal_streak'] != 1 else ''}"),
             ("Best day", week["best_day"]),
             ("Mochi level", f"Lv {lvl} · {name}")]
    tw, th, gap, top = 505, 170, 50, 290
    for i, (label, value) in enumerate(tiles):
        x = 70 + (i % 2) * (tw + gap)
        y = top + (i // 2) * (th + 40)
        d.rounded_rectangle([x, y, x + tw, y + th], radius=36, fill=WHITE, outline="#F2C6D3", width=3)
        d.text((x + 40, y + 28), label, font=_font(32), fill=MUTED)
        size = 64
        f = _font(size, True)
        while d.textlength(value, font=f) > tw - 80 and size > 34:
            size -= 4
            f = _font(size, True)
        d.text((x + 40, y + 74), value, font=f, fill=COCOA)

    # focus per day bars
    chart_top, chart_bottom = 720, 1000
    d.text((70, chart_top - 20), "Focus per day", font=_font(34, True), fill=COCOA)
    days = week["days"]
    mx = max([dd[1] for dd in days] + [week.get("goal_min", 120) * 60, 1])
    bw, bgap, x0 = 112, 41, 70
    goal_y = chart_bottom - (week.get("goal_min", 120) * 60 / mx) * (chart_bottom - chart_top - 60)
    for i, (label, focus, *_r) in enumerate(days):
        x = x0 + i * (bw + bgap)
        h = max(10, (focus / mx) * (chart_bottom - chart_top - 60))
        d.rounded_rectangle([x, chart_bottom - h, x + bw, chart_bottom], radius=22,
                            fill=PINK_DEEP if focus >= week.get("goal_min", 120) * 60 else "#FFC9D6")
        d.text((x + bw / 2, chart_bottom + 34), label, font=_font(30), fill=MUTED, anchor="mm")
    for gx in range(70, 1130, 28):
        d.line([gx, goal_y, gx + 14, goal_y], fill="#E9A9BC", width=3)
    d.text((1130, goal_y - 30), f"goal {week.get('goal_min', 120) // 60}h", font=_font(26), fill=MUTED, anchor="ra")

    # footer
    d.line([70, 1090, 1130, 1090], fill="#F2C6D3", width=2)
    d.text((70, 1115), footer or "Tracked privately on my Mac by Mochi, my on-device AI desk pet.",
           font=_font(28), fill=MUTED)

    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"mochi-week-{end:%Y-%m-%d}.png"
    img.save(path)
    return path


def demo_week() -> dict:
    """Pretty but fake numbers for demo mode."""
    days = [(n, f * 3600, (f + 1.2) * 3600, 900, 2400) for n, f in
            zip(["Thu", "Fri", "Sat", "Sun", "Mon", "Tue", "Wed"], [2.6, 3.1, 1.2, 0.8, 3.8, 4.2, 3.4])]
    return {"days": days, "focus": sum(d[1] for d in days), "active": sum(d[2] for d in days),
            "distraction": 6300, "best_day": "Tue", "best_streak": 5400, "goal_streak": 3, "goal_min": 120,
            "projects": ["Mochi", "CMPT 410 A2"], "courses": [], "jobs": 6}
