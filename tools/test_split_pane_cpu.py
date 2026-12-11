"""Split view, T1: main-area output inside a pane.

Runs main_putc, main_puts, main_print, the timestamp prefix with
main_print_wrapped_ram, deferred_wrap_step with the mention highlight and
names_render_grid with the pane context set to normal mode (x0 0, width 64)
and to each pane (x0 0 width 31, x0 32 width 32). The screen must equal the
same fill with the model's characters drawn through print_char64 at their
absolute columns (and the model's mention cells inverted): nothing outside
the drawn cells changes, the other pane included. The cursor (main_line,
main_col relative to the pane, wrap_indent) must end where the model ends.

Usage: tools/test_split_pane_cpu.py BUILD_FOLDER [--normal-only]
--normal-only checks the model against a build without the pane context.
"""
import argparse
from pathlib import Path
import re
import tempfile

import spxn_page_model
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import target_kind
from test_theme_cpu import LEGACY, execute, fixture

PANES = ((0, 31), (32, 32))
STRINGS = 0x1A00
TABLE = 0x1A00
TIME_ATTR, NICK_ATTR = 12, 11


def newline(state, draws):
    """main_newline: next row, column 0, the wrap indent cleared to spaces.
    Leaving a left-pane row re-asserts attribute cell 15 (the divider)."""
    if state.get('w') == 31:
        state.setdefault('cell15', []).append(state['row'])
    state['row'] += 1
    state['col'] = 0
    if state['indent']:
        width = 6 if state.get('w', 64) == 64 else 3   # a pane's gutter
        for column in range(width):
            draws.append((state['row'], column, ' ', state['attr']))
        state['col'] = width


def char_out(state, draws, text, w):
    """main_putc/main_puts: wrap before a character that would start at w."""
    for ch in text:
        if ch == '\n':
            newline(state, draws)
            continue
        if state['col'] >= w:
            newline(state, draws)
        draws.append((state['row'], state['col'], ch, state['attr']))
        state['col'] += 1


def word_rows(text, column, w):
    """wrap_scan: (first index, end index, next index) of each row."""
    rows, start = [], 0
    while start < len(text):
        avail = w - column
        end = start + avail
        if end >= len(text):
            rows.append((start, len(text), len(text)))
            break
        spaces = [j for j in range(start, end) if text[j] == ' ']
        last = spaces[-1] if spaces else start
        if last == start:
            rows.append((start, end, end))
            start = end
        else:
            rows.append((start, last, last + 1))
            start = last + 1
        column = 0  # replaced by the caller's indent
    return rows


def wrapped(state, draws, text, w, deferred=False):
    """main_print_wrapped_ram / deferred_wrap_step. Returns index -> cell."""
    cells = {}
    if state['col'] >= w:
        newline(state, draws)
    first = True
    start = 0
    while True:
        if not first:
            newline(state, draws)
        first = False
        avail = w - state['col']
        rest = text[start:]
        if len(rest) <= avail:
            end, following = len(text), len(text)
        else:
            stop = start + avail
            spaces = [j for j in range(start, stop) if text[j] == ' ']
            last = spaces[-1] if spaces else start
            end, following = (stop, stop) if last == start else (last, last + 1)
        for index in range(start, end):
            cells[index] = (state['row'], state['col'])
            draws.append((state['row'], state['col'], text[index], state['attr']))
            state['col'] += 1
        start = following
        if start >= len(text):
            break
    state['indent'] = 0
    newline(state, draws)
    return cells


def mentions(text, nick):
    folded = text.lower()
    marked = set()
    for match in re.finditer('(?=' + re.escape(nick.lower()) + ')', folded):
        marked.update(range(match.start(), match.start() + len(nick)))
    return marked


def names_rows(names, w, per_row):
    cells = []
    for token in names.split():
        cell = token[:15] if len(token) <= 15 else token[:14] + '>'
        cells.append(cell.ljust(16))
    while len(cells) % per_row:
        cells.append(' ' * 16)
    return [''.join(cells[i:i + per_row])[:w] for i in range(0, len(cells), per_row)]


