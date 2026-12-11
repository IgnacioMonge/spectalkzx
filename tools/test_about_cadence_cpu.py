"""Linked ABOUT scheduling and bounded Classic RX with an ideal CTS UART.

Serial byte spacing is timed in CPU cycles. Firmware, ULA contention and physical
CTS are not emulated; these checks measure CPU work, not hardware frame rate.
"""
import argparse
import json
from pathlib import Path

import z80

from test_about_entry_rx_cpu import AboutRun
from test_audit_fixes_cpu import load
from test_classic_earth_ram_cpu import BankedEarth


class TimedAbout(AboutRun):
    def __init__(self, folder, spacing=304):
        self.ticks = self.slice_start = self.slice_budget = 0
        self.next_byte = 0
        self.spacing = spacing
        self.received = bytearray()
        super().__init__(folder, 'entry')
        self.run(b'')
        self.ticks = 0

    def now(self):
        return self.slice_start + self.slice_budget - self.machine.ticks_to_stop

    def input(self, port):
        if port == 0xFD3B and self.selector == 0xC7:
            return 0x80 if self.waiting and self.now() >= self.next_byte else 0
        value = super().input(port)
        if port == 0xFD3B and self.selector == 0xC6:
            self.received.append(value)
            self.next_byte = self.now() + self.spacing
        return value

    def step(self, budget):
        self.slice_start, self.slice_budget = self.ticks, budget
        self.machine.ticks_to_stop = budget
        self.machine.run()
        self.ticks = self.now()

    def call(self, name, argument=0):
        machine = self.machine
        machine.pc, machine.sp = self.s[name], 0xFF56
        machine.ix, machine.iy, machine.hl = 0x1234, 0x5678, argument
        self.word(machine.sp, 0x1000)
        before = self.ticks
        for _ in range(10000):
            address = machine.pc
            if address == 0x1000:
                assert (machine.sp, machine.ix, machine.iy) == (0xFF58, 0x1234, 0x5678)
                assert not machine.iff1, 'DI contract changed'
                return self.ticks - before
            if address in self.hooks:
                self.hooks[address]()
                machine.pc = self.word(machine.sp)
                machine.sp += 2
            elif address in self.observe:
                if address == self.s['_parse_irc_message']:
                    self.parsed.append(self.text(machine.hl))
                else:
                    self.arrive('entry')
                machine.clear_breakpoint(address)
                self.step(1)
                machine.set_breakpoint(address)
            else:
                self.step(1000000)
        raise AssertionError(('CPU budget exhausted', name, hex(machine.pc)))


def poll_variant(run, budget, first, gap):
    """Only immediate operands change; execute the linked pump and parser."""
    start = run.s['_about_pump']
    assert bytes(run.m[start:start + 4:2]) == b'\x06\x0e'
    assert run.m[run.s['ap_continue']] == 0x0E
    run.m[start + 1], run.m[start + 3] = budget, first
    run.m[run.s['ap_continue'] + 1] = gap


def pump_cases(folder):
    current = TimedAbout(folder)
    start = current.s['_about_pump']
    assert bytes(current.m[start:start + 4]) == b'\x06\x60\x0e\x01'
    assert bytes(current.m[current.s['ap_continue']:current.s['ap_continue'] + 2]) == b'\x0e\x04'
    results = {}
    for name, params in [('old', (224, 64, 64)), ('short-gap', (224, 1, 4)),
                         ('budget-64', (64, 1, 4)), ('budget-96', (96, 1, 4))]:
        idle = TimedAbout(folder)
        poll_variant(idle, *params)
        idle_ticks = idle.call('_about_pump')
        burst = TimedAbout(folder)
        poll_variant(burst, *params)
        burst.waiting.extend(b'x' * 510)
        burst_ticks = burst.call('_about_pump')
        assert len(burst.received) == params[0], (name, len(burst.received))
        results[name] = dict(idle_tstates=idle_ticks, burst_tstates=burst_ticks,
                             bytes_per_slice=len(burst.received))

        # Long valid, overlong and fragmented lines, with PING after each.
        for spacing in (304, 600, 2000):
            run = TimedAbout(folder, spacing)
            poll_variant(run, *params)
            long_line = b':p!u@h PRIVMSG #room :' + b'x' * 460
            wire = long_line + b'\r\nPING :one\r\n' + b'x' * 520 + b'\r\nPING :two\r\n'
            run.waiting.extend(wire)
            for _ in range(2000):
                run.call('_about_pump')
                if not run.waiting:
                    break
                run.ticks += 69888  # CTS holds unread data between passes.
            assert not run.waiting, (name, spacing)
            assert run.received == wire, (name, spacing, 'transport bytes')
            assert run.parsed == [long_line, b'PING :one', b'PING :two']
            assert run.sent == b'PONG irc.test :one\r\nPONG irc.test :two\r\n'
            assert run.word(run.s['_rx_pos']) == 0 and not run.m[run.s['_rx_overflow']]
    assert results['budget-96']['idle_tstates'] < results['old']['idle_tstates'] / 10
    assert results['budget-96']['burst_tstates'] < results['old']['burst_tstates'] / 2
    return results


