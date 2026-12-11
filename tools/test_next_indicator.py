#!/usr/bin/env python3
"""Check the native Next status indicator shapes against the resident driver."""

from __future__ import annotations

import re
from pathlib import Path

import next_indicator as ni

ROOT = Path(__file__).resolve().parents[1]
RENDERING = ROOT / "asm/spectalk_asm/30_rendering.asm"


def test_shapes_fit_patterns() -> None:
    frames = ni.shapes()
    assert len(frames) == len(ni.SHAPES) == len(set(ni.SHAPES.values()))
    for f in frames:
        assert any(any(row) for row in f)
        assert all(0 <= v <= 15 for row in f for v in row)
    data = ni.pattern_bytes(frames)
    assert len(data) == len(frames) * 32
    for p, f in enumerate(frames):
        pattern = data[p * 32 : (p + 1) * 32]
        assert pattern == bytes(
            (f[y][x] << 4) | f[y][x + 1] for y in range(8) for x in range(0, 8, 2)
        )
    # Slots 122..126 sit above the ABOUT logo patterns 100..121.
    assert ni.FIRST_PATTERN == 122 and ni.FIRST_PATTERN + len(frames) <= 128


def test_palette() -> None:
    data = ni.palette_bytes()
    assert len(data) == len(ni.HUES) * 32
    inks = sorted(ni.HUES)
    assert all(b - a == inks[1] - inks[0] for a, b in zip(inks, inks[1:]))
    for ink in inks:
        assert len(ni.palette(ink)) == 16


def test_resident_shape_table() -> None:
    text = RENDERING.read_text(encoding="latin-1")
    block = text[text.index("next_ind_shapes:") : text.index("_next_ind_on:")]
    rows = [
        tuple(int(v) for v in m.group(1).split(","))
        for m in re.finditer(r"defb\s+([\d,\s]+)", block)
    ]
    # Rows: classic pattern offset (empty 7, away 14, medium 21, small 27) and
    # sprite pattern; the final row is the solid pattern alone.
    names = dict(zip((7, 14, 21, 27), ("empty", "away", "medium", "small")))
    *rows, (solid,) = rows
    for offset, pattern in rows:
        assert pattern == ni.FIRST_PATTERN + ni.SHAPES[names[offset]], names[offset]
    assert solid == ni.FIRST_PATTERN + ni.SHAPES["solid"]
    assert len(rows) + 1 == len(ni.SHAPES)


def main() -> None:
    for name, test in sorted(globals().items()):
        if name.startswith("test_"):
            test()
    print("[OK] Next indicator data")


if __name__ == "__main__":
    main()
