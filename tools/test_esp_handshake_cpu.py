"""Scripted ESP stream handshake in linked Classic/native Next code.

Only UART, keyboard and frame I/O are simulated. The linked backend, senders,
ring reader and response/prompt waiters execute unchanged. Firmware timing,
physical UART behaviour and cross-firmware compatibility are not established.

Documented ESP8266 ESP-AT 2.2 contract: CIPMODE=1 returns terminal OK;
CIPSEND then returns OK and >. No inter-command delay is specified there.
https://docs.espressif.com/projects/esp-at/en/release-v2.2.0.0_esp8266/AT_Command_Set/TCP-IP_AT_Commands.html
The earlier barriers still discard prior-command replies and are preserved.
"""
import argparse
from pathlib import Path

import z80

from test_audit_fixes_cpu import load


class Handshake:
    def __init__(self, folder, replies=None, fail_after=None, cancel=None):
        self.s, image = load(folder)
        self.cpu = z80.Z80Machine()
        self.cpu.memory[:] = image
        self.m = self.cpu.memory
        self.frames = 0
        self.events = []
        self.commands = []
        self.sent = bytearray()
        self.command = bytearray()
        self.replies = replies or {}
        self.fail_after = fail_after
        self.cancel = cancel
        self.hooks = {
            self.s['_frame_wait_drain']: self.frame,
            self.s['_uart_drain_to_buffer']: self.drain,
            self.s['_in_inkey']: self.key,
            self.s['_ay_uart_send']: self.send,
        }
        for address in self.hooks.keys() | {0x1000}:
            self.cpu.set_breakpoint(address)
        for name in ('_uart_tx_failed', '_rx_overflow'):
            self.m[self.s[name]] = 0
        for name in ('_rx_pos', '_rx_last_len'):
            self.word(self.s[name], 0)
        self.word(self.s['_rb_head'], 2040)
        self.word(self.s['_rb_tail'], 2040)
        self.m[self.s['_connection_state']] = 1

    def word(self, address, value=None):
        if value is None:
            return int.from_bytes(self.m[address:address + 2], 'little')
        self.m[address:address + 2] = value.to_bytes(2, 'little')

    def queue(self, delay, payload):
        self.events.append((self.frames + delay, payload))
        self.events.sort(key=lambda item: item[0])

    def drain(self):
        while self.events and self.events[0][0] <= self.frames:
            _, payload = self.events.pop(0)
            for byte in payload:
                head = self.word(self.s['_rb_head'])
                following = (head + 1) & 2047
                assert following != self.word(self.s['_rb_tail']), 'fixture ring overflow'
                self.m[self.s['_ring_buffer'] + head] = byte
                self.word(self.s['_rb_head'], following)

    def frame(self):
        self.frames += 1
        self.drain()

    def key(self):
        self.cpu.hl = 3 if self.cancel and self.cancel(self) else 0

    def send(self):
        if self.m[self.s['_uart_tx_failed']]:
            self.cpu.af |= 1
            return
        if self.fail_after is not None and len(self.sent) == self.fail_after:
            self.m[self.s['_uart_tx_failed']] = 1
            self.cpu.af |= 1
            return
        self.cpu.af &= 0xFFFE
        byte = self.cpu.hl & 255
        self.sent.append(byte)
        self.command.append(byte)
        if byte == 10:
            command = bytes(self.command)
            self.command.clear()
            self.commands.append((self.frames, command))
            replies = self.replies(command, self) if callable(self.replies) else self.replies.get(command, [])
            for delay, payload in replies:
                self.queue(delay, payload)
            self.drain()

    def call(self, name, argument=0, parameters=b'', expected_state=1):
        self.cpu.pc, self.cpu.sp = self.s[name], 0xFF56 - len(parameters)
        self.m[self.cpu.sp + 2:0xFF58] = parameters
        self.cpu.hl, self.cpu.ix, self.cpu.iy = argument, 0x1234, 0x5678
        self.word(self.cpu.sp, 0x1000)
        for _ in range(20000):
            if self.cpu.pc == 0x1000:
                assert (self.cpu.sp, self.cpu.ix, self.cpu.iy) == (0xFF58, 0x1234, 0x5678), 'SP/IX/IY changed'
                assert self.m[self.s['_connection_state']] == expected_state, 'backend changed session state'
                return self.cpu.hl & 255
            if self.cpu.pc in self.hooks:
                cleanup = self.hooks[self.cpu.pc]() or 0
                self.cpu.pc = self.word(self.cpu.sp)
                self.cpu.sp += 2 + cleanup
            else:
                self.cpu.ticks_to_stop = 1000000
                self.cpu.run()
        raise AssertionError(('CPU did not return', name, hex(self.cpu.pc)))

    def queued(self):
        tail, head = self.word(self.s['_rb_tail']), self.word(self.s['_rb_head'])
        return bytes(self.m[self.s['_ring_buffer'] + i] for i in range(tail, head)) if tail <= head else bytes(
            self.m[self.s['_ring_buffer'] + i] for i in list(range(tail, 2048)) + list(range(head)))

    def captured(self):
        at = self.s['_rx_line']
        return bytes(self.m[at:at + 255]).split(b'\0', 1)[0]


