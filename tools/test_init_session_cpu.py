"""Check !init session teardown and !status in linked Classic/native Next code."""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import UI_STUBS, overlay_entry, stub, target_kind


def init(symbols, memory, folder, directory):
    for outcome, state, mode in ((outcome, state, mode)
                                  for outcome, state in ((0, 0), (1, 0), (1, 1))
                                  for mode in (1, 2)):
        sample = bytearray(memory)
        stub(sample, symbols, UI_STUBS + (
            "_notif_cancel_current", "_flush_all_rx_buffers", "_uart_send_line",
            "_classic_clock_init", "_esx_funlink"), 0x43F0)
        sample[symbols['_inbox']:symbols['_inbox'] + 3] = bytes((2, 5, 1))
        for name, value in (("_connection_state", 3), ("_irc_is_away", 1),
                            ("_ping_latency", 2), ("_keepalive_ping_sent", 1),
                            ("_names_pending", 1), ("_friends_ison_sent", 1),
                            ("_autojoin_defer_flags", 7), ("_auth_mode", mode),
                            ("_config_dirty", 9)):
            sample[symbols[name]] = value
        for name, value in (("_irc_server", "irc.saved.test"), ("_irc_port", "6667"),
                            ("_irc_nick", "me"), ("_network_name", "OldNetwork"),
                            ("_user_mode", "+ir"), ("_away_message", "away"),
                            ("_nickserv_nick", "TestServ"), ("_nickserv_pass", "TEST_ONLY")):
            string(sample, symbols[name], value)
        sample[symbols["_channels"] + 32 + 30] = 1
        string(sample, symbols["_channels"] + 32, "#old")
        jump(sample, symbols["_classic_net_close"], 0x4300)
        jump(sample, symbols["_esp_init"], 0x4320)
        jump(sample, symbols["_wait_for_response"], 0x4340)
        result = execute(sample, f"call {symbols['_sys_init']}", f"""
    ld a,({symbols['_connection_state']})
    ld ($4210),a
    ret
    defs $4320-$,0
    ld a,{state}
    ld ({symbols['_connection_state']}),a
    ld hl,{outcome}
    ret
    defs $4340-$,0
    pop de
    pop hl
    pop hl
    push de
    ld hl,1
    ret
    defs $43F0-$,0
    ret
""", directory, "z80n" if target_kind(symbols) == "next" else "z80")
        assert result[0x4210] == 3, "!init did not close the active stream before resetting state"
        assert result[symbols["_connection_state"]] == state
        for name in ("_irc_is_away", "_ping_latency", "_keepalive_ping_sent",
                     "_names_pending", "_friends_ison_sent", "_autojoin_defer_flags",
                     "_network_name", "_user_mode", "_away_message"):
            assert result[symbols[name]] == 0, ("stale session", name)
        assert result[symbols["_channels"] + 32 + 30] == 0
        assert result[symbols["_channel_count"]] == 1
        assert result[symbols['_inbox']:symbols['_inbox'] + 3] == bytes(3), "!init retained old inbox notices"
        for name, value in (("_irc_server", b"irc.saved.test"), ("_irc_port", b"6667"),
                            ("_irc_nick", b"me")):
            at = symbols[name]
            assert result[at:at + len(value) + 1] == value + b"\0", "saved reconnect settings lost"
        assert result[symbols["_auth_mode"]] == (0 if mode == 1 else mode)
        assert result[symbols["_config_dirty"]] == 9
        for name, value in (("_nickserv_nick", b"TestServ"), ("_nickserv_pass", b"TEST_ONLY")):
            at = symbols[name]
            expected = b"\0" if mode == 1 else value + b"\0"
            assert result[at:at + len(expected)] == expected, "pending/saved authentication mixed"
        abi(result)
    print("!init: active stream closes; session flags/channels clear on success, no WiFi and failure; reconnect settings survive")


def status(symbols, memory, folder, directory):
    for state in range(4):
        for latency in range(3):
            sample = bytearray(memory)
            sample[symbols["_connection_state"]] = state
            sample[symbols["_ping_latency"]] = latency
            string(sample, symbols["_irc_nick"], "" if state == 0 and latency == 0 else "me")
            string(sample, symbols["_irc_server"], "irc.saved.test")
            string(sample, symbols["_network_name"], "LiveNetwork" if state >= 2 else "")
            entry = overlay_entry(sample, folder, symbols, 3, 0)
            stub(sample, symbols, ("_notif_center", "_overlay_rx_release"), 0x43F0)
            jump(sample, symbols["_overlay_header"], 0x4340)
            jump(sample, symbols["_print_str64"], 0x4300)
            result = execute(sample, f"ld hl,$5500\nld ($4200),hl\ncall {entry}", """
    pop de
    pop bc
    pop hl
    inc sp
    push de
    ld de,($4200)
copy:
    ld a,(hl)
    ld (de),a
    inc hl
    inc de
    or a
    jr nz,copy
    ld ($4200),de
    ret
    defs $4340-$,0
    ld hl,4
    ret
    defs $43F0-$,0
    ret
""", directory, "z80n" if target_kind(symbols) == "next" else "z80")
            end = int.from_bytes(result[0x4200:0x4202], "little")
            rows = bytes(result[0x5500:end]).split(b"\0")
            values = dict(zip(rows[0:14:2], rows[1:14:2]))
            assert values[b"Nick:"] == (b"-" if state == 0 and latency == 0 else b"me")
            assert values[b"Server:"] == (b"irc.saved.test" if state >= 2 else b"-"), values
            assert values[b"Latency:"] == ((b"Good", b"Medium", b"High")[latency] if state >= 2 else b"-"), values
            assert values[b"State:"] == (b"Offline", b"WiFi OK", b"TCP", b"IRC ready")[state]
            abi(result)
    print("!status: server/latency absent without TCP, current values preserved when connected (12 cases)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--only", choices=("init", "status"))
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    with tempfile.TemporaryDirectory(prefix="init-session-cpu-") as temporary:
        for check in (init, status):
            if not args.only or args.only == check.__name__:
                check(symbols, memory, args.folder, Path(temporary))


if __name__ == "__main__":
    main()
