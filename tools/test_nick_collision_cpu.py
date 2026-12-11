"""Linked NICK query collision regressions; uses the real slot and split helpers."""
import argparse
from pathlib import Path
import tempfile

import spxn_page_model as page
from test_audit_fixes_cpu import load, string
from test_theme_cpu import execute


def text(memory, address):
    return bytes(memory[address:memory.index(0, address)]).decode()


def check(folder):
    s, memory = load(folder)
    cpu = "z80n" if "_next_uart_status" in s else "z80"
    base = s["_channels"]

    def setup(names, current, panes):
        sample = bytearray(memory)
        focus = panes.index(current) if panes else 0
        if page.paged_split(s):
            page.install(sample, s, folder)
        for name in ("_main_print_time_prefix", "_main_print", "_set_attr_sys",
                     "_redraw_input_full", "_badge_flash_on", "_mention_beep"):
            sample[s[name]] = 0xC9
        # Keep main_puts2's callee cleanup and skip its rendering leaf.
        sample[s["_main_puts"]:s["_main_puts"] + 2] = b"\xaf\xc9"
        for name, value in (("_channel_count", len(names)), ("_current_channel_idx", current),
                            ("_pane_split", bool(panes)), ("_pane_focus", focus), ("_pane_cur", focus),
                            ("_pane_x0", 32 * focus), ("_pane_w", 31 + focus if panes else 64), ("_pane_req", 0),
                            ("_deferred_wrap_active", 0), ("_overlay_mode", 0),
                            ("_show_names_list", 0), ("_nav_hist_ptr", 0),
                            ("_channel_context_anchor_idx", 255), ("_main_line", 4), ("_main_col", 0)):
            sample[s[name]] = value
        sample[base:base + 320] = bytes(320)
        for index, nick in enumerate(names):
            string(sample, base + 32 * index, nick)
            sample[base + 32 * index + 30] = 1 if nick.startswith("#") else 3
        sample[s["_cur_chan_ptr"]:s["_cur_chan_ptr"] + 2] = (base + current * 32).to_bytes(2, "little")
        sample[s["_pane_win"]:s["_pane_win"] + 2] = bytes(panes or (0, 0))
        sample[s["_pane_saved"]:s["_pane_saved"] + 5] = bytes((4, 0, 0, 255, 255))
        for name, value in (("_irc_nick", "me"), ("_irc_server", "irc.test"),
                            ("_last_pm_nick", "ana"), ("_notif_pm_nick", "ana")):
            string(sample, s[name], value)
        return sample

    with tempfile.TemporaryDirectory(prefix="nick-collision-cpu-") as tmp:
        directory = Path(tmp)
        cases = 0
        for names in (("Server", "ana", "bea", "#room"), ("Server", "bea", "ana", "#room")):
            old, duplicate = names.index("ana"), names.index("bea")
            for current, panes in ((0, None), (old, None), (duplicate, None), (3, None),
                                   (old, (old, duplicate)), (duplicate, (duplicate, old)),
                                   (old, (duplicate, old)), (duplicate, (old, duplicate)),
                                   (3, (3, old)), (3, (3, duplicate)),
                                   (3, (old, 3)), (3, (duplicate, 3)), (0, (0, 3))):
                sample = setup(names, current, panes)
                sample[base + old * 32 + 30] |= 4
                sample[base + duplicate * 32 + 30] |= 8
                string(sample, 0x1900, ":ana!u@h NICK :bea")
                result = execute(sample, f"    ld hl,$1900\n    call {s['_parse_irc_message']}", directory, cpu)
                count = result[s["_channel_count"]]
                actual = [text(result, base + i * 32) for i in range(count)]
                assert count == 3 and actual.count("bea") == 1, (names, current, panes, actual)
                assert actual[0] == "Server" and "#room" in actual
                merged = actual.index("bea")
                assert result[base + merged * 32 + 30] & 12 == 12, ("lost activity", current, panes)
                expected_current = "bea" if current in (old, duplicate) else names[current]
                assert actual[result[s["_current_channel_idx"]]] == expected_current, ("focus moved", current, panes)
                assert text(result, s["_last_pm_nick"]) == "bea"
                assert text(result, s["_notif_pm_nick"]) == "bea"
                if panes:
                    visible = result[s["_pane_win"]:s["_pane_win"] + 2]
                    if old in panes or duplicate in panes:
                        assert merged in visible, ("visible query lost", panes, actual, visible)
                    # Real refill must replace a removed pane, keeping two distinct live slots.
                    result = execute(bytearray(result[:65536]), f"    call {s['_split_refresh']}\n    call {s['_pane_restore']}",
                                     directory, cpu, cycles=10000000)
                    visible = result[s["_pane_win"]:s["_pane_win"] + 2]
                    assert result[s["_pane_split"]] and visible[0] != visible[1]
                    assert all(index < count for index in visible), ("dead pane", panes, visible)
                    focus = panes.index(current)
                    assert result[s["_pane_focus"]] == focus
                    assert result[s["_current_channel_idx"]] == visible[focus]
                    if page.paged_split(s):
                        page.check(result, s)
                cases += 1

        for names, new_nick, expected in (
                (("Server", "ana", "#room"), "ANA", ("Server", "ANA", "#room")),
                (("Server", "ana", "#bea"), "bea", ("Server", "bea", "#bea")),
                (("Server", "ana", "#room"), "#room", ("Server", "#room", "#room")),
                (("Server", "ana", "#room"), "Server", ("Server", "Server", "#room"))):
            sample = setup(names, 1, None)
            string(sample, 0x1900, f":ana!u@h NICK :{new_nick}")
            result = execute(sample, f"    ld hl,$1900\n    call {s['_parse_irc_message']}", directory, cpu)
            actual = tuple(text(result, base + i * 32) for i in range(result[s["_channel_count"]]))
            assert actual == expected, ("case-only/server/channel guard", actual, expected)
            cases += 1
    print(f"{folder}: NICK collision {cases} linked cases OK (focus, flags, split, case-only, protected slots)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    for folder in parser.parse_args().folders:
        check(folder)
