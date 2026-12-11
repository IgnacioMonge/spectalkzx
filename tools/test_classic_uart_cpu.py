"""Run the linked Classic UartZX adapter against simulated UART ports.

UART ports, the frame wait and PRIVMSG display output are simulated. The core, shared failure
handler, IRC sender, parser, PING handler and ring drain execute from the supplied TAP.
"""
import argparse
import re
import subprocess
import tempfile
from collections import deque
from pathlib import Path

import z80

from test_audit_fixes_cpu import load, string

ROOT = Path(__file__).resolve().parents[1]
CALL_BUDGET = 2_000_000


class Probe:
    def __init__(self, folder):
        self.s, memory = load(folder)
        assert "_next_uart_status" not in self.s, "Classic artifacts required"
        assert self.s["uartRead"] == self.s["uart_read"]
        assert self.s["uart_tx_failed"] == self.s["_uart_tx_failed"]
        assert self.s["uart_tx_fail"] == self.s["_uart_tx_fail"]
        assert self.s["_ay_uart_send"] == self.s["uart_write_fast"]
        self.cpu = z80.Z80Machine()
        self.cpu.memory[:] = memory
        self.m = self.cpu.memory
        self.cpu.set_breakpoint(0x1000)
        self.cpu.set_input_callback(self.read)
        self.cpu.set_output_callback(self.write)
        self.reg = self.status_reads = self.data_reads = self.busy = 0
        self.absent = False
        self.block_at = None
        self.rx, self.tx = deque(), bytearray()
        self.io = self.state_reads = self.state_writes = self.failure_calls = 0
        self.min_sp, self.stack_writes = 0xFF56, 0
        self.cpu.set_read_callback(self.memory_read)
        self.cpu.set_write_callback(self.memory_write)
        for name in ("_uart_tx_failed", "_uart_tx_fail"):
            self.cpu.mark_addr(self.s[name], self.cpu.READ_MARK)
        self.cpu.mark_addr(self.s["_uart_tx_failed"], self.cpu.WRITE_MARK)
        self.cpu.mark_addrs(0xFF16, 64, self.cpu.WRITE_MARK)

    def memory_read(self, address):
        if address == self.s["_uart_tx_failed"]:
            self.state_reads += 1
        elif address == self.s["_uart_tx_fail"]:
            self.failure_calls += 1
        return self.m[address]

    def memory_write(self, address, value):
        if address == self.s["_uart_tx_failed"]:
            self.state_writes += 1
        else:
            self.stack_writes += 1
        self.min_sp = min(self.min_sp, self.cpu.sp)
        self.m[address] = value

    def read(self, port):
        self.io += 1
        self.min_sp = min(self.min_sp, self.cpu.sp)
        assert port == 0xFD3B, f"unexpected input port {port:04x}"
        if self.reg == 0xC7:
            self.status_reads += 1
            busy = self.busy > 0 or self.block_at is not None and len(self.tx) >= self.block_at
            self.busy = max(0, self.busy - 1)
            return 0xFF if self.absent else (0x40 if busy else 0) | (0x80 if self.rx else 0)
        assert self.reg == 0xC6
        self.data_reads += 1
        return 0xFF if self.absent else self.rx.popleft()

    def write(self, port, value):
        self.io += 1
        self.min_sp = min(self.min_sp, self.cpu.sp)
        if port == 0xFC3B:
            self.reg = value
        else:
            assert port == 0xFD3B and self.reg == 0xC6
            assert not self.busy and not self.absent
            assert self.block_at is None or len(self.tx) < self.block_at
            self.tx.append(value)

    def word(self, name, value=None):
        address = self.s[name]
        if value is None:
            return int.from_bytes(self.m[address:address + 2], "little")
        self.m[address:address + 2] = value.to_bytes(2, "little")

    def call(self, name, hl=0x125A, *, flags=0xFF, iff=False, bc=0x1111):
        cpu = self.cpu
        cpu.pc, cpu.sp = self.s[name], 0xFF56
        self.m[0xFF16:0xFF56] = bytes([0xA5]) * 64
        self.m[cpu.sp:0xFF58] = (0x1000).to_bytes(2, "little")
        self.min_sp, self.stack_writes = cpu.sp, 0
        cpu.hl, cpu.bc, cpu.de = hl, bc, 0x22E7
        cpu.f, cpu.iff1, cpu.iff2 = flags, iff, iff
        cpu.alt_af, cpu.alt_bc, cpu.alt_de, cpu.alt_hl = 0x1234, 0x2345, 0x3456, 0x4567
        cpu.ix, cpu.iy = 0x1234, 0x5678
        cpu.ticks_to_stop = CALL_BUDGET
        while cpu.pc != 0x1000:
            assert not cpu.run() & cpu._TICKS_LIMIT_HIT, f"CPU budget: {cpu.pc:04x}"
        self.last_ticks = CALL_BUDGET - cpu.ticks_to_stop
        assert (cpu.sp, cpu.ix, cpu.iy) == (0xFF58, 0x1234, 0x5678), name
        if name in ("_ay_uart_send", "_net_send_byte", "_net_send_string"):
            assert (cpu.alt_af, cpu.alt_bc, cpu.alt_de, cpu.alt_hl) == (0x1234, 0x2345, 0x3456, 0x4567), name
            assert (cpu.iff1, cpu.iff2) == (iff, iff), name
        return bool(cpu.f & 1)


