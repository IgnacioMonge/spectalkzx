"""Native Next ABOUT keeps RX while real Inbox/overlay code runs.

Only UI, UART hardware and MMU1 mapping are modeled; SP/IX/IY are checked.
"""
from pathlib import Path
from collections import deque
import argparse
import z80
from test_audit_fixes_cpu import load, string
from test_audit_report_cpu import fixture, word
from test_memory_map import asm_map


def run(folder, mention, limit):
    s, base = load(folder)
    assert '_next_uart_status' in s
    machine = z80.Z80Machine()
    m = fixture(s, base)
    m[0x43f0] = 0xc9  # UI stubs shared with fixture()
    m[0x43e0:0x43e4] = bytes.fromhex('e1c133e9')
    for name in ('_net_pump_rx', '_uart_drain_to_buffer',
                 '_ay_uart_send', '_net_send_string', '_net_send_line'):
        if name in s:
            m[s[name]:s[name] + 3] = base[s[name]:s[name] + 3]
    for name, value in (('_overlay_mode', 2), ('_uart_drain_limit', limit),
                        ('_inbox_flags', 1), ('next_overlay_page', 17),
                        ('_channel_count', 2), ('_current_channel_idx', 1)):
        m[s[name]] = value
    string(m, s['_irc_nick'], 'self')
    string(m, s['_channels'] + 32, '#room')
    m[s['_channels'] + 62] = 1
    word(m, s['_cur_chan_ptr'], s['_channels'] + 32)
    machine.memory[:] = m
    layout = asm_map()
    inbox_overlay = layout['MM_NEXT_OVL_PAGE_HI'] + 1
    inbox_data = layout['MM_NEXT_INBOX_PAGE']
    pages = {inbox_overlay: bytearray(8192), inbox_data: bytearray(8192), 255: bytearray(8192)}
    mapped = []
    atlas = (folder / 'SPECTALK.OVL').read_bytes()
    at = 8 + 9 * 4
    off = int.from_bytes(atlas[at:at + 2], 'little')
    size = int.from_bytes(atlas[at + 2:at + 4], 'little')
    payload = atlas[off:off + size]
    pages[inbox_overlay][:len(payload)] = payload
    pages[inbox_overlay][-2:] = len(payload).to_bytes(2, 'little')
    current = [255]
    selector = [0]
    line = b':peer!u@h PRIVMSG #room :hello ' + (b'self' if mention else b'world') + b'\r\n'
    ping = b'PING :after-mention\r\n'
    fifo = deque(line + ping)
    tx = bytearray()
    parsed = []

    def w(addr):
        return int.from_bytes(machine.memory[addr:addr + 2], 'little')

    def ret():
        machine.pc = w(machine.sp)
        machine.sp = machine.sp + 2 & 65535

    def inp(port):
        if port == 0x133b:
            return int(bool(fifo))
        if port == 0x143b:
            return fifo.popleft()
        if port == 0x253b:
            assert selector[0] == 0x51
            return current[0]
        raise AssertionError(('input', hex(port), hex(machine.pc)))

    def out(port, value):
        if port == 0x133b:
            tx.append(value)
        elif port == 0x243b:
            selector[0] = value
        else:
            raise AssertionError(('output', hex(port), value, hex(machine.pc)))
    machine.set_input_callback(inp)
    machine.set_output_callback(out)
    end = 0x1000
    mmu = s['next_mmu1_write']
    parse = s['_parse_irc_message']
    for at in (end, mmu, parse):
        machine.set_breakpoint(at)
    for _ in range(6):
        machine.sp = 0xff56
        machine.memory[0xff56:0xff58] = end.to_bytes(2, 'little')
        machine.pc = s['_about_pump']
        machine.ix = 0x1234
        machine.iy = 0x5678
        machine.ticks_to_stop = 2000000
        while machine.pc != end and machine.ticks_to_stop:
            machine.run()
            if machine.pc == mmu:
                # This CPU model lacks NEXTREG; emulate the MMU1 hardware write.
                page = machine.a
                mapped.append(page)
                pages[current[0]][:] = machine.memory[0x2000:0x4000]
                machine.memory[0x2000:0x4000] = pages.setdefault(page, bytearray(8192))
                current[0] = page
                ret()
            elif machine.pc == parse:
                addr = machine.hl
                data = bytes(machine.memory[addr:])
                parsed.append(data[:data.index(0)])
                machine.clear_breakpoint(parse)
                machine.run()
                machine.set_breakpoint(parse)
        assert machine.pc == end, hex(machine.pc)
        assert (machine.sp, machine.ix, machine.iy) == (0xff58, 0x1234, 0x5678)
    (head, tail) = (w(s['_rb_head']), w(s['_rb_tail']))
    ring = bytes(machine.memory[s['_ring_buffer'] + tail:s['_ring_buffer'] + head])
    assert parsed == [line.rstrip(b'\r\n'), ping.rstrip(b'\r\n')], parsed
    assert bytes(tx) == b'PONG irc.test :after-mention\r\n' and (not ring) and (not fifo)
    assert (inbox_overlay in mapped) == mention
    assert (inbox_data in mapped) == mention
    assert current[0] == 255
    assert machine.memory[s['next_overlay_page']] == 17
    print(f'Next ABOUT: mention={mention}, drain={limit}: exact PONG, empty ring/FIFO, MMU1 and SP/IX/IY restored')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    args = parser.parse_args()
    for (mention, limit) in ((False, 0), (True, 0), (True, 8)):
        run(args.folder, mention, limit)
