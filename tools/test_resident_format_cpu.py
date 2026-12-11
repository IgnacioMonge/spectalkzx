#!/usr/bin/env python3
"""Check resident field packing and the shared HH:MM writer in linked artifacts."""
import argparse
from pathlib import Path
import random
import tempfile

import z80

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import target_kind
from test_theme_cpu import execute


def status_format(s, memory, directory, cpu):
    contexts = [
        (1, '#retro', '+nt', 'Libera', 'irc.libera.chat', 1),
        (9, '#abcdefghijklmnopqrst', '+ntsi', 'Net12345678', 'irc.libera.chat', 1),
        (9, 'abcdefghijklmnopqrstu', '+ntsi', 'Net12345678', 'irc.libera.chat', 3),
        (0, 'Server', '', 'Libera', '', 1),
        (1, '#a', '+ntsi', '', 'irc..org', 1),
        (1, '#a', '', '', '1234567890123456789012345678901', 1),
    ]
    vectors = [(context, width) for context in contexts for width in range(-1, 65)]
    randomizer = random.Random(6011)
    for _ in range(128):
        vectors.append(((randomizer.choice((0, 1, 9)),
                         '#' + 'c' * randomizer.randrange(21),
                         randomizer.choice(('', '+n', '+ntsi')),
                         randomizer.choice(('', 'L', 'Net12345678')),
                         randomizer.choice(('', 'nodots', 'irc.a.org', 'one.dot', 'irc..org')),
                         randomizer.choice((1, 3))), randomizer.randrange(-1, 65)))
    for (index, channel, mode, network, server, flags), width in vectors:
        m = bytearray(memory)
        slot = s['_channels'] + index * 32
        string(m, slot, channel)
        string(m, slot + 22, mode)
        m[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = slot.to_bytes(2, 'little')
        m[s['_current_channel_idx']] = index
        string(m, s['_network_name'], network)
        string(m, s['_irc_server'], server)
        sources = [(address, bytes(m[address:address + length])) for address, length in
                   ((slot, 28), (s['_network_name'], 12), (s['_irc_server'], 32))]
        m[0x5000:0x5060] = bytes([0xA5]) * 96
        body = f'''    ld a,{flags}
    push af
    inc sp
    ld hl,{0x5001 + width}
    push hl
    ld hl,$5001
    push hl
    call {s['_sb_format_channel']}
    ld ($1900),hl
'''
        result = execute(m, body, directory, cpu)
        # Choose the first complete presentation that fits, dropping modes first.
        name = network if index == 0 and network else channel
        modes = '(' + mode + ')' if mode and not flags & 2 else ''
        host = network or server
        if not network and server.count('.') >= 2:
            host = server.split('.')[1][:11]
        suffix = '@' + host if index and (network or server) else ''
        available = max(width - 1, 0)
        choices = (name + modes + suffix, name + suffix, name)
        expected = next((choice for choice in choices if len(choice) <= available), name[:available])
        if width <= 1:
            expected = ''
        buffer = bytearray([0xA5]) * 96
        buffer[1:1 + len(expected)] = expected.encode()
        assert result[0x5000:0x5060] == buffer, (index, channel, mode, network, server, flags, width)
        assert int.from_bytes(result[0x1900:0x1902], 'little') == 0x5001 + len(expected)
        for address, before in sources:
            assert result[address:address + len(before)] == before, 'source was modified'
    print(f'Status field packing: {len(vectors)} vectors, exact bytes/pointer, query/modes/host priorities, clipping and guards PASS')


def status_line(s, memory, directory, cpu):
    m = bytearray(memory)
    channel = s['_channels']
    m[s['_cur_chan_ptr']:s['_cur_chan_ptr'] + 2] = channel.to_bytes(2, 'little')
    m[s['_connection_state']] = 3
    m[s['_channel_count']] = 1
    string(m, s['_irc_nick'], 'Iris')
    string(m, s['_irc_server'], 'irc.test.net')
    dest = 0x50F8
    for channel_name, host in (('', 'test'), ('Server', 'irc.test.net')):
        string(m, channel, channel_name)
        m[dest - 1:dest + 56] = bytes([0xA5]) * 57
        result = execute(m, f"    ld hl,{dest}\n    call {s['_sb_build_status']}\n", directory, cpu)
        text = f'[Iris] [{host}]'.ljust(54).encode()
        assert result[dest - 1:dest + 56] == bytes([0xA5]) + text + bytes([0, 0xA5])
    print('Status line: short/full hostname, padding across a page boundary, guards and ABI PASS')


def format_time(s, memory, directory, cpu):
    m = bytearray(memory)
    m[0x1FFF:0x3C21] = bytes([0xA5]) * (0x3C21 - 0x1FFF)
    m[s['_time_hour']] = m[s['_time_minute']] = 0
    body = f'''    ld hl,$2000
format_loop:
    call {s['_format_hhmm']}
    ld a,({s['_time_minute']})
    inc a
    cp 60
    jr c,format_minute
    xor a
    ld ({s['_time_minute']}),a
    ld a,({s['_time_hour']})
    inc a
    ld ({s['_time_hour']}),a
    cp 24
    jr nz,format_loop
    jr format_done
format_minute:
    ld ({s['_time_minute']}),a
    jr format_loop
format_done:
    ld ($1900),hl
'''
    result = execute(m, body, directory, cpu)
    expected = b''.join(f'{hour:02d}:{minute:02d}'.encode() for hour in range(24) for minute in range(60))
    assert result[0x2000:0x3C20] == expected
    assert result[0x1FFF] == result[0x3C20] == 0xA5, 'formatter wrote outside its five bytes'
    assert int.from_bytes(result[0x1900:0x1902], 'little') == 0x3C20
    print('HH:MM writer: all 1440 minute values, exact five-byte output/end pointer, guards and SP/IX/IY PASS')


def notification_center(symbols, image):
    machine = z80.Z80Machine()
    machine.set_memory_block(0, image)
    draw = symbols['_notif_draw']
    returned = 0x1000
    machine.set_breakpoint(draw)
    machine.set_breakpoint(returned)
    address = 0x50F1
    stack = 0xFF40
    for length in (*range(66), 127, 128, 254, 255, 256):
        for attr in (0, 0x47, 0xFF):
            machine.set_memory_block(address, b'x' * length + b'\0')
            frame = returned.to_bytes(2, 'little') + address.to_bytes(2, 'little') + bytes((attr, 0xA5))
            machine.set_memory_block(stack, frame)
            machine.pc, machine.sp = symbols['_notif_center'], stack
            machine.ix, machine.iy = 0x9876, 0x5C3A
            for expected in (draw, returned):
                machine.ticks_to_stop = 1_000_000
                while True:
                    event = machine.run()
                    assert not event & machine._TICKS_LIMIT_HIT, (length, attr, hex(machine.pc))
                    if event & machine._BREAKPOINT_HIT:
                        break
                assert machine.pc == expected, (length, attr, hex(machine.pc))
                if expected == draw:
                    col = max(0, 64 - length) // 2
                    args = bytes((col,)) + address.to_bytes(2, 'little') + bytes((attr,))
                    assert bytes(machine.memory[machine.sp + 2:machine.sp + 6]) == args, (length, attr)
                    machine.pc = int.from_bytes(machine.memory[machine.sp:machine.sp + 2], 'little')
                    machine.sp += 2
            assert (machine.sp, machine.ix, machine.iy) == (stack + 2, 0x9876, 0x5C3A)
            assert bytes(machine.memory[stack + 2:stack + 6]) == frame[2:]
    print('Centered notifications: 213 width/attribute combinations, original caller frame and SP/IX/IY PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    notification_center(symbols, memory)
    cpu = 'z80n' if target_kind(symbols) == 'next' else 'z80'
    with tempfile.TemporaryDirectory(prefix='resident-format-') as temporary:
        directory = Path(temporary)
        status_format(symbols, memory, directory, cpu)
        status_line(symbols, memory, directory, cpu)
        format_time(symbols, memory, directory, cpu)


if __name__ == '__main__':
    main()
