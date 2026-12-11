"""Linked sparse-friend and Spectranext ABOUT silence regressions; ROM I/O stubbed."""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import target_kind
from test_inbox_cpu import entries, formatted, install, sample as inbox_sample, word


def friends(symbols, memory, directory, cpu):
    for slot in range(5):
        for initial, expected in (('b', 1), ('B', 1), ('a', 0)):
            sample = bytearray(memory)
            sample[symbols['_friend_count']] = 1
            string(sample, symbols['_friend_nicks'] + slot * 18, 'bob')
            result = execute(sample, f"ld hl,{ord(initial)}\ncall {symbols['_friend_initial_match']}\nld ($4200),hl", '', directory, cpu)
            abi(result)
            assert result[0x4200] == expected, ('sparse friend slot', slot, initial)
    print('Friend initial lookup: all five sparse slots, case folding and nonmatches PASS')


def silence(symbols, memory, directory, cpu):
    poll = next(symbols[name] for name in symbols if name.endswith('_net_poll'))
    recv = next(symbols[name] for name in symbols if name.endswith('_net_recv'))
    for line, overflow, expected in (('PING :ok', 0, 0), ('', 0, 9000), ('partial', 1, 9000)):
        sample = bytearray(memory)
        string(sample, symbols['_rx_line'], line)
        for name, value in (('_rx_pos', len(line)), ('_server_silence_frames', 9000)):
            sample[symbols[name]:symbols[name] + 2] = value.to_bytes(2, 'little')
        sample[symbols['_rx_overflow']] = overflow
        jump(sample, poll, 0x4300)
        jump(sample, recv, 0x4310)
        jump(sample, symbols['_parse_irc_message'], 0x4330)
        extra = '''ld hl,4 ; SPXN_POLLIN from the pinned driver/spxn.h
    ret
    defs $4310-$,0
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld a,10
    ld (de),a
    ld hl,1
    ret
    defs $4330-$,0
    ld a,1
    ld ($4200),a
    ret
'''
        result = execute(sample, f"call {symbols['_spectranext_about_pump']}", extra, directory, cpu)
        abi(result)
        actual = int.from_bytes(result[symbols['_server_silence_frames']:symbols['_server_silence_frames'] + 2], 'little')
        assert actual == expected, ('ABOUT silence', line, overflow, actual,
                                    result[0x4200], result[symbols['_rx_pos']:symbols['_rx_pos'] + 2])
        assert result[0x4200] == bool(line and not overflow)
        assert result[symbols['_rx_pos']:symbols['_rx_pos'] + 2] == b'\0\0'
    print('Spectranext ABOUT: complete/empty/overflow lines, silence reset and parser dispatch PASS')


def capture(symbols, memory, folder, directory, cpu):
    for command, nick, text, saved in (
        ('PRIVMSG', 'me', 'hola me', b'hola me'),
        ('PRIVMSG', 'me', '\x01ACTION saluda a me\x01', b'saluda a me'),
        ('PRIVMSG', 'act', '\x01ACTION saluda\x01', None),
        ('PRIVMSG', 'version', '\x01VERSION\x01', None),
        ('NOTICE', 'me', '\x01ACTION saluda a me\x01', None),
    ):
        m = inbox_sample(symbols, memory)
        for name in ('_badge_flash_on', '_mention_beep'):
            m[symbols[name]] = 0xC9
        string(m, symbols['_irc_nick'], nick)
        string(m, symbols['_channels'], 'Server')
        string(m, symbols['_channels'] + 32, '#retro')
        m[symbols['_channels'] + 62] = 1
        m[symbols['_channel_count']] = 2
        m[symbols['_overlay_mode']] = 2
        m[symbols['_esx_handle']] = 0x42
        word(m, symbols['_cur_chan_ptr'], symbols['_channels'])
        string(m, 0x5000, f':Alice!u@host {command} #retro :{text}')
        extra = install(m, symbols, folder)
        result = execute(m, f"ld hl,$5000\ncall {symbols['_parse_irc_message']}", extra, directory, cpu, cycles=4000000)
        abi(result)
        assert entries(result, symbols) == ([formatted(saved)] if saved else []), (command, nick, text)
        if target_kind(symbols) == 'classic':
            assert result[symbols['_esx_handle']] == 0x42
        if 'next_overlay_page' in symbols:
            assert result[symbols['next_overlay_page']] == 17
    print('ABOUT parser to real Inbox: one normal/ACTION capture, no tag/NOTICE capture, DAT/page ownership and ABI PASS')


def about_wait(symbols, memory, directory, cpu):
    for active in (0, 1):
        m = bytearray(memory)
        m[symbols['_overlay_mode']] = 2
        m[symbols['_next_overlay_active']] = active
        jump(m, symbols['_frame_wait'], 0x4300)
        jump(m, symbols['uartRead'], 0x4320)
        jump(m, symbols['_net_pump_rx'], 0x4340)
        extra = '''ld a,1
    ld ($4200),a
    ret
    defs $4320-$,0
    ld hl,$5C78
    inc (hl)
    ld a,1
    ld ($4201),a
    or a
    ret
    defs $4340-$,0
    ld a,1
    ld ($4202),a
    ret
'''
        result = execute(m, f"call {symbols['_frame_wait_drain']}", extra, directory, cpu)
        abi(result)
        assert result[0x4200:0x4203] == b'\1\0\0', ('linked ABOUT frame wait touched RX', active)
    print('Next linked frame wait: ABOUT never reads UART or pumps RX, mapped/unmapped overlay and ABI PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--only', choices=('friends', 'silence', 'capture', 'wait'))
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    kind = target_kind(symbols)
    cpu = 'z80n' if kind == 'next' else 'z80'
    with tempfile.TemporaryDirectory(prefix='modal-audit-cpu-') as temporary:
        directory = Path(temporary)
        if args.only in (None, 'friends'):
            friends(symbols, memory, directory, cpu)
        if kind == 'spectranext' and args.only in (None, 'silence'):
            silence(symbols, memory, directory, cpu)
        if args.only in (None, 'capture'):
            capture(symbols, memory, args.folder, directory, cpu)
        if kind == 'next' and args.only in (None, 'wait'):
            about_wait(symbols, memory, directory, cpu)


if __name__ == '__main__':
    main()
