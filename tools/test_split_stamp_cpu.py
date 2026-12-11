"""Split view, T3: the stacked timestamp in the pane gutter.

main_print_time_prefix in a pane draws stacked HH/MM in the first 8px
attribute cell, ATTR_MSG_TIME. Column 2 is blank and text starts in column 3.
The second cell's attribute stays untouched until text uses it. Seeded
pixels in column 3 must survive the prefix. There is no colon.

The 9-px form borrows scanline 7 of a blank cell above (or the header's free
scanline 7 on row 4). Full-height HH end on line 2, line 3 is blank, and
full-height MM occupy 4-7. When borrowing would overwrite text, distinct
3-high HH occupy 0-2, preserving the same gap and the entire row above.
An unchanged minute clears only the 3-column gutter and applies the current
text attribute to its two touched cells. Timestamps off leaves indent 0.

Usage: tools/test_split_stamp_cpu.py BUILD_FOLDER
"""
import argparse
from pathlib import Path
import random
import tempfile

from test_split_pane_cpu import Probe

# The first 52 bytes of ikkle_packed (asm/spectalk_asm/30_rendering.asm):
# glyphs 32..57, two bytes each, high nibble first; '0'..'9' start at 32.
IKKLE = bytes.fromhex(
    '0000880808 00f9f0f9f0f9f0f9f00800'.replace(' ', '') +
    '4884844808 0004e4000c00c000082448'.replace(' ', '') +
    'eaaec44ee24ee62e8ae2ec2cecaee248' + 'eeaeea6e')
TIME = 12
COMPACT = bytes.fromhex('eae0c4e0e6c0e6e0ae20ec608ee0e240eee0ee20')


def address(row, line, byte):
    y = row * 8 + line
    return 0x4000 | ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | byte


def digit_rows(value, compact=False):
    """Four rows of a two-digit value, tens in the high nibble."""
    glyphs = COMPACT if compact else IKKLE[32:52]
    tens, units = divmod(value, 10)
    out = []
    for k in range(4):
        def nibble(d):
            byte = glyphs[2 * d + k // 2]
            return byte >> 4 if k % 2 == 0 else byte & 15
        out.append((nibble(tens) << 4) | nibble(units))
    return out


def borrows(memory, x0, row):
    first = x0 // 2
    above = [memory[address(row - 1, line, first)] for line in range(8)]
    if above[7]:
        return False
    return row == 4 or not any(above)


def stamp(memory, x0, row, hour, minute, time_attr):
    """Apply the stamp the renderer draws to a screen image (in place)."""
    first = x0 // 2
    hh, mm = digit_rows(hour), digit_rows(minute)
    if borrows(memory, x0, row):
        memory[address(row - 1, 7, first)] = hh[0]
        column = hh[1:] + [0]
        memory[0x5800 + (row - 1) * 32 + first] = time_attr
    else:
        column = digit_rows(hour, compact=True)
    for line, value in enumerate(column + mm):
        memory[address(row, line, first)] = value
        memory[address(row, line, first + 1)] &= 0x0F
    memory[0x5800 + row * 32 + first] = time_attr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    assert IKKLE[32:52] == bytes.fromhex('eaaec44ee24ee62e8ae2ec2cecaee248eeaeea6e'), 'digit table'
    compact_digits = [digit_rows(d, compact=True) for d in range(10)]
    assert len({tuple(rows) for rows in compact_digits}) == 10, 'compact digits must be distinct'
    assert all(rows[2] & 15 and rows[3] == 0 for rows in compact_digits), 'exactly one gap scanline'
    with tempfile.TemporaryDirectory(prefix='split-stamp-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        assert probe.split, 'build has no pane context'
        s = probe.symbols
        packed = bytes(probe.memory[s['ikkle_packed']:s['ikkle_packed'] + 64])
        assert packed[32:52] == IKKLE[32:52], 'resident Ikkle digits differ from the model'
        time_attr = probe.record[TIME]
        rng = random.Random(7)
        body = f'''    call {s['_main_print_time_prefix']}
'''
        checked = 0
        for x0, w in ((0, 31), (32, 32)):
            first = x0 // 2
            # (label, row, cell above: 'header' | 'blank' | 'text' | 'stamp', mode, same minute)
            for label, row, above, mode, same in (
                    ('first row under the header', 4, 'header', 1, False),
                    ('occupied header scanline', 4, 'stamp', 1, False),
                    ('blank cell above', 9, 'blank', 1, False),
                    ('text above', 9, 'text', 1, False),
                    ('stamp above', 12, 'stamp', 2, False),
                    ('unchanged minute', 15, 'text', 2, True),
                    ('timestamps off', 17, 'text', 0, False)):
                times = ((hour, (hour * 17) % 60) for hour in range(24)) if (
                    above in ('text', 'stamp') and mode and not same) else ((9, 5), (23, 59), (0, 0), (12, 34))
                for hour, minute in times:
                    sample = probe.base(x0, w)
                    for a in range(0x4000, 0x5B00):
                        sample[a] = rng.randrange(256)
                    lines = [rng.randrange(1, 256) for _ in range(8)]
                    if above == 'header':
                        lines[6:8] = [0, 0]
                    elif above == 'blank':
                        lines = [0] * 8
                    elif above == 'text':
                        lines[0] = lines[7] = 0
                    for line, value in enumerate(lines):
                        sample[address(row - 1, line, first)] = value
                    values = {'_main_line': row, '_main_col': 0, '_current_attr': 0x46,
                              '_show_timestamps': mode, '_time_hour': hour, '_time_minute': minute,
                              '_last_ts_hour': hour if same else 99, '_last_ts_minute': minute}
                    for name, value in values.items():
                        sample[s[name]] = value
                    result = probe.run(sample, body)
                    expected = bytearray(sample)
                    if mode and not same:
                        stamp(expected, x0, row, hour, minute, time_attr)
                        cursor = (3, 3)
                    elif mode:
                        for line in range(8):
                            expected[address(row, line, first)] = 0
                            expected[address(row, line, first + 1)] &= 0x0F
                        expected[0x5800 + row * 32 + first] = 0x46
                        expected[0x5800 + row * 32 + first + 1] = 0x46
                        cursor = (3, 3)
                    else:
                        cursor = (0, 0)
                    name = f'{label} x0={x0} {hour:02}:{minute:02}'
                    for a in range(0x4000, 0x5B00):
                        if result[a] != expected[a]:
                            if a < 0x5800:
                                o = a - 0x4000
                                y = ((o >> 5) & 0xC0) | ((o >> 8) & 7) | ((o >> 2) & 0x38)
                                where = f'pixel row {y // 8} line {y % 8} byte {o & 31}'
                            else:
                                where = f'attr row {(a - 0x5800) // 32} cell {a & 31}'
                            raise AssertionError((name, where, hex(result[a]), hex(expected[a])))
                    got = (result[s['_wrap_indent']], result[s['_main_col']])
                    assert got == cursor, (name, 'wrap_indent/main_col', got)
                    assert result[s['_main_line']] == row, (name, 'main_line')
                    assert result[s['_current_attr']] == 0x46, (name, 'current_attr')
                    checked += 1
        print(f'Stacked timestamp: {checked} cases (9-px form under the header and over a blank cell, '
              'all 24 compact hours, one blank scanline, no colon, 3-column gutter, '
              'seeded neighbour/attributes, unchanged minute, timestamps off) in both panes')


if __name__ == '__main__':
    main()
