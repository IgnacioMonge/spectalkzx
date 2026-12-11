#!/usr/bin/env python3
"""Spectranext split controls in the private Inbox page: call path and refusal.

A Spectranext build keeps only stubs and helpers of the split view resident;
the controls run from the copy of SPCTLK10 in the Inbox page (entries 5-8,
asm/inbox_ram.asm, overlay/split_ovl.asm). Under the Page B model of
tools/spxn_page_model.py this runs the real stubs, loader trampoline and
SPCTLK10 code and checks, for the keys, !split, the idle header refresh and
split_end():
- the action completes at once and leaves the ROM paged out, the loader on
  the shared overlay page with its length, and that page back in the window;
- the RX ring, its pointers and rx_line (overlay_slot) keep every byte;
- no atlas is opened and no overlay is dispatched;
- the refusal for fewer than two windows prints its text from the page.
With the page refused by the cartridge a toggle prints "Split unavailable"
and split view stays off; focus, refresh and split_end() never enter a page.
A direct call into the unmapped window must hit the model's trap.

Usage: tools/test_split_page_cpu.py BUILD_FOLDER
"""
import argparse
from pathlib import Path
import tempfile

import spxn_page_model as page
from test_audit_fixes_cpu import jump, string
from test_split_pane_cpu import Probe
from test_startup_config_cpu import run
from test_theme_cpu import execute

COUNT, SEEN, TEXT, COMMAND = 0x1810, 0x1812, 0x1820, 0x1D00
OTHER_LENGTH = 1000         # length of the overlay the shared page holds
QUEUED, PARTIAL = b'PING :queued\r\n:a!u@h PRIVMSG #a :x\r\n', b':bob!u@h PRIV'
# ui_err: count the call, keep HL and the 24 bytes it points at right now.
UI_ERR = f'''    ld ({SEEN}),hl
    ld de,{TEXT}
    ld bc,24
    ldir
    ld hl,{COUNT}
    inc (hl)
    ret
'''


