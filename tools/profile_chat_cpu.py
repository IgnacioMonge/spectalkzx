"""Profile linked Classic chat processing with an empty physical UART.

Queue one complete IRC line, execute process_irc_data and the main loop's
deferred_wrap_step/net_pump_rx sequence until its final newline (or an inline
short row). The deferred_steps field counts only deferred renderer calls.
The CLI uses real production routines. Cross-target tests can request a
render-only fixture with transport polling stubbed; it is not a timing profile.
T-states exclude ULA contention, interrupts, serial arrival
and unrelated main-loop work/waits. Phase times are inclusive and overlap.
Requires the z80 Python module and a matched map/TAP/DAT artifact directory.
"""
import argparse
from collections import defaultdict
import hashlib
from importlib.metadata import version
import json
from pathlib import Path

import z80

from test_audit_fixes_cpu import load, string
from test_autologin_cpu import target_kind
from test_theme_cpu import LEGACY


BUDGET = 20_000_000
PHASES = ('_process_irc_data', '_parse_irc_message', '_h_privmsg_notice',
          '_main_print_time_prefix', '_set_nick_color', '_main_puts2',
          '_main_puts', '_main_putc', '_print_str64_char', 'plf_regs',
          '_main_clear_indent6', '_main_newline', '_st_stristr',
          '_find_channel', '_deferred_wrap_start', '_deferred_wrap_step',
          '_scroll_main_zone', '_net_pump_rx')
CALLEE_ARGUMENT_BYTES = {'_main_puts2': 4, '_st_stristr': 4}


def calibrate():
    # NOP; CALL (NOP; RET); LD HL,nn = 4+17+4+10+10 = 45 T.
    for instrumented in (False, True):
        cpu = z80.Z80Machine()
        cpu.memory[0x1000:0x1007] = bytes.fromhex('00cd1010213412')
        cpu.memory[0x1010:0x1012] = bytes.fromhex('00c9')
        cpu.pc, cpu.sp, cpu.ticks_to_stop = 0x1000, 0xFF58, 1000
        cpu.set_breakpoint(0x1007)
        if instrumented:
            cpu.set_breakpoint(0x1001)
            cpu.set_breakpoint(0x1010)
        while cpu.pc != 0x1007:
            cpu.run()
            if cpu.pc != 0x1007:
                cpu.step_over_breakpoint()
        assert 1000 - cpu.ticks_to_stop == 45


