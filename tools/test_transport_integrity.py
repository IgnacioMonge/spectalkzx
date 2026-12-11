#!/usr/bin/env python3
"""Loss-boundary regressions and the ASM entry points that implement them."""
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def code(path):
    return " ".join(" ".join(line.split(";", 1)[0].strip()
                            for line in (ROOT / path).read_text(encoding="utf-8").splitlines()).split())


class Receiver:
    def __init__(self, start=0):
        self.head = self.tail = start
        self.ring = bytearray(2048)
        self.partial = bytearray()
        self.discard = False
        self.raw_gap = False

    def gap(self):
        self.tail = self.head
        self.partial.clear()
        self.discard = True

    def marker_gap(self):
        self.raw_gap = True
        following = (self.head + 1) & 2047
        if following == self.tail:
            self.ring[(self.head - 1) & 2047] = 0
        else:
            self.ring[self.head] = 0
            self.head = following

    def push(self, byte):
        following = (self.head + 1) & 2047
        if following == self.tail:
            self.marker_gap()
            return False
        self.ring[self.head] = byte
        self.head = following
        return True

    def read(self):
        lines = []
        while self.tail != self.head:
            byte = self.ring[self.tail]
            self.tail = (self.tail + 1) & 2047
            if byte == 0:
                self.discard = True
                continue
            elif byte == 13:
                continue
            if byte == 10:
                if self.partial and not self.discard:
                    lines.append(bytes(self.partial))
                self.partial.clear()
                self.discard = False
            elif len(self.partial) < 510:
                self.partial.append(byte)
            else:
                self.discard = True
        return lines


def receive(receiver, data):
    for byte in data:
        receiver.push(byte)
    return receiver.read()


def loss_boundaries():
    # Complete queued lines survive; the line containing the gap never executes.
    pending = b"a\n" * 1019 + b"\nPING :ab"
    assert len(pending) == 2047
    for start in range(2048):
        rx = Receiver(start)
        for byte in pending:
            assert rx.push(byte)
        assert not rx.push(ord("X"))
        assert rx.read() == [b"a"] * 1019
        assert receive(rx, b"cd\r\nPING :safe\r\n") == [b"PING :safe"]
    rx = Receiver()
    assert receive(rx, b"a" * 510 + b"\r\n") == [b"a" * 510]
    assert receive(rx, b"a" * 511 + b"\nOK\n") == [b"OK"]
    assert receive(rx, b"PING :ab") == []
    rx.gap()
    assert receive(rx, b"cd\n") == []
    assert receive(rx, b"PING :safe\n") == [b"PING :safe"]


def cts_backpressure():
    # A full ring leaves the byte in the UART (CTS holds the ESP): no gap, no loss.
    lines = [b":s NOTICE n :seq %06d xxxxxxxx" % i for i in range(400)]
    sent = b"".join(line + b"\r\n" for line in lines)
    rx = Receiver(1500)
    pos = 0
    got = []
    while pos < len(sent):
        while pos < len(sent) and (rx.head + 1) & 2047 != rx.tail:
            assert rx.push(sent[pos])
            pos += 1
        got += rx.read()
        assert not rx.discard
    assert got == lines


def gap_marker_model():
    # Next marks a UART gap with NUL: queued complete lines survive, the line
    # holding the marker is dropped and parsing resumes after the next LF.
    for start in range(2048):
        rx = Receiver(start)
        for byte in b"one\ntwo\nthr":
            assert rx.push(byte)
        rx.marker_gap()
        assert rx.raw_gap and not rx.discard
        assert receive(rx, b"ee-lost-tail\nfour\n") == [b"one", b"two", b"four"]
        # Full-ring fallback replaces the newest byte, never the oldest line.
        rx = Receiver(start)
        for byte in b"one\n" + b"x" * 2043:
            assert rx.push(byte)
        rx.marker_gap()
        assert rx.read() == [b"one"] and rx.discard
        assert receive(rx, b"tail\nsafe\n") == [b"safe"]


def hardware_fifo_gap():
    # Next preserves complete queued lines and drains the FIFO in one pass.
    rx = Receiver()
    for byte in b"queued\nPING :head":
        assert rx.push(byte)
    fifo = deque(b"old\n" * 40 + b"damaged")
    rx.marker_gap()
    reads = 0
    while fifo and reads < 1024:
        fifo.popleft()
        reads += 1
    assert not fifo and rx.read() == [b"queued"]
    # Traffic keeps arriving: no fault state may persist and mute it.
    assert receive(rx, b"tail\nPING :safe\nPING :next\n") == [b"PING :safe", b"PING :next"]


