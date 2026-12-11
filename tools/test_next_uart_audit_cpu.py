"""Next UART regressions; --source-driver assembles actual driver/drain source.

The installed z80 emulator supplies UART I/O; sender, status, ring and parser
opcodes execute unchanged. Faults exercise the marker, FIFO drain and reader.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

import z80
import test_audit_fixes_cpu as linked
from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import overlay_entry

PORT_INPUT = lambda port: 0
PORT_OUTPUT = lambda port, value: None
ROOT = Path(__file__).resolve().parents[1]
MACHINE = None
LAST_STACK_USED = 0


def cpu_run(memory, start, end, directory, cpu, cycles):
    global MACHINE, LAST_STACK_USED
    machine = z80.Z80Machine()
    MACHINE = machine
    machine.memory[:] = memory
    machine.pc = start
    machine.set_breakpoint(end)
    machine.set_input_callback(PORT_INPUT)
    machine.set_output_callback(PORT_OUTPUT)
    lowest_sp = [0xff58]

    def memory_write(address, value):
        # The reserved stack is above the ring; keep its writes observable.
        if 0xfd00 <= address < 0xff58:
            lowest_sp[0] = min(lowest_sp[0], address)
        machine.memory[address] = value

    machine.set_write_callback(memory_write)
    machine.mark_addrs(0xfd00, 0x300, machine.WRITE_MARK)
    machine.ticks_to_stop = cycles
    while machine.pc != end and machine.ticks_to_stop:
        machine.run()
    assert machine.pc == end, f'CPU budget exhausted at {machine.pc:04x}'
    LAST_STACK_USED = 0xff58 - lowest_sp[0]
    return bytes(machine.memory)


linked.run = cpu_run


def source_driver(symbols, memory, directory):
    source = (ROOT / 'asm/next_uart.asm').read_text()
    original_entries = {name: symbols[name] for name in
                        ('_ay_uart_init', '_ay_uart_send', 'uartRead', '_next_uart_status', 'drain_next_status')}
    symbols['_linked_uartRead'] = symbols['uartRead']
    externs = re.findall(r'^EXTERN (\w+)$', source, re.M)
    symbols.setdefault('_next_uart_gap', 0x1800)  # isolated scratch for old maps
    symbols.setdefault('_rx_loss_pending', 0x1801)
    definitions = '\n'.join(f'{name} EQU {symbols[name]}' for name in externs
                            if name in symbols)
    source = re.sub(r'^(SECTION|EXTERN|PUBLIC) .*$', '', source, flags=re.M)
    source = re.sub(r'^DEFC (\w+)\s*=\s*(.*)$', r'\1 EQU \2', source, flags=re.M)
    resident = (ROOT / 'asm/spectalk_asm/40_text_numeric_screen.asm').read_text()
    drain = 'drain_next_status:' + resident.split('drain_next_status:', 1)[1].split('\nELSE', 1)[0]
    asm, binary, sym = (directory / name for name in ('driver.asm', 'driver.bin', 'driver.sym'))
    # Keep the real driver outside the overlay window so linked UDP runs too.
    asm.write_text('ORG $1000\n' + definitions + '\n' + source + '\nsource_driver_end:\n' + drain)
    result = subprocess.run(['sjasmplus', '--nologo', '--dirbol', '--raw=' + str(binary),
                             '--sym=' + str(sym), '-I' + str(ROOT),
                             '-I' + str(ROOT / 'vendor/uartzx'), str(asm)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    code = binary.read_bytes()
    assert len(code) < 0x800, 'source UART overlaps fixture scratch state'
    memory[0x1000:0x1000 + len(code)] = code
    for line in sym.read_text().splitlines():
        match = re.match(r'(\w+): EQU 0x([0-9A-Fa-f]+)', line)
        if match:
            symbols[match[1]] = int(match[2], 16)
    for name, address in original_entries.items():
        jump(memory, address, symbols[name])
    uart_bytes = symbols['source_driver_end'] - 0x1000
    print(f'Current UART ASM: {uart_bytes} bytes plus {len(code) - uart_bytes} bytes actual drain helper, linked against supplied resident symbols')


def tx(symbols, memory, directory, full, tail, overlay=0, stuck=False):
    global PORT_INPUT, PORT_OUTPUT
    s, sample = symbols, bytearray(memory)
    head = (tail - 1) & 2047 if full else tail
    for name, value in (('_rb_head', head), ('_rb_tail', tail)):
        sample[s[name]:s[name]+2] = value.to_bytes(2, 'little')
    sample[s['_ring_buffer']:s['_ring_buffer']+2048] = b'Q' * 2048
    sample[s['_uart_tx_failed']] = 0
    sample[s['_rx_overflow']] = 0
    sample[s['_overlay_mode']] = overlay
    if stuck:
        for name, value in (('_connection_state', 3), ('_sntp_init_sent', 1),
                            ('_sntp_waiting', 1), ('_status_bar_dirty', 0)):
            sample[s[name]] = value
    status_reads, data_reads, sent = [], [], []
    fifo = bytearray(b'q')

    def uart_input(port):
        if port == 0x133b:
            status_reads.append(MACHINE.pc)
            return bool(fifo) | (2 if stuck or len(status_reads) == 1 else 0)
        assert port == 0x143b, f'unexpected UART input port {port:04x}'
        data_reads.append(port)
        assert fifo, 'TX polling consumed a nonexistent RX byte'
        return fifo.pop(0)

    PORT_INPUT = uart_input
    PORT_OUTPUT = lambda port, value: sent.append((port, value))
    result = execute(sample, f'''ld hl,$125a
    call {s['_ay_uart_send']}
    ld ($4202),hl
    ld a,0
    adc a,0
    ld ($4201),a''', '', directory, 'z80', cycles=20000000)
    abi(result)
    assert result[0x4202:0x4204] == b'\x5a\x12', 'TX byte/HL changed'
    if 'uart_try_write' in s:
        attempts = sum(s['uart_try_write'] <= pc < s['uart_try_write'] + 29 for pc in status_reads)
        assert (attempts == s['UART_TX_POLL_BUDGET'] if stuck else 1 <= attempts <= 2), 'TX global attempt bound changed'
    else:
        assert len(status_reads) == (192 if stuck else 2), 'TX poll bound changed'
    assert sent == ([] if stuck else [(0x133b, 0x5a)]), 'wrong TX byte/port'
    assert len(data_reads) == (0 if full or overlay else 1), 'RX read without a reserved ring slot'
    assert result[0x4201] == int(stuck), 'TX carry result changed'
    assert result[s['_uart_tx_failed']] == int(stuck), 'TX fail-stop latch changed'
    if stuck:
        assert all(result[s[name]] == 0 for name in
                   ('_connection_state', '_sntp_init_sent', '_sntp_waiting'))
        assert result[s['_status_bar_dirty']] == 1, 'TX timeout skipped application disconnect effects'
    expected = head if full or overlay else (head + 1) & 2047
    assert int.from_bytes(result[s['_rb_head']:s['_rb_head']+2], 'little') == expected, 'queued RX was lost'
    assert int.from_bytes(result[s['_rb_tail']:s['_rb_tail']+2], 'little') == tail, 'RX tail moved'
    assert result[s['_rx_overflow']] == 0, 'TX polling invalidated the RX ring'
    if full or overlay:
        assert result[s['_ring_buffer']:s['_ring_buffer']+2048] == b'Q' * 2048


def stack_profiles(symbols, memory, directory):
    global PORT_INPUT, PORT_OUTPUT
    s, measured = symbols, {}
    for case in ('ready', 'busy+RX', 'fault/recovery', 'fault+late-error', 'timeout'):
        sample = bytearray(memory)
        for name in ('_rb_head', '_rb_tail', '_rx_pos'):
            sample[s[name]:s[name]+2] = b'\0\0'
        sample[s['_uart_tx_failed']] = sample[s['_overlay_mode']] = 0
        fifo = bytearray(b'damaged' if case.startswith('fault') else b'q' if case == 'busy+RX' else b'')
        polls = []

        def input_byte(port):
            if port == 0x133b:
                polls.append(port)
                return bool(fifo) | (2 if case == 'timeout' or case == 'busy+RX' and len(polls) == 1 else
                                     4 if case.startswith('fault') and len(polls) == 1 else
                                     0x40 if case == 'fault+late-error' and len(polls) == 3 else 0)
            assert port == 0x143b and fifo
            return fifo.pop(0)

        PORT_INPUT, PORT_OUTPUT = input_byte, lambda port, value: None
        result = execute(sample, f"ld hl,$125a\ncall {s['_ay_uart_send']}", '', directory, 'z80', cycles=20000000)
        abi(result)
        assert not fifo
        measured[case] = LAST_STACK_USED - 2  # exclude the caller's return address
    expected = ({'ready': 8, 'busy+RX': 8, 'fault/recovery': 16, 'fault+late-error': 18, 'timeout': 8}
                if 'uart_try_write' in s else
                {'ready': 4, 'busy+RX': 6, 'fault/recovery': 8, 'fault+late-error': 8, 'timeout': 4})
    if 'uart_write_send' in s:  # UartZX 71f3f31/fba3fcb tail-jump to the raw RX error latch
        expected['fault+late-error'] = 16
    assert measured == expected, ('TX internal stack changed', measured, expected)
    print('TX internal stack bytes (caller return excluded): ' + ', '.join(f'{case}={used}' for case, used in measured.items()))
    return measured


def gap(symbols, memory, directory, start, full=False, fault=0x80, mode=0,
        with_data=True, late_fault=0):
    global PORT_INPUT
    s, sample = symbols, bytearray(memory)
    data = b'one\n' + b'x' * 2043 if full else b'one\ntwo\nbroken'
    for offset, byte in enumerate(data):
        sample[s['_ring_buffer'] + ((start + offset) & 2047)] = byte
    for name, value in (('_rb_tail', start), ('_rb_head', (start + len(data)) & 2047), ('_rx_pos', 0)):
        sample[s[name]:s[name]+2] = value.to_bytes(2, 'little')
    sample[s['_rx_overflow']] = 0
    sample[s['_overlay_mode']] = mode
    if '_next_uart_gap' in s:
        sample[s['_next_uart_gap']] = 0
    fifo = bytearray(b'lost\n' if with_data else b'')
    status_reads = []

    def uart_input(port):
        if port == 0x133b:
            status_reads.append(port)
            error = fault if len(status_reads) == 1 else (late_fault if len(status_reads) == 3 else 0)
            return error | bool(fifo)
        assert port == 0x143b and fifo, 'fault flush read outside the FIFO'
        return fifo.pop(0)

    PORT_INPUT = uart_input
    body = f'''ld bc,$133b
    ld de,$abcd
    ld hl,$1234
    call {s['_next_uart_status']}
    ld ($4209),a
    ld ($420a),bc
    ld ($420c),de
    ld ($420e),hl
    ld a,({s['_rx_overflow']})
    ld ($4208),a
'''
    if not full and mode != 2:
        for byte in b'tail\nfour\n':
            body += f"ld hl,{byte}\ncall {s['_rb_push']}\n"
    expected = [] if mode == 2 else ([b'one'] if full else [b'one', b'two', b'four'])
    for index in range(len(expected) + 1):
        if mode == 2:
            break
        body += f'''call {s['_try_read_line_nodrain']}
    ld a,l
    ld (${0x4210 + index:04x}),a
    ld hl,{s['_rx_line']}
    ld de,${0x5000 + index * 32:04x}
    ld bc,16
    ldir
'''
    result = execute(sample, body, '', directory, 'z80n')
    abi(result)
    assert not fifo, 'hardware fault FIFO was not drained'
    expected_polls = (8 if with_data else 3) + bool(late_fault and with_data)
    assert len(status_reads) == expected_polls, ('fault drain failed to stop on clean FIFO-empty', len(status_reads), expected_polls)
    assert result[0x4209:0x4210] == bytes.fromhex('403b13cdab3412'), 'status flags/BC/DE/HL changed'
    assert result[0x4208] == 0, 'UART fault discarded a line before its marker'
    if '_next_uart_gap' in s:
        assert result[s['_next_uart_gap']] == 1, 'direct UART consumer missed the fault'
    if 'uart_rx_errors' in s:
        assert result[s['uart_rx_errors']] == 0, 'transferred hardware errors kept RX gated'
    if mode == 2:
        assert result[s['_rb_head']:s['_rb_head']+2] == sample[s['_rb_head']:s['_rb_head']+2], 'ABOUT fault left a stale ring marker'
        assert result[s['_ring_buffer']:s['_ring_buffer']+2048] == sample[s['_ring_buffer']:s['_ring_buffer']+2048]
        return
    assert result[0x4210:0x4210+len(expected)+1] == b'\1' * len(expected) + b'\0'
    for index, line in enumerate(expected):
        assert result[0x5000+index*32:0x5000+index*32+len(line)+1] == line + b'\0'


def immediate_tx(symbols, memory, directory):
    global PORT_INPUT, PORT_OUTPUT
    s = symbols
    for state, busy, fault in ((0, 0, 0), (0, 1, 0), (0, 0, 4),
                               (0, 1, 0x40), (1, 0, 0), (2, 0, 0)):
        sample = bytearray(memory)
        sample[s['_uart_tx_failed']] = state
        sample[s['uart_rx_errors']] = 0
        reads, writes = [], []

        def status(port):
            assert port == 0x133b, 'immediate TX consumed RX'
            reads.append(port)
            return busy * 2 | fault

        PORT_INPUT = status
        PORT_OUTPUT = lambda port, value: writes.append((port, value))
        result = execute(sample, f'''ld bc,$1234
    ld de,$abcd
    ld hl,$5678
    ld a,$5a
    call {s['uart_try_write']}
    ld ($4200),a
    ld ($4202),bc
    ld ($4204),de
    ld ($4206),hl
    ld a,0
    adc a,0
    ld ($4201),a''', '', directory, 'z80')
        abi(result)
        assert result[0x4200:0x4208] == bytes((0x5a, int(bool(state or busy)))) + bytes.fromhex('3412cdab7856')
        assert len(reads) == int(state == 0), 'immediate TX made more than one status sample'
        assert writes == ([(0x133b, 0x5a)] if not state and not busy else [])
        assert result[s['_uart_tx_failed']] == state, 'temporary busy changed shared fail-stop state'
        assert result[s['uart_rx_errors']] == (fault if not state else 0), 'TX destroyed clear-on-read errors'
    print('Immediate TX: ready/busy/error capture and shared states 0/1/2, one sample, no RX, ABI PASS')


def tx_failure_once(symbols, memory, directory):
    global PORT_INPUT, PORT_OUTPUT
    s, sample = symbols, bytearray(memory)
    for name in ('_rb_head', '_rb_tail', '_rx_pos'):
        sample[s[name]:s[name]+2] = b'\0\0'
    sample[s['_uart_tx_failed']] = sample[s['_overlay_mode']] = 0
    sample[0x1804] = 0
    jump(sample, s['_uart_tx_fail'], 0x4300)
    polls, reads, writes = [], [], []

    def busy_input(port):
        if port == 0x133b:
            polls.append(MACHINE.pc)
            return 3
        assert port == 0x143b
        reads.append(port)
        return ord('x')

    PORT_INPUT = busy_input
    PORT_OUTPUT = lambda port, value: writes.append((port, value))
    body = f'ld de,$abcd\nld hl,$125a\n'
    for index, state in enumerate((None, None, 2)):
        if state is not None:
            body += f'ld a,{state}\nld ({s["_uart_tx_failed"]}),a\n'
        body += f'''call {s['_ay_uart_send']}
    ld a,0
    adc a,0
    ld (${0x4210 + index:04x}),a
'''
    body += 'ld ($4202),de\nld ($4204),hl'
    handler = f'''ld a,($1804)
    inc a
    ld ($1804),a
    ld a,1
    ld ({s['_uart_tx_failed']}),a
    scf
    ret'''
    result = execute(sample, body, handler, directory, 'z80', cycles=20000000)
    abi(result)
    attempts = sum(s['uart_try_write'] <= pc < s['uart_try_write'] + 29 for pc in polls)
    assert attempts == s['UART_TX_POLL_BUDGET'], 'RX progress reset/exceeded the global TX timeout'
    assert len(reads) == 2047 and not writes, 'stalled TX did not reserve RX room'
    assert result[0x1804] == 1 and result[s['_uart_tx_failed']] == 2, 'failure effects repeated or state 2 was lost'
    assert result[0x4210:0x4213] == b'\1\1\1'
    assert result[0x4202:0x4206] == bytes.fromhex('cdab5a12'), 'TX timeout changed E/HL'
    print('TX timeout: fixed global budget despite RX progress/full ring, one-shot effects and states 1/2 refusal PASS')


def tx_error_bridge(symbols, memory, directory):
    global PORT_INPUT, PORT_OUTPUT
    s = symbols
    for busy in (False, True):
        for fault in (4, 0x40):
            sample = bytearray(memory)
            queued = b'one\nbroken'
            sample[s['_ring_buffer']:s['_ring_buffer']+len(queued)] = queued
            for name, value in (('_rb_head', len(queued)), ('_rb_tail', 0), ('_rx_pos', 0)):
                sample[s[name]:s[name]+2] = value.to_bytes(2, 'little')
            for name in ('_uart_tx_failed', '_next_uart_gap', '_rx_overflow', '_overlay_mode', 'uart_rx_errors'):
                sample[s[name]] = 0
            polls, writes = [], []
            fifo = bytearray(b'damaged\n')

            def status(port):
                if port == 0x133b:
                    polls.append(MACHINE.pc)
                    return bool(fifo) | ((fault | (2 if busy else 0)) if len(polls) == 1 else 0)
                assert port == 0x143b and fifo
                return fifo.pop(0)

            PORT_INPUT = status
            PORT_OUTPUT = lambda port, value: writes.append((port, value))
            body = f'ld hl,$125a\ncall {s["_ay_uart_send"]}\nld ($4204),hl\n'
            for byte in b'tail\nsafe\n':
                body += f'ld hl,{byte}\ncall {s["_rb_push"]}\n'
            for index in range(3):
                body += f'''call {s['_try_read_line_nodrain']}
    ld a,l
    ld (${0x4210 + index:04x}),a
    ld hl,{s['_rx_line']}
    ld de,${0x5000 + index * 32:04x}
    ld bc,16
    ldir
'''
            result = execute(sample, body, '', directory, 'z80')
            abi(result)
            assert not fifo and writes == [(0x133b, 0x5a)]
            assert result[0x4204:0x4206] == bytes.fromhex('5a12')
            assert result[s['_uart_tx_failed']] == result[s['uart_rx_errors']] == 0
            assert result[s['_next_uart_gap']] == 1, 'TX-cleared error never reached application gap state'
            assert result[0x4210:0x4213] == b'\1\1\0'
            assert result[0x5000:0x5004] == b'one\0' and result[0x5020:0x5025] == b'safe\0'
    print('TX clear-on-read faults: ready/busy capture, queued complete lines, marker and LF recovery PASS')


def bounded_recovery(symbols, memory, directory):
    global PORT_INPUT
    s = symbols
    for start in (0, 2040):
        sample = bytearray(memory)
        queued = b'one\nbroken'
        for offset, byte in enumerate(queued):
            sample[s['_ring_buffer'] + ((start + offset) & 2047)] = byte
        for name, value in (('_rb_tail', start), ('_rb_head', (start + len(queued)) & 2047), ('_rx_pos', 0)):
            sample[s[name]:s[name]+2] = value.to_bytes(2, 'little')
        for name in ('_overlay_mode', '_rx_overflow', '_next_uart_gap', 'uart_rx_errors'):
            sample[s[name]] = 0
        polls, reads = [], []

        def flooding_input(port):
            if port == 0x133b:
                polls.append(port)
                return 1 | (4 if len(polls) == 1 else 0x40 if len(polls) == 1026 else 0)
            assert port == 0x143b
            reads.append(port)
            return ord('x')

        PORT_INPUT = flooding_input
        sample = bytearray(execute(sample, f"call {s['_uart_drain_to_buffer']}", '', directory, 'z80'))
        abi(sample)
        assert len(polls) == 1026 and len(reads) == 1024, 'RX recovery has no fixed global work bound'
        assert sample[s['uart_rx_errors']] == 0x40, 'final destructive status error was cleared without transfer'
        PORT_INPUT = lambda port: 0
        sample = bytearray(execute(sample, f"ld bc,$133b\ncall {s['_next_uart_status']}", '', directory, 'z80'))
        assert sample[s['uart_rx_errors']] == 0 and sample[s['_next_uart_gap']] == 1
        fifo = bytearray(b'tail\nsafe\n')

        def healthy_input(port):
            if port == 0x133b:
                return bool(fifo)
            assert port == 0x143b and fifo
            return fifo.pop(0)

        PORT_INPUT = healthy_input
        body = f"ld a,32\nld ({s['_uart_drain_limit']}),a\ncall {s['_uart_drain_to_buffer']}\n"
        for index in range(3):
            body += f'''call {s['_try_read_line_nodrain']}
    ld a,l
    ld (${0x4210 + index:04x}),a
    ld hl,{s['_rx_line']}
    ld de,${0x5000 + index * 32:04x}
    ld bc,16
    ldir
'''
        result = execute(sample, body, '', directory, 'z80')
        abi(result)
        assert not fifo and result[0x4210:0x4213] == b'\1\1\0'
        assert result[0x5000:0x5004] == b'one\0' and result[0x5020:0x5025] == b'safe\0', 'cached ring indices overwrote gap or recovery remained muted'
    print('RX recovery: 1024-sample work bound, final-error transfer, cached ring reload/wrap and later healthy lines PASS')


def mid_drain_gap(symbols, memory, directory):
    global PORT_INPUT
    s = symbols
    for start in (0, 2040):
        sample = bytearray(memory)
        for name in ('_rb_head', '_rb_tail'):
            sample[s[name]:s[name]+2] = start.to_bytes(2, 'little')
        sample[s['_rx_pos']:s['_rx_pos']+2] = b'\0\0'
        for name in ('_overlay_mode', '_rx_overflow', '_next_uart_gap', 'uart_rx_errors'):
            sample[s[name]] = 0
        good, uncertain, fault = bytearray(b'one\nbroken'), bytearray(b'lost\n'), [False]

        def receive_then_fault(port):
            if port == 0x133b:
                if good:
                    return 1
                if not fault[0]:
                    fault[0] = True
                    return 4 | bool(uncertain)
                return bool(uncertain)
            assert port == 0x143b
            return good.pop(0) if good else uncertain.pop(0)

        PORT_INPUT = receive_then_fault
        body = f"ld a,32\nld ({s['_uart_drain_limit']}),a\ncall {s['_uart_drain_to_buffer']}"
        sample = bytearray(execute(sample, body, '', directory, 'z80'))
        abi(sample)
        assert not good and not uncertain and fault[0]
        assert int.from_bytes(sample[s['_rb_head']:s['_rb_head']+2], 'little') == (start + 11) & 2047, 'fault gap used a stale uncommitted producer head'
        assert bytes(sample[s['_ring_buffer'] + ((start + offset) & 2047)] for offset in range(11)) == b'one\nbroken\0', 'fault overwrote healthy bytes received earlier in the same drain'
        body = ''
        for byte in b'tail\nsafe\n':
            body += f'ld hl,{byte}\ncall {s["_rb_push"]}\n'
        for index in range(3):
            body += f'''call {s['_try_read_line_nodrain']}
    ld a,l
    ld (${0x4210 + index:04x}),a
    ld hl,{s['_rx_line']}
    ld de,${0x5000 + index * 32:04x}
    ld bc,16
    ldir
'''
        result = execute(sample, body, '', directory, 'z80')
        abi(result)
        assert result[0x4210:0x4213] == b'\1\1\0'
        assert result[0x5000:0x5004] == b'one\0' and result[0x5020:0x5025] == b'safe\0'
    print('Mid-drain fault: healthy complete lines before cached-head publication survive, wrap and damaged-line recovery PASS')


def flow_and_init(symbols, memory, directory):
    global PORT_INPUT, PORT_OUTPUT
    s = symbols
    cases = ((0, 0x32, 4), (1, 0x32, 4), (2, 0x32, 3), (2, 0x32, 4),
             (3, 0x32, 255), (4, 0x32, 4), (2, 0x31, 255), (2, 0x33, 4),
             (0x12, 0x32, 4))
    for board, core, sub in cases:
        for enabled in (False, True):
            selected, trace = [0], []

            def output(port, value):
                assert port == 0x243b and not MACHINE.iff1
                selected[0] = value
                trace.append(value)

            def input_register(port):
                assert port == 0x253b and not MACHINE.iff1
                return {0x0f: board, 1: core, 0x0e: sub}[selected[0]]

            PORT_INPUT, PORT_OUTPUT = input_register, output
            result = execute(bytearray(memory), f'''{'ei' if enabled else 'di'}
    ld hl,$1200
    call {s['_next_uart_flow_supported']}
    ld ($4200),hl
    ld a,i
    push af
    pop bc
    ld ($4202),bc''', '', directory, 'z80')
            abi(result)
            expected = (board & 15) in (2, 3) and core == 0x32 and sub >= 4
            assert result[0x4200:0x4202] == bytes((expected, 0x12)), 'unknown board/core enabled flow'
            assert bool(result[0x4202] & 4) == enabled, 'capability probe changed IFF'
            assert trace == ([15] + ([1] + ([14] if core == 0x32 else []) if (board & 15) in (2, 3) else []))
    for enabled in (False, True):
        for name, expected in (('_next_uart_flow_enable', 0x79), ('_next_uart_flow_disable', 0x59)):
            selected, frame, writes = [0x40], [0x59 if expected == 0x79 else 0x79], []

            def flow_output(port, value):
                assert not MACHINE.iff1
                writes.append((port, value))
                if port == 0x153b:
                    selected[0] = value
                else:
                    assert port == 0x163b and selected[0] == 0
                    frame[0] = value

            def flow_input(port):
                assert not MACHINE.iff1
                assert port in (0x153b, 0x163b), 'flow helper touched RX/status/baud'
                return selected[0] if port == 0x153b else frame[0]

            PORT_INPUT, PORT_OUTPUT = flow_input, flow_output
            result = execute(bytearray(memory), f'''{'ei' if enabled else 'di'}
    ld hl,$1234
    call {s[name]}
    ld ($4200),hl
    ld a,i
    push af
    pop bc
    ld ($4202),bc''', '', directory, 'z80')
            abi(result)
            assert writes == [(0x153b, 0), (0x163b, expected), (0x153b, 0x40)]
            assert result[0x4200:0x4202] == bytes.fromhex('3412') and bool(result[0x4202] & 4) == enabled
    selected, writes, polls = [0], [], []

    def init_output(port, value):
        assert not MACHINE.iff1
        writes.append((port, value))
        if port == 0x243b:
            selected[0] = value

    def init_input(port):
        assert not MACHINE.iff1
        if port == 0x133b:
            polls.append(port)
            return 0
        assert port in (0x243b, 0x253b)
        return selected[0] if port == 0x243b else 0

    PORT_INPUT, PORT_OUTPUT = init_input, init_output
    sample = bytearray(memory)
    sample[s['_uart_tx_failed']] = sample[s['uart_rx_errors']] = 255
    sample[0x1804] = 0
    jump(sample, s['_frame_wait'], 0x4300)
    result = execute(sample, f"ei\ncall {s['_ay_uart_init']}", 'ld hl,$1804\ninc (hl)\nret', directory, 'z80')
    abi(result)
    assert writes == [(0x153b, 0x30), (0x163b, 0x98), (0x163b, 0x18),
                      (0x243b, 0x11), (0x153b, 0x30), (0x143b, 0x73),
                      (0x143b, 0x81)]
    assert result[0x1804] == 10 and len(polls) == 522, 'startup ten frame waits/512 fixed reads changed'
    assert result[s['_uart_tx_failed']] == result[s['uart_rx_errors']] == 0
    print('Flow capability/control and init: board/core gating, IFF/selection/frame preservation, reset/baud/ten waits/512 reads PASS')


def udp_transaction(symbols, memory, folder, directory):
    global PORT_INPUT, PORT_OUTPUT
    s = symbols
    cases = (
        (b'48', 48, None, True),
        (b'60,1.2.3.4,123', 60, None, True),
        (b'255', 255, None, True),
        (b'48', 48, 'first', False),
        (b'48', 48, 'final', False),
        (b'48', 48, 'tail', False),
        (b'48', 44, None, False),
        (b'60', 48, None, False),
        (b'44', 48, None, False),
        (b'4x', 48, None, False),
        (b'256', 48, None, False),
    )
    for length_field, payload_size, fault, valid in cases:
        sample = bytearray(memory)
        entry = overlay_entry(sample, folder, s, 5, 0)
        for name, value in (('_sntp_tz', 0), ('_uart_tx_failed', 0), ('_next_uart_gap', 0),
                            ('_sntp_queried', 0), ('_connection_state', 3), ('_overlay_mode', 1),
                            ('_time_hour', 12), ('_time_minute', 34), ('_time_second', 56)):
            sample[s[name]] = value
        if 'uart_rx_errors' in s:
            sample[s['uart_rx_errors']] = 0
        for name in ('_frame_wait', '_draw_status_bar'):
            sample[s[name]] = 0xc9
        incoming, command, commands = bytearray(), bytearray(), []
        payload_left, packet_read, faulted = [0], [None], [False]
        prefix = b'+IPD,' + length_field + b':'
        packet = b'\0' * 40 + (0xddf3f880 + 3723).to_bytes(4, 'big') + b'\0' * (payload_size - 44)

        def output(port, value):
            assert port == 0x133b
            if payload_left[0]:
                assert value == (0x0b if payload_left[0] == 60 else 0)
                payload_left[0] -= 1
                if not payload_left[0]:
                    incoming.extend(prefix + packet)
                    packet_read[0] = 0
                return
            command.append(value)
            if not command.endswith(b'\r\n'):
                return
            line = bytes(command)
            commands.append(line)
            command.clear()
            if line.startswith(b'AT+CIPDOMAIN='):
                incoming.extend(b'+CIPDOMAIN:1.2.3.4\r\nOK\r\n')
            elif line.startswith(b'AT+CIPSTART='):
                incoming.extend(b'OK\r\n')
            elif line == b'AT+CIPSEND=60\r\n':
                incoming.extend(b'>')
                payload_left[0] = 60
            else:
                assert line == b'AT+CIPCLOSE\r\n'

        def input_byte(port):
            if port == 0x133b:
                if fault == 'tail':
                    inject = packet_read[0] == len(prefix) + 44
                elif fault == 'first':
                    inject = packet_read[0] == len(prefix) + payload_size
                else:
                    inject = fault == 'final' and b'AT+CIPCLOSE\r\n' in commands
                if inject and not faulted[0]:
                    faulted[0] = True
                    return 4 | bool(incoming)
                return bool(incoming)
            assert port == 0x143b and incoming
            if packet_read[0] is not None:
                packet_read[0] += 1
            return incoming.pop(0)

        PORT_INPUT, PORT_OUTPUT = input_byte, output
        result = execute(sample, f'call {entry}', '', directory, 'z80', cycles=10000000)
        abi(result)
        clock = [result[s[name]] for name in ('_time_hour', '_time_minute', '_time_second')]
        assert clock == ([1, 2, 3] if valid else [12, 34, 56]), (length_field, payload_size, fault, clock)
        assert result[s['_sntp_queried']] == int(valid)
        assert result[s['_uart_tx_failed']] == int(fault in ('first', 'final'))
        assert result[s['_connection_state']] == (0 if fault in ('first', 'final') else 3)
        assert faulted[0] == bool(fault) and len(commands) == (3 if fault == 'first' else 4)
        if valid:
            assert packet_read[0] == len(prefix) + payload_size and not incoming
    print('Whole UDP transaction: length, truncation, IPv4 metadata, RX-tail and close-TX fault cases PASS')


def direct_receivers(symbols, memory, folder, directory):
    global PORT_INPUT, PORT_OUTPUT
    s, sample = symbols, bytearray(memory)
    sample[s['_overlay_mode']] = 2
    sample[s['_next_uart_gap']] = sample[s['_rx_overflow']] = 0
    sample[s['_rb_head']:s['_rb_head']+2] = b'\0\0'
    sample[s['_rb_tail']:s['_rb_tail']+2] = b'\0\0'
    sample[s['_rx_pos']:s['_rx_pos']+2] = (6).to_bytes(2, 'little')
    string(sample, s['_rx_line'], 'broken')
    sample[0x1802] = 0
    jump(sample, s['_parse_irc_message'], 0x4300)
    parse = 'ld a,($1802)\ninc a\nld ($1802),a\nret'
    first = [True]

    def fault_input(port):
        assert port == 0x133b
        value = 0x80 if first[0] else 0
        first[0] = False
        return value

    PORT_INPUT = fault_input
    sample = bytearray(execute(sample, f"call {s['_about_pump']}", parse, directory, 'z80'))
    abi(sample)
    assert sample[s['_next_uart_gap']] == 0 and sample[s['_rx_overflow']] == 1
    assert sample[s['_rb_head']:s['_rb_head']+2] == b'\0\0', 'ABOUT left a queued NUL'
    assert sample[0x1802] == 0, 'ABOUT dispatched a damaged partial line'

    for data, dispatched in ((b'tail\n', 0), (b'safe\n', 1)):
        fifo = bytearray(data)

        def input_byte(port):
            if port == 0x133b:
                return bool(fifo)
            assert port == 0x143b and fifo
            return fifo.pop(0)

        PORT_INPUT = input_byte
        sample = bytearray(execute(sample, f"call {s['_about_pump']}", parse, directory, 'z80'))
        abi(sample)
        assert sample[0x1802] == dispatched and sample[s['_rx_overflow']] == 0
        assert sample[s['_rx_pos']:s['_rx_pos']+2] == b'\0\0'
    assert sample[s['_rx_line']:s['_rx_line']+5] == b'safe\0'
    resume = f"xor a\nld ({s['_overlay_mode']}),a\n"
    for byte in b'after\n':
        resume += f"ld hl,{byte}\ncall {s['_rb_push']}\n"
    resume += f"call {s['_try_read_line_nodrain']}\nld ($4201),hl"
    sample = bytearray(execute(sample, resume, parse, directory, 'z80'))
    abi(sample)
    assert sample[0x4201] == 1 and sample[s['_rx_line']:s['_rx_line']+6] == b'after\0', 'ABOUT exit discarded an intact ring line'

    sample = bytearray(memory)
    overlay_entry(sample, folder, s, 5, 0)
    # Locate the private wrapper by its actual uartRead/latch operands.
    linked_read = s.get('_linked_uartRead', s['uartRead'])
    pattern = b'\xcd' + linked_read.to_bytes(2, 'little') + b'\xf5\x3a' + s['_next_uart_gap'].to_bytes(2, 'little')
    hits = [offset for offset in range(0x2000, 0x3ffe) if sample[offset:offset+len(pattern)] == pattern]
    assert len(hits) == 1, 'raw UDP wrapper missing/ambiguous in linked overlay'
    wrapper = hits[0]
    sample[s['_next_uart_gap']] = sample[s['_rx_overflow']] = 0
    first[0] = True
    PORT_INPUT = fault_input
    body = f'''call {wrapper}
    ld a,0
    adc a,0
    ld ($4201),a'''
    sample = bytearray(execute(sample, body, '', directory, 'z80'))
    abi(sample)
    assert sample[0x4201] == 0 and sample[s['_next_uart_gap']] == 1
    assert sample[s['_rx_overflow']] == 0
    PORT_INPUT = lambda port: 1 if port == 0x133b else 0x55
    sample = bytearray(execute(sample, body, '', directory, 'z80'))
    assert sample[0x4201] == 0 and sample[s['_next_uart_gap']] == 1, 'UDP gap was not sticky'
    sample = bytearray(execute(sample, f"call {s['_reset_rx_state']}\n" + body, '', directory, 'z80'))
    abi(sample)
    assert sample[s['_next_uart_gap']] == 0 and sample[0x4201] == 1, 'reset failed to recover raw UDP'
    for name in ('_rb_head', '_rb_tail', '_rx_pos'):
        assert sample[s[name]:s[name]+2] == b'\0\0'
    for pending in (False, True) if 'uart_rx_errors' in s else (False,):
        sample = bytearray(memory)
        entry = overlay_entry(sample, folder, s, 5, 0)
        for name, value in (('_sntp_tz', 0), ('_uart_tx_failed', 0), ('_next_uart_gap', 0),
                            ('_connection_state', 3), ('_sntp_init_sent', 1), ('_sntp_waiting', 1),
                            ('_time_hour', 12), ('_time_minute', 34), ('_time_second', 56)):
            sample[s[name]] = value
        if 'uart_rx_errors' in s:
            sample[s['uart_rx_errors']] = 4 if pending else 0
        polls, sent = [], []

        def udp_fault(port):
            assert port == 0x133b, 'UDP accepted a response after a TX-discovered gap'
            polls.append(port)
            return 4 if len(polls) == 1 and not pending else 0

        PORT_INPUT = udp_fault
        PORT_OUTPUT = lambda port, value: sent.append((port, value))
        sample = bytearray(execute(sample, f'call {entry}', '', directory, 'z80'))
        abi(sample)
        assert not sent and len(polls) == 3, 'UDP did not reject an error during command TX'
        assert sample[s['_uart_tx_failed']] == 1 and sample[s['_connection_state']] == 0
        assert sample[s['_sntp_init_sent']] == sample[s['_sntp_waiting']] == 0
        assert [sample[s[name]] for name in ('_time_hour', '_time_minute', '_time_second')] == [12, 34, 56], 'damaged UDP transaction committed time'
    print('Direct ABOUT discard/recovery, whole raw UDP rejection including TX faults, sticky invalidation and reset PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--source-driver', action='store_true')
    parser.add_argument('--negative-control', action='store_true')
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    with tempfile.TemporaryDirectory(prefix='next-uart-audit-') as tmp:
        directory = Path(tmp)
        if args.source_driver:
            source_driver(symbols, memory, directory)
        if args.negative_control:
            for name, check in (('H6', lambda: tx(symbols, memory, directory, True, 0)),
                                ('H7', lambda: gap(symbols, memory, directory, 2040))):
                try:
                    check()
                except AssertionError as error:
                    print(f'{name} old binary failure reproduced: {error}')
                else:
                    raise AssertionError(f'{name} negative control unexpectedly passed')
            return
        for tail in (0, 1, 1000, 2047):
            tx(symbols, memory, directory, True, tail)
            tx(symbols, memory, directory, False, tail)
        tx(symbols, memory, directory, False, 0, overlay=1)
        tx(symbols, memory, directory, True, 0, stuck=True)
        stack_profiles(symbols, memory, directory)
        if 'uart_try_write' in symbols:
            immediate_tx(symbols, memory, directory)
            tx_failure_once(symbols, memory, directory)
            tx_error_bridge(symbols, memory, directory)
            bounded_recovery(symbols, memory, directory)
            mid_drain_gap(symbols, memory, directory)
            flow_and_init(symbols, memory, directory)
        for start, fault in ((0, 0x04), (2040, 0x20), (0, 0x40), (2040, 0x80)):
            gap(symbols, memory, directory, start, fault=fault)
            gap(symbols, memory, directory, start, full=True, fault=fault)
            gap(symbols, memory, directory, start, fault=fault, with_data=False)
        if 'uart_try_write' in symbols:
            gap(symbols, memory, directory, 2040, fault=4, late_fault=0x40)
        for start in (0, 2040):
            gap(symbols, memory, directory, start, mode=2)
            gap(symbols, memory, directory, start, mode=8)
        direct_receivers(symbols, memory, args.folder, directory)
        udp_transaction(symbols, memory, args.folder, directory)
    print('Next UART ring reservation, ordered gap, full-ring fallback, timeout and ABI PASS')


if __name__ == '__main__':
    main()
