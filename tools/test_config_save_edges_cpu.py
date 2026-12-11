"""Linked manual-save channel selection and exact credential suffix regressions.

HOSTPYTHON -B tools/test_config_save_edges_cpu.py BUILD
Only filesystem, overlay loading, UI and transport I/O are hooked.
"""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import UI_STUBS, net_send_block_symbol, overlay_entry, target_kind
from test_c_to_asm_leaves_cpu import hooked_run, run_memory, word
from test_config_persistence_cpu import Files, seeded, text, ui_hooks


def save(symbols, memory, folder, *, manual=True, fault=None):
    sample = bytearray(memory)
    kind = target_kind(symbols)
    path = "/CFG/SPECTALK.CFG" if kind == "spectranext" else "/SYS/CONFIG/SPECTALK.CFG"
    storage = Files(symbols, kind, path, fault=fault)
    writer = parse_map(folder / "SPCTLK4.map")
    writer_entry = overlay_entry(sample, folder, symbols, 3, 1)
    entry = writer_entry
    hooks = storage.hooks(writer) | ui_hooks(symbols)

    def dispatch(m):
        assert word(m.memory, m.sp + 2) == 0x0103, "unexpected bookmark save"
        # Replace the overlay trampoline while preserving callee argument cleanup.
        overlay_entry(m.memory, folder, symbols, 3, 1)
        ret = bytes(m.memory[m.sp:m.sp + 2])
        m.memory[m.sp:m.sp + 4] = writer_entry.to_bytes(2, "little") + ret

    if manual:
        hooks[symbols["_overlay_exec"]] = dispatch
        hooks[symbols["_net_pump_rx"]] = lambda m: None
        entry = symbols["_cmd_save"]
    result = run_memory(sample, entry, hooks=hooks, ticks=10000000)
    assert result[symbols["_config_dirty"]] == (1 if fault else 0)
    return bytearray(result), bytes(storage.files[path]), storage


def reload(symbols, base, folder, storage):
    sample = bytearray(base)
    sample[symbols["_has_esxdos"]] = 1
    entry = overlay_entry(sample, folder, symbols, 8, 0)
    loader = parse_map(folder / "SPCTLK9.map")
    hooks = storage.hooks(loader) | ui_hooks(symbols)
    hooks[loader["_font_load"]] = lambda m: setattr(m, "hl", 1)
    # Keep the snapshot valid when the replay allocates another CPU machine.
    return run_memory(sample, entry, hooks=hooks, ticks=10000000)


def channels(symbols, base, folder):
    from tempfile import TemporaryDirectory
    from test_audit_fixes_cpu import execute, abi
    from test_autologin_cpu import stub, install_send_capture, capture_with_nop, captured

    for label, state, mode, overlay, active, expected in (
        ("parted-last", 3, 0, 0, False, ""),
        ("offline", 0, 0, 0, False, "#old"),
        ("before-join-echo", 3, 3, 0, False, "#old"),
        ("bookmark-selector", 3, 0, 6, False, "#old"),
        ("one-live", 3, 0, 0, True, "#new"),
        ("mixed-live", 3, 0, 0, True, "#new,&local"),
        ("nine-live", 3, 0, 0, True, None),
    ):
        sample, values, _, _ = seeded(symbols, base, 0)
        sample[symbols["_connection_state"]] = state
        sample[symbols["_auth_mode"]] = mode
        sample[symbols["_auth_profile"]] = 0
        sample[symbols["_overlay_mode"]] = overlay
        sample[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] = b"\0\0"
        sample[symbols["_rx_overflow"]] = 0
        sample[symbols["_deferred_wrap_active"]] = 0
        cache = symbols["_autojoin_channels"]
        string(sample, cache, "#old")
        string(sample, symbols["_search_pattern"], "stale scratch")
        if label != "nine-live":
            for i in range(1, 10):
                sample[symbols["_channels"] + i * 32 + 30] = 0
            # Queries, inactive channels and non-channel names never enter the CSV.
            slots = (("friend", 3),)
            if active:
                slots = (("#new", 1), ("&local", 1), ("#query", 3), ("#parted", 0), ("nick", 1))
                if label == "one-live":
                    slots = slots[:1]
            for i, (name, flags) in enumerate(slots, 1):
                string(sample, symbols["_channels"] + i * 32, name)
                sample[symbols["_channels"] + i * 32 + 30] = flags
        # Guard the byte immediately beyond the complete 198-byte cache.
        sample[cache + 198] = 0xA5
        old_cache = bytes(sample[cache:cache + 198])
        expected = values["_autojoin_channels"] if expected is None else expected
        saved, data, storage = save(symbols, sample, folder)
        lines = [line for line in data.splitlines() if line.startswith(b"channels=")]
        assert lines == ([b"channels=" + expected.encode()] if expected else []), (label, lines)
        loaded = reload(symbols, base, folder, storage)
        assert text(loaded, cache) == expected, label
        assert saved[cache + 198] == 0xA5, (label, "cache overflow")
        if label == "parted-last" or active:
            # Continue from committed state through the real disconnect reset.
            saved[symbols["_connection_state"]] = 0
            with TemporaryDirectory() as tmp:
                result = execute(saved, f"call {symbols['_reset_all_channels']}", "", Path(tmp),
                                 "z80n" if target_kind(symbols) == "next" else "z80")
                abi(result)
            reset = bytearray(result[:65536])
            assert reset[symbols["_channel_count"]] == 1
            _, again, _ = save(symbols, reset, folder)
            lines = [line for line in again.splitlines() if line.startswith(b"channels=")]
            if label in ("one-live", "mixed-live"):
                # Replay the committed/reset cache; never seed it with expected.
                replay = bytearray(reset)
                replay[symbols["_connection_state"]] = 3
                stub(replay, symbols, UI_STUBS, 0x4320)
                install_send_capture(replay, symbols)
                with TemporaryDirectory() as tmp:
                    result = execute(replay,
                                     f"ld hl,$5500\nld ($4200),hl\ncall {symbols['_session_autojoin_replay']}",
                                     capture_with_nop(symbols), Path(tmp),
                                     "z80n" if target_kind(symbols) == "next" else "z80")
                    abi(result)
                assert captured(result) == b"JOIN " + expected.encode() + b"\r\n", (label, "reconnect", captured(result))
            assert lines == ([b"channels=" + expected.encode()] if expected else []), (label, "offline", lines)
            # Fail the first/final flush and the final transaction stages.
            faults = {("write", 0), ("write", len(storage.writes) - 1), ("close", 0), ("rename", 0)}
            if target_kind(symbols) == "spectranext":
                faults.add(("commit", 0))
            for fault in sorted(faults):
                failed, old, _ = save(symbols, sample, folder, fault=fault)
                assert old == b"previous CFG\r\n", (label, fault, "previous CFG")
                assert bytes(failed[cache:cache + 198]) == old_cache, (label, fault, "cache")
        assert text(saved, cache) == expected, (label, "cache")
        if label == "nine-live":
            assert len(expected) == 197 and saved[cache + 197] == 0
            assert len(data) > 512 and len(storage.writes) >= 2
    print("Channels: changed/empty/query/nine-channel cache survives disconnect, reconnect JOIN and offline save; failed flush/commit preserves cache; offline/login/selector roundtrip")