class Probe:
    def __init__(self, folder, directory):
        self.symbols, memory = load(folder)
        self.folder = folder
        dat = (folder / 'SPECTALK.DAT').read_bytes()
        start = self.symbols['font_lut']
        end = self.symbols.get('_bpe_dict_end', self.symbols['bpe_dict'] + 222)
        memory[start:end] = dat[:end - start]
        self.memory = memory
        self.cpu = 'z80n' if target_kind(self.symbols) == 'next' else 'z80'
        self.directory = directory
        self.split = '_pane_split' in self.symbols
        self.record = LEGACY[0]

    def base(self, x0, w):
        s = self.symbols
        sample = fixture(self.memory, s, self.record, 1)
        for address in range(0x4000, 0x5800):
            sample[address] = (address * 37 + 11) & 0xFF
        for address in range(0x5800, 0x5B00):
            sample[address] = 0x38 | (address & 0x07)
        for name in ('_net_pump_rx', '_badge_flash_on'):
            if name in s:
                sample[s[name]] = 0xC9
        if self.cpu == 'z80n':
            # z88dk-ticks has no zxnDMA: an LDIR stand-in moves the same block.
            at = s['smz_copy16n']
            sample[at:at + 3] = bytes.fromhex('edb0c9')
        for name, value in (('_overlay_mode', 0), ('_pagination_active', 0),
                            ('_channel_context_next_row', 0), ('_wrap_indent', 0),
                            ('_deferred_wrap_active', 0), ('_show_timestamps', 0)):
            sample[s[name]] = value
        if self.split:
            sample[s['_pane_split']] = int(w != 64)
            sample[s['_pane_x0']] = x0
            sample[s['_pane_w']] = w
        else:
            assert (x0, w) == (0, 64), 'build has no pane context (_pane_split/_pane_x0/_pane_w)'
        if spxn_page_model.paged_split(s):
            # Spectranext: split controls run from the Inbox page copy of SPCTLK10.
            spxn_page_model.install(sample, s, self.folder)
        return sample

    def run(self, sample, body):
        result = execute(sample, body, self.directory, self.cpu, cycles=30000000)
        if spxn_page_model.paged_split(self.symbols):
            spxn_page_model.check(result, self.symbols)
        return result

    def reference(self, x0, draws, xors, timestamp=None):
        s = self.symbols
        sample = self.base(x0, 64 if x0 == 0 and not self.split else 32)
        if timestamp is not None:
            from test_split_stamp_cpu import stamp
            stamp(sample, x0, *timestamp, self.record[TIME_ATTR])
        table = bytearray()
        for row, column, ch, attr in draws:
            table += bytes((row, x0 + column, ord(ch), attr))
        table += b'\xff'
        assert TABLE + len(table) < 0x2000
        sample[TABLE:TABLE + len(table)] = table
        body = f'''    ld hl,{TABLE}
ref_loop:
    ld a,(hl)
    cp $ff
    jr z,ref_done
    ld e,a
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    push hl
    push bc
    push de
    call {s['_print_char64']}
    pop hl
    jr ref_loop
ref_done:
'''
        result = bytearray(self.run(sample, body))
        for row, column in xors:
            column += x0
            mask = 0xF0 if column % 2 == 0 else 0x0F
            for line in range(8):
                y = row * 8 + line
                address = 0x4000 | ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | (column >> 1)
                result[address] ^= mask
        return result


def assign(sample, symbols, values):
    for name, value in values.items():
        if isinstance(value, bytes):
            sample[symbols[name]:symbols[name] + len(value)] = value
        elif name in ('_pkt_txt', '_deferred_wrap_p'):
            sample[symbols[name]:symbols[name] + 2] = value.to_bytes(2, 'little')
        else:
            sample[symbols[name]] = value


