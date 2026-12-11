"""Linked regressions for ABOUT/session, manual NAMES, MODE and save ownership.

HOSTPYTHON tools/test_session_audit_cpu.py build/next [--only modes]
Uses the installed linked-CPU harness; firmware, unrelated drawing and overlay
loading are stubbed. No storage, network or hardware I/O is performed.
"""

import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, jump, load, string
from test_audit_report_cpu import capture, execute, fixture, sender, sent, word
from test_autologin_cpu import overlay_entry, stub, target_kind


def text(memory, address):
    return bytes(memory[address:memory.index(0, address)])


def room(symbols, memory):
    sample = fixture(symbols, memory)
    channel = symbols['_channels'] + 32
    string(sample, channel, '#room')
    sample[channel + 30] = 1
    word(sample, channel + 28, 8)
    sample[symbols['_channel_count']] = 2
    sample[symbols['_current_channel_idx']] = 1
    word(sample, symbols['_cur_chan_ptr'], channel)
    return sample


def modes(symbols, memory, folder, directory, cpu):
    cases = (('+i-r', False), ('-i+r', True), ('+r', True), ('-r', False),
             ('+ir', True), ('+i-r+i', False), ('-ir', False),
             ('+i-r+r', True), ('+r-r', False), ('-r+r', True),
             ('+R', False), ('+i', False), ('r', False))
    for trailing in (False, True):
        for mode, identified in cases:
            sample = fixture(symbols, memory)
            sample[symbols['_auth_mode']] = 1
            sample[symbols['_autojoin_defer_flags']] = 6
            sample[symbols['_autojoin_ident_grace']] = 250
            string(sample, 0x5000, ':irc.test MODE me ' + (':' if trailing else '') + mode)
            result = execute(sample,
                             f"ld hl,$5000\ncall {symbols['_parse_irc_message']}",
                             '', directory, cpu)
            assert result[symbols['_auth_mode']] == (3 if identified else 1), ('MODE auth', trailing, mode)
            assert result[symbols['_config_dirty']] == identified, ('MODE persisted rejected login', mode)
            assert bool(result[symbols['_autojoin_defer_flags']] & 2) != identified, ('MODE wait', mode)
            assert result[symbols['_autojoin_ident_grace']] == (0 if identified else 250), mode
            assert text(result, symbols['_user_mode']) == mode[:5].encode(), ('MODE display spelling', mode)
            abi(result)
    print('H4 MODE: 26 signed/non-trailing auth, dirty, grace and ABI cases PASS')


