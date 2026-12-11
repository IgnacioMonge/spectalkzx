#!/usr/bin/env python3
"""Native Next banner: Layer 2 640x256x4 pixels for theme 1 (Next).

The source PNG has one pixel per 640-mode pixel over the ULA banner rows:
512x16, ULA x 0..255 -> 640 x 64..575 and ULA y 0..15 -> Layer 2 y 32..47.
It holds the wordmark and the badge; this tool draws the two text lines in
the resident Ikkle-4 font, with the version from include/spectalk_contract.h.
Colours must lie on the Next 9-bit grid; index 0 of the generated palette is
opaque black. The NEX packer stores the pixels in banks FIRST_BANK..+4 and the
overlay uploads the palettes into the first Layer 2 palette.

Layer 2 row 48 (ULA line 16) holds the separator: indices 1..14 in dithered
bands, cut by the wordmark's p descender (index 15, white) between black gaps. A Copper list switches the Layer 2 palette offset (NextREG $70) to 1,
the rainbow, for that line only. The Copper never writes palette registers,
so CPU palette uploads need no sync.

usage: next_banner.py [--png PNG] --palette-h OUT.h [--copper-inc OUT.inc]
                      [--glass-inc OUT.inc]
       next_banner.py [--png PNG] --preview OUT.png
       next_banner.py --ula-header OUT.h

--ula-header packs release/ula_banner.txt, the Classic/Spectranext wordmark.
"""

from __future__ import annotations

import argparse
import colorsys
import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "release/next_banner/banner_512x16.png"
IKKLE_ASM = ROOT / "asm/spectalk_asm/30_rendering.asm"  # _ikkle_packed
CONTRACT = ROOT / "include/spectalk_contract.h"         # VERSION, BANNER_RULE_NOTCH
ULA_SOURCE = ROOT / "release/ula_banner.txt"
FIRST_BANK = 30          # banks 30..34 (pages 60..69), free in the native map
BANK_COUNT = 5           # 320 columns x 256 bytes, column-major
BANK_SIZE = 16384
WIDTH, HEIGHT = 512, 16
LEFT_640 = 64            # ULA x 0 in 640-mode pixels (32-pixel border)
TOP = 32                 # ULA y 0 in Layer 2 scanlines
SEPARATOR = TOP + HEIGHT  # Layer 2 row of the rainbow separator (ULA line 16)
LEVELS = (0, 36, 73, 109, 146, 182, 219, 255)
RAINBOW_HUES = 14        # separator indices 1..14, red to violet
# The p descender reaches the separator: its tip uses the one spare index of
# the rainbow palette, with 4 black pixels (2 ULA pixels) on each side.
TIP_INDEX = RAINBOW_HUES + 1
TIP = (255, 255, 255)
TIP_X = range(31, 35)
TIP_GAP = range(26, 40)
RAINBOW_SPAN = 280       # degrees; magenta would hit a transparent colour
# Global transparency (NextREG $14): $E3 by default, $E2 while ABOUT shows the
# starfield. Opaque Layer 2 entries must not encode to either RRRGGGBB value.
TRANSPARENT = (0xE3, 0xE2)
# Clip window written by banner_render_ovl (NextREG $18): X values are doubled
# in 320/640 modes. X2 = 144 covers the last banner column (287) whether X2
# doubles to 2*X2 (ZEsarUX 13 leaves 287 unclipped at 143, so the ULA row
# shows through) or 2*X2+1; the extra columns are right border under opaque
# palette index 0. Y2 includes the separator row.
CLIP = (16, 144, TOP, SEPARATOR)
# Copper (NextREG $60): WAIT %1hhhhhhv vvvvvvvv (h in 8-pixel units), MOVE
# %0rrrrrrr value, HALT $FFFF. The rainbow switches in the horizontal blank
# of the previous line (h = 40). Line 17 restores offset 0 at h = 0;
# ABOUT rewrites the program from COPPER_TAIL with its starfield split there.
COPPER_HBLANK = 40
# Input rows 22..23 (lines 176..191): theme 1 paper 1 is the transparent
# colour there, so the fallback colour (NextREG $4A, RRRGGGBB) shows through.
# One flat deep blue: rims or a gradient overlap the glyph scanlines and
# distract. It also colours any other paper-1 cell.
GLASS_LINE = 176
GLASS = (0x01,)
COPPER_SPLIT_LINE = 17
MODE_640 = 0x20          # NextREG $70: 640x256x4, palette offset in bits 3..0
# Ikkle-4 text right of the wordmark. One Ikkle pixel is two 640-mode pixels
# wide, as on the ULA, so each character advances 8 pixels. The lines share
# the top and baseline of the wordmark x-height (rows 4..13). Both colours
# already appear in the wordmark, so the palette is unchanged.
TEXT_X = 216
TEXT_ROWS = (4, 10)
TEXT_LIMIT = 460         # badge starts at 468
TEXT_GREY = (182, 182, 182)
TEXT_CYAN = (0, 146, 182)


