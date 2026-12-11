"""Split timestamps receive the new theme's time colour through !theme.

Historical hours, gaps and minutes keep their pixels, including hours
borrowing the header's last scanline. Both cells carry the time attribute
after a theme change and when scrolling next to the header. Exercises the
linked theme confirmation and resident headers with unrelated UI/loader stubs.

Usage: tools/test_split_theme_stamp_cpu.py BUILD_FOLDER
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import string
from test_autologin_cpu import overlay_entry
from test_split_mode_cpu import ACTIVE
from test_split_pane_cpu import Probe
from test_split_scroll_cpu import model as scroll_model
from test_split_stamp_cpu import IKKLE, TIME, address, digit_rows, stamp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-theme-stamp-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        s = probe.symbols
        assert probe.split, 'build has no pane context'
        ikkle = bytes(probe.memory[s['ikkle_packed']:s['ikkle_packed'] + 128])
        assert ikkle[:52] == IKKLE

        def split(sample, entry):
            sample = bytearray(sample)
            at = s['_overlay_exec']
            sample[at:at + 11] = bytes.fromhex('e1c1e53a15183c321518c9')
            target = s['_split_refresh'] if entry == 8 else s['_split_action']
            argument = '' if entry == 8 else f'    ld l,{entry}\n'
            result = bytearray(probe.run(sample, argument + f'    call {target}\n'))
            assert result[0x1815] == 0, ('split dispatched overlay', entry)
            return result

        def set_values(sample, **values):
            for name, value in values.items():
                sample[s['_' + name]] = value

        def setup(source, focus):
            sample = probe.base(0, 64)
            for name in ('_redraw_fixed_ui', '_redraw_input_full', '_overlay_rx_release',
                         '_mention_beep', '_ui_err'):
                sample[s[name]] = 0xC9
            sample[s['_channels']:s['_channels'] + 320] = bytes(320)
            for slot, name in enumerate(('Server', '#left', '#right')):
                string(sample, s['_channels'] + slot * 32, name)
                sample[s['_channels'] + slot * 32 + 30] = ACTIVE
            set_values(sample, channel_count=3, current_channel_idx=1,
                       nav_hist_ptr=1, current_theme=source)
            sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = (s['_channels'] + 32).to_bytes(2, 'little')
            sample[s['_nav_history']] = 2
            sample = bytearray(probe.run(sample, f"    call {s['_apply_theme']}\n"))
            sample = split(sample, 7)
            return split(sample, 6) if focus else sample

        def theme(sample, target_theme):
            sample = bytearray(sample)
            pattern = s['_search_pattern']
            sample[pattern:pattern + 2] = b'xy'
            changed = target_theme != sample[s['_current_theme']]
            target = overlay_entry(sample, args.folder, s, 0, 2)
            at = s['_overlay_exec']
            stub = bytes.fromhex('e1 c1 e5 ed 43 18 18 c3') + target.to_bytes(2, 'little')
            sample[at:at + len(stub)] = stub
            string(sample, 0x1900, str(target_theme))
            result = bytearray(probe.run(sample, f"    ld hl,0x1900\n    call {s['_cmd_theme']}\n"))
            assert result[0x1818:0x181a] == bytes((0, 2)), 'wrong theme overlay route'
            if '_pending_theme' in s:
                assert result[pattern:pattern + 2] == b'xy'
                assert result[s['_pending_theme']] == 0
            else:
                assert result[pattern:pattern + 2] == bytes((changed, target_theme))
            return split(result, 8)

        def check_header(result, reference, focus):
            for line in range(8):
                for cell in range(32):
                    wanted = reference[address(3, line, cell)]
                    assert result[address(3, line, cell)] == wanted, \
                        ('header/remnant', focus, line, cell, result[address(3, line, cell)], wanted)
            for cell in range(32):
                assert result[0x5860 + cell] == result[s['_theme_attrs'] + TIME], ('header colour', focus, cell)

        checked = 0
        for source in (4, 2):
            for focus in (0, 1):
                active = setup(source, focus)
                for first_hour in range(0, 24, 4):
                    sample = bytearray(active)
                    expected = bytearray(sample)
                    placements = []
                    body = []
                    old_time = sample[s['_theme_attrs'] + TIME]
                    for pane, x0, width in ((0, 0, 31), (1, 32, 32)):
                        body += [f'    ld a,{x0}', f"    ld ({s['_pane_x0']}),a",
                                 f'    ld a,{width}', f"    ld ({s['_pane_w']}),a"]
                        rows = [(4 + offset * 3 + compact, first_hour + offset, not compact)
                                for offset in range(4) for compact in (0, 1)]
                        if pane != focus:
                            rows.append((19, (first_hour + 3) % 24, True))
                        for row, hour, borrowed in rows:
                            minute = (hour * 17 + 5) % 60
                            for name, value in (('_main_line', row), ('_main_col', 0),
                                                ('_show_timestamps', 1), ('_time_hour', hour),
                                                ('_time_minute', minute)):
                                body += [f'    ld a,{value}', f'    ld ({s[name]}),a']
                            body.append(f"    call {s['_main_print_time_prefix']}")
                            stamp(expected, x0, row, hour, minute, old_time)
                            placements.append((pane, row, hour, minute, borrowed))
                    sample = bytearray(probe.run(sample, '\n'.join(body) + '\n'))
                    for pane, row, hour, minute, borrowed in placements:
                        for line in range(8):
                            assert sample[address(row, line, 16 * pane)] == expected[address(row, line, 16 * pane)], \
                                ('real stamp fixture', source, focus, pane, row, hour, line)
                        if borrowed:
                            assert sample[address(row - 1, 7, 16 * pane)] == digit_rows(hour)[0]

                    # Real ordinary text with timestamps disabled; invert one
                    # nibble as mention/context highlighting does, including padding.
                    string(sample, 0x1A00, '09:59 normal text')
                    for pane, x0, width in ((0, 0, 31), (1, 32, 32)):
                        set_values(sample, pane_x0=x0, pane_w=width, main_line=15,
                                   main_col=0, wrap_indent=0, show_timestamps=0)
                        sample = bytearray(probe.run(sample, f"    call {s['_main_print_time_prefix']}\n"
                                                       f"    ld hl,0x1A00\n    call {s['_main_puts']}\n"))
                        mask = (0, 0xF0, 0x0F)[first_hour // 4 % 3]
                        for line in range(8):
                            sample[address(15, line, 16 * pane)] ^= mask
                    set_values(sample, pane_x0=32 * focus, pane_w=32 if focus else 31,
                               main_line=16, main_col=0, wrap_indent=0, show_timestamps=0,
                               config_dirty=0)
                    sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((16, 0, 0, 255, 255))
                    before = bytes(sample)
                    result = theme(sample, 1)
                    label = (source, focus, first_hour)
                    assert result[s['_current_theme']] == 1 and result[s['_config_dirty']], label
                    assert result[s['_pane_focus']] == focus, ('focus', label)
                    check_header(result, before, focus)
                    base = result[s['_theme_attrs'] + 5]
                    time = result[s['_theme_attrs'] + TIME]
                    assert base != time, ('theme must expose a colour clash', label)
                    gutters = set()
                    for pane, row, hour, minute, borrowed in placements:
                        cell = 16 * pane
                        hour_rows = digit_rows(hour, compact=not borrowed)
                        own = hour_rows[1:] + [0] if borrowed else hour_rows
                        for line, pixels in enumerate(own + digit_rows(minute)):
                            assert result[address(row, line, cell)] == pixels, (
                                'historical HH/MM/gap', label, pane, row, hour, line,
                                result[address(row, line, cell)], pixels)
                        gutters.add((row, cell))
                        if borrowed:
                            assert result[address(row - 1, 7, cell)] == hour_rows[0], (
                                'borrowed hour top', label, pane, row)
                            assert result[0x5800 + (row - 1) * 32 + cell] == time, (
                                'borrowed scanline colour', label, pane, row)
                            gutters.add((row - 1, cell))
                    for row in range(4, 20):
                        for cell in range(32):
                            if row >= 16 and cell // 16 == focus:
                                continue  # The real confirmation occupies this pane.
                            for line in range(8):
                                at = address(row, line, cell)
                                assert result[at] == before[at], ('history/neighbour/inverted text', label, row, cell, line)
                            expected_attr = time if (row, cell) in gutters else base
                            assert result[0x5800 + row * 32 + cell] == expected_attr, (
                                'history time or base', label, row, cell)

                    # Three real scrolls bring the second borrowed stamp to row 4.
                    for pane, x0, width in ((0, 0, 31), (1, 32, 32)):
                        set_values(result, pane_x0=x0, pane_w=width, main_line=19,
                                   main_col=0, wrap_indent=0)
                        wanted = result
                        for _ in range(3):
                            wanted = scroll_model(wanted, x0, 19, base)
                        result = bytearray(probe.run(result, (f"    call {s['_main_newline']}\n") * 3))
                        for row in range(4, 20):
                            for cell in range(16 * pane, 16 * pane + 16):
                                for line in range(8):
                                    at = address(row, line, cell)
                                    assert result[at] == wanted[at], ('scroll pixels', label, pane, row, cell, line)
                                at = 0x5800 + row * 32 + cell
                                assert result[at] == wanted[at], ('scroll colour', label, pane, row, cell)
                        cell = 16 * pane
                        hour = first_hour + 1
                        assert result[address(3, 7, cell)] == digit_rows(hour)[0], ('scroll hour top', label, pane)
                        assert result[0x5860 + cell] == result[0x5880 + cell] == time, ('scroll hour colour', label, pane)
                    before_redraw = bytes(result)
                    result = split(result, 8)
                    check_header(result, before_redraw, focus)

                    # A fresh stamp still has the normal tall hour and time colour.
                    for pane, x0, width in ((0, 0, 31), (1, 32, 32)):
                        set_values(result, pane_x0=x0, pane_w=width, main_line=19,
                                   main_col=0, show_timestamps=1, time_hour=23, time_minute=59)
                        wanted = bytearray(result)
                        stamp(wanted, x0, 19, 23, 59, result[s['_theme_attrs'] + TIME])
                        result = bytearray(probe.run(result, f"    call {s['_main_print_time_prefix']}\n"))
                        assert result[address(18, 7, 16 * pane)] == digit_rows(23)[0], ('new tall stamp', label, pane)
                        for row in (18, 19):
                            for line in range(8):
                                at = address(row, line, 16 * pane)
                                assert result[at] == wanted[at], ('new stamp pixels', label, pane, row, line)
                            at = 0x5800 + row * 32 + 16 * pane
                            assert result[at] == wanted[at], ('new stamp colour', label, pane, row)
                    checked += 1

                # Selecting the current theme preserves the screen and stamp colour.
                sample = bytearray(active)
                set_values(sample, main_line=4, main_col=0, show_timestamps=1,
                           time_hour=9, time_minute=5)
                sample = bytearray(probe.run(sample, f"    call {s['_main_print_time_prefix']}\n"))
                set_values(sample, main_line=16, main_col=0, wrap_indent=0, show_timestamps=0)
                before = bytes(sample)
                result = theme(sample, source)
                for row in (3, 4):
                    for line in range(8):
                        at = address(row, line, 16 * focus)
                        assert result[at] == before[at], ('same theme changed timestamp', source, focus, row, line)
                    at = 0x5800 + row * 32 + 16 * focus
                    assert result[at] == before[at], ('same theme changed stamp colour', source, focus, row)

                # A real switch with matching chat/header inks keeps the tall glyph intact.
                target = 2 if source == 4 else 4
                result = theme(sample, target)
                for row in (3, 4):
                    for line in range(8):
                        at = address(row, line, 16 * focus)
                        assert result[at] == before[at], ('same-ink switch changed timestamp', target, focus)
                    assert result[0x5800 + row * 32 + 16 * focus] == result[s['_theme_attrs'] + TIME]
        print(f'Split theme timestamps: {checked} fixtures PASS; all 24 hours tall/compact in both panes, '
              '4/2 to 1, borrowed pixels and uniform time colour, scroll/header, ordinary/inverted text and same theme')


if __name__ == '__main__':
    main()
