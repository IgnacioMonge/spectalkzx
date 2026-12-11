"""Run linked ABOUT loading/rendering with IRC arriving at storage boundaries.

Storage/ROM, UART/keyboard and unrelated UI effects are simulated. Entry,
loading, rendering, line readers, parser and PONG sender execute; PRIVMSG
handling runs normally. This does not prove hardware CTS.
"""
import argparse
from collections import deque
from pathlib import Path

import z80

from test_audit_fixes_cpu import load
from test_autologin_cpu import target_kind
from test_theme_cpu import ALTO, LEGACY


class AboutRun:
    def __init__(self, folder, stage, prefix=b'', queued=b'', failure=''):
        self.s, memory = load(folder)
        self.kind = target_kind(self.s)
        assert self.kind in ('classic', 'spectranext')
        self.machine = z80.Z80Machine()
        self.machine.memory[:] = memory
        self.m = self.machine.memory
        self.stage, self.failure = stage, failure
        self.waiting = deque()
        self.parsed, self.sent, self.reads = [], bytearray(), []
        self.selector = 0
        self.files = {1: (folder / 'SPECTALK.OVL').read_bytes(),
                      2: (folder / 'SPECTALK.DAT').read_bytes()}
        self.offsets = {1: 0, 2: 0}
        self.hooks = {}
        for name, handler in (
            ('_esx_fopen', self.open_file), ('_esx_fopen_update', self.open_file),
            ('_esx_fcreate', self.open_file), ('_esx_fwrite', self.write_file),
            ('_ovl_open', self.open_atlas),
            ('_dat_open', self.open_dat), ('_esx_fread', self.read_file),
            ('_esx_fseek_set', self.seek), ('_esx_fclose', self.close),
            ('_spxn_rom_hlcall', self.socket),
        ):
            if name in self.s:
                self.hooks[self.s[name]] = handler
        for name in ('_ui_err', '_clear_main',
                     '_notif_clear', '_redraw_input_full', '_draw_status_bar_real'):
            self.hooks[self.s[name]] = lambda: None
        if self.kind == 'spectranext':
            for address in (0x3FF9, 0x007C, 0x3E36):
                self.hooks[address] = lambda: None
            self.hooks[0x3E9F] = self.reserve
        self.machine.set_input_callback(self.input)
        self.machine.set_output_callback(self.output)
        self.observe = {self.s['_parse_irc_message'], self.s['_overlay_exec']}
        for address in self.hooks.keys() | self.observe | {0x1000}:
            self.machine.set_breakpoint(address)
        for name, value in (('_connection_state', 3), ('_current_theme', 1),
                            ('_channel_count', 1), ('_uart_drain_limit', 32)):
            self.m[self.s[name]] = value
        for name, value in (('_irc_server', 'irc.test'), ('_irc_nick', 'self'),
                            ('_channels', 'Server')):
            self.put_string(self.s[name], value.encode())
        channel = self.s['_channels'] + 32
        self.put_string(channel, b'#room')
        self.m[channel + 30] = 1
        self.m[self.s['_channel_count']] = 2
        self.m[self.s['_current_channel_idx']] = 1
        self.word(self.s['_cur_chan_ptr'], channel)
        self.m[self.s['_inbox_flags']] = 1
        self.files[3] = bytearray(845)
        self.offsets[3] = 0
        self.m[self.s['_theme_attrs']:self.s['_theme_attrs'] + 20] = LEGACY[0][:20]
        start, end = self.s['font_lut'], self.s.get('_bpe_dict_end', self.s['bpe_dict'] + 222)
        self.m[start:end] = self.files[2][:end - start]
        self.m[self.s['_rx_line']:self.s['_rx_line'] + len(prefix)] = prefix
        self.word(self.s['_rx_pos'], len(prefix))
        base = self.s['_ring_buffer']
        self.m[base:base + len(queued)] = queued
        self.word(self.s['_rb_head'], len(queued))
        if self.kind == 'spectranext':
            self.m[self.s.get('_net_state', self.s.get('_net_open'))] = 1
            self.m[self.s['_net_fd']] = 7

    def word(self, address, value=None):
        if value is None:
            return int.from_bytes(self.m[address:address + 2], 'little')
        self.m[address:address + 2] = value.to_bytes(2, 'little')

    def text(self, address):
        data = bytes(self.m[address:])
        return data[:data.index(0)]

    def put_string(self, address, data):
        self.m[address:address + len(data) + 1] = data + b'\0'

    def arrive(self, stage):
        if stage == self.stage:
            self.waiting.extend(self.arrival)
            self.stage = None

    def open_atlas(self):
        self.offsets[1] = 0
        self.m[self.s['_esx_handle']] = 0 if self.failure == 'open' else 1

    def open_dat(self):
        self.arrive('dat')
        self.offsets[2] = 0
        self.m[self.s['_esx_handle']] = 2

    def open_file(self):
        if self.text(self.machine.hl) == b'SPECTALK.OVL':
            self.open_atlas()
        elif self.text(self.machine.hl) == b'/SYS/SPTINBOX.DAT':
            self.offsets[3] = 0
            self.m[self.s['_esx_handle']] = 3
        else:
            assert self.text(self.machine.hl) == b'SPECTALK.DAT'
            self.open_dat()

    def write_file(self):
        handle = self.m[self.s['_esx_handle']]
        assert handle == 3
        offset = self.offsets[handle]
        count = self.word(self.s['_esx_count'])
        address = self.word(self.s['_esx_buf'])
        assert offset + count <= 845
        self.files[handle][offset:offset + count] = self.m[address:address + count]
        self.offsets[handle] += count
        self.word(self.s['_esx_result'], count)
        self.machine.bc = self.machine.hl = count

    def close(self):
        self.machine.hl = 0

    def seek(self):
        self.offsets[self.m[self.s['_esx_handle']]] = self.machine.hl
        self.machine.hl = 1

    def read_file(self):
        handle = self.m[self.s['_esx_handle']]
        self.arrive('atlas' if handle == 1 else 'dat')
        offset = self.offsets[handle]
        count = self.word(self.s['_esx_count'])
        address = self.word(self.s['_esx_buf'])
        assert address >= 0x4000, 'ROM READ destination must be ordinary RAM'
        data = self.files[handle][offset:offset + count]
        if self.failure == ('atlas-read' if handle == 1 else 'dat-read'):
            data = data[:max(0, len(data) - 1)]
        self.m[address:address + len(data)] = data
        self.offsets[handle] += len(data)
        self.word(self.s['_esx_result'], len(data))
        self.machine.bc = self.machine.hl = len(data)
        self.reads.append((handle, offset, len(data)))

    def reserve(self):
        self.machine.a = 0xB1
        self.machine.f &= ~1

    def socket(self):
        regs = self.s['_spxn_regs']
        command = self.machine.l
        self.machine.hl = 0
        if command == 0x24:  # POLLFD
            self.word(regs + 1, 4 if self.waiting else 0)
            self.machine.hl = 0 if self.waiting else 0x40  # ROM_ZERO, raw F
        elif command == 0x15:  # RECV
            count, address = self.word(regs + 1), self.word(regs + 3)
            data = bytes(self.waiting.popleft() for _ in range(min(count, len(self.waiting))))
            self.m[address:address + len(data)] = data
            self.word(regs + 1, len(data))
        else:
            assert command == 0x12, ('unexpected ROM socket call', command)
            count, address = self.word(regs + 1), self.word(regs + 3)
            self.sent.extend(self.m[address:address + count])

    def input(self, port):
        if port & 0xFF == 0xFE:
            return 0xFF  # No keyboard key held during normal-parser recovery.
        assert port == 0xFD3B, hex(port)
        if self.selector == 0xC7:
            return 0x80 if self.waiting else 0
        assert self.selector == 0xC6 and self.waiting
        return self.waiting.popleft()

    def output(self, port, value):
        if port == 0xFC3B:
            self.selector = value
        elif port == 0xFD3B:
            assert self.selector == 0xC6
            self.sent.append(value)
        else:
            assert port & 0xFF in (0xFE, 0xFB), hex(port)

    def call(self, name, argument=0):
        machine = self.machine
        machine.pc, machine.sp = self.s[name], 0xFF56
        machine.ix, machine.iy, machine.hl = 0x1234, 0x5678, argument
        self.word(machine.sp, 0x1000)
        for _ in range(10000):
            if machine.pc == 0x1000:
                assert (machine.sp, machine.ix, machine.iy) == (0xFF58, 0x1234, 0x5678), (name, 'SP/IX/IY changed', hex(machine.sp), hex(machine.ix), hex(machine.iy))
                assert not machine.iff1, 'DI contract changed'
                return
            if machine.pc in self.hooks:
                self.hooks[machine.pc]()
                machine.pc = self.word(machine.sp)
                machine.sp += 2
            elif machine.pc in self.observe:
                address = machine.pc
                if address == self.s['_parse_irc_message']:
                    self.parsed.append(self.text(machine.hl))
                else:
                    self.arrive('entry')
                machine.clear_breakpoint(address)
                machine.ticks_to_stop = 1
                machine.run()
                machine.set_breakpoint(address)
            else:
                machine.ticks_to_stop = 1000000
                machine.run()
        raise AssertionError(f'CPU did not return from {name}: {machine.pc:04x}')

    def run(self, arrival):
        self.arrival = arrival
        self.call('_sys_about')
        assert self.stage is None, 'arrival boundary was not reached'
        for _ in range(len(arrival) + 100):
            if not self.waiting and self.word(self.s['_rb_head']) == self.word(self.s['_rb_tail']):
                break
            self.call('_about_pump' if self.m[self.s['_overlay_mode']] == 2 else '_process_irc_data')
        assert not self.waiting, 'transport was not consumed'
        assert self.word(self.s['_rb_head']) == self.word(self.s['_rb_tail']), 'queued input remained'
        assert self.word(self.s['_rx_pos']) == 0 and not self.m[self.s['_rx_overflow']], 'partial input remained'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    queued = b'PING :queued\r\n'
    message = b':peer!u@host PRIVMSG #room :message during ABOUT'
    header = b':peer!u@host PRIVMSG #room :'
    long_message = header + b'x' * (510 - len(header))
    assert len(long_message) == 510
    cases = 0
    for line in (message, b'PING :split', long_message):
        wire = line + b'\r\n'
        for cut in sorted({0, 1, 4, len(line), len(line) + 1, len(wire)}):
            for stage in ('entry', 'atlas', 'dat'):
                for in_line in (False, True):
                    if in_line and cut == len(wire):
                        continue
                    run = (AboutRun(args.folder, stage, prefix=wire[:cut].replace(b'\r', b''))
                           if in_line else AboutRun(args.folder, stage, queued=queued + wire[:cut]))
                    arrival = wire[cut:] + b'PING :arrived\r\n'
                    run.run(arrival)
                    expected_lines = ([] if in_line else [b'PING :queued']) + [line, b'PING :arrived']
                    assert run.parsed == expected_lines, (stage, cut, in_line, run.parsed)
                    expected = b'' if in_line else b'PONG irc.test :queued\r\n'
                    if line.startswith(b'PING'):
                        expected += b'PONG irc.test :split\r\n'
                    assert run.sent == expected + b'PONG irc.test :arrived\r\n', (stage, cut, run.sent)
                    cases += 1
    for failure in ('open', 'atlas-read', 'dat-read'):
        run = AboutRun(args.folder, 'entry', prefix=b'PING :par', failure=failure)
        run.run(b'tial\r\n' + message + b'\r\n')
        assert run.parsed == [b'PING :partial', message], (failure, run.parsed)
        assert run.sent == b'PONG irc.test :partial\r\n'
        cases += 1
    burst = [message + str(i).encode() for i in range(80)]
    burst[::8] = [b'PING :burst' + str(i).encode() for i in range(10)]
    run = AboutRun(args.folder, 'entry')
    run.run(b'\r\n'.join(burst) + b'\r\n')
    assert run.parsed == burst, 'burst lost, duplicated or reordered messages'
    assert run.sent == b''.join(b'PONG irc.test :' + line[6:] + b'\r\n' for line in burst if line.startswith(b'PING :'))
    cases += 1
    run = AboutRun(args.folder, 'entry')
    run.m[run.s['_rx_overflow']] = 1
    run.run(b'damaged tail\r\nPING :recovered\r\n')
    assert run.parsed == [b'PING :recovered']
    assert run.sent == b'PONG irc.test :recovered\r\n'
    cases += 1
    run = AboutRun(args.folder, 'entry')
    run.run(b'')
    run.waiting.extend(b'PING')
    run.call('_about_pump')
    assert run.word(run.s['_rx_pos']) == 4
    run.call('_overlay_call', 1)
    run.call('_overlay_exit_full')
    run.waiting.extend(b' :at-exit\r\n')
    for _ in range(20):
        run.call('_process_irc_data')
    assert run.parsed == [b'PING :at-exit'] and run.sent == b'PONG irc.test :at-exit\r\n'
    cases += 1
    for mode in (0, 1, 3, 4, 5, 6, 7, 8):
        run = AboutRun(args.folder, 'entry', prefix=b'partial', queued=b'tail')
        run.m[run.s['_overlay_mode']] = mode
        run.call('_overlay_rx_release')
        assert run.word(run.s['_rx_pos']) == 0 and run.m[run.s['_rx_overflow']] == 1
        assert run.word(run.s['_rb_head']) == run.word(run.s['_rb_tail'])
        cases += 1
    if args.baseline:
        compared = []
        for theme, attributes in enumerate((*LEGACY, ALTO), 1):
            if theme in (2, 4) and (args.folder / 'SPCTLK11.map').is_file():
                continue  # The line-only themes have their own exact-pixel gate.
            screens = []
            for folder in (args.baseline, args.folder):
                run = AboutRun(folder, 'entry')
                run.m[run.s['_current_theme']] = theme
                run.m[run.s['_theme_attrs']:run.s['_theme_attrs'] + 20] = attributes[:20]
                run.run(b'')
                screens.append(bytes(run.m[0x4000:0x5B00]))
            assert screens[0] == screens[1], ('ABOUT graphics changed', theme)
            compared.append(theme)
        print(f'Themes {compared}: identical baseline/candidate ULA pixels and attributes PASS')
    print(f'{run.kind}: {cases} linked ABOUT arrival/fragmentation cases; exact parser order, PONG bytes and SP/IX/IY PASS; HW PENDING')


if __name__ == '__main__':
    main()