MODE = b'AT+CIPMODE=1\r\n'
SEND = b'AT+CIPSEND\r\n'
FLOW_ON = b'AT+UART_CUR=115200,8,1,0,3\r\n'
FLOW_OFF = b'AT+UART_CUR=115200,8,1,0,0\r\n'
FLOW_QUERY = b'AT+UART_CUR?\r\n'


class InitHandshake(Handshake):
    """Execute ESP initialization; stub only board/UART controls, MMU1 reg, and reset pulse."""
    def __init__(self, folder, supported=True, overrides=None, cancel=None, baud=115200):
        super().__init__(folder, replies=self.reply, cancel=cancel)
        self.supported, self.overrides = supported, overrides or {}
        self.baud = baud
        self.flow, self.resets, self.enables, self.inits = False, 0, 0, 0
        self.esp_mode = 0
        self.reset_latches = []
        atlas = (folder / 'SPECTALK.OVL').read_bytes()
        assert atlas[:4] == b'STOA', 'invalid overlay atlas'
        offset = int.from_bytes(atlas[8 + 4 * 4:8 + 4 * 4 + 2], 'little')
        size = int.from_bytes(atlas[8 + 4 * 4 + 2:8 + 4 * 4 + 4], 'little')
        sp5 = atlas[offset:offset + size]
        self.sp5_page = bytearray(8192)
        self.sp5_page[:size] = sp5
        self.sp5_page[8190:8192] = size.to_bytes(2, 'little')
        self.orig_mmu1 = bytes(self.m[0x2000:0x4000])
        self.mmu1 = 0xFF
        self.m[self.s['_next_overlay_active']] = 0
        reset_addr = int.from_bytes(sp5[10:12], 'little')
        for address, hook in (
            (self.s['_ay_uart_init'], self.init),
            (self.s['_next_uart_flow_supported'], self.capability),
            (self.s['_next_uart_flow_enable'], self.enable),
            (self.s['_next_uart_flow_disable'], self.disable),
            (self.s['nextreg_read'], self.read_mmu1),
            (self.s['next_mmu1_write'], self.write_mmu1),
            (reset_addr, self.reset),
        ):
            self.hooks[address] = hook
            self.cpu.set_breakpoint(address)

    def reply(self, command, run):
        if command in self.overrides:
            response = self.overrides[command]
            return response(run) if callable(response) else response
        if command == b'AT+CIFSR\r\n':
            return [(1, b'+CIFSR:STAIP,"192.168.1.2"\r\n'), (2, b'OK\r\n')]
        if command in (FLOW_ON, FLOW_OFF):
            self.esp_mode = 3 if command == FLOW_ON else 0
        if command == FLOW_QUERY:
            return [(1, f'+UART_CUR:{self.baud},8,1,0,{self.esp_mode}\r\nOK\r\n'.encode())]
        return [(1, b'OK\r\n')]

    def init(self):
        assert not self.flow, 'reinitialized UART before disabling flow'
        self.inits += 1
        self.m[self.s['_uart_tx_failed']] = 0
        if self.resets:
            self.fail_after = None

    def capability(self):
        assert not self.flow, 'negotiation started with FPGA flow enabled'
        self.cpu.hl = int(self.supported)

    def enable(self):
        assert [cmd for _, cmd in self.commands[-2:]] == [FLOW_ON, FLOW_QUERY]
        assert self.esp_mode == 3
        self.flow = True
        self.enables += 1

    def disable(self):
        self.flow = False

    def read_mmu1(self):
        assert (self.cpu.af >> 8) == 0x51, 'unexpected nextreg_read'
        self.cpu.af = (self.mmu1 << 8) | (self.cpu.af & 0xFF)

    def write_mmu1(self):
        page = (self.cpu.af >> 8) & 0xFF
        assert page in (20, 0xFF), f'unexpected MMU1 page {page}'
        self.mmu1 = page
        self.m[0x2000:0x4000] = self.sp5_page if page == 20 else self.orig_mmu1

    def reset(self):
        assert not self.flow, 'reset entered with FPGA flow enabled'
        assert self.mmu1 == 20, 'reset entered with wrong MMU1 page'
        self.resets += 1
        self.reset_latches.append(self.m[self.s['_uart_tx_failed']])
        self.esp_mode = 0
        self.command.clear()
        self.events.clear()
        self.queue(1, b'ready\r\n')
        return 0