def names(symbols, memory, folder, directory, cpu):
    cases = (
        ('kick-self', ':oper!u@h KICK #room me :bye'),
        ('kick-other', ':oper!u@h KICK #room peer :bye'),
        ('nick-self', ':me!u@h NICK :newme'),
        ('nick-query', ':peer!u@h NICK :newpeer'),
        ('join', ':peer!u@h JOIN :#room'),
        ('part', ':peer!u@h PART #room :bye'),
        ('mode-user', ':irc.test MODE me :+r'),
        ('mode-channel', ':oper!u@h MODE #room +nt'),
        ('900-own', ':irc.test 900 me account :logged in'),
        ('900-other', ':irc.test 900 other account :logged in'),
        ('error', ':irc.test ERROR :bye'),
        ('kill', ':oper!u@h KILL me :bye'),
    )
    for label, line in cases:
        sample = room(symbols, memory)
        sample[symbols['_show_names_list']] = 1
        sample[symbols['_names_was_manual']] = 1
        sample[symbols['_auth_mode']] = 1
        sample[symbols['_show_traffic']] = 1
        sample[symbols['_autojoin_defer_flags']] = 6
        close = '_net_close' if target_kind(symbols) == 'spectranext' else '_classic_net_close'
        stub(sample, symbols, (close, '_inbox_reset', '_notif_cancel_current'), 0x43F0)
        # Keep the shared modal output guards live; only lower UI effects remain stubbed.
        for name in ('_main_print', '_main_puts', '_main_putc', '_main_newline',
                     '_main_print_time_prefix', '_notify'):
            address = symbols[name]
            sample[address:address + 3] = memory[address:address + 3]
        sample[symbols['_main_col']] = 7
        sample[symbols['_main_line']] = 4
        sample[symbols['_notif_enabled']] = 1
        string(sample, symbols['_notif_buf'], 'unchanged')
        if label == 'nick-query':
            string(sample, symbols['_channels'] + 64, 'peer')
            sample[symbols['_channels'] + 64 + 30] = 3
            sample[symbols['_channel_count']] = 3
        string(sample, 0x5000, line)
        result = execute(sample,
                         f"ld hl,$5000\ncall {symbols['_parse_irc_message']}",
                         '', directory, cpu)
        if label == 'kick-self':
            assert result[symbols['_channel_count']] == 1, 'NAMES swallowed own KICK'
        elif label in ('kick-other', 'part', 'join'):
            expected = 9 if label == 'join' else 7
            assert result[symbols['_channels'] + 60] == expected, ('NAMES count state', label)
        elif label == 'nick-self':
            assert text(result, symbols['_irc_nick']) == b'newme', 'NAMES swallowed own NICK'
        elif label == 'nick-query':
            assert text(result, symbols['_channels'] + 64) == b'newpeer', 'NAMES swallowed query NICK'
        elif label == 'mode-channel':
            assert text(result, symbols['_channels'] + 32 + 22) == b'+nt', 'NAMES swallowed channel MODE'
        elif label in ('mode-user', '900-own'):
            assert result[symbols['_auth_mode']] == 3, ('NAMES swallowed auth', label)
            assert result[symbols['_config_dirty']] == 1, label
            assert not result[symbols['_autojoin_defer_flags']] & 2, label
        elif label == '900-other':
            assert result[symbols['_auth_mode']] == 1, 'NAMES accepted another nick 900'
        else:
            assert result[symbols['_connection_state']] == 1, ('NAMES swallowed disconnect', label)
            assert result[symbols['_channel_count']] == 1, label
        assert result[symbols['_overlay_mode']] == 0, ('NAMES leaked suppression mode', label)
        assert result[symbols['_main_col']] == 7 and result[symbols['_main_line']] == 4, ('NAMES output advanced', label)
        assert text(result, symbols['_notif_buf']) == b'unchanged', ('NAMES displayed notification', label)
        abi(result)
    print('H2 NAMES: 12 state events (KICK/NICK/JOIN/PART/MODE/900/ERROR/KILL), silent output and ABI PASS')