def ikkle_font() -> bytes:
    """The resident 128-byte Ikkle-4 table: chars 32..95, two bytes each."""
    block = IKKLE_ASM.read_text(encoding="latin-1").split("_ikkle_packed:", 1)[1]
    values = re.findall(r"0x([0-9A-Fa-f]{2})", block.split("; ===", 1)[0])
    if len(values) != 128:
        raise SystemExit(f"{IKKLE_ASM}: expected 128 Ikkle bytes, found {len(values)}")
    return bytes(int(v, 16) for v in values)


def version() -> str:
    match = re.search(r'#define VERSION "([^"]+)"', CONTRACT.read_text(encoding="ascii"))
    if not match:
        raise SystemExit(f"{CONTRACT}: VERSION not found")
    return match[1]


def text_lines() -> tuple:
    return ((("IRC CLIENT FOR SPECTRUM NEXT", TEXT_GREY),),
            (("VERSION ", TEXT_GREY), (version(), TEXT_CYAN)))


def draw_text(im: Image.Image) -> None:
    """Draw text_lines() like ikkle_draw: lowercase folds, others are blank."""
    font, px = ikkle_font(), im.load()
    for top, line in zip(TEXT_ROWS, text_lines()):
        x = TEXT_X
        for text, colour in line:
            for ch in text.upper():
                code = ord(ch) if 32 <= ord(ch) < 96 else 32
                glyph = font[(code - 32) * 2:(code - 32) * 2 + 2]
                rows = (glyph[0] >> 4, glyph[0] & 15, glyph[1] >> 4, glyph[1] & 15)
                for dy, bits in enumerate(rows):
                    for dx in range(4):
                        if bits >> (3 - dx) & 1:
                            px[x + 2 * dx, top + dy] = colour
                            px[x + 2 * dx + 1, top + dy] = colour
                x += 8
        if x > TEXT_LIMIT:
            raise SystemExit(f"banner text ends at x={x}, past {TEXT_LIMIT}")


def load(path: Path = SOURCE) -> tuple[list[list[int]], list[tuple[int, int, int]]]:
    """Return (rows of palette indices, palette) with black as index 0."""
    im = Image.open(path).convert("RGB")
    if im.size != (WIDTH, HEIGHT):
        raise SystemExit(f"{path}: expected {WIDTH}x{HEIGHT}, got {im.size}")
    draw_text(im)
    pixels = [im.getpixel((x, y)) for y in range(HEIGHT) for x in range(WIDTH)]
    colours = sorted(set(pixels) - {(0, 0, 0)})
    for colour in colours:
        if any(v not in LEVELS for v in colour):
            raise SystemExit(f"{path}: colour {colour} is not on the 9-bit grid")
    palette = [(0, 0, 0)] + colours
    if len(palette) > 16:
        raise SystemExit(f"{path}: {len(palette)} colours, 4bpp allows 16")
    index = {c: i for i, c in enumerate(palette)}
    rows = [[index[pixels[y * WIDTH + x]] for x in range(WIDTH)] for y in range(HEIGHT)]
    return rows, palette


