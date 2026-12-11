#!/usr/bin/env python3
"""B1: keep real PING/PONG across RX loss, saves and incomplete manual NAMES.

Usage: HOSTPYTHON tools/test_rx_keepalive_cpu.py BUILD_FOLDER
Only transport and unrelated UI calls are stubbed; parser/ring recovery is linked.
"""
import argparse
from pathlib import Path

import test_release_audit_cpu as audit
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import target_kind


def word(memory, symbols, name, value):
    at = symbols[name]
    memory[at:at + 2] = value.to_bytes(2, "little")


def number(memory, symbols, name):
    return int.from_bytes(memory[symbols[name]:symbols[name] + 2], "little")


def wire(symbols):
    result = audit.Wire(symbols)
    result.hooks.pop(symbols["_try_read_line_nodrain"], None)
    return result


def queued(memory, symbols, data, tail=0):
    assert len(data) <= 2047
    start = symbols["_ring_buffer"]
    for index, byte in enumerate(data):
        memory[start + ((tail + index) & 2047)] = byte
    word(memory, symbols, "_rb_tail", tail)
    word(memory, symbols, "_rb_head", (tail + len(data)) & 2047)


def read(memory, symbols):
    machine, result = audit.call(memory, symbols["_try_read_line_nodrain"])
    value = bytes(result[symbols["_rx_line"]:symbols["_rx_line"] + 512]).split(b"\0")[0]
    return machine.l, result, value


def overflow(symbols, memory):
    for tail in (0, 1, 1000, 2047):
        sample = audit.session(symbols, memory)
        word(sample, symbols, "_rx_pos", 2)
        string(sample, symbols["_rx_line"], "PI")
        data = b"NG :saved-token\r\n:irc.test PONG me :lag\r\n"
        data += b"x" * (2047 - len(data))
        queued(sample, symbols, data, tail)
        sample[symbols["_keepalive_ping_sent"]] = 1
        machine, result = audit.call(sample, symbols["_rb_push"], hl=65)
        assert machine.l == 0
        assert number(result, symbols, "_rb_head") == number(sample, symbols, "_rb_head")
        assert number(result, symbols, "_rb_tail") == tail
        assert result[symbols["_rx_loss_pending"]] == 1
        transport = wire(symbols)
        for wanted in (b"PING :saved-token", b":irc.test PONG me :lag"):
            valid, result, line = read(result, symbols)
            assert valid and line == wanted, (tail, line)
            _, result = audit.call(result, symbols["_parse_irc_message"],
                                   hl=symbols["_rx_line"], wire=transport)
        assert bytes(transport.sent) == b"PONG irc.test :saved-token\r\n"
        assert result[symbols["_keepalive_ping_sent"]] == 0, "real queued PONG was lost"
        valid, result, _ = read(result, symbols)
        assert not valid and result[symbols["_rx_overflow"]] == 1
        queued(result, symbols, b"broken-tail\nPING :later\r\n", number(result, symbols, "_rb_head"))
        valid, result, line = read(result, symbols)
        assert valid and line == b"PING :later", "bytes on opposite sides of gap were joined"
    print("overflow: earlier PING/PONG survive wrapped full rings; gap fragments never execute")


def gap_marker(symbols, memory):
    for tail in (0, 2047):
        sample = audit.session(symbols, memory)
        sample[symbols["_keepalive_ping_sent"]] = 1
        queued(sample, symbols, b"PING :before\nPING :broken\0tail\n:irc.test PONG me :lag\n", tail)
        transport = wire(symbols)
        for wanted in (b"PING :before", b":irc.test PONG me :lag"):
            valid, sample, line = read(sample, symbols)
            assert valid and line == wanted, "NUL gap line reached the IRC parser"
            _, sample = audit.call(sample, symbols["_parse_irc_message"],
                                   hl=symbols["_rx_line"], wire=transport)
        assert bytes(transport.sent) == b"PONG irc.test :before\r\n"
        assert sample[symbols["_keepalive_ping_sent"]] == 0
    print("gap: explicit NUL discards only its line, complete controls before/after survive")