def flow_initialization(folder):
    for baud in (115200, 115273):
        run = InitHandshake(folder, baud=baud)
        assert run.call('_esp_init') == 1
        assert run.flow and run.enables == 1 and run.resets == 0
        assert FLOW_OFF not in [cmd for _, cmd in run.commands]
    for baud in (117000, '11527x'):
        run = InitHandshake(folder, baud=baud)
        assert run.call('_esp_init', expected_state=0) == 0
        assert not run.enables and run.resets == 2

    run = InitHandshake(folder, supported=False)
    assert run.call('_esp_init') == 1
    assert not run.flow and not run.enables and not run.resets
    assert not any(cmd.startswith(b'AT+UART_CUR=') for _, cmd in run.commands), 'unknown board negotiated flow'
    for reply in (b'ERROR\r\n', b'FAIL\r\n'):
        run = InitHandshake(folder, overrides={FLOW_ON: [(1, reply)], FLOW_OFF: [(1, reply)]})
        assert run.call('_esp_init') == 1, reply
        commands = [cmd for _, cmd in run.commands]
        assert commands.count(FLOW_ON) == 1 and FLOW_OFF not in commands
        assert commands[commands.index(FLOW_ON) + 1] == b'AT\r\n'
        assert not run.flow and not run.enables and not run.resets
    run = InitHandshake(folder, overrides={FLOW_ON: []}, baud=115273)
    assert run.call('_esp_init') == 1
    commands = [cmd for _, cmd in run.commands]
    assert commands.count(FLOW_ON) == commands.count(FLOW_OFF) == 1
    assert commands[commands.index(FLOW_OFF) + 1] == FLOW_QUERY
    assert not run.flow and not run.enables and not run.resets
    assert run.frames < 100, 'fallback exceeded bounded command waits'
    # Lost mode proof after a successful set must restore and confirm no-flow.
    def lose_proof(run):
        return [] if run.esp_mode == 3 else [(1, b'+UART_CUR:115200,8,1,0,0\r\nOK\r\n')]
    run = InitHandshake(folder, overrides={FLOW_QUERY: lose_proof})
    assert run.call('_esp_init') == 1
    assert not run.flow and not run.enables and FLOW_OFF in [cmd for _, cmd in run.commands]
    run = InitHandshake(folder, cancel=lambda run: run.flow)
    assert run.call('_esp_init', expected_state=0) == 0
    assert not run.flow and run.enables == 1 and not run.resets, 'BREAK left flow enabled or reset the ESP'
    # Failed restore exhausts exactly the existing two-reset recovery budget.
    run = InitHandshake(folder, overrides={FLOW_ON: [], FLOW_OFF: [(1, b'ERROR\r\n')]})
    assert run.call('_esp_init', expected_state=0) == 0
    assert not run.flow and not run.enables and run.resets == 2 and run.inits == 3
    assert run.frames < 150, 'reset recovery became unbounded'

    run = InitHandshake(folder, overrides={FLOW_ON: [(1, b'+INFO: NOT OK\r\n')]})
    assert run.call('_esp_init') == 1
    assert not run.enables and not run.resets
    assert [cmd for _, cmd in run.commands if cmd.startswith(b'AT+UART_CUR')] == [FLOW_ON, FLOW_OFF, FLOW_QUERY]

    def late_ack(run):
        run.esp_mode = 3
        return [(31, b'OK\r\n')]
    run = InitHandshake(folder, overrides={FLOW_ON: late_ack, FLOW_OFF: []})
    assert run.call('_esp_init', expected_state=0) == 0
    assert not run.enables and run.resets == 2
    assert [cmd for _, cmd in run.commands].count(FLOW_QUERY) == 3

    def fail_during_flow_set(run):
        if not run.resets:
            run.fail_after = len(run.sent) + 12
        return [(1, b'OK\r\n')]
    run = InitHandshake(folder, overrides={b'AT+CIPMUX=0\r\n': fail_during_flow_set})
    ready_latches = []

    def observe_ready():
        if any(frame == run.frames + 1 and payload == b'ready\r\n' for frame, payload in run.events):
            ready_latches.append(run.m[run.s['_uart_tx_failed']])
        run.frame()

    run.hooks[run.s['_frame_wait_drain']] = observe_ready
    assert run.call('_esp_init') == 1
    assert run.reset_latches == ready_latches == [1] and run.inits == 2 and run.enables == 1
    assert run.m[run.s['_uart_tx_failed']] == 0
    print(f'{folder}: 14 linked Next flow negotiation/fallback/recovery scripts PASS')