def credentials(symbols, base, folder):
    # Drive the actual /login overlay, save the confirmed payload, reload it.
    sample, _, _, _ = seeded(symbols, base, 0)
    sample[symbols["_connection_state"]] = 3
    sample[symbols["_overlay_mode"]] = 0
    sample[symbols["_auth_profile"]] = 0
    sample[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] = b"\0\0"
    sample[symbols["_rx_overflow"]] = 0
    entry = overlay_entry(sample, folder, symbols, 6, 7)
    payload = "AUTH me secret  "
    string(sample, symbols["_overlay_slot"], "Auth " + payload)
    hooks = {symbols[name]: lambda m: None for name in UI_STUBS if name in symbols}
    name = net_send_block_symbol(symbols) or "_net_send_byte"
    wire = bytearray()

    def sent(m):
        if name == "_net_send_byte":
            wire.append(m.hl & 255)
            m.f &= ~1
        else:
            p, n = word(m.memory, m.sp + 2), word(m.memory, m.sp + 4)
            wire.extend(m.memory[p:p + n])
        m.hl = 0

    hooks[symbols[name]] = sent
    logged = run_memory(sample, entry, hooks=hooks)
    assert wire == b"PRIVMSG Auth :" + payload.encode() + b"\r\n", wire
    assert logged[symbols["_auth_mode"]] == 1
    logged[symbols["_auth_mode"]] = 3  # successful server authentication
    _, data, storage = save(symbols, logged, folder)
    assert b"authcmd=" + payload.encode() + b"\r\n" in data
    restored = reload(symbols, base, folder, storage)
    assert text(restored, symbols["_nickserv_pass"]) == payload
    wire.clear()
    hooked_run(restored, symbols["_send_identify"], hl=symbols["_nickserv_pass"], hooks=hooks)
    assert wire == b"PRIVMSG Auth :" + payload.encode() + b"\r\n", wire

    for mode in (0, 2):
        sample, _, _, _ = seeded(symbols, base, mode)
        password = "serverpass  \t"
        payload = "p" * 61 + "  "
        string(sample, symbols["_irc_pass"], password)
        string(sample, symbols["_nickserv_pass"], payload)
        _, data, storage = save(symbols, sample, folder, manual=False)
        restored = reload(symbols, base, folder, storage)
        assert text(restored, symbols["_irc_pass"]) == password, mode
        assert text(restored, symbols["_nickserv_pass"]) == payload, mode
        assert restored[symbols["_auth_mode"]] == mode

    # Existing hand-edited syntax: key/value padding, both separators, comments,
    # malformed lines, CR/LF variants and ordinary trailing whitespace trimming.
    storage.files[storage.path] = bytearray(
        b" \t; comment=x\r\n\t# comment:y\ninvalid line\r\n\n"
        b" server \t : \tirc.test \t\r\n port = 6697 \t\n"
        b"nickserv = Auth \t\rpass : server  \t\n"
        b"nickpass = legacy  \r\nauthcmd = AUTH me secret  \r\n"
    )
    restored = reload(symbols, base, folder, storage)
    for name, expected in (("_irc_server", "irc.test"), ("_irc_port", "6697"),
                           ("_nickserv_nick", "Auth"), ("_irc_pass", "server  \t"),
                           ("_nickserv_pass", "AUTH me secret  ")):
        assert text(restored, symbols[name]) == expected, name
    print("Credentials: /login -> save -> reload, full-width authcmd/nickpass/pass suffixes and ordinary CFG whitespace")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, base = load(args.folder)
    channels(symbols, base, args.folder)
    credentials(symbols, base, args.folder)
    print(target_kind(symbols) + ": config edge regressions pass; SP/IX/IY intact")


if __name__ == "__main__":
    main()
