"""Linked failed login-save retries before the first JOIN echo.

HOSTPYTHON -B tools/test_login_save_retry_cpu.py BUILD
Runs the resident command and real bookmark/CFG transactions; only firmware,
overlay loading, UI and transport are hooked.
"""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_c_to_asm_leaves_cpu import run_memory, word
from test_config_persistence_cpu import Files, seeded, text, ui_hooks


def retry(symbols, base, folder, profile, state, fault, automatic=False):
    kind = target_kind(symbols)
    directory = "/CFG/" if kind == "spectranext" else "/SYS/CONFIG/"
    cfg, bookmark = directory + "SPECTALK.CFG", directory + "SPTBM2.CFG"
    sample, _, _, _ = seeded(symbols, base, 3)
    for name, value in (("_connection_state", state), ("_overlay_mode", 0),
                        ("_auth_profile", profile), ("_bookmark_sel", 0),
                        ("_rx_overflow", 0), ("_deferred_wrap_active", 0),
                        ("_autojoin_defer_flags", 0), ("_show_names_list", 0),
                        ("_pane_req", 0), ("_sw_active", 0), ("_search_mode", 0),
                        ("_search_pending_type", 0), ("_config_dirty", 0)):
        sample[symbols[name]] = value
    sample[symbols["_srvlog"] + 1] = 0
    sample[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] = b"\0\0"
    for i in range(1, 10):
        sample[symbols["_channels"] + i * 32 + 30] = 0
    string(sample, symbols["_autojoin_channels"], "#persist,&kept")
    storage = Files(symbols, kind, cfg, fault=fault)
    previous = b"irc.test|6667||#persist,&kept|Auth|OLD|2\n"
    storage.files[bookmark] = bytearray(previous)
    writer = parse_map(folder / "SPCTLK4.map")
    bm_symbols = writer if kind == "spectranext" else parse_map(folder / "SPCTLK3.map")
    hooks = storage.hooks(writer | bm_symbols) | ui_hooks(symbols)
    hooks[symbols["_net_pump_rx"]] = lambda m: None
    calls = []

    def dispatch(m):
        value = word(m.memory, m.sp + 2)
        group, entry = value & 255, value >> 8
        assert (group, entry) in ((3, 1), (3, 3) if kind == "spectranext" else (2, 2))
        calls.append((group, entry))
        address = overlay_entry(m.memory, folder, symbols, group, entry)
        ret = bytes(m.memory[m.sp:m.sp + 2])
        m.memory[m.sp:m.sp + 4] = address.to_bytes(2, "little") + ret

    hooks[symbols["_overlay_exec"]] = dispatch

    def run(memory, entry="_cmd_save"):
        return run_memory(memory, symbols[entry], hooks=hooks, ticks=10000000)

    first = run(sample, "_idle_poll" if automatic else "_cmd_save")
    assert first[symbols["_bookmark_sel"]] == 0, "login save changed the UI selection"
    assert text(first, symbols["_autojoin_channels"]) == "#persist,&kept"
    assert bytes(storage.files[cfg]) == b"previous CFG\r\n", "failed save replaced CFG"
    if profile and fault != ("write", 1):
        assert bytes(storage.files[bookmark]) == previous, "failed save replaced bookmark"
    before_idle = len(calls)
    for _ in range(3):
        first = run(first, "_idle_poll")
    assert len(calls) == before_idle, "failed login save retried on idle"
    # Shared search/history scratch is not durable storage for a retry.
    string(first, symbols["_search_pattern"], "unrelated scratch")
    storage.fault = None
    second = run(first)
    if profile:
        assert bytes(storage.files[bookmark]).split(b"|")[3] == b"#persist,&kept", (
            "bookmark retry lost saved channels", bytes(storage.files[bookmark]))
    else:
        assert bytes(storage.files[bookmark]) == previous, "default login rewrote a bookmark"
    lines = [line for line in storage.files[cfg].splitlines() if line.startswith(b"channels=")]
    assert lines == [b"channels=#persist,&kept"], ("CFG retry lost saved channels", lines)
    assert first[symbols["_auth_mode"]] == 4, "failed login save forgot retry state"
    assert first[symbols["_config_dirty"]] == 1, "failed login save is not pending"
    assert second[symbols["_auth_mode"]] == 2 and second[symbols["_config_dirty"]] == 0
    assert second[symbols["_bookmark_sel"]] == 0
    assert text(second, symbols["_autojoin_channels"]) == "#persist,&kept"
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, base = load(args.folder)
    checks = 0
    for fault in (("create", 0), ("write", 0), ("rename", 0), ("write", 1)):
        checks += retry(symbols, base, args.folder, 2, 3, fault, automatic=True)
    for profile, state in ((0, 3), (0, 0), (2, 0)):
        checks += retry(symbols, base, args.folder, profile, state, ("write", 0))
    print(f"{target_kind(symbols)}: {checks} login-save retries preserve bookmark/CFG channels; no idle retry storm; SP/IX/IY intact")


if __name__ == "__main__":
    main()
