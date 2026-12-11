"""Compare untrimmed/trimmed ABOUT with dirty workspace, ticks and reopen.

Uses real linked loaders and renderers; firmware and ports use AboutRun's
existing host models. This is not a hardware acceptance test.
"""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_about_entry_rx_cpu import AboutRun
from test_theme_cpu import ALTO, LEGACY


def startup_after_wire(folder):
    symbols = parse_map(folder / 'SPCTLK11.map')
    if 'wire_frame_over_startup' not in symbols:
        return
    assert symbols['__code_user_tail'] <= symbols['_earth_frame_buffer']
    header_entry = 5 if 'cat_cache_fill' in symbols else 4
    for entry in (3, header_entry):
        clean, used = AboutRun(folder, 'entry'), AboutRun(folder, 'entry')
        clean.arrival = b''
        used.m[used.s['_current_theme']] = 2
        used.run(b'')
        for _ in range(50):
            used.call('_overlay_call_timed', 2)
        used.call('_overlay_call', 1)
        used.call('_overlay_exit_full')
        for run in (clean, used):
            run.m[0x4000:0x5B00] = bytes(0x1B00)
            run.m[run.s['_main_line']] = 2
            run.m[run.s['_main_col']] = 0
            run.m[run.s['_current_theme']] = 2
            run.m[run.s['_theme_attrs']:run.s['_theme_attrs'] + 20] = LEGACY[1][:20]
            run.m[run.s['_overlay_slot']] = 0
            code = bytes((0x21, 10, entry, 0xE5, 0xCD)) + run.s['_overlay_exec'].to_bytes(2, 'little') + b'\xC9'
            run.m[0x1800:0x1800 + len(code)] = code
            run.s['startup_probe'] = 0x1800
            run.call('startup_probe')
        assert bytes(clean.m[0x4000:0x5B00]) == bytes(used.m[0x4000:0x5B00]), ('startup reload', entry)
    print('Wire workspace overwritten: startup status/header fresh reloads match cold startup PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    args = parser.parse_args()
    cases = 0
    for theme, attrs in enumerate((*LEGACY, ALTO), 1):
        # Themes 2 and 4 run the line-only ABOUT from SPCTLK11 when it is linked.
        wire = theme in (2, 4) and (args.candidate / 'SPCTLK11.map').is_file()
        s = parse_map(args.candidate / ('SPCTLK11.map' if wire else 'SPCTLK2.map'))
        for fill in (0, 0x5A, 0xA5, 0xFF):
            old = AboutRun(args.baseline, 'entry')
            new = AboutRun(args.candidate, 'entry')
            for run, folder in ((old, args.baseline), (new, args.candidate)):
                own = parse_map(folder / ('SPCTLK11.map' if wire else 'SPCTLK2.map'))
                run.about_head = own['_earth_frame_buffer']
                run.about_tail = (run.about_head + 608 if wire else own['__bss_user_tail'])
                run.m[run.s['_current_theme']] = theme
                run.m[run.s['_theme_attrs']:run.s['_theme_attrs'] + 20] = attrs[:20]
                run.m[run.about_head:run.about_tail] = bytes([fill]) * (run.about_tail - run.about_head)
                run.run(b'')
            for tick in range(50):
                assert bytes(new.m[0x4000:0x5B00]) == bytes(old.m[0x4000:0x5B00]), (theme, fill, tick, 'screen')
                assert bytes(new.m[new.about_head:new.about_tail]) == bytes(old.m[old.about_head:old.about_tail]), (theme, fill, tick, 'workspace')
                old.call('_overlay_call_timed', 2)
                new.call('_overlay_call_timed', 2)
                assert new.m[s['_earth_ready']] == 1
            for run in (old, new):
                run.call('_overlay_call', 1)
                run.call('_overlay_exit_full')
                run.m[run.about_head:run.about_tail] = bytes([fill ^ 255]) * (run.about_tail - run.about_head)
                run.call('_sys_about')
            assert bytes(new.m[0x4000:0x5B00]) == bytes(old.m[0x4000:0x5B00]), 'reopen screen'
            assert bytes(new.m[new.about_head:new.about_tail]) == bytes(old.m[old.about_head:old.about_tail]), 'reopen workspace'
            cases += 1
    startup_after_wire(args.candidate)
    print(f'{new.kind}: {cases} dirty-BSS cases, four themes, 800 ticks and reopen match baseline; HW PENDING')


if __name__ == '__main__':
    main()