class Profile:
    def __init__(self, folder, nickname, length, scroll, timestamp, instrumented, *, render_only=False):
        self.s, memory = load(folder)
        assert render_only or target_kind(self.s) == 'classic', 'This profile models Classic only'
        self.cpu = z80.Z80Machine()
        self.cpu.memory[:] = memory
        self.m = self.cpu.memory
        self.selector = 0
        self.cpu.set_input_callback(self.input)
        self.cpu.set_output_callback(self.output)
        self.cpu.ticks_to_stop = BUDGET
        self.entries = {self.s[name]: name for name in PHASES} if instrumented else {}
        self.frames = []
        self.stats = defaultdict(lambda: {'calls': 0, 'tstates': 0})
        for address in (*self.entries, 0x1000):
            self.cpu.set_breakpoint(address)
        self.m[0x4000:0x5800] = bytes((i * 13 + 7) & 255 for i in range(6144))
        self.m[0x5800:0x5B00] = bytes([7]) * 768
        start, end = self.s['font_lut'], self.s['_bpe_dict_end']
        self.m[start:end] = (folder / 'SPECTALK.DAT').read_bytes()[:end - start]
        self.m[self.s['_theme_attrs']:self.s['_theme_attrs'] + 20] = LEGACY[0][:20]
        for name, value in (('_connection_state', 3), ('_current_theme', 1),
                            ('_channel_count', 2), ('_current_channel_idx', 1),
                            ('_main_line', 19 if scroll else 3), ('_nick_color_mode', 1),
                            ('_uart_drain_limit', 32), ('_time_hour', 12), ('_time_minute', 34),
                            ('_show_timestamps', {'off': 0, 'always': 1, 'same': 2, 'changed': 2}[timestamp]),
                            ('_last_ts_hour', 12), ('_last_ts_minute', 33 if timestamp == 'changed' else 34)):
            self.m[self.s[name]] = value
        for name, value in (('_irc_server', 'irc.test'), ('_irc_nick', 'self'), ('_channels', 'Server')):
            string(self.m, self.s[name], value)
        channel = self.s['_channels'] + 32
        string(self.m, channel, '#room')
        self.m[channel + 30] = 1
        self.word(self.s['_cur_chan_ptr'], channel)
        body = ('ordinary chat text ' * 20)[:length]
        wire = f':{nickname}!u@host PRIVMSG #room :{body}\r\n'.encode()
        self.m[self.s['_ring_buffer']:self.s['_ring_buffer'] + len(wire)] = wire
        self.word(self.s['_rb_head'], len(wire))
        self.typed = b'partially typed message\0'.ljust(128, b'\xA5')
        self.m[self.s['_line_buffer']:self.s['_line_buffer'] + 128] = self.typed
        self.wire_bytes = len(wire)
        self.render_only = render_only
        if render_only:
            # Cross-target renderer comparisons omit transport polling only.
            self.m[self.s['_net_pump_rx']] = 0xC9

    def word(self, address, value=None):
        if value is None:
            return int.from_bytes(self.m[address:address + 2], 'little')
        self.m[address:address + 2] = value.to_bytes(2, 'little')

    def input(self, port):
        if port & 255 == 0xFE:
            return 0xFF  # No key held.
        assert port == 0xFD3B and self.selector == 0xC7, ('unexpected input', hex(port), self.selector)
        return 0  # UART has no additional bytes.

    def output(self, port, value):
        if port == 0xFC3B:
            self.selector = value
        else:
            assert port & 255 == 0xFE, ('unexpected output', hex(port), value)

    def call(self, name):
        cpu = self.cpu
        cpu.pc, cpu.sp, cpu.ix, cpu.iy = self.s[name], 0xFF56, 0x1234, 0x5678
        self.word(cpu.sp, 0x1000)
        for _ in range(100000):
            address, now = cpu.pc, BUDGET - cpu.ticks_to_stop
            while self.frames and self.frames[-1][1:3] == (address, cpu.sp):
                phase, _, _, started = self.frames.pop()
                self.stats[phase]['tstates'] += now - started
            if address not in self.entries and address != 0x1000 and not any(f[1] == address for f in self.frames):
                cpu.clear_breakpoint(address)
            if address == 0x1000:
                assert not self.frames
                assert (cpu.sp, cpu.ix, cpu.iy, cpu.iff1) == (0xFF58, 0x1234, 0x5678, 0)
                return
            if address in self.entries:
                phase, return_to = self.entries[address], self.word(cpu.sp)
                self.stats[phase]['calls'] += 1
                self.frames.append((phase, return_to,
                                    cpu.sp + 2 + CALLEE_ARGUMENT_BYTES.get(phase, 0), now))
                cpu.set_breakpoint(return_to)
            cpu.step_over_breakpoint()
            events = cpu.run()
            assert not events & cpu._TICKS_LIMIT_HIT, ('budget exhausted', name)
        raise AssertionError(('did not return', name, hex(cpu.pc)))

    def run(self):
        assert not self.render_only, 'Timing requires the real Classic transport path'
        before = bytes(self.m[0x4000:0x5B00])
        self.call('_process_irc_data')
        rows = 0
        while self.m[self.s['_deferred_wrap_active']]:
            self.call('_deferred_wrap_step')
            self.call('_net_pump_rx')
            rows += 1
            assert rows < 16
        assert self.word(self.s['_rb_head']) == self.word(self.s['_rb_tail'])
        assert self.word(self.s['_rx_pos']) == 0 and not self.m[self.s['_rx_overflow']]
        assert bytes(self.m[self.s['_line_buffer']:self.s['_line_buffer'] + 128]) == self.typed
        assert bytes(self.m[0x4000:0x5B00]) != before, 'message did not render'
        return {'tstates': BUDGET - self.cpu.ticks_to_stop, 'deferred_steps': rows,
                'wire_bytes': self.wire_bytes, 'phases': dict(self.stats),
                'screen_sha256': hashlib.sha256(self.m[0x4000:0x5B00]).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    calibrate()
    results = []
    for nickname in ('peer', 'marta'):
        for length in (24, 180):
            for scroll in (False, True):
                for timestamp in ('off', 'always', 'same', 'changed'):
                    observed = Profile(args.folder, nickname, length, scroll, timestamp, True)
                    plain = Profile(args.folder, nickname, length, scroll, timestamp, False)
                    result, control = observed.run(), plain.run()
                    assert result['tstates'] == control['tstates'], 'instrumentation changed timing'
                    assert bytes(observed.m) == bytes(plain.m), 'instrumentation changed memory'
                    result.update(nick=nickname, body_bytes=length, scroll=scroll, timestamp=timestamp)
                    results.append(result)
                    print(nickname, length, scroll, timestamp, result['tstates'], flush=True)
    evidence = {'scope': __doc__, 'z80_version': version('z80'), 'calibration_tstates': 45,
                'artifacts': {name: hashlib.sha256((args.folder / name).read_bytes()).hexdigest()
                              for name in ('SpecTalkZX.map', 'SpecTalkZX.tap', 'SPECTALK.DAT', 'SPECTALK.OVL')},
                'cases': results}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, indent=2) + '\n')
    print('32 complete message paths; instrumented/plain T-states and memory identical; input preserved. HW PENDING')


if __name__ == '__main__':
    main()
