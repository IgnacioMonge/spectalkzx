#!/usr/bin/env python3
"""Run Spectranext registration, socket RX and line parsing in a linked TAP.

ROM calls, frame waits, UI and cold clock acquisition are stubbed. The real
cmd_connect, socket backend, ASM line reader and session teardown execute.
"""

import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import UI_STUBS, stub, target_kind


def call_site(memory, symbols, callee):
    start, end = symbols["_cmd_connect"], symbols["_cmd_connect_retry"]
    instruction = b"\xcd" + symbols[callee].to_bytes(2, "little")
    sites = [pos for pos in range(start, end - 2)
             if memory[pos:pos + 3] == instruction]
    assert len(sites) == 1, (callee, sites)
    return sites[0]


def probe(symbols, memory, directory, wire, *, immediate_hup=False, negative=False,
          endpoint=None):
    assert len(wire) <= 512  # Each scripted RECV fits its first contiguous grant.
    sample = bytearray(memory)
    sample[symbols["_connection_state"]] = 1
    for name, value in (("_irc_server", "192.0.2.1"), ("_irc_port", "6667"),
                        ("_irc_nick", "me")):
        string(sample, symbols[name], value)
    sample[0x5000:0x5000 + len(wire)] = wire
    if endpoint:
        string(sample, 0x5200, endpoint)
    stub(sample, symbols, UI_STUBS + ("_clock_init", "_clock_sync_fallback", "_notif_clear"), 0x48F0)
    for name, target in (("_spxn_rom_hlcall", 0x4300), ("_frame_wait", 0x4600),
                         ("_ui_err", 0x4650), ("_in_inkey", 0x48F0),
                         ("_spxn_rom_detect", 0x4840), ("_spxn_rom_ixcall", 0x4880)):
        jump(sample, symbols[name], target)
    # Instrument this caller; the linked ASM reader itself remains untouched.
    at = call_site(sample, symbols, "_try_read_line_nodrain")
    sample[at + 1:at + 3] = (0x4700).to_bytes(2, "little")
    if negative:
        at = call_site(sample, symbols, "_net_take_closed")
        sample[at:at + 3] = b"\xcd\xf0\x48"  # Suppress only registration's closure check.
    regs = symbols["_spxn_regs"]
    body = f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    ld ($4230),hl
    ld hl,$5100
    ld ($420C),hl
    ld hl,{0x5200 if endpoint else 0}
    call {symbols['_cmd_connect']}
    ld a,1
    ld ($420E),a"""
    extra = f"""ld a,h
    cp $3E
    jp nz,0
    ld a,l
    or a
    jr z,rom_socket
    cp $0F
    jr z,rom_ok
    cp $12
    jr z,rom_send
    cp $24
    jr z,rom_poll
    cp $15
    jp z,rom_recv
    cp $03
    jp nz,0
    ld hl,$4206
    inc (hl)
rom_ok:
    ld hl,0
    ret
rom_socket:
    ld a,7
    ld ({regs}),a
    jr rom_ok
rom_send:
    ld bc,({regs + 1})
    ld hl,({regs + 3})
    ld de,($4200)
    ldir
    ld ($4200),de
    jr rom_ok
rom_poll:
    ld hl,$4204
    inc (hl)
    ld hl,($4230)
    ld de,{0x5000 + len(wire)}
    or a
    sbc hl,de
    ld hl,2
    jr z,poll_ready
    ld hl,{6 if immediate_hup else 4}
poll_ready:
    ld ({regs + 1}),hl
    ld hl,0
    ret
rom_recv:
    ld hl,$4205
    inc (hl)
    ld hl,{0x5000 + len(wire)}
    ld de,($4230)
    or a
    sbc hl,de
    ld ({regs + 1}),hl
    ld b,h
    ld c,l
    ld hl,($4230)
    ld de,({regs + 3})
    ldir
    ld ($4230),hl
    ld hl,0
    ret
    defs $4600-$,0
    ld hl,($4202)
    inc hl
    ld ($4202),hl
    ld de,200
    or a
    sbc hl,de
    ret nz
    ld a,1
    ld ($420F),a
    jp 0
    defs $4650-$,0
    ld ($4209),hl
    ld hl,$4208
    inc (hl)
    ret
    defs $4700-$,0
    call {symbols['_try_read_line_nodrain']}
    ld a,l
    or a
    ret z
    push hl
    ld hl,$4207
    inc (hl)
    ld hl,{symbols['_rx_line']}
    ld de,($420C)
    ld bc,({symbols['_rx_last_len']})
    inc bc
    ldir
    ld ($420C),de
    pop hl
    ret
    defs $4840-$,0
    ld hl,1
    ret
    defs $4880-$,0
    ld a,h
    cp $3E
    jp nz,0
    ld a,l
    cp $27
    jp nz,0
    ld de,({regs + 3})
    ld a,192
    ld (de),a
    inc de
    ld a,0
    ld (de),a
    inc de
    ld a,2
    ld (de),a
    inc de
    ld a,1
    ld (de),a
    ld hl,0
    ret
    defs $48F0-$,0
    ld hl,0
    ret
