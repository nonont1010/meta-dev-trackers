#!/usr/bin/env python3
"""Render the metatrack SVG brand kit. PNGs are produced by ImageMagick."""

from __future__ import annotations

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CYAN = "#00e5ff"
BLUE = "#38bdf8"
EMERALD = "#00ff9d"
VOID = "#050811"
PANEL = "#070d1c"
INK = "#f0f6fc"


def hex_points(cx: float, cy: float, r: float, rotate_deg: float = -90.0) -> str:
    pts = []
    for i in range(6):
        ang = math.radians(rotate_deg + i * 60.0)
        pts.append(f"{cx + r * math.cos(ang):.1f},{cy + r * math.sin(ang):.1f}")
    return " ".join(pts)


def emblem(size: int, stroke: float) -> str:
    """Two parallel truck-tire treads. Blocks stay large enough to read at 32px."""
    track_w = size * 0.20
    gap = size * 0.08
    total = track_w * 2 + gap
    left = (size - total) / 2
    right = left + track_w + gap
    top = size * 0.12
    bottom = size * 0.88
    rail = max(stroke, size * 0.028)
    parts = [
        f'<rect x="{left - rail:.1f}" y="{top:.1f}" width="{rail:.1f}" height="{bottom - top:.1f}" rx="{rail / 2:.1f}" fill="{CYAN}"/>',
        f'<rect x="{left + track_w:.1f}" y="{top:.1f}" width="{rail:.1f}" height="{bottom - top:.1f}" rx="{rail / 2:.1f}" fill="{CYAN}"/>',
        f'<rect x="{right - rail:.1f}" y="{top:.1f}" width="{rail:.1f}" height="{bottom - top:.1f}" rx="{rail / 2:.1f}" fill="{BLUE}"/>',
        f'<rect x="{right + track_w:.1f}" y="{top:.1f}" width="{rail:.1f}" height="{bottom - top:.1f}" rx="{rail / 2:.1f}" fill="{BLUE}"/>',
    ]
    block_h = size * 0.09
    step = size * 0.145
    y = top + size * 0.03
    index = 0
    while y + block_h <= bottom - size * 0.02:
        stagger = (block_h * 0.35) if index % 2 else 0.0
        width = track_w * 0.62
        for origin, color in ((left, CYAN), (right, BLUE)):
            x = origin + (track_w - width) / 2
            yy = y + (stagger if origin == left else 0.0)
            parts.append(
                f'<rect x="{x:.1f}" y="{yy:.1f}" width="{width:.1f}" height="{block_h * 0.72:.1f}" '
                f'rx="{stroke * 0.25:.1f}" fill="{color}"/>'
            )
            chevron_y = yy + block_h * 0.36
            parts.append(
                f'<polyline points="{x + width * 0.15:.1f},{chevron_y - block_h * 0.18:.1f} '
                f'{x + width * 0.5:.1f},{chevron_y + block_h * 0.16:.1f} '
                f'{x + width * 0.85:.1f},{chevron_y - block_h * 0.18:.1f}" '
                f'fill="none" stroke="{VOID}" stroke-width="{max(2.0, stroke * 0.35):.1f}" '
                f'stroke-linecap="round" stroke-linejoin="round"/>'
            )
        y += step
        index += 1
    return "\n".join(parts)


def square_svg() -> str:
    body = emblem(512, 16)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" role="img" aria-label="metatrack">
  <rect width="512" height="512" rx="96" fill="{VOID}"/>
  <rect x="28" y="28" width="456" height="456" rx="72" fill="none" stroke="{CYAN}" stroke-opacity="0.35" stroke-width="4"/>
  {body}
</svg>
'''


def hero_svg() -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 360" role="img" aria-label="metatrack hero">
  <defs>
    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
      <path d="M 24 0 L 0 0 0 24" fill="none" stroke="{CYAN}" stroke-opacity="0.16" stroke-width="1"/>
    </pattern>
    <linearGradient id="fade" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{VOID}"/>
      <stop offset="1" stop-color="{VOID}" stop-opacity="0.2"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="360" fill="{VOID}"/>
  <rect width="1200" height="360" fill="url(#grid)"/>
  <g transform="translate(40 20) scale(0.62)">{emblem(512, 16)}</g>
  <text x="430" y="150" fill="{INK}" font-family="ui-monospace, monospace" font-size="72" font-weight="700" letter-spacing="6">metatrack</text>
  <text x="430" y="210" fill="{CYAN}" font-family="ui-monospace, monospace" font-size="22" letter-spacing="3">CLI · TUI · GUI · WEB</text>
  <text x="430" y="258" fill="#94a3b8" font-family="ui-monospace, monospace" font-size="18">one snapshot · four surfaces · loopback by default</text>
  <rect x="430" y="286" width="168" height="36" rx="6" fill="none" stroke="{EMERALD}" stroke-width="2"/>
  <text x="446" y="310" fill="{EMERALD}" font-family="ui-monospace, monospace" font-size="16">v0.1.0  PASS</text>
</svg>
'''


