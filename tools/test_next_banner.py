#!/usr/bin/env python3
"""Check the native Next Layer 2 banner data and its clip window."""

from __future__ import annotations

import next_banner as nb


def test_ula_wordmark() -> None:
    rows = nb.ULA_SOURCE.read_text(encoding="ascii").split()
    data = nb.ula_bitmap()
    assert len(data) == 15 * 14
    for y in range(1, 16):
        for x in range(112):
            on = (data[(y - 1) * 14 + x // 8] >> (7 - (x & 7))) & 1
            assert on == (rows[y][x] == "#"), (x, y)
    lit = [x for row in rows[:16] for x, ch in enumerate(row) if ch == "#"]
    assert (min(lit), max(lit)) == (0, 106)
    # White "spec" ends before cell 8, where cyan "talk" starts.
    assert all(row[61:64] == "..." for row in rows[:16]), "ULA colour clash at x=61..63"
    # The p descender reaches the rule through its notch.
    assert rows[16][13:20] == "..###.." and rows[15][15:18] == "###"


def test_round_trip() -> None:
    rows, palette = nb.load()
    image = nb.l2_banks()
    assert len(image) == nb.BANK_COUNT * nb.BANK_SIZE
    assert nb.decode(image) == rows
    assert palette[0] == (0, 0, 0)
    assert 2 <= len(palette) <= 16


def test_only_banner_bytes_are_set() -> None:
    image = bytearray(nb.l2_banks())
    for column in range(nb.LEFT_640 // 2, (nb.LEFT_640 + nb.WIDTH) // 2):
        base = column * 256 + nb.TOP
        image[base:base + nb.HEIGHT + 1] = bytes(nb.HEIGHT + 1)
    assert not any(image)


def test_separator_row() -> None:
    row = nb.decode(nb.l2_banks(), nb.HEIGHT + 1)[-1]
    assert row == nb.separator_row()
    hues = [v for x, v in enumerate(row) if x not in nb.TIP_GAP]
    assert set(hues) == set(range(1, nb.RAINBOW_HUES + 1))
    # Dithering only mixes neighbouring hues, left to right.
    assert all(0 <= b - a <= 1 for a, b in zip(sorted(hues), sorted(hues)[1:]))
    assert row[0] == 1 and row[-1] == nb.RAINBOW_HUES
    # The p tip: white in the spare rainbow index, black gaps either side.
    assert [row[x] for x in nb.TIP_GAP] == [nb.TIP_INDEX if x in nb.TIP_X else 0 for x in nb.TIP_GAP]
    assert nb.rainbow()[nb.TIP_INDEX] == nb.TIP and len(nb.rainbow()) == 16
    stem = nb.load()[0][nb.HEIGHT - 1]
    assert [x for x in nb.TIP_GAP if stem[x]] == list(range(nb.TIP_X[0] - 1, nb.TIP_X[-1] + 2))
    data = b"".join(nb.palette_bytes(p) for p in nb.palettes(nb.load()[1]))
    assert not set(data[0::2]) & set(nb.TRANSPARENT)


def test_copper_program() -> None:
    _, palette = nb.load()
    offsets = nb.palettes(palette)
    program, tail = nb.copper(palette)
    assert len(offsets) * 32 <= 256 * 2
    assert program[tail:] == nb.wait(nb.COPPER_SPLIT_LINE) + bytes((0x70, 0x20)) + nb.glass() + bytes((0xFF, 0xFF))
    glass = nb.glass()
    assert len(glass) == 4 * len(nb.GLASS) == 4  # one flat colour from row 22
    for i, colour in enumerate(nb.GLASS):
        assert glass[4 * i:4 * i + 4] == nb.wait(nb.GLASS_LINE + i - 1, nb.COPPER_HBLANK) + bytes((0x4A, colour))
        assert colour not in nb.TRANSPARENT
    assert nb.glass_inc().count("defb") == len(nb.GLASS)
    # Only the separator line (16) switches to the rainbow offset.
    assert program[:tail] == nb.wait(nb.HEIGHT - 1, nb.COPPER_HBLANK) + bytes((0x70, 0x21))
    assert offsets == [palette, nb.rainbow()]
    assert nb.copper_inc().count(f"NEXT_COPPER_TAIL = {tail}") == 1


def test_clip_matches_banner() -> None:
    x1, x2, y1, y2 = nb.CLIP
    # X doubles in 320/640 modes; 2*x2 must reach the last banner column
    # even where the +1 is not applied.
    assert 2 * x1 == nb.LEFT_640 // 2
    assert 2 * x2 == (nb.LEFT_640 + nb.WIDTH) // 2
    assert (y1, y2) == (nb.TOP, nb.SEPARATOR)


def test_ikkle_text() -> None:
    rows, palette = nb.load()
    font = nb.ikkle_font()
    assert font[(ord("V") - 32) * 2:(ord("V") - 32) * 2 + 2] == bytes((0xAA, 0xA4))
    grey, cyan = palette.index(nb.TEXT_GREY), palette.index(nb.TEXT_CYAN)
    lines = ["IRC CLIENT FOR SPECTRUM NEXT", "VERSION " + nb.version()]
    for top, text in zip(nb.TEXT_ROWS, lines):
        for i, ch in enumerate(text):
            glyph = font[(ord(ch) - 32) * 2:(ord(ch) - 32) * 2 + 2]
            bits = (glyph[0] >> 4, glyph[0] & 15, glyph[1] >> 4, glyph[1] & 15)
            for dy in range(4):
                for dx in range(8):
                    x = nb.TEXT_X + i * 8 + dx
                    on = bits[dy] >> (3 - dx // 2) & 1
                    colour = cyan if top == nb.TEXT_ROWS[1] and i >= 8 else grey
                    assert rows[top + dy][x] == (colour if on else 0), (text, ch, dx, dy)
    # Nothing between the text and the badge.
    assert all(row[x] == 0 for row in rows for x in range(nb.TEXT_X + 28 * 8, 468))


def test_wordmark_bright_split() -> None:
    from PIL import Image
    im = Image.open(nb.SOURCE).convert("RGB")
    top = {im.getpixel((x, y)) for y in range(8) for x in range(216)}
    bot = {im.getpixel((x, y)) for y in range(8, 16) for x in range(216)}
    assert (255, 255, 255) not in top and (0, 219, 255) not in top, top
    assert (182, 182, 182) in top and (0, 146, 182) in top, top
    assert (255, 255, 255) in bot and (0, 219, 255) in bot, bot


def test_palette_encoding() -> None:
    data = nb.palette_bytes([(0, 0, 0), (255, 255, 255), (219, 0, 0), (0, 36, 255)])
    assert len(data) == 32
    assert data[0:2] == bytes((0x00, 0))
    assert data[2:4] == bytes((0xFF, 1))
    assert data[4:6] == bytes((0xC0, 0))      # R=6
    assert data[6:8] == bytes((0x07, 1))      # G=1, B=7
    header = nb.palette_header()
    assert "next_banner_palette[64]" in header
    assert f"#define NEXT_BANNER_CLIP_X2 {nb.CLIP[1]}" in header


def main() -> None:
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
    print("[OK] Next banner data")


if __name__ == "__main__":
    main()