def assembly_contract(p):
    # Compare the full actual UART object with sjasmplus at its linked address.
    body = (ROOT / "asm/divmmc_uart.asm").read_text()
    body = re.sub(r"(?m)^DEFC (\w+) = (\w+)", r"\1 EQU \2", body)
    lines = [line for line in body.splitlines()
             if not line.startswith(("SECTION ", "PUBLIC ", "EXTERN "))]
    body = "\n".join("    " + line if line.startswith("INCLUDE ") else line for line in lines)
    start, end = p.s["uart_init"], p.s["classic_uart_end"]
    externs = "\n".join(f"{name} EQU {p.s[name]}" for name in
                        ("_uart_tx_failed", "_uart_tx_fail", "_frame_wait"))
    with tempfile.TemporaryDirectory(prefix="classic-fast-asm-") as folder:
        tmp = Path(folder)
        (tmp / "uart.asm").write_text(f"    org {start}\n{externs}\n{body}\n")
        result = subprocess.run(["sjasmplus", f"-I{ROOT}", "--nologo", "--msg=war", "--raw=uart.bin", "uart.asm"],
                                cwd=tmp, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0 and not result.stdout and not result.stderr, result.stdout + result.stderr
        image = (tmp / "uart.bin").read_bytes()
    assert image == bytes(p.m[start:end]), "sjasmplus differs from the actual z88dk-linked UART object"
    assert len(image) <= 113, ("complete UART module exceeds 113 B", len(image))
    assert "uart_write" not in p.s, "unused compatible adapter linked"
    print(f"Classic UART module: {len(image)} B <= 113 B; sjasmplus = linked z88dk; one shared state byte PASS")


class DuplexProbe(Probe):
    """3.5 MHz, 115200 baud 8N1. CTS holds one RX byte until the data read."""
    BYTE_TICKS = 304

    def __init__(self, folder, incoming):
        super().__init__(folder)
        self.rx.extend(incoming)
        self.tx_ready = 0
        self.rx_ready = None
        self.tx_times = []
        self.rx_times = []
        self.head_at_tx = []

    def read(self, port):
        now = CALL_BUDGET - self.cpu.ticks_to_stop
        if self.reg == 0xC6:
            assert self.rx_ready is not None and now >= self.rx_ready
            self.rx_times.append((len(self.tx), now - self.rx_ready))
            self.rx_ready = now + self.BYTE_TICKS
        value = super().read(port)
        if self.reg == 0xC7:
            if now < self.tx_ready:
                value |= 0x40
            if self.rx_ready is None or now < self.rx_ready:
                value &= ~0x80
        return value

    def write(self, port, value):
        super().write(port, value)
        if port == 0xFD3B:
            now = CALL_BUDGET - self.cpu.ticks_to_stop
            assert now >= self.tx_ready
            self.tx_times.append(now)
            self.head_at_tx.append(self.word("_rb_head"))
            self.tx_ready = now + self.BYTE_TICKS
            if len(self.tx) == 40:
                self.rx_ready = now


def long_privmsg(folder, incoming, pong=b""):
    body = bytes(33 + i % 90 for i in range(400))
    wire = b"PRIVMSG #zx :" + body + b"\r\n"
    assert len(wire) == 415
    p = DuplexProbe(folder, incoming)
    cpu = p.cpu
    for name in ("_main_print_time_prefix", "_main_puts", "_main_print_wrapped_ram"):
        p.m[p.s[name]] = 0xC9  # No local echo or screen-driven RX pumps.
    keyboard = p.s["_in_inkey"]
    p.m[keyboard:keyboard + 4] = bytes.fromhex("210000c9")  # No key pressed.
    string(p.m, p.s["_irc_server"], "irc.test")
    p.m[p.s["_connection_state"]] = 3
    p.m[0x1800:0x1804] = b"#zx\0"
    p.m[0x1900:0x1901 + len(body)] = body + b"\0"
    head = 2040
    p.word("_rb_tail", head)
    p.word("_rb_head", head)
    # Return from the real callee-cleanup sender into a loop calling process_irc_data.
    loop = 0x1500
    p.m[loop:loop + 5] = b"\xcd" + p.s["_process_irc_data"].to_bytes(2, "little") + b"\x18\xfb"
    cpu.pc, cpu.sp = p.s["_irc_send_privmsg"], 0xff52
    p.m[cpu.sp:cpu.sp + 6] = b"".join(v.to_bytes(2, "little") for v in (loop, 0x1800, 0x1900))
    cpu.ix, cpu.iy = 0x1234, 0x5678
    cpu.ticks_to_stop = CALL_BUDGET

    def run_to(address):
        cpu.set_breakpoint(address)
        while cpu.pc != address:
            assert not cpu.run() & cpu._TICKS_LIMIT_HIT, f"CPU budget at {cpu.pc:04x}"
        cpu.clear_breakpoint(address)
        return CALL_BUDGET - cpu.ticks_to_stop

    run_to(loop)
    assert p.tx == wire and (cpu.sp, cpu.ix, cpu.iy) == (0xff58, 0x1234, 0x5678)
    tx_ticks = p.tx_times[-1] - p.tx_times[0]
    received = len(incoming) if "uart_try_write_fast" in p.s else 0
    assert p.data_reads == received and p.word("_rb_tail") == head
    assert p.head_at_tx[39] == head and p.head_at_tx[-1] == (head + received) & 2047
    if not incoming:
        return tx_ticks, None, None, None

    injected = p.tx_times[39]
    parsed = run_to(p.s["_parse_irc_message"])
    assert incoming.endswith(b"\r\n")
    ring = p.s["_ring_buffer"]
    assert bytes(p.m[ring + ((head + i) & 2047)] for i in range(len(incoming))) == incoming
    assert bytes(p.m[cpu.hl:cpu.hl + len(incoming) - 1]) == incoming[:-2] + b"\0"
    assert not p.rx and p.data_reads == len(incoming) and not p.m[p.s["_rx_loss_pending"]]
    assert p.tx == wire
    if received:
        first_tx, first_delay = p.rx_times[0]
        last_tx = p.rx_times[-1][0]
        assert 40 <= first_tx <= last_tx < len(wire)
        print(f"  RX {received} B: first data read {first_delay} T after injection, "
              f"first/last reads at TX bytes {first_tx}/{last_tx}")
    if not pong:
        return tx_ticks, parsed - injected, None, None

    run_to(loop + 3)  # Return from the real parser/handler and its UART writes.
    assert p.tx == wire + pong
    assert p.tx_times[len(wire) - 1] < p.tx_times[len(wire)]
    return tx_ticks, parsed - injected, p.tx_times[len(wire)] - injected, p.tx_times[-1] - injected


def benchmark(folder):
    symbols, _ = load(folder)
    resident = symbols["__data_compiler_tail"] - symbols["__crt_org_code"]
    end = symbols["__BSS_END_tail"]
    print(f"{folder}: resident {resident} B, BSS {end - symbols['__BSS_head']} B, "
          f"end ${end:04X}, free {symbols['_ring_buffer'] - end} B")
    line = b":ana!u@host PRIVMSG #zx :recibido durante TX\r\n"
    assert len(line) == 46
    for label, incoming, pong in (("empty", b"", b""), ("line", line, b""),
                                  ("PING", b"PING :probe\r\n", b"PONG irc.test :probe\r\n")):
        ticks = long_privmsg(folder, incoming, pong)
        print(f"  {label:5} T (TX first to last; injection to parser, PONG first, PONG last):",
              " / ".join("-" if t is None else str(t) for t in ticks))


def irc_retry(folder):
    for busy in (0, 1):
        p = Probe(folder)
        p.busy = busy
        p.rx.extend(b"xyz")
        assert not p.call("_net_send_byte", iff=True) and p.tx == b"Z"
        assert p.data_reads == busy and bytes(p.rx) == b"xyz"[busy:]
        assert (p.cpu.e, p.cpu.hl) == (0xE7, 0x125A)
        if not busy:
            print(f"Classic IRC byte, TX ready: {p.last_ticks} T")

    for guard, value in ((None, 0), ("_overlay_exec_active", 1), ("_overlay_mode", 2),
                         ("_pending_theme", 0x80)):
        p = Probe(folder)
        ring = p.s["_ring_buffer"]
        p.word("_rb_head", 2047)
        p.word("_rb_tail", 1 if guard else 0)
        if guard:
            p.m[p.s[guard]] = value
        p.m[ring:ring + 2048] = bytes([0xA5]) * 2048
        p.rx.extend(b"held")
        p.busy = 255  # The final permitted sample accepts the same byte.
        assert not p.call("_net_send_byte", iff=True) and p.tx == b"Z"
        assert p.state_reads == p.status_reads == 256 and p.data_reads == 0 and bytes(p.rx) == b"held"
        assert p.word("_rb_head") == 2047 and p.m[ring:ring + 2048] == bytes([0xA5]) * 2048
        assert (p.cpu.e, p.cpu.hl) == (0xE7, 0x125A)
        assert not p.m[p.s["_rx_loss_pending"]]

    p = Probe(folder)
    p.word("_rb_head", 2047)
    p.word("_rb_tail", 1)  # One free slot across wrap.
    p.rx.extend(b"xy")
    p.block_at = 0
    assert p.call("_net_send_byte") and not p.tx
    assert p.word("_rb_head") == 0 and p.word("_rb_tail") == 1
    assert p.m[p.s["_ring_buffer"] + 2047] == ord("x") and bytes(p.rx) == b"y"
    assert not p.m[p.s["_rx_loss_pending"]]

    p = Probe(folder)
    p.absent = True
    p.word("_rb_head", 2047)
    p.word("_rb_tail", 2045)
    ring = p.s["_ring_buffer"]
    p.m[ring:ring + 2048] = bytes([0xA5]) * 2048
    assert p.call("_net_send_byte", iff=True) and not p.tx
    assert p.status_reads == 256 and p.data_reads == 0
    assert p.failure_calls == p.state_writes == 1
    assert (p.word("_rb_head"), p.word("_rb_tail")) == (2047, 2045)
    assert p.m[ring:ring + 2048] == bytes([0xA5]) * 2048
    print("Classic absent IRC UART: 256 attempts, one failure, RX ring preserved")

    p = Probe(folder)
    p.busy = 255
    p.rx.append(0xFF)

    def reconnected(port):
        if p.reg == 0xC7:
            p.absent = p.status_reads < 254
        return p.read(port)

    p.cpu.set_input_callback(reconnected)
    assert not p.call("_net_send_byte", iff=True) and p.tx == b"Z"
    assert (p.status_reads, p.data_reads, p.failure_calls) == (256, 1, 0)
    assert p.word("_rb_head") == 1 and p.m[p.s["_ring_buffer"]] == 0xFF

    for payload in (b"", bytes(range(256))):
        p = Probe(folder)
        p.block_at = 0
        p.rx.extend(payload)
        assert p.call("_net_send_byte")
        assert p.state_reads == p.status_reads == 256 and p.data_reads == len(payload)
        assert p.failure_calls == p.state_writes == 1
        print(f"Classic saturated TX, {len(payload)} RX bytes: {p.last_ticks} T, "
              f"{0xff56 - p.min_sp} B internal stack")

    p = Probe(folder)
    p.rx.extend(bytes(range(256)) + b"held")
    p.block_at = 3
    p.m[0x1800:0x1808] = b"command\0"
    effects = ("_connection_state", "_sntp_init_sent", "_sntp_waiting")
    for name in effects:
        p.m[p.s[name]] = 1
    assert p.call("_net_send_string", 0x1800, iff=True)
    assert p.cpu.hl == 0x1803 and p.tx == b"com"
    assert p.data_reads == 256 and bytes(p.rx) == b"held"
    assert p.state_reads == p.status_reads == 3 + 256  # One latch read and one status sample per attempt.
    assert p.word("_rb_head") == 256 and p.m[p.s["_ring_buffer"]:p.s["_ring_buffer"] + 256] == bytes(range(256))
    assert all(not p.m[p.s[name]] for name in effects)
    assert p.m[p.s["_uart_tx_failed"]] == p.m[p.s["_status_bar_dirty"]] == 1
    io = p.io
    for state in (1, 2):
        p.m[p.s["_uart_tx_failed"]] = state
        p.m[p.s["_status_bar_dirty"]] = 0
        previous_reads = p.state_reads
        assert p.call("_net_send_string", 0x1803) and p.cpu.hl == 0x1803
        assert p.state_reads == previous_reads + 1
        assert p.io == io and p.failure_calls == p.state_writes == 1
        assert p.m[p.s["_uart_tx_failed"]] == state and not p.m[p.s["_status_bar_dirty"]]
    print("Classic IRC: full ring, overlay/ABOUT/theme ownership, 256 attempts, one RX per BUSY, "
          "first-unsent cursor and one-shot failure PASS")


def check(folder):
    p = Probe(folder)
    assembly_contract(p)
    irc_retry(folder)
    for carry in (0, 1):
        p.rx.append(0x80)
        assert p.call("uart_read_sampled", flags=carry, bc=0xfd3b) == bool(carry)
        assert p.cpu.a == 0x80 and (p.cpu.de, p.cpu.hl) == (0x22E7, 0x125A)
    assert p.status_reads == 0 and p.data_reads == 2
    p = Probe(folder)
    assert not p.call("uartRead") and p.data_reads == 0
    for byte in (0, 0x7F, 0x80, 0xFF):
        p.rx.append(byte)
        assert p.call("uartRead") and p.cpu.a == byte
        assert (p.cpu.de, p.cpu.hl) == (0x22E7, 0x125A)
    print("Classic scalar RX: empty, zero/high bytes and ABI PASS")

    for byte in (0, 0x5A, 0x80, 0xFF):
        for flags in (0, 0xFF):
            for iff in (False, True):
                p = Probe(folder)
                p.rx.extend(b"pending")
                assert not p.call("_ay_uart_send", 0x1200 | byte, flags=flags, iff=iff)
                assert p.last_ticks <= 143, ("ready TX exceeds 143 T", p.last_ticks)
                assert p.tx == bytes([byte]) and p.status_reads == 1 and p.data_reads == 0
                assert (p.cpu.e, p.cpu.hl) == (0xE7, 0x1200 | byte)
                assert (p.min_sp, p.stack_writes) == (0xFF56, 0)
                assert (p.state_reads, p.state_writes, p.failure_calls) == (1, 0, 0)
    print(f"Classic fast TX: {p.last_ticks} T <= 143 T, byte/E/HL/carry/IFF/alternate registers, zero internal stack and one state check PASS")

    for state in (1, 2):
        p = Probe(folder)
        p.m[p.s["_uart_tx_failed"]] = state
        assert p.call("_ay_uart_send", flags=0)
        assert (p.io, p.state_reads, p.state_writes, p.failure_calls) == (0, 1, 0, 0)
        assert p.m[p.s["_uart_tx_failed"]] == state

    for busy, absent in ((1, False), (255, False), (256, False), (0, True)):
        p = Probe(folder)
        p.busy, p.absent = busy, absent
        p.rx.extend(b"pending")
        for name in ("_connection_state", "_sntp_init_sent", "_sntp_waiting"):
            p.m[p.s[name]] = 1
        failed = p.call("_ay_uart_send")
        assert failed == (busy == 256 or absent)
        assert p.last_ticks < 12000
        assert p.status_reads == (256 if failed else busy + 1) and p.data_reads == 0
        assert p.tx == (b"" if failed else b"Z")
        assert (p.cpu.e, p.cpu.hl) == (0xE7, 0x125A)
        assert (p.min_sp, p.stack_writes) == (0xFF56, 0)
        assert (p.state_reads, p.state_writes, p.failure_calls) == (1, int(failed), int(failed))
        assert p.m[p.s["_uart_tx_failed"]] == int(failed)
        for name in ("_connection_state", "_sntp_init_sent", "_sntp_waiting"):
            assert p.m[p.s[name]] == int(not failed)
        if failed:
            assert p.m[p.s["_status_bar_dirty"]] == 1
            for state in (1, 2):
                p.m[p.s["_uart_tx_failed"]] = state
                p.m[p.s["_status_bar_dirty"]] = 0
                io = p.io
                assert p.call("_ay_uart_send")
                assert p.io == io and p.data_reads == 0
                assert (p.state_writes, p.failure_calls) == (1, 1)
                assert p.m[p.s["_uart_tx_failed"]] == state
                assert p.m[p.s["_status_bar_dirty"]] == 0, "failure effects repeated"
    print("Classic TX: byte/ABI, 256-poll bound, untouched RX and one-shot disconnect PASS")

    command = b"CMD arg\r\n"
    for failed_at in (None, 0, 4, len(command) - 1):
        p = Probe(folder)
        p.block_at = failed_at
        p.busy = 1
        p.rx.extend(b"direct reader")
        p.m[0x1800:0x1800 + len(command) + 1] = command + b"\0"
        assert p.call("_uart_send_string", 0x1800) == (failed_at is not None)
        count = len(command) if failed_at is None else failed_at
        assert p.tx == command[:count] and p.cpu.hl == 0x1800 + count
        assert p.failure_calls == int(failed_at is not None) and bytes(p.rx) == b"direct reader"
    print("Classic strings: complete send and first-unsent-byte fail-stop PASS")

    for timezone in (-13, 0, 10, 13):
        p = Probe(folder)
        p.m[p.s["_sntp_tz"]] = timezone & 255
        p.m[p.s["_connection_state"]] = 1  # STATE_WIFI_OK
        p.call("_classic_clock_init")
        assert p.tx == f'AT+CIPSNTPCFG=1,{timezone},"pool.ntp.org"\r\n'.encode(), (timezone, p.tx)
    print("Classic linked inline SNTP: signed/two-digit timezone keeps E across sends PASS")

    for full in (False, True):
        p = Probe(folder)
        payload = bytes(range(40))
        p.rx.extend(payload)
        head, tail = (2047, 0) if full else (2040, 500)
        p.word("_rb_head", head)
        p.word("_rb_tail", tail)
        p.m[p.s["_uart_drain_limit"]] = 32
        ring = p.s["_ring_buffer"]
        p.m[ring:ring + 2048] = bytes([0xA5]) * 2048
        p.call("_uart_drain_to_buffer")
        count = 0 if full else 32
        assert p.data_reads == count and bytes(p.rx) == payload[count:]
        assert p.word("_rb_head") == (head + count) & 2047
        assert p.word("_rb_tail") == tail and p.m[p.s["_rx_overflow"]] == 0
        expected = bytearray([0xA5]) * 2048
        for index in range(count):
            expected[(head + index) & 2047] = payload[index]
        assert p.m[ring:ring + 2048] == expected
    print("Classic ring: wrap, budget and full-ring CTS backpressure PASS")

    for absent in (False, True):
        p = Probe(folder)
        p.absent = absent
        p.m[p.s["_uart_tx_failed"]] = 2
        # Count the calls while leaving IY/interrupt hardware outside this test.
        address = p.s["_frame_wait"]
        p.m[address:address + 5] = bytes.fromhex("21001834c9")
        p.call("_ay_uart_init")
        assert p.m[0x1800] == 10 and p.status_reads == 523
        assert p.data_reads == (523 if absent else 0)
        assert p.m[p.s["_uart_tx_failed"]] == 0
    print("Classic init: ten frame waits, bounded startup reads, absent UART and shared latch PASS")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--compare", nargs="+", type=Path, default=[], metavar="BASELINE",
                        help="also benchmark these directories of matching Classic TAP/map/DAT artifacts")
    args = parser.parse_args()
    check(args.folder)
    for folder in [*args.compare, args.folder]:
        benchmark(folder)
