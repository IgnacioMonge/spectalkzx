"""Check the reported audit defects against a freshly linked target image.

Run with the same artifact directory layout as test_audit_fixes_cpu.py.
Firmware, frame waits and unrelated drawing are stubbed; no hardware I/O occurs.
"""

import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute as run_probe, jump, load, string
from test_autologin_cpu import (
    UI_STUBS, capture_block, capture_sender, install_send_capture as sender,
    net_send_block_symbol, stub,
)


def capture(symbols):
    return capture_block() if net_send_block_symbol(symbols) else capture_sender()


def execute(memory, body, extra, directory, cpu):
    extra += """
    defs $43E0-$,0
    pop hl
    pop bc
    inc sp
    jp (hl)
    defs $43F0-$,0
    ret
"""
    return run_probe(memory, body, extra, directory, cpu)


def word(memory, address, value):
    memory[address:address + 2] = value.to_bytes(2, "little")


def fixture(symbols, memory):
    sample = bytearray(memory)
    stub(sample, symbols, UI_STUBS, target=0x43F0)
    jump(sample, symbols["_notify"], 0x43E0)
    for name in ("_net_pump_rx", "_uart_drain_to_buffer"):
        if name in symbols:
            sample[symbols[name]:symbols[name] + 2] = b"\xaf\xc9"
    for name in ("_clock_poll_rx", "_classic_clock_poll_rx"):
        if name in symbols:
            sample[symbols[name]:symbols[name] + 3] = b"\x2e\0\xc9"
    sample[symbols["_connection_state"]] = 3
    sample[symbols["_channel_count"]] = 1
    sample[symbols["_channels"] + 30] = 3
    word(sample, symbols["_cur_chan_ptr"], symbols["_channels"])
    string(sample, symbols["_channels"], "Server")
    string(sample, symbols["_irc_nick"], "me")
    string(sample, symbols["_irc_server"], "irc.test")
    return sample


def sent(result):
    end = int.from_bytes(result[0x4200:0x4202], "little")
    return bytes(result[0x5500:end])