"""
    return execute(sample, body, extra, directory, "z80", cycles=8000000)


def value(memory, address):
    return int.from_bytes(memory[address:address + 2], "little")


def cstring(memory, address):
    return bytes(memory[address:]).split(b"\0", 1)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    assert target_kind(symbols) == "spectranext"
    # The text is a resident constant, or its message-catalog reference
    # (tools/msg_catalog.py): the SPECTALK.DAT offset in the build's manifest.
    lost = symbols.get("_SB_CONN_LOST", symbols.get("_S_CONN_LOST"))
    if lost is None:
        manifest = (args.folder / "msg_catalog.tsv").read_text(encoding="utf-8").splitlines()
        lost, = (int(line.split("\t")[0]) for line in manifest if line.split("\t")[2] == "Connection lost")
    partial = b":server 433 me :truncated"
    queued = b":server 433 me :busy\r\n:server 433 me :again\n" + partial
    welcome = b":server 001 me :welcome\r\nPING :after-welcome\r\n" + partial
    with tempfile.TemporaryDirectory(prefix="spectranext-registration-cpu-") as temporary:
        directory = Path(temporary)
        for wire, lines, nick in ((partial, [], b"me"),
                                  (queued, [b":server 433 me :busy", b":server 433 me :again"], b"me__")):
            for immediate_hup in (False, True):
                result = probe(symbols, memory, directory, wire, immediate_hup=immediate_hup)
                abi(result)
                assert result[0x420E:0x4210] == b"\1\0", "registration did not return before the guard"
                assert result[0x4206] == result[0x4208] == 1, "closure/abort was not reported exactly once"
                assert value(result, 0x4209) == lost, "registration reported an error other than connection loss"
                assert result[symbols["_connection_state"]] == 1
                cleared = (("_net_state", "_rx_overflow") if "_net_state" in symbols else
                           ("_net_open", "_net_hup_pending", "_net_poll_in", "_rx_overflow"))
                for name in cleared:
                    assert result[symbols[name]] == 0, name
                for name in ("_rb_head", "_rb_tail", "_rx_pos"):
                    assert value(result, symbols[name]) == 0, name
                assert result[symbols["_cursor_visible"]] == 1
                assert result[0x4207] == len(lines)
                assert bytes(result[0x5100:value(result, 0x420C)]) == b"".join(line + b"\0" for line in lines)
                assert cstring(result, symbols["_irc_nick"]) == nick, "incomplete 433 was executed or complete replies were lost"
                assert value(result, 0x4202) == max(2, len(lines) + 1)

        for immediate_hup in (False, True):
            result = probe(symbols, memory, directory, welcome, immediate_hup=immediate_hup)
            abi(result)
            assert result[0x420E:0x4210] == b"\1\0"
            assert result[symbols["_connection_state"]] == 3
            assert result[0x4206] == result[0x4208] == 0
            assert result[0x4207] == 1
            tail, head = (value(result, symbols[name]) for name in ("_rb_tail", "_rb_head"))
            base = symbols["_ring_buffer"]
            assert bytes(result[base + tail:base + head]) == welcome.split(b"\n", 1)[1], "welcome discarded following complete input"

        for endpoint, pending, expected in (
                (None, 0, True), ("192.0.2.2", 0, False),
                ("192.0.2.1:6668", 0, False), ("192.0.2.2", 1, True)):
            sample = bytearray(memory)
            string(sample, symbols["_irc_pass"], "fixture")
            sample[symbols["_server_pass_pending"]] = pending
            result = probe(symbols, sample, directory, welcome, endpoint=endpoint)
            abi(result)
            assert result[symbols["_connection_state"]] == 3
            lines = bytes(result[0x5500:value(result, 0x4200)]).splitlines()
            assert b"NICK me" in lines, lines
            assert [line for line in lines if line.startswith(b"PASS ")] == (
                [b"PASS fixture"] if expected else []), (endpoint, pending, lines)
        print("Spectranext registration: server PASS sent only for its selected endpoint")

        result = probe(symbols, memory, directory, partial, negative=True)
        assert result[0x420E:0x4210] == b"\0\1", "negative control unexpectedly completed"
        assert result[0x4206] == result[0x4208] == 0
        assert result[symbols["_connection_state"]] == 2
        if "_net_state" in symbols:
            assert result[symbols["_net_state"]] == 3, "negative control must retain RX_ENDED"
        else:
            assert result[symbols["_net_hup_pending"]] == 2
        assert value(result, symbols["_rx_pos"]) == len(partial)
    print("Spectranext linked registration: 4 partial-HUP/queued-reply aborts, 2 welcome queue-retention cases and closure-check negative control PASS")


if __name__ == "__main__":
    main()