def successful(folder):
    results = {}
    for label, response in (
        ('immediate', [(0, b'\r\nOK\r\n')]),
        ('delayed', [(24, b'\r\nOK\r\n')]),
        ('fragmented', [(1, b'\r\nO'), (4, b'K\r'), (6, b'\n')]),
        ('multi-line', [(1, b'AT+CIPMODE=1\r\nnoise\r\nOK\r\n')]),
        ('last-frame', [(100, b'OK\r\n')]),
    ):
        run = Handshake(folder, {MODE: response, SEND: [(1, b'\r\nOK\r\n'), (3, b'>banner\r\n')]})
        assert run.call('_classic_net_start_stream') == 1, label
        assert [command for _, command in run.commands] == [MODE, SEND], (label, run.commands)
        mode_at, send_at = (frame for frame, _ in run.commands)
        assert send_at >= mode_at + max(delay for delay, _ in response), 'CIPSEND preceded complete CIPMODE reply'
        assert run.captured() == b'\r\nOK\r\n', (label, run.captured())
        assert run.queued() == b'banner\r\n', 'prompt waiter consumed stream data after >'
        assert run.frames == send_at + 3, 'prompt deadline shifted'
        results[label] = {'mode_frame': mode_at, 'send_frame': send_at, 'prompt_frame': run.frames}
    return results


def failures(folder):
    for reply in (b'ERROR\r\n', b'FAIL\r\n'):
        run = Handshake(folder, {MODE: [(1, reply)]})
        assert run.call('_classic_net_start_stream') == 2
        assert run.sent == MODE, 'failed CIPMODE sent CIPSEND'
    run = Handshake(folder)
    assert run.call('_classic_net_start_stream') == 2 and run.frames == 120
    run = Handshake(folder, {MODE: [(101, b'OK\r\n')]})
    assert run.call('_classic_net_start_stream') == 2 and run.frames == 120, 'late OK escaped the deadline'
    for reply in (b'ERROR\r\n', b'CLOSED\r\n', b':s 465 me :banned\r\n', b''):
        run = Handshake(folder, {MODE: [(1, b'OK\r\n')], SEND: [(1, reply)]})
        assert run.call('_classic_net_start_stream') == 3
        assert [command for _, command in run.commands] == [MODE, SEND]
        assert run.frames == run.commands[-1][0] + 250, 'prompt timeout changed'
        assert run.captured() == reply, 'prompt failure diagnostic lost'
    for predicate, expected in ((lambda run: bool(run.commands), 2),
                                (lambda run: len(run.commands) == 2, 3)):
        run = Handshake(folder, {MODE: [(1, b'OK\r\n')]}, cancel=predicate)
        assert run.call('_classic_net_start_stream') == expected
        assert len(run.commands) == (1 if expected == 2 else 2)
    for count, expected in ((5, 2), (len(MODE) + 5, 3)):
        run = Handshake(folder, {MODE: [(1, b'OK\r\n')]}, fail_after=count)
        assert run.call('_classic_net_start_stream') == expected
        assert run.sent == (MODE + SEND)[:count], 'partial TX retried or continued'
        assert run.m[run.s['_uart_tx_failed']] == 1