def channels(symbols, memory, directory, cpu):
    for prefix in ("", "#", "&"):
        for length in (19, 20, 21, 22, 50, 63):
            name = prefix + "a" * length
            target = name if prefix else "#" + name
            sample = fixture(symbols, memory)
            sender(sample, symbols)
            jump(sample, symbols["_ui_err"], 0x4340)
            string(sample, 0x5000, name)
            result = execute(sample, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    call {symbols['_cmd_join']}""", capture(symbols) + """
    defs $4340-$,0
    ld a,1
    ld ($4210),a
    ret
""", directory, cpu)
            valid = len(target) <= 21
            expected = ("JOIN " + target + "\r\n").encode() if valid else b""
            assert sent(result) == expected, ("JOIN spelling/length", name, sent(result))
            assert result[0x4210] == (not valid), ("missing length error", name)
            abi(result)

    # A forced JOIN or an old autojoin setting must not create a truncated slot.
    for prefix in ("#", "&"):
        sample = fixture(symbols, memory)
        sender(sample, symbols)
        target = prefix + "a" * 21
        string(sample, 0x5000, f":me!u@h JOIN :{target}")
        result = execute(sample, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    call {symbols['_parse_irc_message']}""", capture(symbols), directory, cpu)
        assert result[symbols["_channel_count"]] == 1, "truncated channel slot created"
        assert sent(result) == ("PART " + target + "\r\n").encode()
        abi(result)
    # A server-accepted self-JOIN needs a local slot; otherwise PART exactly.
    for full, target in ((False, "#new-room"), (True, "#new-room"), (True, "#room3")):
        sample = fixture(symbols, memory)
        sender(sample, symbols)
        jump(sample, symbols["_ui_err"], 0x4340)
        jump(sample, symbols["_notify"], 0x4360)
        jump(sample, symbols["_switch_to_channel"], 0x43F0)
        if full:
            for slot in range(1, 10):
                address = symbols["_channels"] + 32 * slot
                string(sample, address, f"#room{slot}")
                sample[address + 30] = 1
            sample[symbols["_channel_count"]] = 10
        rejected = full and target == "#new-room"
        string(sample, 0x5000, f":me!u@h JOIN :{target}")
        result = execute(sample, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,$5000
    call {symbols['_parse_irc_message']}""", capture(symbols) + """
    defs $4340-$,0
    ld a,1
    ld ($4210),a
    ret
    defs $4360-$,0
    ld a,1
    ld ($4211),a
    jp $43E0
""", directory, cpu)
        assert sent(result) == (("PART " + target + "\r\n").encode() if rejected else b"")
        assert result[symbols["_channel_count"]] == (10 if full else 2)
        assert result[0x4210] == rejected, "self-JOIN allocation error mismatch"
        assert result[0x4211] == (not rejected), "self-JOIN feedback mismatch"
        abi(result)
    print("Channels: exact JOIN spelling/length, forced JOIN rejection and full-slot PART rollback/feedback OK")


def prompt(symbols, memory, directory, cpu):
    for action, key in (("quit", "n"), ("quit", "y"), ("server", "y"),
                        ("deferred", "n"), ("closed", "n"), ("error", "n"),
                        ("closed", "y"), ("error", "y")):
        sample = fixture(symbols, memory)
        sender(sample, symbols)
        wait = "_net_frame_wait" if "_spxn_rom_held" in symbols else "_frame_wait_drain"
        jump(sample, symbols[wait], 0x4340)
        jump(sample, symbols["_in_inkey"], 0x4370)
        jump(sample, symbols["_h_privmsg_notice"], 0x4390)
        jump(sample, symbols["_force_disconnect"], 0x43B0)
        if action == "server":
            for name in ("_classic_clock_init", "_clock_init", "_sntp_udp_fallback",
                         "_clock_sync_fallback", "_classic_net_prepare", "_net_prepare",
                         "_draw_status_bar_real"):
                if name in symbols:
                    sample[symbols[name]] = 0xC9
            connect = "_net_connect" if "_spxn_rom_held" in symbols else "_classic_net_connect"
            jump(sample, symbols[connect], 0x43C0)
        if action == "deferred":
            sample[symbols["_deferred_wrap_active"]] = 1
            jump(sample, symbols["_deferred_wrap_step"], 0x43D0)
        wire = b"PING :audit-token\r\n:nick!u@h PRIVMSG me :hello\r\n"
        dropped = action in ("closed", "error")
        if dropped:
            wire = b"CLOSED\r\n" if action == "closed" else b":irc.test ERROR :bye\r\n"
        disconnect = (f"ld a,1\nld ($4212),a\nld ({symbols['_connection_state']}),a\nret"
                      if dropped else "ret")
        later = b"PING :key-release\r\n"
        sample[0xF500:0xF500 + len(wire + later)] = wire + later
        word(sample, symbols["_rb_head"], len(wire))
        args = "irc.new.test 6667" if action == "server" else "reason survives incoming messages"
        string(sample, symbols["_temp_input"], args)
        command = "_cmd_connect" if action == "server" else "_cmd_quit"
        result = execute(sample, f"""ld hl,$5500
    ld ($4200),hl
    ld hl,{symbols['_temp_input']}
    call {symbols[command]}""", capture(symbols) + f"""
    defs $4340-$,0
    ld hl,$4210
    inc (hl)
    ld a,(hl)
    cp 3
    ret nz
    ld hl,{len(wire + later)}
    ld ({symbols['_rb_head']}),hl
    ret
    defs $4370-$,0
    ld a,($4210)
    ld hl,0
    or a
    ret z
    cp 3
    ret nc
    ld l,'{key}'
    ret
    defs $4390-$,0
    ld a,1
    ld ($4211),a
    ld hl,$5858
    ld ({symbols['_temp_input']}),hl
    ret
    defs $43B0-$,0
    {disconnect}
    defs $43C0-$,0
    pop de
    pop bc
    pop bc
    inc sp
    push de
    ld hl,5
    ret
    defs $43D0-$,0
    xor a
    ld ({symbols['_deferred_wrap_active']}),a
    inc a
    ld ($4213),a
    ret
""", directory, cpu)
        expected = b"PONG irc.test :audit-token\r\nPONG irc.test :key-release\r\n"
        if dropped:
            expected = b""
        if action == "quit" and key == "y":
            expected += b"QUIT :reason survives incoming messages\r\n"
        assert sent(result) == expected, ("prompt IRC/arguments", action, key, sent(result))
        if dropped:
            assert result[0x4212] == 1, ("prompt discarded disconnect", action)
            assert result[symbols["_connection_state"]] == 1
        else:
            assert result[0x4211] == 1, "prompt discarded PRIVMSG"
        if action == "server":
            start = symbols["_irc_server"]
            assert result[start:start + 13] == b"irc.new.test\0", "server argument overwritten"
            start = symbols["_irc_port"]
            assert result[start:start + 5] == b"6667\0", "port argument overwritten"
        if action == "deferred":
            assert result[0x4213] == 1, "prompt stalled deferred rendering"
        abi(result)
    print("Prompt: IRC, CLOSED/ERROR, key release, deferred rendering and server/QUIT arguments OK")


def save(symbols, memory, directory, cpu):
    for active, expected in ((1, 0), (0, 1)):
        sample = fixture(symbols, memory)
        sample[symbols["_auth_mode"]] = 3
        sample[symbols["_sw_active"]] = active
        sample[symbols["_search_pattern"]:symbols["_search_pattern"] + 20] = bytes(range(20))
        jump(sample, symbols["_cmd_save"], 0x4300)
        result = execute(sample, f"call {symbols['_idle_poll']}", """
    ld a,1
    ld ($4210),a
    ret
""", directory, cpu)
        assert result[0x4210] == expected, ("save while switcher owns scratch", active)
        assert result[symbols["_search_pattern"]:symbols["_search_pattern"] + 20] == bytes(range(20))
        abi(result)
    print("Save: deferred while switcher owns search_pattern; resumes when selector closes")


def seek(symbols, memory, directory, cpu):
    if "_spxn_rom_held" in symbols or "_esx_fseek_set" not in symbols:
        return  # Cartridge and Next builds omit classic _esx_fseek_set.
    for carry in (0, 1):
        sample = bytearray(memory)
        jump(sample, 8, 0x4300)
        for name in ("_next_overlay_suspend", "_next_overlay_restore"):
            if name in symbols:
                sample[symbols[name]] = 0xC9
        result = execute(sample, f"""ld hl,$1234
    call {symbols['_esx_fseek_set']}
    ld ($4210),hl
    push af
    pop bc
    ld ($4212),bc""", f"""
    pop hl
    inc hl
    push hl
    ld hl,$beef
    {'scf' if carry else 'or a'}
    ret
""", directory, cpu)
        assert result[0x4210] == 1 - carry, ("seek boolean", carry)
        assert result[0x4212] & 1 == carry, ("seek carry", carry)
        abi(result)
    print("Seek: real success/error carry is converted correctly and preserved")


def receive(symbols, memory, directory, cpu):
    if "_overlay_exec_active" not in symbols:
        return
    sample = bytearray(memory)
    sample[symbols["_overlay_exec_active"]] = 1
    word(sample, symbols["_rx_pos"], 17)
    sample[0xF500:0xF510] = b"overlay sentinel"
    result = execute(sample, f"ld l,65\ncall {symbols['_rb_push']}", "", directory, cpu)
    assert result[symbols["_rx_overflow"]] == 1
    assert result[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] == b"\0\0"
    assert result[0xF500:0xF510] == b"overlay sentinel"
    abi(result)

    # Exercise the real loader cleanup and reader, retaining a pre-overlay fragment.
    sample = bytearray(memory)
    sample[0xF500:0xF510] = bytes.fromhex("010008f500000000c900000000000000")
    word(sample, symbols["ovl_loaded_len"], 16)
    word(sample, symbols["_rb_head"], 500)
    word(sample, symbols["_rb_tail"], 490)
    string(sample, symbols["_rx_line"], "old fragment")
    word(sample, symbols["_rx_pos"], len("old fragment"))
    wire = b"lost-tail\nPING :safe\n"
    sample[0xF500 + 500:0xF500 + 500 + len(wire)] = wire
    result = execute(sample, f"""ld bc,0
    push bc
    call $4300
    ld hl,{500 + len(wire)}
    ld ({symbols['_rb_head']}),hl
    call {symbols['_try_read_line_nodrain']}
    ld ($4210),hl""", f"""
    call {symbols['___sdcc_enter_ix']}
    jp {symbols['ovl_read_ok']}
""", directory, cpu)
    start = symbols["_rx_line"]
    assert result[0x4210] == 1
    assert result[start:start + 11] == b"PING :safe\0", "fragment reached parser"
    assert result[symbols["_rx_overflow"]] == 0
    abi(result)
    print("RX: overlay guard marks loss; real loader/reader discard the interrupted line")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--only", choices=("channels", "prompt", "save", "seek", "receive"))
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    cpu = "z80n" if "_next_uart_status" in symbols else "z80"
    checks = (channels, prompt, save, seek, receive)
    failures = []
    with tempfile.TemporaryDirectory(prefix="audit-report-cpu-") as temporary:
        for check in checks:
            if args.only and check.__name__ != args.only:
                continue
            try:
                check(symbols, memory, Path(temporary), cpu)
            except AssertionError as error:
                failures.append((check.__name__, str(error)))
                print(f"FAIL {check.__name__}: {error}")
    assert not failures, failures


if __name__ == "__main__":
    main()