def scheduler(folder, expected_order):
    """Execute the actual compiled main segment from read_key to overlay exit.

    Stub callees here to isolate ordering/gating; other suites execute rendering,
    parser and exits. IX points to a zeroed main-local frame, as in the compiler.
    """
    result = None
    for key in (0, 3, ord('n'), ord('N'), ord('x')):
        for last, now in ((0, 1), (0, 2), (254, 0), (255, 0), (250, 4)):
            s, memory = load(folder)
            cpu = z80.Z80Machine()
            cpu.memory[:] = memory
            m = cpu.memory
            call_key = b'\xcd' + s['_read_key'].to_bytes(2, 'little')
            start = bytes(m).find(call_key, s['_main'])
            stop_code = b'\x3a' + s['_channel_context_pending'].to_bytes(2, 'little')
            stop = bytes(m).find(stop_code, start)
            assert s['_main'] < start < stop
            anim = next(v for n, v in s.items() if n.startswith('_main_about_anim_last_'))
            m[anim], m[s['_last_frames_lo']] = last, now
            m[s['_overlay_mode']] = 2
            m[s['_connection_state']] = 3
            m[0xFF60:0xFF90] = bytes(48)
            cpu.pc, cpu.sp, cpu.ix = start, 0xFF50, 0xFF80
            events = []
            def ret():
                cpu.pc = int.from_bytes(m[cpu.sp:cpu.sp + 2], 'little')
                cpu.sp += 2
            def tick():
                assert cpu.l == 2
                record('draw')
            def record(event):
                events.append(event)
                # These void callees may destroy all caller-saved registers.
                cpu.af, cpu.bc, cpu.de, cpu.hl = 0xA55A, 0x1234, 0x5678, 0x9ABC
            def read_key():
                cpu.l = key
            callbacks = {s['_read_key']: read_key,
                         s['_key_click']: lambda: None,
                         s['_cursor_show']: lambda: None,
                         s['_about_pump']: lambda: record('pump'),
                         s['_overlay_call_timed']: tick,
                         s['_overlay_call']: lambda: record('draw' if cpu.l == 2 else 'close'),
                         s['_overlay_exec']: lambda: events.append('open'),
                         s['_overlay_exit_full']: lambda: events.append('exit')}
            for address in callbacks.keys() | {stop}:
                cpu.set_breakpoint(address)
            for _ in range(1000):
                if cpu.pc == stop:
                    break
                if cpu.pc in callbacks:
                    callbacks[cpu.pc]()
                    ret()
                else:
                    cpu.ticks_to_stop = 10000
                    cpu.run()
            assert cpu.pc == stop, ('scheduler stuck', hex(cpu.pc))
            due = not key and (now - last) % 256 >= 2
            assert ('draw' in events) == due, (key, last, now, events)
            assert m[anim] == (now if due else last)
            assert events.count('pump') == 1
            if due:
                assert events == expected_order, events
                result = events
            if key in (ord('n'), ord('N')):
                assert events == ['pump', 'close', 'open'], events
            elif key:
                assert events == ['pump', 'close', 'exit'], events
    return result


def ei_parser_probe(folder, receive_only=False):
    """Try Gemini's exact whole-pump EI wrapper on a real 128K Inbox mention.

    Fail at the first unsafe paging OUT, before inventing any ROM IRQ effects.
    BankedEarth already checks this invariant for normal banked playback.
    """
    run = BankedEarth(folder, True)
    run.open()
    run.waiting.extend(b':peer!u@h PRIVMSG #room :hello self\r\n')
    address = 0x1800
    code = (b'\xfd\xe5\xfd\x21\x3a\x5c\xfb\xcd' +
            run.s['_about_pump'].to_bytes(2, 'little') + b'\xf3\xfd\xe1\xc9')
    run.m[address:address + len(code)] = code
    run.s['_ei_probe'] = address
    if receive_only:
        # Explore the adaptation separately: DI before entering the real parser.
        parser = run.s['_parse_irc_message'].to_bytes(2, 'little')
        call = bytes(run.m).find(b'\xcd' + parser, run.s['ap_line'], run.s['ap_continue'])
        assert call >= 0
        run.m[call + 1:call + 3] = b'\x20\x18'
        run.m[0x1820:0x1824] = b'\xf3\xc3' + parser
    try:
        run.call('_ei_probe')
    except AssertionError as error:
        assert not receive_only, str(error)
        assert str(error) == 'paging outside DI', str(error)
        return 'whole-pump EI reaches 128K paging with interrupts enabled'
    if receive_only:
        assert run.parsed == [b':peer!u@h PRIVMSG #room :hello self']
        assert run.m[run.s['_inbox'] + 2] == 1
        return 'receive-only EI preserves the 128K paging invariant; IRQ timing not tested'
    raise AssertionError('EI probe no longer reproduces unsafe paging; reassess candidate')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    report = {'pump': pump_cases(args.folder),
              'scheduler': scheduler(args.folder, ['draw', 'pump']),
              'ei_parser': ei_parser_probe(args.folder),
              'ei_receive_only': ei_parser_probe(args.folder, True)}
    if args.baseline:
        report['baseline_scheduler'] = scheduler(args.baseline, ['pump', 'draw'])
    print(json.dumps(report, indent=2))
    print('PASS: bounded serial RX, exact IRC/PONG, compiled scheduler/wrap/keys; HW PENDING')


if __name__ == '__main__':
    main()
