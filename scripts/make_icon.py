"""Render the 512x512 Actor icon (.actor/icon.png) and its SVG source (.actor/icon.svg).

Flat-vector look: a white shield with an amber check mark inside a clock ring —
"monitor your marks / deadlines, checked". Drawn with Pillow at 4x supersampling
and downsampled with LANCZOS for clean anti-aliased edges (no AI look: no
gradients, glows, sparkles or text).

Usage:  python3 scripts/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT_PNG = ROOT / ".actor" / "icon.png"
OUT_SVG = ROOT / ".actor" / "icon.svg"

SIZE = 512
SCALE = 4  # supersampling factor

BG = "#0F2A44"      # deep navy
SHIELD = "#FFFFFF"  # white shield
CHECK = "#F2B33D"   # amber check / clock hands
RING = "#0F2A44"    # navy clock ring and ticks

SHIELD_CX = 256.0
SHIELD_TOP = 92.0
SHIELD_BOTTOM = 414.0
SHIELD_HALF_W = 118.0
SHIELD_STRAIGHT_TO = 232.0  # y where the sides start curving to the tip
CORNER_R = 20.0

CLOCK_CX, CLOCK_CY = 256.0, 246.0
CLOCK_R = 74.0          # outer ring radius
CLOCK_STROKE = 17.0
TICK_INNER = 46.0
TICK_OUTER = 58.0
TICK_W = 7.0
CHECK_W = 23.0
CHECK_PTS = [(220.0, 247.0), (246.0, 273.0), (297.0, 215.0)]


def _bezier(p0, p1, p2, p3, steps=40):
    out = []
    for i in range(1, steps + 1):
        t = i / steps
        mt = 1 - t
        x = (mt**3) * p0[0] + 3 * (mt**2) * t * p1[0] + 3 * mt * (t**2) * p2[0] + (t**3) * p3[0]
        y = (mt**3) * p0[1] + 3 * (mt**2) * t * p1[1] + 3 * mt * (t**2) * p2[1] + (t**3) * p3[1]
        out.append((x, y))
    return out


def shield_polygon() -> list[tuple[float, float]]:
    import math

    cx = SHIELD_CX
    left, right = cx - SHIELD_HALF_W, cx + SHIELD_HALF_W
    top = SHIELD_TOP
    r = CORNER_R
    pts: list[tuple[float, float]] = []

    # top-left corner: (left, top+r) → (left+r, top)
    for i in range(0, 9):
        a = 180 + (90 * i / 8)
        pts.append((left + r + r * math.cos(math.radians(a)), top + r + r * math.sin(math.radians(a))))
    # top edge → top-right corner: (right-r, top) → (right, top+r)
    for i in range(0, 9):
        a = 270 + (90 * i / 8)
        pts.append((right - r + r * math.cos(math.radians(a)), top + r + r * math.sin(math.radians(a))))
    # right side down to the shoulder
    pts.append((right, SHIELD_STRAIGHT_TO))
    # right curve to the tip
    pts.extend(_bezier((right, SHIELD_STRAIGHT_TO), (right, 322.0), (cx + 66.0, 386.0), (cx, SHIELD_BOTTOM)))
    # left curve from the tip back up
    pts.extend(
        reversed(_bezier((left, SHIELD_STRAIGHT_TO), (left, 322.0), (cx - 66.0, 386.0), (cx, SHIELD_BOTTOM)))
    )
    pts.append((left, SHIELD_STRAIGHT_TO))
    return pts


def _s(v: float) -> float:
    return v * SCALE


def _line_round(draw: ImageDraw.ImageDraw, pts, fill, width):
    w = _s(width)
    scaled = [(_s(x), _s(y)) for x, y in pts]
    draw.line(scaled, fill=fill, width=int(round(w)), joint="curve")
    for x, y in scaled:  # round caps / joins
        draw.ellipse((x - w / 2, y - w / 2, x + w / 2, y + w / 2), fill=fill)


def render_png() -> None:
    img = Image.new("RGBA", (SIZE * SCALE, SIZE * SCALE), BG)
    draw = ImageDraw.Draw(img)

    draw.polygon([(_s(x), _s(y)) for x, y in shield_polygon()], fill=SHIELD)

    # clock ring: navy annulus
    cx, cy = _s(CLOCK_CX), _s(CLOCK_CY)
    outer, inner = _s(CLOCK_R), _s(CLOCK_R - CLOCK_STROKE)
    draw.ellipse((cx - outer, cy - outer, cx + outer, cy + outer), fill=RING)
    draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=SHIELD)

    # clock ticks at 12 / 3 / 6 / 9
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        _line_round(
            draw,
            [(CLOCK_CX + dx * TICK_INNER, CLOCK_CY + dy * TICK_INNER),
             (CLOCK_CX + dx * TICK_OUTER, CLOCK_CY + dy * TICK_OUTER)],
            RING, TICK_W,
        )

    # amber check (long arm reads as a clock hand pointing to ~2 o'clock)
    _line_round(draw, CHECK_PTS, CHECK, CHECK_W)

    img = img.resize((SIZE, SIZE), Image.LANCZOS)
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    img.save(OUT_PNG, format="PNG", optimize=True)


def render_svg() -> None:
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in shield_polygon())
    cx, cy = CLOCK_CX, CLOCK_CY
    r_mid = CLOCK_R - CLOCK_STROKE / 2
    ticks = []
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        ticks.append(
            f'<line x1="{cx + dx * TICK_INNER:.1f}" y1="{cy + dy * TICK_INNER:.1f}" '
            f'x2="{cx + dx * TICK_OUTER:.1f}" y2="{cy + dy * TICK_OUTER:.1f}" />'
        )
    check = " ".join(f"{x:.1f},{y:.1f}" for x, y in CHECK_PTS)
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">
  <rect width="{SIZE}" height="{SIZE}" fill="{BG}"/>
  <polygon points="{poly}" fill="{SHIELD}"/>
  <circle cx="{cx}" cy="{cy}" r="{r_mid:.1f}" fill="none" stroke="{RING}" stroke-width="{CLOCK_STROKE:.1f}"/>
  <g stroke="{RING}" stroke-width="{TICK_W:.1f}" stroke-linecap="round">
    {"".join(ticks)}
  </g>
  <polyline points="{check}" fill="none" stroke="{CHECK}" stroke-width="{CHECK_W:.1f}" stroke-linecap="round" stroke-linejoin="round"/>
</svg>
'''
    OUT_SVG.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    render_png()
    render_svg()
    with Image.open(OUT_PNG) as im:
        print(f"wrote {OUT_PNG} — {im.size[0]}x{im.size[1]} {im.mode} {OUT_PNG.stat().st_size} bytes")
    print(f"wrote {OUT_SVG} — {OUT_SVG.stat().st_size} bytes")