def endnames(symbols, memory, folder, directory, cpu):
    for lost, manual, matching in ((0, 1, True), (1, 1, True), (0, 0, True), (0, 1, False)):
        sample = room(symbols, memory)
        sample[symbols['_show_names_list']] = manual
        sample[symbols['_names_was_manual']] = manual
        sample[symbols['_names_pending']] = 1
        sample[symbols['_search_data_lost']] = lost
        word(sample, symbols['_names_count_acc'], 12)
        string(sample, symbols['_names_target_channel'], '#room')
        string(sample, 0x5000, ':irc.test 366 me ' + ('#room' if matching else '#other') + ' :End')
        wire = b'PING :after-366\r\n'
        sample[0xF500:0xF500 + len(wire)] = wire
        word(sample, symbols['_rb_head'], len(wire))
        sender(sample, symbols)
        result = execute(sample, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    call {symbols['_parse_irc_message']}
    call {symbols['_try_read_line_nodrain']}
    ld a,l
    ld ($4210),a
    or a
    jr z,endnames_done
    ld hl,{symbols['_rx_line']}
    call {symbols['_parse_irc_message']}
endnames_done:""", capture(symbols), directory, cpu)
        assert sent(result) == b'PONG irc.test :after-366\r\n', (
            '366 dropped subsequent complete line', lost, manual, matching, sent(result))
        if matching:
            assert result[symbols['_names_pending']] == 0
            assert result[symbols['_show_names_list']] == 0
            assert result[symbols['_channels'] + 60] == (8 if lost and manual else 12)
        else:
            assert result[symbols['_names_pending']] == 1
        abi(result)
    print('H3 366: all manual/automatic replies retain following PING; loss/cancel and channel matching PASS')


def save(symbols, memory, folder, directory, cpu):
    for outcome in ('load-failed', 'save-failed', 'success'):
        for stale in (1, 0x45):
            sample = fixture(symbols, memory)
            sample[symbols['_auth_mode']] = 3
            sample[symbols['_auth_profile']] = 3
            sample[symbols['_bookmark_sel']] = 1
            sample[symbols['_config_dirty']] = 9
            sample[symbols['_overlay_slot']] = stale
            string(sample, symbols['_autojoin_channels'], '#persist')
            jump(sample, symbols['_overlay_exec'], 0x4300)
            first = '' if outcome == 'load-failed' else f"ld a,{int(outcome == 'success')}\nld ({symbols['_overlay_slot']}),a"
            extra = f"""pop bc
    pop de
    push bc
    ld hl,$4210
    inc (hl)
    ld a,(hl)
    cp 1
    jr nz,save_config
    {first}
    ret
save_config:
    xor a
    ld ({symbols['_config_dirty']}),a
    ld a,1
    ld ({symbols['_overlay_slot']}),a
    ret
"""
            result = execute(sample, f"ld hl,0\ncall {symbols['_cmd_save']}", extra, directory, cpu)
            assert result[0x4210] == (2 if outcome == 'success' else 1), ('bookmark failure reached config save', outcome, stale)
            assert result[symbols['_bookmark_sel']] == 1, 'bookmark selection leaked'
            assert result[symbols['_auth_mode']] == (2 if outcome == 'success' else 4)
            assert result[symbols['_config_dirty']] == (0 if outcome == 'success' else 1)
            assert text(result, symbols['_search_pattern']) == b'#persist'
            abi(result)
    print('H5 Save: stale result cannot turn overlay-load/save failure into config save; successful routing and ABI PASS')


def authnames(symbols, memory, folder, directory, cpu):
    for paginating, lost in ((1, 0), (0, 1)):
        sample = fixture(symbols, memory)
        for name, value in (('_auth_mode', 3), ('_show_names_list', 1),
                            ('_names_pending', 1), ('_names_was_manual', 1),
                            ('_pagination_active', paginating), ('_search_data_lost', lost)):
            sample[symbols[name]] = value
        scratch = bytes(range(1, 65))
        at = symbols['_search_pattern']
        sample[at:at + 64] = scratch
        string(sample, symbols['_rx_line'], 'partial')
        word(sample, symbols['_rx_pos'], 7)
        wire = b'PING :waiting-for-366\r\n'
        sample[0xF500:0xF500 + len(wire)] = wire
        word(sample, symbols['_rb_head'], len(wire))
        jump(sample, symbols['_cmd_save'], 0x4300)
        # Model save's ownership effects, making an early call observable beyond its count.
        extra = f"""ld hl,$4210
    inc (hl)
    xor a
    ld ({symbols['_search_pattern']}),a
    ld hl,0
    ld ({symbols['_rb_head']}),hl
    ld ({symbols['_rx_pos']}),hl
    ret
"""
        result = execute(sample, f"call {symbols['_idle_poll']}", extra, directory, cpu)
        assert result[0x4210] == 0, ('auth save ran before manual NAMES released ownership', paginating, lost)
        assert result[at:at + 64] == scratch, 'auth save changed NAMES scratch'
        assert text(result, symbols['_rx_line']) == b'partial'
        assert result[symbols['_rx_pos']:symbols['_rx_pos'] + 2] == (7).to_bytes(2, 'little')
        assert result[symbols['_rb_head']:symbols['_rb_head'] + 2] == len(wire).to_bytes(2, 'little')
        assert result[symbols['_rb_tail']:symbols['_rb_tail'] + 2] == b'\0\0'
        assert result[0xF500:0xF500 + len(wire)] == wire
        abi(result)
        resumed = bytearray(result)
        resumed[symbols['_show_names_list']] = 0
        result = execute(resumed, f"call {symbols['_idle_poll']}", extra, directory, cpu)
        assert result[0x4210] == 1, ('auth save did not resume after NAMES release', paginating, lost)
        abi(result)
    print('H2 auth save: 2 NAMES owners (paginating/canceled awaiting 366) preserve RX/scratch and resume once, ABI PASS')


def joinnames(symbols, memory, folder, directory, cpu):
    sample = room(symbols, memory)
    for name in ('_show_names_list', '_names_was_manual', '_names_pending', '_pagination_active'):
        sample[symbols[name]] = 1
    word(sample, symbols['_names_count_acc'], 4)
    word(sample, symbols['_names_timeout_frames'], 77)
    string(sample, symbols['_names_target_channel'], '#room')
    string(sample, 0x5000, ':me!u@h JOIN :#other')
    result = execute(sample, f"ld hl,$5000\ncall {symbols['_parse_irc_message']}", '', directory, cpu)
    other = symbols['_channels'] + 64
    assert result[symbols['_channel_count']] == 3 and result[symbols['_current_channel_idx']] == 2
    assert text(result, other) == b'#other' and result[other + 30] & 0x11 == 0x11
    assert text(result, symbols['_names_target_channel']) == b'#room', 'own JOIN replaced manual NAMES target'
    assert result[symbols['_names_count_acc']:symbols['_names_count_acc'] + 2] == b'\4\0'
    assert result[symbols['_counting_new_users']] == 0, 'own JOIN replaced manual NAMES accumulator ownership'
    assert result[symbols['_names_timeout_frames']:symbols['_names_timeout_frames'] + 2] == (77).to_bytes(2, 'little')
    assert all(result[symbols[name]] == 1 for name in ('_show_names_list', '_names_was_manual', '_names_pending', '_pagination_active'))
    abi(result)

    sample = bytearray(result)
    string(sample, 0x5000, ':irc.test 353 me = #other :@me Alice Bob')
    string(sample, 0x5100, ':irc.test 366 me #other :End')
    result = execute(sample, f"ld hl,$5000\ncall {symbols['_parse_irc_message']}\nld hl,$5100\ncall {symbols['_parse_irc_message']}", '', directory, cpu)
    assert result[other + 28:other + 30] == b'\3\0' and not result[other + 30] & 0x10
    assert text(result, symbols['_names_target_channel']) == b'#room'
    assert result[symbols['_names_count_acc']:symbols['_names_count_acc'] + 2] == b'\4\0'
    assert result[symbols['_show_names_list']] == result[symbols['_names_pending']] == 1
    abi(result)

    sample = bytearray(result)
    string(sample, 0x5000, ':irc.test 353 me = #room :Carol Dave')
    string(sample, 0x5100, ':irc.test 366 me #room :End')
    wire = b'PING :after-original-366\r\n'
    sample[0xF500:0xF500 + len(wire)] = wire
    word(sample, symbols['_rb_head'], len(wire))
    sample[symbols['_names_render_grid']:symbols['_names_render_grid'] + 3] = b'\x2e\0\xc9'
    sender(sample, symbols)
    result = execute(sample, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    call {symbols['_parse_irc_message']}
    ld hl,$5100
    call {symbols['_parse_irc_message']}
    call {symbols['_try_read_line_nodrain']}
    ld a,l
    or a
    jr z,joinnames_done
    ld hl,{symbols['_rx_line']}
    call {symbols['_parse_irc_message']}
joinnames_done:""", capture(symbols), directory, cpu)
    assert result[symbols['_channels'] + 60:symbols['_channels'] + 62] == b'\6\0', 'manual NAMES count lost after own JOIN'
    assert result[symbols['_show_names_list']] == result[symbols['_names_pending']] == 0
    assert sent(result) == b'PONG irc.test :after-original-366\r\n', 'manual NAMES completion lost queued PING after own JOIN'
    abi(result)
    print('H2 own JOIN: manual target/accumulator survive; new channel counts independently; original 366 completes and preserves PING, ABI PASS')