def cases(probe, x0, w):
    s = probe.symbols
    attrs = s['_theme_attrs']
    record = probe.record
    out = []

    # main_putc: character wrap at the pane width.
    text = 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ-=+*/<>'
    state = {'row': 4, 'col': 2, 'indent': 0, 'attr': 0x07, 'w': w}
    draws = []
    char_out(state, draws, text, w)
    body = f'''    ld hl,{STRINGS}
putc_loop:
    ld a,(hl)
    or a
    jr z,putc_done
    push hl
    ld l,a
    call {s['_main_putc']}
    pop hl
    inc hl
    jr putc_loop
putc_done:
'''
    out.append(('main_putc', {'_main_line': 4, '_main_col': 2, '_current_attr': 0x07},
                text, body, state, draws, []))

    # main_puts from an odd column, with an embedded line feed.
    text = 'The quick brown fox jumps over the lazy dog; the quick brown fox again!\nNext line'
    state = {'row': 7, 'col': 3, 'indent': 0, 'attr': 0x05, 'w': w}
    draws = []
    char_out(state, draws, text, w)
    body = f'''    ld hl,{STRINGS}
    call {s['_main_puts']}
'''
    out.append(('main_puts', {'_main_line': 7, '_main_col': 3, '_current_attr': 0x05},
                text, body, state, draws, []))

    # main_print of a short line: printed, then a new line.
    text = 'Short line'
    state = {'row': 11, 'col': 0, 'indent': 0, 'attr': 0x04, 'w': w}
    draws = []
    char_out(state, draws, text, w)
    newline(state, draws)
    body = f'''    ld hl,{STRINGS}
    call {s['_main_print']}
'''
    out.append(('main_print', {'_main_line': 11, '_main_col': 0, '_current_attr': 0x04},
                text, body, state, draws, []))

    # Timestamp prefix, nick, then word wrap (58 full-width, 28/29 pane columns).
    nick, text = 'nick> ', ('una linea larga que tiene que partirse por palabras en varias filas '
                            'del panel sin tocar nada fuera de el, ni el otro panel ni la columna '
                            'del divisor, y terminar con un salto de linea.')
    state = {'row': 5, 'col': 0, 'indent': 0, 'attr': record[TIME_ATTR], 'w': w}
    draws = []
    if w == 64:
        char_out(state, draws, '12:34 ', w)
    else:
        state['col'], state['stamp'] = 3, (12, 34)     # stacked stamp in the gutter
    state['attr'], state['indent'] = 0x06, 1
    char_out(state, draws, nick, w)
    wrapped(state, draws, text, w)
    nick_at = STRINGS + 0x200
    body = f'''    call {s['_main_print_time_prefix']}
    ld hl,{nick_at}
    call {s['_main_puts']}
    ld hl,{STRINGS}
    call {s['_main_print_wrapped_ram']}
'''
    out.append(('timestamp_wrap', {'_main_line': 5, '_main_col': 0, '_current_attr': 0x06,
                                   '_show_timestamps': 1, '_time_hour': 12, '_time_minute': 34},
                text, body, state, draws, [], (nick_at, nick)))

    # Deferred wrap with the mention highlight across row breaks.
    text = ('ana: mira lo que dice ANA sobre bananana y Ana; la linea sigue y sigue para que '
            'la mencion caiga cerca del corte de fila: xxxxxxxxxxxxxxxxxxxxxxana fin')
    state = {'row': 9, 'col': 10, 'indent': 1, 'attr': 0x06, 'w': w}
    draws = []
    cells = wrapped(state, draws, text, w, deferred=True)
    xors = [cells[i] for i in sorted(mentions(text, 'ana')) if i in cells]
    nick_at = STRINGS + 0x200
    body = f'''dws_loop:
    call {s['_deferred_wrap_step']}
    ld a,({s['_deferred_wrap_active']})
    or a
    jr nz,dws_loop
'''
    values = {'_main_line': 9, '_main_col': 10, '_current_attr': 0x02, '_wrap_indent': 6 if w == 64 else 3,
              '_deferred_wrap_active': 0x81, '_deferred_wrap_attr': 0x06,
              '_deferred_wrap_p': STRINGS, '_pkt_txt': STRINGS, '_irc_nick': b'ana\0'}
    out.append(('deferred_mention', values, text, body, state, draws, xors))

    if w < 64:
        # Starting a deferred wrap right at pane_w (long nick prefix) must wrap before wrap_scan.
        text = 'mensaje tras nick largo'
        state = {'row': 6, 'col': w, 'indent': 1, 'attr': 0x05, 'w': w}
        draws = []
        wrapped(state, draws, text, w, deferred=True)
        values = {'_main_line': 6, '_main_col': w, '_current_attr': 0x05, '_wrap_indent': 3,
                  '_deferred_wrap_active': 1, '_deferred_wrap_attr': 0x05,
                  '_deferred_wrap_p': STRINGS, '_pkt_txt': STRINGS}
        out.append(('deferred_at_pane_w', values, text, body, state, draws, []))

    # Clearing an odd indent preserves column 3's pixels and every other cell.
    indent = 6 if w == 64 else 3
    state = {'row': 8, 'col': indent, 'indent': 1, 'attr': 0x46, 'w': w}
    draws = [(8, column, ' ', 0x46) for column in range(indent)]
    body = f'''    call {s['_main_clear_indent6']}
'''
    out.append(('clear_indent', {'_main_line': 8, '_main_col': 17,
                                 '_current_attr': 0x46, '_wrap_indent': indent},
                '', body, state, draws, []))

    # The first text character shares the final gutter byte in a pane.
    state = {'row': 6, 'col': 0, 'indent': 1, 'attr': record[TIME_ATTR], 'w': w}
    draws = []
    if w == 64:
        char_out(state, draws, '12:34 ', w)
    else:
        state['col'], state['stamp'] = 3, (12, 34)
    state['attr'] = 0x46
    char_out(state, draws, 'X', w)
    body = f'''    call {s['_main_print_time_prefix']}
    ld l,'X'
    call {s['_main_putc']}
'''
    out.append(('timestamp_first_text', {'_main_line': 6, '_main_col': 0,
                                         '_current_attr': 0x46, '_show_timestamps': 1,
                                         '_time_hour': 12, '_time_minute': 34},
                '', body, state, draws, []))

    # Smart mode repeats the gutter on this row and every continuation row.
    # Timestamp-off uses the entire pane, with the same wrapping entry point.
    text = ('abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ '
            'continued text wraps across the pane without losing a character')
    for mode in (0, 2):
        state = {'row': 5, 'col': 0, 'indent': int(bool(mode)), 'attr': 0x46, 'w': w}
        draws = []
        if mode:
            char_out(state, draws, ' ' * indent, w)
        wrapped(state, draws, text, w)
        body = f'''    call {s['_main_print_time_prefix']}
    ld hl,{STRINGS}
    call {s['_main_print_wrapped_ram']}
'''
        values = {'_main_line': 5, '_main_col': 0, '_current_attr': 0x46,
                  '_show_timestamps': mode, '_time_hour': 12, '_time_minute': 34,
                  '_last_ts_hour': 12, '_last_ts_minute': 34}
        out.append((f'timestamp_mode_{mode}_wrap', values, text, body, state, draws, []))

    # /names grid: 16-column cells, as many as fit, cut at the pane width.
    text = '@alice bob +carol dave_the_very_long_nickname eve frank gina hal'
    per_row = 4 if w == 64 else 2
    state = {'row': 12, 'col': 0, 'indent': 0, 'attr': record[NICK_ATTR], 'w': w}
    draws = []
    for line in names_rows(text, w, per_row):
        for column, ch in enumerate(line):
            draws.append((state['row'], column, ch, record[NICK_ATTR]))
        if w == 31:
            state.setdefault('cell15', []).append(state['row'])
        state['row'] += 1
    body = f'''    ld hl,{STRINGS}
    call {s['_names_render_grid']}
    ld a,l
    ld ($1810),a
'''
    out.append(('names_grid', {'_main_line': 12, '_main_col': 0, '_current_attr': 0x03},
                text, body, state, draws, []))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--normal-only', action='store_true')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-pane-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        layouts = [(0, 64)] if args.normal_only else [(0, 64), *PANES]
        if not args.normal_only:
            assert probe.split, 'build has no pane context (_pane_split/_pane_x0/_pane_w)'
        s = probe.symbols
        checked = 0
        for x0, w in layouts:
            for case in cases(probe, x0, w):
                name, values, text, body, state, draws, xors = case[:7]
                sample = probe.base(x0, w)
                string(sample, STRINGS, text)
                if len(case) > 7:
                    string(sample, *case[7])
                assign(sample, s, values)
                result = probe.run(sample, body)
                timestamp = (values['_main_line'], *state['stamp']) if 'stamp' in state else None
                expected = probe.reference(x0, draws, xors, timestamp)
                for row in state.get('cell15', ()):
                    expected[0x5800 + row * 32 + 15] = probe.record[5]
                label = f'{name} x0={x0} w={w}'
                # Normal mode keeps the full-row fast paths, which blank the
                # rest of the row: there only the drawn columns are compared.
                last = {}
                for row, column, _, _ in draws:
                    last[row] = max(last.get(row, -1), column)
                for address in range(0x4000, 0x5B00):
                    mask = 0xFF
                    if w == 64 and name != 'clear_indent':
                        if address < 0x5800:
                            offset = address - 0x4000
                            row = (((offset >> 5) & 0xC0) | ((offset >> 2) & 0x38)) // 8
                            column = (offset & 31) * 2
                        else:
                            row, column = (address - 0x5800) // 32, (address & 31) * 2
                        if row in last:
                            if column > last[row]:
                                mask = 0
                            elif column + 1 > last[row] and address < 0x5800:
                                mask = 0xF0
                    if (result[address] ^ expected[address]) & mask:
                        if address < 0x5800:
                            offset = address - 0x4000
                            y = ((offset >> 5) & 0xC0) | ((offset >> 8) & 7) | ((offset >> 2) & 0x38)
                            where = f'pixel row {y // 8} line {y % 8} byte {offset & 31}'
                        else:
                            where = f'attr row {(address - 0x5800) // 32} cell {address & 31}'
                        raise AssertionError((label, where, hex(result[address]), hex(expected[address])))
                indent = (6 if w == 64 else 3) if state['indent'] else 0
                cursor = (result[s['_main_line']], result[s['_main_col']], result[s['_wrap_indent']])
                assert cursor == (state['row'], state['col'], indent), \
                    (label, 'cursor', cursor, state)
                if name == 'names_grid':
                    assert result[0x1810] == 0, (label, 'names grid cancelled')
                checked += 1
        print(f'Pane output: {checked} cases ({len(layouts)} layouts) match the print_char64 model; '
              'the rest of the screen keeps its fill')


if __name__ == '__main__':
    main()
