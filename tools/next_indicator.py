#!/usr/bin/env python3
"""Native Next status indicator: shaded 8x8 sprite shapes for theme 1 (Next).

Each shape fills the top-left 8x8 of a 4-bit 16x16 sprite pattern; the rest
is transparent. Patterns live in 4-bit slots 122..126, above the ABOUT globe
and logo uploads, so they survive ABOUT.

Pixel indices share one meaning across colours; the sprite palette offset
selects the hue from the status ink (offset = ink: 2 red, 4 green, 6 yellow).
Index 0 is transparent (NextREG $4B = 0 while the indicator is enabled).

asm/spectalk_asm/30_rendering.asm (next_ind_shapes) hard-codes SHAPES.

usage: next_indicator.py --header OUT.h
       next_indicator.py --preview OUT.png
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

FIRST_PATTERN = 122  # 4-bit pattern slots 122..126
LEVELS = (0, 36, 73, 109, 146, 182, 219, 255)
PAPER = (182, 182, 182)  # theme 1 status bar paper (white, not bright)
SS = 6  # supersampling per pixel axis

# Shape -> pattern offset from FIRST_PATTERN; follows the classic patterns.
SHAPES = {"solid": 0, "medium": 1, "small": 2, "away": 3, "empty": 4}

# Index meaning: 1..8 body shade, 9..13 band shade, 14..15 specular.
BODY = range(1, 9)
BAND = range(9, 14)
SPEC = (14, 15)

# Ink -> (dark body, light body, band tint, specular) colours before the grid.
HUES = {
    2: ((60, 0, 0), (255, 90, 60), (110, 0, 20), (255, 230, 210)),
    4: ((0, 50, 0), (130, 255, 90), (0, 90, 40), (230, 255, 220)),
    6: ((90, 60, 0), (255, 255, 100), (150, 90, 0), (255, 255, 230)),
}


def snap(c: tuple[float, float, float]) -> tuple[int, int, int]:
    return tuple(min(LEVELS, key=lambda v: abs(v - x)) for x in c)


def mix(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def palette(ink: int) -> list[tuple[int, int, int]]:
    dark, light, band, spec = HUES[ink]
    out = [(0, 0, 0)]
    out += [snap(mix(dark, light, i / 7)) for i in range(8)]
    out += [
        snap(mix(mix(band, (0, 0, 0), 0.4), mix(band, light, 0.45), i / 4))
        for i in range(5)
    ]
    out += [snap(mix(light, spec, 0.5)), snap(spec)]
    return out


LIGHT = (-0.55, -0.6, 0.58)


def norm(v):
    n = math.sqrt(sum(x * x for x in v))
    return tuple(x / n for x in v)


def sphere(
    radius: float,
    light=LIGHT,
    bands: int = 2,
    band_width: float = 0.38,
    spec: bool = True,
) -> list[list[int]]:
    """8x8 indices of a lit sphere centred in the cell, with meridian bands."""
    lx, ly, lz = norm(light)
    hx, hy, hz = norm((lx, ly, lz + 1))
    frame = [[0] * 8 for _ in range(8)]
    for py in range(8):
        for px in range(8):
            inside = shade = banded = hot = 0
            for sy in range(SS):
                for sx in range(SS):
                    x = (px + (sx + 0.5) / SS - 4) / radius
                    y = (py + (sy + 0.5) / SS - 4) / radius
                    d = x * x + y * y
                    if d >= 1:
                        continue
                    z = math.sqrt(1 - d)
                    inside += 1
                    shade += max(0.0, x * lx + y * ly + z * lz) * 0.85 + 0.15
                    banded += math.cos(bands * math.atan2(x, z)) > 1 - band_width * 2
                    hot += (x * hx + y * hy + z * hz) ** 24
            if inside * 2 < SS * SS:
                continue
            shade /= inside
            if spec and hot / inside > 0.45:
                frame[py][px] = SPEC[1] if hot / inside > 0.8 else SPEC[0]
            elif banded * 2 >= inside:
                frame[py][px] = BAND[min(4, int(shade * 5))]
            else:
                frame[py][px] = BODY[min(7, int(shade * 8))]
    return frame


def ring() -> list[list[int]]:
    """8x8 indices of a ring (outline sphere) facing the viewer."""
    radius, tube = 2.75, 0.62
    frame = [[0] * 8 for _ in range(8)]
    for py in range(8):
        for px in range(8):
            hits = 0
            for sy in range(SS):
                for sx in range(SS):
                    x = px + (sx + 0.5) / SS - 4
                    y = py + (sy + 0.5) / SS - 4
                    hits += abs(math.hypot(x, y) - radius) < tube
            if hits * 2 >= SS * SS:
                frame[py][px] = BODY[4]  # mid shade, as the edge-on depth term
    return frame


def shapes() -> list[list[list[int]]]:
    """Shapes in SHAPES order."""
    out = {
        "solid": sphere(3.2),
        "medium": sphere(2.05, band_width=0.3),
        "small": sphere(1.3, bands=0, spec=False),
        "away": sphere(3.2, light=(0.95, -0.25, 0.2), spec=False),
        "empty": ring(),
    }
    return [out[name] for name in sorted(SHAPES, key=SHAPES.get)]


def pattern_bytes(frames) -> bytes:
    """32 packed 4-bit bytes (8x8) per shape; SPCTLK1 pads each to 16x16."""
    return bytes(
        (f[y][x] << 4) | f[y][x + 1]
        for f in frames
        for y in range(8)
        for x in range(0, 8, 2)
    )


def palette_bytes() -> bytes:
    data = bytearray()
    for ink in sorted(HUES):
        for r, g, b in palette(ink):
            r3, g3, b3 = LEVELS.index(r), LEVELS.index(g), LEVELS.index(b)
            data += bytes(((r3 << 5) | (g3 << 2) | (b3 >> 1), b3 & 1))
    return bytes(data)


def c_array(name: str, data: bytes) -> str:
    body = ",\n    ".join(
        ", ".join(f"0x{v:02X}" for v in data[i : i + 16])
        for i in range(0, len(data), 16)
    )
    return f"static const uint8_t {name}[{len(data)}] = {{\n    {body}\n}};\n"


def header() -> str:
    inks = sorted(HUES)
    return (
        "/* Generated by tools/next_indicator.py. */\n"
        f"#define NEXT_IND_PATTERN_SLOT {FIRST_PATTERN // 2}\n"
        f"#define NEXT_IND_SHAPE_COUNT {len(SHAPES)}\n"
        f"#define NEXT_IND_PAL_FIRST {inks[0] * 16}\n"
        f"#define NEXT_IND_PAL_STRIDE {(inks[1] - inks[0]) * 16}\n"
        f"#define NEXT_IND_PAL_COUNT {len(inks)}\n"
        + c_array("next_ind_patterns", pattern_bytes(shapes()))
        + c_array("next_ind_palette", palette_bytes())
    )


def preview(path: Path) -> None:
    from PIL import Image, ImageDraw

    frames = shapes()
    scale, cell = 8, 8 * 8 + 8
    sheet = Image.new(
        "RGB", (120 + cell * len(frames), 8 + len(HUES) * cell), (24, 24, 24)
    )
    draw = ImageDraw.Draw(sheet)
    for row, ink in enumerate(sorted(HUES)):
        pal = palette(ink)
        y0 = 8 + row * cell
        draw.text(
            (8, y0 + 24),
            {2: "rojo", 4: "verde", 6: "amarillo"}[ink],
            fill=(255, 255, 255),
        )
        for i, f in enumerate(frames):
            im = Image.new("RGB", (8, 8), PAPER)
            for y in range(8):
                for x in range(8):
                    if f[y][x]:
                        im.putpixel((x, y), pal[f[y][x]])
            sheet.paste(
                im.resize((8 * scale, 8 * scale), Image.NEAREST), (120 + i * cell, y0)
            )
    sheet.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--header", type=Path)
    parser.add_argument("--preview", type=Path)
    args = parser.parse_args()
    if args.header:
        args.header.parent.mkdir(parents=True, exist_ok=True)
        args.header.write_text(header(), encoding="ascii")
    if args.preview:
        preview(args.preview)


if __name__ == "__main__":
    main()