def saving(symbols, memory):
    cases = ((b"PING :first\r\n", b"PONG irc.test :first\r\n"),
             (b"PING one :two\r\n", b"PONG irc.test :two\r\n"),
             (b"PINGX :no\r\n", b""),
             (b":irc.test PONG me :lag\r\n", b""))
    native = target_kind(symbols) == "next"
    for lines, expected in cases:
        sample = audit.session(symbols, memory)
        sample[symbols["_keepalive_ping_sent"]] = 1
        if b"PONG " in lines:
            word(sample, symbols, "_keepalive_timeout", 25)
        if native:
            # Only an existing partial rx_line needs completing on native Next.
            string(sample, symbols["_rx_line"], lines[:2].decode())
            word(sample, symbols, "_rx_pos", 2)
            queued(sample, symbols, lines[2:])
        else:
            queued(sample, symbols, lines)
        transport = wire(symbols)
        _, result = audit.call(sample, symbols["_save_pending_keepalive"], wire=transport)
        assert bytes(transport.sent) == expected, (lines, bytes(transport.sent))
        assert result[symbols["_keepalive_ping_sent"]] == (0 if b"PONG " in lines else 1)
        if b"PONG " in lines:
            assert result[symbols["_ping_latency"]] == 1, "save bypassed normal PONG lag measurement"
    if native:
        sample = audit.session(symbols, memory)
        queued(sample, symbols, b":friend PRIVMSG me :keep this chat\r\nPING :queued\r\n")
        transport = wire(symbols)
        _, result = audit.call(sample, symbols["_cmd_save"], wire=transport)
        assert not transport.sent
        assert number(result, symbols, "_rb_tail") == number(sample, symbols, "_rb_tail")
        assert result[symbols["_rx_overflow"]] == 0, "Next save invalidated intact queued chat"
    sample = audit.session(symbols, memory)
    string(sample, symbols["_rx_line"], "PING :partial")
    word(sample, symbols, "_rx_pos", len("PING :partial"))
    transport = wire(symbols)
    _, result = audit.call(sample, symbols["_cmd_save"], wire=transport)
    assert not transport.sent and result[symbols["_rx_loss_pending"]] == 1
    assert result[symbols["_rx_overflow"]] == 1, "save accepted the discarded partial tail"
    sample = audit.session(symbols, memory)
    queued(sample, symbols, b"PING :queued\n")
    sample[symbols["_deferred_wrap_active"]] = 1
    transport = wire(symbols)
    _, result = audit.call(sample, symbols["_cmd_save"], wire=transport)
    assert not transport.sent, "save read rx_line while a deferred wrap owned it"
    if not native:
        sample = audit.session(symbols, memory)
        queued(sample, symbols, b"PING :bounded\r\n" * 33)
        transport = wire(symbols)
        _, result = audit.call(sample, symbols["_save_pending_keepalive"], wire=transport)
        assert bytes(transport.sent) == b"PONG irc.test :bounded\r\n" * 32
        assert number(result, symbols, "_rb_tail") != number(result, symbols, "_rb_head"), "save drain exceeded its budget"
    for during in ("login", "disconnect"):
        sample = audit.session(symbols, memory)
        sample[symbols["_auth_mode"]] = 2
        sample[symbols["_auth_profile"]] = 3
        word(sample, symbols, "_rx_pos", 1)  # native Next has a partial to finish
        transport = wire(symbols)
        overlays = []

        def changed(machine):
            if during == "login":
                machine.set_memory_block(symbols["_auth_mode"], b"\x01")
            else:
                machine.set_memory_block(symbols["_connection_state"], b"\x01")
            audit.ret(machine, hl=0)

        def overlay(machine):
            overlays.append(tuple(machine.memory[machine.sp + 2:machine.sp + 4]))
            audit.ret(machine, 2)

        transport.hooks[symbols["_process_pending_line"]] = changed
        transport.hooks[symbols["_overlay_exec"]] = overlay
        _, result = audit.call(sample, symbols["_cmd_save"], wire=transport)
        assert overlays == ([] if during == "login" else [(3, 1)]), (during, overlays)
    print("save: complete controls survive, partial lines defer recovery, draining respects owners")