def word(memory, address):
    return int.from_bytes(memory[address:address + 2], 'little')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-page-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        s = probe.symbols
        if not page.paged_split(s):
            print('Split controls are resident in this build: N/A')
            return
        resident = bytes(probe.memory[s['__crt_org_code']:s['__data_compiler_tail']])
        for name in ('split_off', 'split_refill', 'split_header_name', 'split_needs_two'):
            assert name not in s, f'{name} is still resident'
        assert b'Split needs 2 windows' not in resident, 'page text is still resident'

        def setup(windows=3, available=True, stub_err=True):
            sample = probe.base(0, 64)
            size = page.install(sample, s, args.folder, page=available)
            assert b'Split needs 2 windows\0' in sample[page.SHADOW:page.SHADOW + size]
            sample[s['_spxn_overlay_len']:s['_spxn_overlay_len'] + 2] = OTHER_LENGTH.to_bytes(2, 'little')
            page.fence(sample, s, '_ovl_open', '_overlay_exec', '_overlay_exec_rx', '_esx_fread')
            if stub_err:
                jump(sample, s['_ui_err'], 0x1400)
            for name in ('_redraw_input_full', '_draw_status_bar', '_badge_flash_on', '_mention_beep'):
                sample[s[name]] = 0xC9
            for name in ('_show_names_list', '_sw_active', '_channel_context_pending', '_auth_mode',
                         '_pane_req', '_pane_focus', '_pane_cur', '_pane_split'):
                sample[s[name]] = 0
            channels = s['_channels']
            sample[channels:channels + 320] = bytes(320)
            for slot, name in enumerate(('Server', '#b', '#a')[:windows]):
                string(sample, channels + slot * 32, name)
                sample[channels + slot * 32 + 30] = 1
            current = min(1, windows - 1)
            sample[s['_channel_count']] = windows
            sample[s['_current_channel_idx']] = current
            sample[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = (channels + current * 32).to_bytes(2, 'little')
            sample[s['_nav_history']], sample[s['_nav_hist_ptr']] = 2, 1
            sample[s['_connection_state']] = 3
            # IRC owns the ring (wrapping) and a partial line while the user acts.
            tail = 2040
            for index, byte in enumerate(QUEUED):
                sample[s['_ring_buffer'] + ((tail + index) & 2047)] = byte
            for name, value in (('_rb_tail', tail), ('_rb_head', (tail + len(QUEUED)) & 2047),
                                ('_rx_pos', len(PARTIAL))):
                sample[s[name]:s[name] + 2] = value.to_bytes(2, 'little')
            sample[s['_rx_line']:s['_rx_line'] + len(PARTIAL)] = PARTIAL
            return sample

        def go(sample, body, case, entered):
            result = execute(sample, body, probe.directory, probe.cpu, extra=UI_ERR, cycles=60000000)
            page.check(result, s, entered=entered)
            assert result[s['_spxn_overlay_page']] == page.WORK_PAGE, (case, 'overlay page')
            assert word(result, s['_spxn_overlay_len']) == OTHER_LENGTH, (case, 'overlay length')
            for start, length, what in ((page.WINDOW, page.SIZE, 'shared page in the window'),
                                        (page.SHADOW, page.SIZE, 'Inbox page copy'),
                                        (s['_ring_buffer'], 2048, 'RX ring'),
                                        (s['_rx_line'], 512, 'rx_line'),
                                        (s['_rb_head'], 2, 'rb_head'), (s['_rb_tail'], 2, 'rb_tail'),
                                        (s['_rx_pos'], 2, 'rx_pos')):
                assert result[start:start + length] == sample[start:start + length], (case, what)
            return result

        def state(result):
            return tuple(result[s[name]] for name in
                         ('_pane_split', '_pane_focus', '_current_channel_idx', '_pane_w', '_pane_req'))

        on = f"    ld l,7\n    call {s['_split_action']}\n"
        string_at = lambda memory, address: bytes(memory[address:memory.index(0, address)])
        cases = (
            ('toggle key', on, (1, 0, 1, 31, 0)),
            ('!split', f"    ld hl,{COMMAND}\n    call {s['_parse_user_input']}\n", (1, 0, 1, 31, 0)),
            ('focus key', on + f"    ld l,6\n    call {s['_split_action']}\n", (1, 1, 2, 32, 0)),
            ('idle refresh', on + f"    ld a,1\n    ld ({s['_pane_req']}),a\n    call {s['_idle_poll']}\n",
             (1, 0, 1, 31, 0)),
            ('split_end', on + f"    call {s['_split_end']}\n", (0, 0, 1, 64, 0)),
            ('toggle off', on + on, (0, 0, 1, 64, 0)),
        )
        for case, body, want in cases:
            sample = setup()
            string(sample, COMMAND, '!split')
            result = go(sample, body, case, True)
            assert state(result) == want, (case, state(result))
            assert not result[COUNT], (case, 'error printed')
            assert tuple(result[s['_pane_win']:s['_pane_win'] + 2]) == (1, 2), (case, 'pane windows')
        # One window: the refusal is printed from the page while it is mapped.
        result = go(setup(windows=1), on, 'one window', True)
        assert state(result)[0] == 0 and result[COUNT] == 1, ('one window', state(result), result[COUNT])
        assert page.WINDOW <= word(result, SEEN) < page.WINDOW + page.SIZE, 'refusal text is not in the page'
        assert string_at(result, TEXT) == b'Split needs 2 windows', string_at(result, TEXT)
        # The real printer reads that text through the mapped page, pump included.
        sample = setup(windows=1, stub_err=False)
        sample[s['_net_pump_rx']] = 0xC9
        line = sample[s['_main_line']]
        result = go(sample, on, 'one window, printed', True)
        row = bytes(result[0x4000 + ((line & 0x18) << 8) + ((line & 7) << 5) + scan * 256 + column]
                    for scan in range(8) for column in range(32))
        blank = bytes(sample[0x4000 + ((line & 0x18) << 8) + ((line & 7) << 5) + scan * 256 + column]
                      for scan in range(8) for column in range(32))
        assert result[s['_main_line']] == line + 1 and row != blank, 'refusal not printed from the page'
        assert result[s['_current_attr']] == probe.record[15], 'refusal colour'
        print('Inbox page: toggle, !split, focus, idle refresh, split_end and the two-window refusal run '
              'from the private copy; ROM, overlay page/length, window, ring and rx_line restored PASS')

        # The cartridge refused the Inbox page: nothing may enter a page.
        for case, body, messages in (
                ('toggle key', on, 1),
                ('!split', f"    ld hl,{COMMAND}\n    call {s['_parse_user_input']}\n", 1),
                ('focus key', f"    ld l,6\n    call {s['_split_action']}\n", 0),
                ('idle refresh', f"    ld a,1\n    ld ({s['_pane_req']}),a\n    call {s['_idle_poll']}\n", 0),
                ('split_end', f"    call {s['_split_end']}\n", 0),
                ('split_end, split forced on', f"    ld a,1\n    ld ({s['_pane_split']}),a\n"
                                               f"    call {s['_split_end']}\n", 0)):
            sample = setup(available=False)
            string(sample, COMMAND, '!split')
            result = go(sample, body, 'refused: ' + case, False)
            assert result[COUNT] == messages, (case, 'messages', result[COUNT])
            if messages:
                assert word(result, SEEN) == s['split_no_page'], (case, 'message')
                assert string_at(result, TEXT) == b'Split unavailable', string_at(result, TEXT)
            assert result[s['_pane_split']] == ('forced' in case), (case, 'split view')
            assert result[s['_pane_w']] == 64, (case, 'pane width')
        # The real printer shows it as an error line in the 64-column layout.
        sample = setup(available=False, stub_err=False)
        sample[s['_net_pump_rx']] = 0xC9
        line = sample[s['_main_line']]
        result = go(sample, on, 'refused: printed', False)
        assert result[s['_main_line']] == line + 1 and result[s['_current_attr']] == probe.record[15], \
            ('refusal line', result[s['_main_line']], line, result[s['_current_attr']])
        print('Inbox page refused: toggle and !split print "Split unavailable", split stays off; '
              'focus, idle refresh and split_end enter no page PASS')

        # Model self-check: code called in the window while it is unmapped must trap.
        sample = setup()
        entry = word(sample, page.SHADOW + 2 + 2 * 5)
        assert page.WINDOW <= entry < page.WINDOW + page.SIZE
        sample[0x1000:0x100A] = bytes((0xF3, 0x31, 0x58, 0xFF, 0xCD)) + entry.to_bytes(2, 'little') + b'\xc3\0\0'
        result = run(sample, 0x1000, 0, probe.directory, probe.cpu, 1000000)
        assert result[page.TRAP] == 1, 'unmapped Page B code did not trap'
        print('Page model: a call into the unmapped window traps PASS')


if __name__ == '__main__':
    main()
