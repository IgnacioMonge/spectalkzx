"""Linked split actions preserve queued and fragmented IRC, including idle's RX race.

Usage: HOSTPYTHON tools/test_split_rx_cpu.py BUILD_FOLDER
Runs the resident receive loop, line reader, split key actions, !split command
parser and idle header refresh. IRC parsing is replaced with exact line capture;
transport arrival and unrelated UI are simulated. Older binaries use their real
SPCTLK8 loader with simulated storage/paging, proving the regression fails before
the fix. Spectranext runs the controls from the Inbox page copy of SPCTLK10
(tools/spxn_page_model.py): the same lines must arrive, with no atlas open and
the ROM paged out afterwards. This does not prove IRC rendering or hardware
flow control.
"""
import argparse
from pathlib import Path
import tempfile

import spxn_page_model
from test_audit_fixes_cpu import jump, string
from test_autologin_cpu import target_kind
from test_split_pane_cpu import Probe
from test_theme_cpu import execute


CAPTURE, PACKET, COMMAND, CACHE, HEADER = 0x1A00, 0x1C00, 0x1D00, 0x2800, 0x3400
LINES = (b':a!u@h PRIVMSG #left :first', b':b!u@h PRIVMSG #right :second',
         b':c!u@h PRIVMSG #left :arrived')


def word(memory, address, value=None):
    if value is None:
        return int.from_bytes(memory[address:address + 2], 'little')
    memory[address:address + 2] = value.to_bytes(2, 'little')


def legacy_loader(sample, s, folder):
    """Install only the old split overlay's physical storage/page boundaries."""
    kind = target_kind(s)
    atlas = (folder / 'SPECTALK.OVL').read_bytes()
    pair = 8 + 7 * 4
    offset, size = word(atlas, pair), word(atlas, pair + 2)
    image = atlas[offset:offset + size]
    assert len(image) == size
    if kind == 'classic':
        ram_sym = '_ovl_bank_ok' if '_ovl_bank_ok' in s else '_dmc_bank_ok'
        sample[CACHE:CACHE + size] = image
        sample[s[ram_sym]] = 1
        word(sample, s['ovl_bank_len'] + 14, size)
        jump(sample, s['ovl_bank_fetch'], 0x1500)
        return f'''    defs $1500-$,0
    ld hl,{CACHE}
    ldir
    or a
    ret
'''
    sample[0x2000:0x2000 + size] = image
    if kind == 'next':
        word(sample, 0x3FFE, size)
        for name in ('nextreg_read', 'next_mmu1_write'):
            sample[s[name]] = 0xC9
        return ''
    # The firmware bootstrap stages the image already placed in Page B.
    header = bytearray(320)
    header[:64] = atlas[:64]
    header[64:66] = bytes.fromhex('b7c9')  # or a / ret
    sample[HEADER:HEADER + len(header)] = header
    sample[s['_spxn_page_ready']] = 1
    word(sample, s['ovl_loaded_len'], size)
    for name in ('ovl_spxn_pagein', 'ovl_spxn_pageout'):
        sample[s[name]] = 0xC9
    jump(sample, s['_ovl_open'], 0x1500)
    jump(sample, s['_esx_fread'], 0x1510)
    return f'''    defs $1500-$,0
    ld a,1
    ld ({s['_esx_handle']}),a
    ret
    defs $1510-$,0
    ld hl,{HEADER}
    ld de,({s['_esx_buf']})
    ld bc,320
    ldir
    ld hl,320
    ld ({s['_esx_result']}),hl
    ret
'''


def setup(probe, folder, split=True):
    s = probe.symbols
    sample = probe.base(0, 31 if split else 64)
    for name in ('_badge_flash_on', '_redraw_input_full', '_draw_status_bar',
                 '_notif_clear', '_ui_err', '_overlay_exit_full'):
        sample[s[name]] = 0xC9
    for name in ('_in_inkey', '_classic_clock_poll_rx', '_clock_poll_rx', '_net_take_closed'):
        if name in s:
            sample[s[name]:s[name] + 4] = bytes.fromhex('210000c9')
    for name in ('_overlay_mode', '_show_names_list', '_sw_active', '_pagination_active',
                 '_deferred_wrap_active', '_channel_context_pending', '_auth_mode',
                 '_rx_overflow', '_pane_req', '_pane_focus', '_pane_cur'):
        sample[s[name]] = 0
    for name in ('_rb_head', '_rb_tail', '_rx_pos'):
        word(sample, s[name], 0)
    if target_kind(s) == 'spectranext':
        sample[s['_spxn_work_page']] = sample[s['_spxn_overlay_page']] = 1
    if spxn_page_model.paged_split(s):
        spxn_page_model.fence(sample, s, '_ovl_open')
    sample[s['_connection_state']] = 3
    sample[s['_channel_count']] = 3
    sample[s['_current_channel_idx']] = 1
    sample[s['_channels']:s['_channels'] + 320] = bytes(320)
    for slot, name in enumerate(('Server', '#left', '#right')):
        string(sample, s['_channels'] + slot * 32, name)
        sample[s['_channels'] + slot * 32 + 30] = 1
    word(sample, s['_cur_chan_ptr'], s['_channels'] + 32)
    sample[s['_nav_history']], sample[s['_nav_hist_ptr']] = 2, 1
    sample[s['_pane_win']:s['_pane_win'] + 2] = bytes((1, 2))
    sample[s['_pane_saved']:s['_pane_saved'] + 5] = bytes((4, 0, 0, 255, 255))
    sample[s['_main_line']], sample[s['_main_col']] = 4, 0
    storage = '' if '_split_action' in s else legacy_loader(sample, s, folder)
    jump(sample, s['_net_pump_rx'], 0x1400)
    jump(sample, s['_parse_irc_message'], 0x1480)
    extra = f'''    ld a,($1810)
    or a
    ret nz
    inc a
    ld ($1810),a
    ld hl,{PACKET}
pump_byte:
    ld a,(hl)
    or a
    ret z
    push hl
    ld l,a
    call {s['_rb_push']}
    pop hl
    inc hl
    jr pump_byte
    defs $1480-$,0
    ld de,($1812)
capture_byte:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    or a
    jr nz,capture_byte
    ld ($1812),de
    ret
{storage}'''
    return sample, extra