def recovery(symbols, memory):
    for pending in (0, 1, 2):
        sample = audit.session(symbols, memory)
        sample[symbols["_rx_loss_pending"]] = 1
        sample[symbols["_keepalive_ping_sent"]] = pending
        word(sample, symbols, "_keepalive_timeout", 1499)
        word(sample, symbols, "_server_silence_frames", 1777)
        transport = wire(symbols)
        _, result = audit.call(sample, symbols["_irc_recover_rx_loss"], wire=transport)
        expected = b"PONG irc.test\r\n" + (b"PING :keepalive\r\n" if pending == 1 else b"")
        assert bytes(transport.sent) == expected
        assert number(result, symbols, "_server_silence_frames") == 1777, "loss invented server activity"
        assert result[symbols["_keepalive_ping_sent"]] == (2 if pending else 0)
        assert number(result, symbols, "_keepalive_timeout") == (0 if pending == 1 else 1499)
        result[symbols["_rx_loss_pending"]] = 1
        word(result, symbols, "_keepalive_timeout", 1500)
        transport = wire(symbols)
        _, repeated = audit.call(result, symbols["_irc_recover_rx_loss"], wire=transport)
        assert b"PING" not in transport.sent
        assert number(repeated, symbols, "_keepalive_timeout") == 1500, "repeated loss postpones dead-peer timeout"
    for owner in ("_overlay_mode", "_deferred_wrap_active"):
        sample = audit.session(symbols, memory)
        sample[symbols[owner]] = 1
        sample[symbols["_rx_loss_pending"]] = 1
        transport = wire(symbols)
        _, result = audit.call(sample, symbols["_irc_recover_rx_loss"], wire=transport)
        assert not transport.sent and result[symbols["_rx_loss_pending"]] == 1
    print("recovery: one retry per real PONG, no invented RX or timeout suppression, owners defer TX")


def native_fault(symbols, memory):
    if target_kind(symbols) != "next":
        return
    for full in (False, True):
        for mode in (0, 2, 3):
            sample = audit.session(symbols, memory)
            sample[symbols["_overlay_mode"]] = mode
            sample[symbols["_keepalive_ping_sent"]] = 1
            data = b"PING :prior\n"
            if full:
                data += b"x" * (2047 - len(data))
            queued(sample, symbols, data)
            _, result = audit.call(sample, symbols["next_uart_mark_gap"])
            assert result[symbols["_rx_loss_pending"]] == (mode != 2), "FIFO loss did not reach recovery outside ABOUT"
            if mode == 0:
                transport = wire(symbols)
                _, recovered = audit.call(result, symbols["_irc_recover_rx_loss"], wire=transport)
                assert bytes(transport.sent) == b"PONG irc.test\r\nPING :keepalive\r\n"
                assert recovered[symbols["_keepalive_ping_sent"]] == 2
                valid, _, line = read(recovered, symbols)
                assert valid and line == b"PING :prior", "FIFO recovery lost earlier complete control"
    print("native UART: FIFO fault latches recovery outside ABOUT; lost PONG gets one retry")


def names(symbols, memory):
    for entry in ("_h_numeric_366", "_names_finish_incomplete"):
        sample = audit.session(symbols, memory, ["#retro"])
        for name in ("_names_was_manual", "_names_pending", "_search_data_lost"):
            sample[symbols[name]] = 1
        string(sample, symbols["_names_target_channel"], "#retro")
        queued(sample, symbols, b"PING :after-names\r\n:irc.test PONG me :lag\r\n")
        transport = wire(symbols)
        if entry == "_h_numeric_366":
            result = audit.parse(symbols, sample, ":irc.test 366 me #retro :End", transport)
        else:
            _, result = audit.call(sample, symbols[entry], wire=transport)
        assert not transport.sent, "NAMES completion emitted from inside the parser"
        assert number(result, symbols, "_rb_tail") == number(sample, symbols, "_rb_tail")
        valid, result, line = read(result, symbols)
        assert valid and line == b"PING :after-names"
    print("names: incomplete 366 and timeout preserve queued control traffic without re-entry")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    audit.GUARD_Z80N = target_kind(symbols) == "next"
    for check in (overflow, gap_marker, saving, recovery, native_fault, names):
        check(symbols, memory)
    print(f"B1 keepalive CPU checks PASS on {target_kind(symbols)} (HW PENDING)")


if __name__ == "__main__":
    main()
