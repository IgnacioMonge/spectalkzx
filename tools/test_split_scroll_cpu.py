"""Split view, T2: half-width scroll and the divider column.

main_newline in a pane (rows 4-19) at row 19 moves rows 5-19 of that pane up
one row (16 bytes per scanline and 16 attribute cells) and clears row 19 of
the pane to the chat background; the left pane's byte 15 keeps the divider
(x=125, mask $04) on the new row. On leaving a left-pane row, attribute cell
15 is re-asserted to the chat background (ATTR_MAIN_BG), so text in columns
30-31 never recolours the divider. A pane scroll also sets row 3 scanline 7
of the gutter byte to row 4's scanline 7 when scanlines 0-6 of that byte are
blank (the top of a 9-px stamp on row 5), else to 0. Nothing else on the
screen changes. The
T-states of a pane scroll and of the normal full-width scroll are reported.

Usage: tools/test_split_scroll_cpu.py BUILD_FOLDER
"""
import argparse
from pathlib import Path
import random
import subprocess
import tempfile

from test_split_pane_cpu import Probe
from test_config_parse_perf_cpu import counter

DIVIDER = 0x04
BG = 5


def address(row, line, byte):
    y = row * 8 + line
    return 0x4000 | ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | byte


def model(before, x0, row, bg):
    after = bytearray(before)
    first = x0 // 2
    if x0 == 0:
        after[0x5800 + row * 32 + 15] = bg
    if row < 19:
        return after
    gutter = [before[address(4, line, first)] for line in range(7)]
    after[address(3, 7, first)] = 0 if any(gutter) else before[address(4, 7, first)]
    for r in range(4, 19):
        for line in range(8):
            for b in range(first, first + 16):
                after[address(r, line, b)] = after[address(r + 1, line, b)]
        for b in range(first, first + 16):
            after[0x5800 + r * 32 + b] = after[0x5800 + (r + 1) * 32 + b]
    for line in range(8):
        for b in range(first, first + 16):
            after[address(19, line, b)] = 0
        if x0 == 0:
            after[address(19, line, 15)] = DIVIDER
    for b in range(first, first + 16):
        after[0x5800 + 19 * 32 + b] = bg
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-scroll-cpu-') as temporary:
        directory = Path(temporary)
        probe = Probe(args.folder, directory)
        assert probe.split, 'build has no pane context'
        s = probe.symbols
        bg = probe.record[BG]
        rng = random.Random(2026)
        body = f'''    call {s['_main_newline']}
'''
        timing = {}
        checked = 0
        for x0, w in ((0, 31), (32, 32), (0, 64)):
            for row, blank in ((10, False), (19, False), (19, True)):
                if blank and w == 64:
                    continue
                sample = probe.base(x0, w)
                for a in range(0x4000, 0x5B00):
                    sample[a] = rng.randrange(256)
                if blank:   # row 4's gutter byte holds only the top of row 5's stamp
                    for line in range(7):
                        sample[address(4, line, x0 // 2)] = 0
                for name, value in (('_main_line', row), ('_main_col', 9), ('_current_attr', 0x45)):
                    sample[s[name]] = value
                result = probe.run(sample, body)
                label = f'x0={x0} w={w} row={row} blank={blank}'
                assert result[s['_main_line']] == min(row + 1, 19) and result[s['_main_col']] == 0, \
                    (label, 'cursor', result[s['_main_line']], result[s['_main_col']])
                if w == 64:
                    if row == 19:
                        completed = subprocess.run(
                            ['z88dk-ticks', '-m' + probe.cpu, '-pc', '1000', '-start', '1000', '-end', '0000',
                             '-counter', '30000000', str(directory / 'input.bin')],
                            capture_output=True, text=True, check=True, timeout=60)
                        timing['full'] = counter(completed.stdout + completed.stderr)
                    continue
                expected = model(sample, x0, row, bg)
                for a in range(0x4000, 0x5B00):
                    if result[a] != expected[a]:
                        if a < 0x5800:
                            o = a - 0x4000
                            y = ((o >> 5) & 0xC0) | ((o >> 8) & 7) | ((o >> 2) & 0x38)
                            where = f'pixel row {y // 8} line {y % 8} byte {o & 31}'
                        else:
                            where = f'attr row {(a - 0x5800) // 32} cell {a & 31}'
                        raise AssertionError((label, where, hex(result[a]), hex(expected[a])))
                if row == 19 and not blank:
                    completed = subprocess.run(
                        ['z88dk-ticks', '-m' + probe.cpu, '-pc', '1000', '-start', '1000', '-end', '0000',
                         '-counter', '30000000', str(directory / 'input.bin')],
                        capture_output=True, text=True, check=True, timeout=60)
                    timing[x0] = counter(completed.stdout + completed.stderr)
                checked += 1
        dma = ' (zxnDMA modelled by LDIR)' if probe.cpu == 'z80n' else ''
        print(f'Pane scroll: {checked} newline cases match the model (rows 4-19, 16 bytes per scanline, '
              f'divider and cell 15 kept, row 3 stamp top follows); T-states per newline with scroll{dma}: left {timing[0]}, '
              f'right {timing[32]}, full width {timing["full"]}')


if __name__ == '__main__':
    main()