def separator_row() -> list[int]:
    """Indices 1..14 across 512 pixels, ordered-dithered between neighbours,
    with the p tip (TIP_INDEX) and its black gaps."""
    row = []
    for x in range(WIDTH):
        t = x * RAINBOW_HUES / WIDTH - 0.5
        step = int(t + (0.125, 0.625, 0.375, 0.875)[x & 3] + 1) - 1
        row.append(1 + min(RAINBOW_HUES - 1, max(0, step)))
    for x in TIP_GAP:
        row[x] = TIP_INDEX if x in TIP_X else 0
    return row


def rainbow() -> list[tuple[int, int, int]]:
    hues = []
    for i in range(RAINBOW_HUES):
        r, g, b = colorsys.hsv_to_rgb(i * RAINBOW_SPAN / 360 / (RAINBOW_HUES - 1), 1, 1)
        hues.append(tuple(min(LEVELS, key=lambda v: abs(v - c * 255)) for c in (r, g, b)))
    return [(0, 0, 0)] + hues + [TIP]


def palettes(palette: list[tuple[int, int, int]]) -> list[list[tuple[int, int, int]]]:
    """Layer 2 palette offsets 0 (banner) and 1 (rainbow separator)."""
    return [palette, rainbow()]


def palette_bytes(palette: list[tuple[int, int, int]]) -> bytes:
    """16 entries for NextREG $44: RRRGGGBB, then 0000000B."""
    out = bytearray()
    for r, g, b in palette + [(0, 0, 0)] * (16 - len(palette)):
        r3, g3, b3 = LEVELS.index(r), LEVELS.index(g), LEVELS.index(b)
        rgb8 = (r3 << 5) | (g3 << 2) | (b3 >> 1)
        if rgb8 in TRANSPARENT:
            raise SystemExit(f"colour {(r, g, b)} encodes to transparent ${rgb8:02X}")
        out += bytes((rgb8, b3 & 1))
    return bytes(out)


def wait(line: int, h: int = 0) -> bytes:
    return bytes((0x80 | (h << 1) | (line >> 8), line & 0xFF))


def copper(palette: list[tuple[int, int, int]]) -> tuple[bytes, int]:
    """(main Copper program, byte index of its tail for NextREG $61/$62)."""
    rainbow_offset = len(palettes(palette)) - 1
    program = bytearray(wait(HEIGHT - 1, COPPER_HBLANK) + bytes((0x70, MODE_640 | rainbow_offset)))
    tail = len(program)
    program += wait(COPPER_SPLIT_LINE) + bytes((0x70, MODE_640)) + glass() + b"\xff\xff"
    return bytes(program), tail


def glass() -> bytes:
    """Copper fallback-colour changes for the input rows."""
    out = bytearray()
    for i, colour in enumerate(GLASS):
        out += wait(GLASS_LINE + i - 1, COPPER_HBLANK) + bytes((0x4A, colour))
    return bytes(out)


def l2_banks(path: Path = SOURCE) -> bytes:
    """Five 16K banks; only the banner and separator bytes are non-zero."""
    rows, _ = load(path)
    image = bytearray(BANK_COUNT * BANK_SIZE)
    for y, row in [*enumerate(rows), (SEPARATOR - TOP, separator_row())]:
        for x in range(0, WIDTH, 2):
            column = (LEFT_640 + x) // 2
            image[column * 256 + TOP + y] = (row[x] << 4) | row[x + 1]
    return bytes(image)