def action_call(symbols, entry):
    # The fallback runs this same regression against the defective build.
    if '_split_action' in symbols:
        return f"    ld l,{entry}\n    call {symbols['_split_action']}\n"
    return f"    ld hl,{entry << 8 | 7}\n    push hl\n    call {symbols['_overlay_exec_rx']}\n"


def run_case(probe, folder, action, arrival, command=False):
    s = probe.symbols
    case = (action, arrival, 'command' if command else 'key/idle')
    sample, extra = setup(probe, folder, split=action != 'on')
    prefix, queued, packet = b'', b'', b'\r\n'.join(LINES) + b'\r\n'
    if arrival != 'pump':
        queued = b'\r\n'.join(LINES[:2]) + b'\r\n'
        packet = LINES[2] + b'\r\n'
        if arrival == 'partial':
            prefix, queued = queued[:12], queued[12:]
    sample[s['_rx_line']:s['_rx_line'] + len(prefix)] = prefix
    word(sample, s['_rx_pos'], len(prefix))
    # Include a ring wrap, independent of the overlay's execution address.
    tail = 2030
    for index, byte in enumerate(queued):
        sample[s['_ring_buffer'] + ((tail + index) & 2047)] = byte
    word(sample, s['_rb_tail'], tail)
    word(sample, s['_rb_head'], (tail + len(queued)) & 2047)
    sample[PACKET:PACKET + len(packet) + 1] = packet + b'\0'
    sample[CAPTURE:CAPTURE + 256] = bytes([0xA5]) * 256
    if command:
        string(sample, COMMAND, '!split')
        first = f"    ld hl,{COMMAND}\n    call {s['_parse_user_input']}\n"
    elif action == 'header':
        sample[s['_pane_req']] = 1
        first = f"    call {s['_idle_poll']}\n"
    else:
        first = action_call(s, 6 if action == 'focus' else 7)
    body = f'''    ld hl,{CAPTURE}
    ld ($1812),hl
{first}    ld a,({s['_pane_split']})
    ld ($1816),a
    ld a,({s['_pane_focus']})
    ld ($1817),a
    ld b,8
receive_loop:
    push bc
    call {s['_process_irc_data']}
    call {s['_idle_poll']}
    pop bc
    djnz receive_loop
'''
    result = execute(sample, body, probe.directory, probe.cpu, extra=extra, cycles=30000000)
    if spxn_page_model.paged_split(s):
        spxn_page_model.check(result, s, entered=True)
        assert result[s['_spxn_overlay_page']] == 1, (case, 'shared overlay page')
    end = word(result, 0x1812)
    assert CAPTURE <= end <= CAPTURE + 256, (case, 'capture pointer', hex(end))
    expected = b'\0'.join(LINES) + b'\0'
    assert bytes(result[CAPTURE:end]) == expected, (
        case, 'received lines/order', bytes(result[CAPTURE:end]), expected)
    assert word(result, s['_rx_pos']) == 0 and not result[s['_rx_overflow']], (case, 'RX state')
    assert word(result, s['_rb_head']) == word(result, s['_rb_tail']), (case, 'queued RX left')
    assert not result[s['_pane_req']], (case, 'request not completed')
    state = tuple(result[s[name]] for name in ('_pane_split', '_pane_focus', '_current_channel_idx'))
    want = {'focus': (1, 1, 2), 'on': (1, 0, 1), 'off': (0, 0, 1),
            'header': (1, 0, 1)}[action]
    assert state == want, (case, state)
    assert tuple(result[0x1816:0x1818]) == want[:2], (case, 'action did not complete immediately')


def normal_release(probe, folder):
    sample, extra = setup(probe, folder, split=False)
    s = probe.symbols
    word(sample, s['_rx_pos'], 7)
    word(sample, s['_rb_head'], 19)
    word(sample, s['_rb_tail'], 11)
    result = execute(sample, f"    call {s['_overlay_rx_release']}\n", probe.directory,
                     probe.cpu, extra=extra)
    assert word(result, s['_rx_pos']) == 0 and result[s['_rx_overflow']] == 1, 'normal overlay fragment contract'
    assert word(result, s['_rb_tail']) == (11 if target_kind(s) == 'next' else 19), 'normal overlay ring contract'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='split-rx-cpu-') as temporary:
        probe = Probe(args.folder, Path(temporary))
        for action in ('focus', 'on', 'off', 'header'):
            for arrival in ('queued', 'partial', 'pump'):
                run_case(probe, args.folder, action, arrival)
        for action in ('on', 'off'):
            for arrival in ('queued', 'partial', 'pump'):
                run_case(probe, args.folder, action, arrival, command=True)
        normal_release(probe, args.folder)
    print('Split RX: keys/!split/header, queued/partial/pump race, line order and normal overlay release PASS')


if __name__ == '__main__':
    main()