def tx_fail_stop():
    for failed_at in range(len(b"CMD arg\r\n")):
        sent = bytearray()
        failed = False
        for index, byte in enumerate(b"CMD arg\r\nNEXT\r\n"):
            busy = 192 if index == failed_at else 0
            if failed:
                continue
            for poll in range(192):
                if poll >= busy:
                    sent.append(byte)
                    break
            else:
                failed = True
        assert sent == b"CMD arg\r\n"[:failed_at]
    assert next(p for p in range(192) if p >= 191) == 191


def source_contract():
    helpers = code("asm/spectalk_asm/10_core_helpers.asm")
    gap = helpers.split("_rx_discard_pending:", 1)[1].split("PUBLIC", 1)[0]
    assert "ld hl, (_rb_head) ld (_rb_tail), hl" in gap
    assert "ld a, 1 ld (_rx_overflow), a ld (_rx_loss_pending), a jp _rx_pos_reset" in gap
    ring = code("asm/spectalk_asm/20_rx_ring_uart.asm")
    assert "_rb_push_full: ld hl, (_rb_head) dec hl ld a, h and 7 ld h, a" in ring
    assert "ld (hl), 0 ld a, 1 ld (_rx_loss_pending), a ld l, 0 ret" in ring
    assert "ld a, (_overlay_exec_active) or a jr nz, rb_push_overlay_drop" in ring
    assert "rb_push_overlay_drop: call _rx_discard_pending" in ring
    loader = code("asm/overlay_loader.asm")
    assert " ".join(loader.split()).count("jp ovl_enter") == 2
    assert "ld de, ovl_return push de jp (hl) ovl_return: xor a ld (_overlay_exec_active), a ret" in loader
    output = code("asm/spectalk_asm/40_text_numeric_screen.asm")
    assert "ld a, (_overlay_exec_active) or a ret nz" in output
    assert "call _ay_uart_send pop hl ret c inc hl" in output
    ready = output.split("drain_read_ready:", 1)[1].split("drain_maybe_wait:", 1)[0]
    assert ready.index("jr z, drain_ring_full") < ready.index("in a, (c)")
    assert "drain_ring_full: ld h, b ld l, c ld (_rb_head), hl exx ret" in ready
    assert "_rx_discard_pending" not in ready
    runtime = code("asm/spectalk_asm/80_ui_runtime.asm")
    assert "sbc hl, de jr z, fwd_check_frame call uartRead" in runtime
    assert "_rb_push" not in code("asm/divmmc_uart.asm")
    assert output.count("call drain_next_status") == 2
    assert "drain_next_status: exx ld (_rb_head), hl exx call _next_uart_status bit 6, a ret z exx ld hl, (_rb_head) ld de, (_rb_tail) exx ret" in output
    for target in ("divmmc", "next"):
        driver = code(f"asm/{target}_uart.asm")
        if target == "next":
            assert "DEFC uart_tx_failed = _uart_tx_failed" in driver
            assert "ld a, (_uart_tx_failed) or a scf ret nz" in driver
            assert 'INCLUDE "vendor/uartzx/next_core_try.inc"' in driver
            assert 'INCLUDE "vendor/uartzx/next_try_write.inc"' in driver
            assert "call uart_try_write push af ld bc, UART_TX call _next_uart_status" in driver
            assert "next_uart_send_failed: pop de jp _uart_tx_fail" in driver
            core = code("vendor/uartzx/next_core_try.inc")
            assert "UART_ERROR_MASK EQU 0x44" in " ".join(core.split())
            assert "jr nc, uart_latch_rx_error" in core
            attempt = code("vendor/uartzx/next_try_write.inc")
            assert attempt.count("in a, (c)") == 1
            assert "call nz, uart_latch_rx_error" in attempt
            assert "ld (uart_tx_failed), a" not in attempt
        else:
            assert "DEFC uart_tx_failed = _uart_tx_failed" in driver
            assert "DEFC uartRead = uart_read" in driver
            assert 'INCLUDE "vendor/uartzx/divmmc_fast.inc"' in driver
            assert "DEFC uart_tx_fail = _uart_tx_fail" in driver
            assert "DEFC _ay_uart_send = uart_write_fast" in driver
            assert "call uart_write" not in driver
            core = code("vendor/uartzx/divmmc_fast.inc")
            assert core.count("ld a, (uart_tx_failed) or a scf ret nz") == 1
            sender = core.split("uart_write_fast:", 1)[1]
            assert "jp uart_tx_fail" in sender
            assert "ld (uart_tx_failed), a" not in sender
            assert "ld a, (uart_tx_failed) or a scf ret nz ld d, a" in sender
            assert "dec d jr nz, uart_write_wait" in core
            assert "ld (uart_tx_failed), a" in core
    driver = code("asm/next_uart.asm")
    assert driver.count("call _next_uart_status") == 2
    assert "and 0xE4" in driver and "ld de, 1024" in driver
    assert "next_rx_fault" not in driver  # no latch: bursts must not mute RX
    assert "call next_uart_mark_gap" in driver and "ld (hl), 0" in driver
    marker = driver.split("next_uart_mark_gap:", 1)[1].split("_next_uart_flow_supported:", 1)[0]
    assert "ld (_next_uart_gap), a" in marker and "_rx_overflow" not in marker
    assert marker.index("ret z") < marker.index("ld (_rx_loss_pending), a")
    sender = driver.split("next_uart_send_wait:", 1)[1].split("next_uart_send_ready:", 1)[0]
    assert sender.index("ld hl, (_rb_head)") < sender.index("in a, (c)")
    assert "sbc hl, de pop de pop hl jr z, next_uart_send_wait" in sender
    parser = code("asm/spectalk_asm/20_rx_ring_uart.asm")
    assert "or a jr nz, trln_keep inc a ld (_rx_overflow), a jr trln_run_end trln_keep:" in parser
    assert "and 0xFE or 0x40 ret" in driver
    release = helpers.split("_overlay_rx_release:", 1)[1].split("EXTERN", 1)[0]
    assert "ld hl, (_rb_head) ld de, (_rb_tail) ld (_rb_tail), hl" in release
    assert "IFNDEF SPECTALK_NEXT IFDEF SPECTALK_SPECTRANEXT" in release
    assert "cp (hl) jr z, overlay_release_work pop af jr overlay_release_checked" in release
    exit_body = helpers.split("_overlay_exit_full:", 1)[1].split("_set_border:", 1)[0]
    assert "call nz, _overlay_rx_release" in exit_body
    assert "ld (_rx_overflow), a" not in exit_body
    app = (ROOT / "src/spectalk.c").read_text(encoding="utf-8")
    assert "uart_tx_failed == 1" in app and "uart_tx_failed = 2;" in app
    wait = app.split('        while (1) {\n#ifdef SPECTALK_NEXT', 1)[1].split('#endif', 1)[0]
    native, other = wait.split('#else')
    assert 'frame_wait_drain();' in native
    assert 'call z,_frame_wait' in other and '_last_frames_lo' in other
    header = (ROOT / 'include/spectalk.h').read_text(encoding='utf-8')
    budget = header.split('#define DRAIN_NORMAL    0', 1)[1]
    assert '#else\n#define DRAIN_NORMAL    32\n#endif' in budget
    assert "uart_tx_failed ? STATE_DISCONNECTED : STATE_WIFI_OK" in app
    # Classic enables session CTS only on the AT-probe timeout path.
    esp = (ROOT / 'overlay/classic_esp_ovl.c').read_text(encoding='utf-8')
    assert 'S_AT_UART_CTS[] = "AT+UART_CUR=115200,8,1,0,2"' in esp
    init = esp.split("void classic_esp_init_ovl(void)", 1)[1].split("esp_init_fail:", 1)[0]
    probe = init.index("// 3. Test final AT")
    assert init.count("esp_hard_cmd(S_AT_UART_CTS)") == 1
    assert probe < init.index("esp_hard_cmd(S_AT_UART_CTS)")
    ovl5 = (ROOT / "overlay/spectalk_ovl5.c").read_text(encoding="utf-8")
    assert "next_esp_reset:" in ovl5
    assert "S_AT_UART_CTS" not in ovl5
    for path in (ROOT / "overlay").glob("*.c"):
        assert "reset_rx_state()" not in path.read_text(encoding="utf-8"), path


if __name__ == "__main__":
    loss_boundaries()
    cts_backpressure()
    gap_marker_model()
    hardware_fifo_gap()
    tx_fail_stop()
    source_contract()
    print("Transport loss, fail-stop and overlay RX contracts OK")