def decode(image: bytes, height: int = HEIGHT) -> list[list[int]]:
    """Inverse of l2_banks over the banner rectangle (used by the tests)."""
    rows = []
    for y in range(height):
        row = []
        for x in range(0, WIDTH, 2):
            value = image[((LEFT_640 + x) // 2) * 256 + TOP + y]
            row += [value >> 4, value & 15]
        rows.append(row)
    return rows


def c_array(name: str, data: bytes) -> str:
    body = ",\n    ".join(", ".join(f"0x{v:02X}" for v in data[i:i + 8])
                          for i in range(0, len(data), 8))
    return f"static const uint8_t {name}[{len(data)}] = {{\n    {body}\n}};\n"


def ula_bitmap(path: Path = ULA_SOURCE) -> bytes:
    """Rows 1..15 of the 112x17 ULA artwork, 14 bytes each; row 16 must be the
    y=16 rule with BANNER_RULE_NOTCH in bytes 1..2."""
    rows = path.read_text(encoding="ascii").split()
    if len(rows) != 17 or any(len(r) != 112 or set(r) - set("#.") for r in rows):
        raise ValueError(f"{path}: expected 17 rows of 112 '#'/'.'")
    packed = [bytes(int(r[i:i + 8].replace("#", "1").replace(".", "0"), 2)
                    for i in range(0, 112, 8)) for r in rows]
    notch = int(re.search(r"#define BANNER_RULE_NOTCH 0x([0-9A-F]{4})",
                          CONTRACT.read_text(encoding="ascii"))[1], 16)
    rule = b"\xff" + notch.to_bytes(2, "little") + b"\xff" * 11
    if packed[0] != bytes(14) or packed[16] != rule:
        raise ValueError(f"{path}: row 0 must be blank and row 16 the notched rule")
    # "spec" is white in cells 0..7, "talk" cyan in cells 8..13.
    return b"".join(packed[1:16])


def palette_header(path: Path = SOURCE) -> str:
    _, palette = load(path)
    data = b"".join(palette_bytes(p) for p in palettes(palette))
    program, tail = copper(palette)
    return ("/* Generated by tools/next_banner.py from release/next_banner/"
            f"banner_512x16.png; {len(palette)} colours. */\n"
            f"#define NEXT_BANNER_CLIP_X1 {CLIP[0]}\n"
            f"#define NEXT_BANNER_CLIP_X2 {CLIP[1]}\n"
            f"#define NEXT_BANNER_CLIP_Y1 {CLIP[2]}\n"
            f"#define NEXT_BANNER_CLIP_Y2 {CLIP[3]}\n"
            f"#define NEXT_COPPER_TAIL {tail}\n"
            + c_array("next_banner_palette", data)
            + c_array("next_copper", program))


def glass_inc() -> str:
    data = glass()
    return "; Generated by tools/next_banner.py: input glass Copper bytes.\n" + "".join(
        "    defb " + ",".join(f"${v:02X}" for v in data[i:i + 4]) + "\n"
        for i in range(0, len(data), 4))


def copper_inc(path: Path = SOURCE) -> str:
    _, palette = load(path)
    _, tail = copper(palette)
    return ("; Generated by tools/next_banner.py.\n"
            f"DEFC NEXT_COPPER_TAIL = {tail}\n"
            f"DEFC NEXT_COPPER_SPLIT_LINE = {COPPER_SPLIT_LINE}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--png", type=Path, default=SOURCE)
    parser.add_argument("--palette-h", type=Path)
    parser.add_argument("--ula-header", type=Path, help="Classic/Spectranext wordmark")
    parser.add_argument("--copper-inc", type=Path)
    parser.add_argument("--glass-inc", type=Path)
    parser.add_argument("--preview", type=Path, help="decode the packed banks to a PNG")
    args = parser.parse_args()
    if args.ula_header:
        args.ula_header.parent.mkdir(parents=True, exist_ok=True)
        args.ula_header.write_text(
            "/* Generated by tools/next_banner.py from release/ula_banner.txt: y=1..15. */\n"
            + c_array("ula_banner_bits", ula_bitmap()), encoding="ascii")
    if args.palette_h:
        args.palette_h.parent.mkdir(parents=True, exist_ok=True)
        args.palette_h.write_text(palette_header(args.png), encoding="ascii")
    if args.copper_inc:
        args.copper_inc.parent.mkdir(parents=True, exist_ok=True)
        args.copper_inc.write_text(copper_inc(args.png), encoding="ascii")
    if args.glass_inc:
        args.glass_inc.parent.mkdir(parents=True, exist_ok=True)
        args.glass_inc.write_text(glass_inc(), encoding="ascii")
    if args.preview:
        _, palette = load(args.png)
        offsets = palettes(palette)
        rows = decode(l2_banks(args.png), HEIGHT + 1)
        im = Image.new("RGB", (WIDTH, HEIGHT + 1))
        im.putdata([offsets[0 if y < HEIGHT else -1][i]
                    for y, row in enumerate(rows) for i in row])
        im.resize((WIDTH * 2, (HEIGHT + 1) * 4), Image.NEAREST).save(args.preview)


if __name__ == "__main__":
    main()