def guard_and_connect(folder):
    # This delayed previous OK must be discarded before sending CIPMODE.
    run = Handshake(folder, {MODE: [(3, b'ERROR\r\n')]})
    run.queue(1, b'OK\r\n')
    run.word(run.s['_rx_pos'], 2)
    run.m[run.s['_rx_line']:run.s['_rx_line'] + 2] = b'OL'
    assert run.call('_classic_net_start_stream') == 2
    assert run.sent == MODE and run.frames == 23, 'previous OK acknowledged CIPMODE'
    # CONNECT is an early result; its trailing OK still belongs to CIPSTART.
    for payload, expected in ((b'CONNECT\r\nOK\r\n', 1), (b'OK\r\nCONNECT\r\n', 1),
                              (b'DNS Fail\r\n', 3), (b'CLOSED\r\n', 4),
                              (b'connect fail\r\n', 4), (b'ERROR\r\n', 5)):
        run = Handshake(folder)
        run.queue(1, payload)
        assert run.call('_classic_wait_connect', 3) == expected, payload
        if payload.startswith(b'CONNECT'):
            assert run.queued() == b'OK\r\n', 'connect response ownership changed'
    run = Handshake(folder)
    run.queue(1, b'CON')
    run.queue(3, b'NECT\r\n')
    assert run.call('_classic_wait_connect', 3) == 1 and run.frames == 3
    run = Handshake(folder)
    assert run.call('_classic_wait_connect', 3) == 6 and run.frames == 3
    run = Handshake(folder, cancel=lambda run: True)
    assert run.call('_classic_wait_connect', 3) == 2 and run.frames == 1
    run = Handshake(folder)
    run.m[run.s['_uart_tx_failed']] = 1
    assert run.call('_classic_wait_connect', 3) == 5 and run.frames == 0


def connection_sequence(folder):
    for secure, protocol, port in ((0, b'TCP', b'6667'), (1, b'SSL', b'6697')):
        connect = b'AT+CIPSTART="' + protocol + b'","irc.test",' + port + b'\r\n'
        run = Handshake(folder, {connect: [(1, b'CONNECT\r\n'), (4, b'OK\r\n')],
                                 MODE: [(1, b'OK\r\n')], SEND: [(1, b'>')]})
        run.queue(4, b'OK\r\n')  # prior command, before CIPSTART's barrier
        run.m[0x1800:0x1809] = b'irc.test\0'
        run.m[0x1820:0x1825] = port + b'\0'
        parameters = bytes.fromhex('00182018') + bytes((secure,))
        assert run.call('_classic_net_connect', parameters=parameters) == 1
        assert run.call('_classic_net_start_stream') == 1
        assert [command for _, command in run.commands] == [connect, MODE, SEND]
        assert run.commands[0][0] == 20 and run.commands[1][0] == 41, 'a previous reply barrier changed'
        assert not run.queued(), 'reply tail escaped into the stream'


def check(folder):
    assert '_classic_net_start_stream' in load(folder)[0], 'Classic/native Next artifacts required'
    connection_sequence(folder)
    results = successful(folder)
    failures(folder)
    guard_and_connect(folder)
    if '_next_uart_flow_supported' in load(folder)[0]:
        flow_initialization(folder)
    print(f'{folder}: 30 linked ESP sequence/ownership/error/BREAK/TX/ring/ABI scripts PASS')
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    results = check(args.folder)
    if args.baseline:
        before = check(args.baseline)
        for name, result in results.items():
            assert result['mode_frame'] == before[name]['mode_frame'] == 20, 'pre-CIPMODE guard changed'
            assert before[name]['send_frame'] - result['send_frame'] == 20, (name, before[name], result)
            assert before[name]['prompt_frame'] - result['prompt_frame'] == 20
        print('CIPMODE terminal OK -> CIPSEND: 20 fewer simulated frames in all successful scripts; HW PENDING')


if __name__ == '__main__':
    main()