def about(symbols, memory, folder, directory, cpu):
    for loaded in (False, True):
        for event in ('ERROR', 'CLOSED', 'PING'):
            sample = fixture(symbols, memory)
            sample[symbols['_overlay_mode']] = 2 if loaded else 0
            sample[symbols['_auth_mode']] = 2
            if '_next_uart_gap' in symbols:
                sample[symbols['_next_uart_gap']] = int(not loaded)
            string(sample, symbols['_nickserv_pass'], 'keep-secret')
            string(sample, symbols['_irc_pass'], 'keep-server-secret')
            previous_entry = None
            if not loaded and target_kind(symbols) != 'classic':
                previous_entry = overlay_entry(sample, folder, symbols, 6, 1)
            jump(sample, symbols['_overlay_call'], 0x4300)
            jump(sample, symbols['_overlay_exec'], 0x4320)
            stub(sample, symbols, ('_overlay_exit_full', '_inbox_reset', '_notif_cancel_current'), 0x43F0)
            close = '_net_close' if target_kind(symbols) == 'spectranext' else '_classic_net_close'
            stub(sample, symbols, (close,), 0x43F0)
            wire = {'ERROR': b':irc.test ERROR :bye\r\n', 'CLOSED': b'CLOSED\r\n', 'PING': b'PING :queued\r\n'}[event]
            sample[0xF500:0xF500 + len(wire)] = wire
            word(sample, symbols['_rb_head'], len(wire))
            body = (f"call {symbols['_process_pending_line']}" if loaded else f"ld hl,0\ncall {symbols['_sys_about']}")
            stale_call = f'call {previous_entry}' if previous_entry else ''
            extra = f"""ld a,($4210)
    inc a
    ld ($4210),a
    {stale_call}
    ret
    defs $4320-$,0
    pop bc
    pop de
    push bc
    ld a,1
    ld ($4211),a
    ret
"""
            # A pending PING only needs a non-I/O send sink for this ownership check.
            sender(sample, symbols, 0x43F0)
            result = execute(sample, body, extra, directory, cpu)
            # Raw CLOSED is handled by process_irc_data, outside this direct parser path.
            expected_close = loaded and event == 'ERROR'
            assert text(result, symbols['_nickserv_pass']) == b'keep-secret', 'ABOUT transition changed stored password'
            assert text(result, symbols['_irc_pass']) == b'keep-server-secret', 'ABOUT transition ran stale !pass overlay'
            assert result[0x4210] == expected_close, ('ABOUT called stale entry 1', loaded, event)
            assert result[symbols['_connection_state']] == (1 if event == 'ERROR' else 3), ('ABOUT parser disconnect', loaded, event)
            assert result[0x4211] == (not loaded), 'ABOUT render dispatch changed'
            if not loaded and '_next_uart_gap' in symbols:
                assert result[symbols['_next_uart_gap']] == 0, 'ABOUT inherited an old ring gap'
            abi(result)
    print('H1 ABOUT: 6 transition/loaded ERROR/CLOSED/PING cases; loaded ERROR closes, raw CLOSED retains parser behavior, ABI PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--only', choices=('about', 'names', 'endnames', 'modes', 'save', 'authnames', 'joinnames'))
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
    with tempfile.TemporaryDirectory(prefix='session-audit-cpu-') as temporary:
        for check in (about, names, endnames, modes, save, authnames, joinnames):
            if args.only in (None, check.__name__):
                check(symbols, memory, args.folder, Path(temporary), cpu)


if __name__ == '__main__':
    main()