def icon(name: str, glyph: str) -> str:
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="{name}">
  <rect x="4" y="4" width="56" height="56" rx="12" fill="{PANEL}" stroke="{CYAN}" stroke-width="2"/>
  <path d="M8 24 H56 M8 40 H56 M24 8 V56 M40 8 V56" stroke="{CYAN}" stroke-opacity="0.12" stroke-width="1"/>
  {glyph}
</svg>
'''


GLYPHS = {
    "icon-core": f'<polygon points="{hex_points(32, 32, 16)}" fill="none" stroke="{CYAN}" stroke-width="2.5"/>'
    f'<polygon points="{hex_points(32, 32, 6)}" fill="{EMERALD}"/>',
    "icon-store": f'<rect x="18" y="16" width="28" height="32" rx="3" fill="none" stroke="{BLUE}" stroke-width="2.5"/>'
    f'<path d="M22 26 H42 M22 34 H42 M22 42 H34" stroke="{CYAN}" stroke-width="2.5" stroke-linecap="round"/>',
    "icon-cli": f'<rect x="16" y="18" width="32" height="28" rx="3" fill="none" stroke="{CYAN}" stroke-width="2.5"/>'
    f'<path d="M22 30 L28 34 L22 38 M32 38 H42" stroke="{EMERALD}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>',
    "icon-web": f'<circle cx="32" cy="32" r="14" fill="none" stroke="{CYAN}" stroke-width="2.5"/>'
    f'<path d="M18 32 H46 M32 18 C38 24 38 40 32 46 C26 40 26 24 32 18" fill="none" stroke="{BLUE}" stroke-width="2.5"/>',
    "icon-verify": f'<circle cx="32" cy="32" r="14" fill="none" stroke="{CYAN}" stroke-width="2.5"/>'
    f'<path d="M24 33 L30 39 L42 25" fill="none" stroke="{EMERALD}" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"/>',
}


def main() -> None:
    docs_assets = ROOT / "docs" / "assets"
    icons = docs_assets / "icons"
    examples = docs_assets / "examples"
    square_dir = ROOT / "assets"
    for d in (docs_assets, icons, examples, square_dir):
        d.mkdir(parents=True, exist_ok=True)
    (docs_assets / "logo.svg").write_text(hero_svg(), encoding="utf-8")
    square = square_svg()
    (square_dir / "logo.svg").write_text(square, encoding="utf-8")
    (docs_assets / "icon.svg").write_text(square, encoding="utf-8")
    for name, glyph in GLYPHS.items():
        (icons / f"{name}.svg").write_text(icon(name, glyph), encoding="utf-8")
    arch = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 280" role="img" aria-label="Four surfaces, one core">
      <rect width="960" height="280" fill="{VOID}"/>
      <g font-family="ui-monospace, monospace" font-size="16" fill="{INK}" text-anchor="middle">
        <rect x="40" y="36" width="140" height="56" rx="8" fill="{PANEL}" stroke="{CYAN}" stroke-width="2"/>
        <text x="110" y="70">CLI</text>
        <rect x="220" y="36" width="140" height="56" rx="8" fill="{PANEL}" stroke="{CYAN}" stroke-width="2"/>
        <text x="290" y="70">TUI</text>
        <rect x="400" y="36" width="140" height="56" rx="8" fill="{PANEL}" stroke="{CYAN}" stroke-width="2"/>
        <text x="470" y="70">GUI</text>
        <rect x="580" y="36" width="140" height="56" rx="8" fill="{PANEL}" stroke="{CYAN}" stroke-width="2"/>
        <text x="650" y="70">WEB</text>
        <rect x="300" y="160" width="240" height="64" rx="8" fill="{PANEL}" stroke="{EMERALD}" stroke-width="2"/>
        <text x="420" y="198">commands + store</text>
      </g>
      <g stroke="{BLUE}" stroke-width="2" fill="none">
        <path d="M110 92 V130 H420 V160"/>
        <path d="M290 92 V140 H420"/>
        <path d="M470 92 V140 H420"/>
        <path d="M650 92 V130 H420 V160"/>
      </g>
    </svg>
    '''
    (examples / "architecture-overview.svg").write_text(arch, encoding="utf-8")
    print("wrote svg kit")


if __name__ == "__main__":
    main()
