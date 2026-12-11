#!/usr/bin/env python3
"""Linked saves while replayed JOINs await their server echoes.

HOSTPYTHON -B tools/test_save_pending_joins_cpu.py BUILD
Runs the cold CFG parser, registration, IRC parser, login and save overlays.
Only filesystem/transport firmware, overlay loading and UI are hooked.
"""
import argparse
from pathlib import Path

import z80

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import UI_STUBS, overlay_entry, target_kind
from test_c_to_asm_leaves_cpu import word
from test_config_persistence_cpu import Files, text
from test_release_audit_cpu import Z80N, Z80N_ADD_A, Wire, session


def window_names(symbols, memory):
    base = symbols["_channels"]
    active = [bool(memory[base + slot * 32 + 30] & 1) for slot in range(10)]
    count = memory[symbols["_channel_count"]]
    assert 1 <= count <= 10 and active == [slot < count for slot in range(10)], (
        "ACTIVE slots must be exactly 0..channel_count-1", count, active)
    return [text(memory, base + slot * 32) for slot in range(count)]


class Session:
    def __init__(self, symbols, base, folder, channels="#one,#two"):
        self.s, self.folder = symbols, folder
        self.kind = target_kind(symbols)
        directory = "/CFG/" if self.kind == "spectranext" else "/SYS/CONFIG/"
        self.cfg, self.bookmark = directory + "SPECTALK.CFG", directory + "SPTBM2.CFG"
        self.original_bookmark = b"irc.test|6667||#one,#two|Auth|OLD|2\n"
        self.storage = Files(symbols, self.kind, self.cfg, old=(
            b"server=irc.test\r\nport=6667\r\nnick=me\r\n"
            b"autojoin=1\r\nchannels=" + channels.encode() + b"\r\n"))
        self.storage.files[self.bookmark] = bytearray(self.original_bookmark)
        self.wire = Wire(symbols)
        self.calls = []
        self.hooks = {address: self.adapt(callback) for address, callback in self.wire.hooks.items()}
        # Keep the real disconnect/reset path, including its session flags.
        del self.hooks[symbols["_force_disconnect"]]
        del self.hooks[symbols["_overlay_exec_rx"]]
        for name in (*UI_STUBS, "_net_close", "_classic_net_close", "_inbox_reset",
                     "_draw_status_bar_real", "_clear_main_zone", "_channel_context_banner",
                     "_history_save_draft"):
            if name in symbols:
                self.hooks[symbols[name]] = lambda m: None
        self.hooks[symbols["_overlay_exec"]] = self.dispatch
        sample = session(symbols, base)
        for name, value in (("_connection_state", 1), ("_has_esxdos", 1),
                            ("_auth_mode", 0), ("_auth_profile", 0), ("_bookmark_sel", 0),
                            ("_friend_count", 0), ("_ignore_count", 0), ("_notif_enabled", 0),
                            ("_config_dirty", 0), ("_pane_split", 0), ("_pane_req", 0),
                            ("_sw_active", 0), ("_search_mode", 0), ("_search_pending_type", 0),
                            ("_deferred_wrap_active", 0), ("_show_names_list", 0)):
            sample[symbols[name]] = value
        for name in ("_irc_pass", "_nickserv_pass", "_nickserv_nick", "_autojoin_channels"):
            string(sample, symbols[name], "")
        sample[symbols["_srvlog"] + 1] = 0
        loader = parse_map(folder / "SPCTLK9.map")
        entry = overlay_entry(sample, folder, symbols, 8, 0)
        hooks = self.hooks | self.storage.hooks(loader)
        if "_font_load" in loader:
            hooks[loader["_font_load"]] = lambda m: setattr(m, "hl", 1)
        self.memory = self.execute(sample, entry, hooks=hooks)
        assert text(self.memory, symbols["_autojoin_channels"]) == channels, "cold CFG load"
        writer = parse_map(folder / "SPCTLK4.map")
        bookmarks = writer if self.kind == "spectranext" else parse_map(folder / "SPCTLK3.map")
        self.hooks |= self.storage.hooks(writer | bookmarks)

    @staticmethod
    def adapt(callback):
        """Reuse Wire's transport hooks with hooked_run's callee-pop convention."""
        def hook(m):
            before = m.sp
            callback(m)
            consumed = m.sp - before - 2
            m.sp = before
            return consumed
        return hook

    def dispatch(self, m):
        value = word(m.memory, m.sp + 2)
        group, entry = value & 255, value >> 8
        self.calls.append((group, entry))
        address = overlay_entry(m.memory, self.folder, self.s, group, entry)
        self.guard_opcodes(m)
        saved_return = bytes(m.memory[m.sp:m.sp + 2])
        m.memory[m.sp:m.sp + 4] = address.to_bytes(2, "little") + saved_return

    def guard_opcodes(self, m):
        if self.kind == "next":
            for at in range(65535):
                if m.memory[at] == 0xED and m.memory[at + 1] in Z80N:
                    self.guards.add(at)
                    m.set_breakpoint(at)

    def execute(self, memory, entry, hl=0, hooks=None):
        # Same ABI guard as hooked_run; the release-audit shim also covers Z80N.
        m = z80.Z80Machine()
        m.set_memory_block(0, memory)
        m.pc, m.sp, m.hl, m.ix, m.iy = entry, 0xFF56, hl, 0x1234, 0x5678
        m.memory[m.sp:m.sp + 2] = b"\0\0"
        hooks = self.hooks if hooks is None else hooks
        for at in (0, *hooks):
            m.set_breakpoint(at)
        self.guards = set()
        self.guard_opcodes(m)
        m.ticks_to_stop = 40_000_000
        while m.pc:
            if m.pc in hooks:
                consumed = hooks[m.pc](m) or 0
                m.pc, m.sp = word(m.memory, m.sp), m.sp + 2 + consumed
            elif m.pc in self.guards:
                opcode = m.memory[m.pc + 1]
                if m.memory[m.pc] != 0xED or opcode not in Z80N:
                    self.guards.remove(m.pc)
                    m.clear_breakpoint(m.pc)
                else:
                    if opcode in Z80N_ADD_A:
                        pair = Z80N_ADD_A[opcode]
                        setattr(m, pair, (getattr(m, pair) + m.a) & 65535)
                    elif opcode == 0x23:
                        m.a = (m.a << 4 | m.a >> 4) & 255
                    else:
                        raise AssertionError(f"unhandled Z80N ED {opcode:02X} at ${m.pc:04X}")
                    m.pc += 2
            else:
                event = m.run()
                assert not event & m._TICKS_LIMIT_HIT, ("timeout", hex(m.pc))
        assert (m.sp, m.ix, m.iy) == (0xFF58, 0x1234, 0x5678), "SP/IX/IY"
        return bytearray(m.memory)

    def run(self, name, hl=0):
        self.memory = self.execute(self.memory, self.s[name], hl=hl)
        window_names(self.s, self.memory)

    def parse(self, line):
        string(self.memory, self.s["_rx_line"], line)
        self.run("_parse_irc_message", self.s["_rx_line"])

    def command(self, line):
        string(self.memory, self.s["_line_buffer"], line)
        self.run("_parse_user_input", self.s["_line_buffer"])

    def connect(self, expected):
        before = len(self.wire.sent)
        self.wire.lines.append(b":irc.test 001 me :Welcome")
        self.run("_cmd_connect")
        assert self.memory[self.s["_connection_state"]] == 3, "registration failed"
        assert window_names(self.s, self.memory) == ["Server"], "disconnect left channel windows"
        self.parse(":irc.test 376 me :End of MOTD")
        if self.memory[self.s["_nickserv_pass"]]:
            self.parse(":irc.test 900 me account :You are now logged in")
        sent = bytes(self.wire.sent[before:])
        assert b"NICK me\r\n" in sent and b"USER me " in sent, sent
        joins = [line for line in sent.splitlines() if line.startswith(b"JOIN ")]
        assert joins == ([b"JOIN " + expected.encode()] if expected else []), ("reconnect JOIN", joins, expected)

    def check(self, expected, learned, label, unordered=False):
        def channels(actual):
            if not unordered:
                return actual
            items = actual.lower().split(",") if actual else []
            assert len(items) == len(set(items)), (label, "duplicate channels", actual)
            return set(items)

        ram = text(self.memory, self.s["_autojoin_channels"])
        cfg = [line for line in self.storage.files[self.cfg].splitlines() if line.startswith(b"channels=")]
        assert channels(ram) == channels(expected), (label, "RAM", ram, expected)
        assert len(cfg) <= 1, (label, "duplicate CFG key", cfg)
        actual = cfg[0][9:].decode() if cfg else ""
        assert channels(actual) == channels(expected), (label, "CFG", cfg, expected)
        if learned:
            fields = bytes(self.storage.files[self.bookmark]).strip().split(b"|")
            bookmark = ""
            for name in ram.split(",") if ram else ():
                candidate = bookmark + ("," if bookmark else "") + name
                if len(candidate) > 63:
                    break
                bookmark = candidate
            assert fields[3].decode() == bookmark, (label, "bookmark whole-name prefix", fields[3], bookmark)
            assert fields[4:] == [b"Auth", b"AUTH me secret", b"2"], (label, "learned login", fields)
        else:
            assert bytes(self.storage.files[self.bookmark]) == self.original_bookmark, label
        assert self.memory[self.s["_bookmark_sel"]] == 0, "save changed selected bookmark"
        assert self.memory[self.s["_config_dirty"]] == 0, label

    def save(self, expected, learned, label, unordered=False):
        # The second command covers a successful save after AUTH_SAVE became AUTH_LEARNED.
        for attempt in range(2):
            string(self.memory, self.s["_search_pattern"], "unrelated scratch")
            self.command("!save")
            self.check(expected, learned, f"{label}, manual {attempt + 1}", unordered)


def exercise(symbols, base, folder, learned, part_pending, fault=False):
    probe = Session(symbols, base, folder)
    probe.connect("#one,#two")
    if learned:
        probe.memory[symbols["_auth_profile"]] = 2
        probe.command("/login Auth AUTH me secret")
        probe.parse(":irc.test 900 me account :You are now logged in")
        assert probe.memory[symbols["_auth_mode"]] == 3, "login was not confirmed"
        previous_cfg = bytes(probe.storage.files[probe.cfg])
        if fault:
            probe.storage.calls.clear()
            probe.storage.fault = ("write", 0)
        probe.run("_idle_poll")
        if fault:
            assert bytes(probe.storage.files[probe.cfg]) == previous_cfg, "failed bookmark save replaced CFG"
            assert bytes(probe.storage.files[probe.bookmark]) == probe.original_bookmark, "failed bookmark save replaced bookmark"
            assert probe.memory[symbols["_auth_mode"]] == 4, "retry state was lost"
            calls = len(probe.calls)
            for _ in range(3):
                probe.run("_idle_poll")
            assert len(probe.calls) == calls, "failed save retried automatically"
            probe.storage.fault = None
        else:
            probe.check("#one,#two", learned, "automatic save before echoes")
    probe.save("#one,#two", learned, "before echoes")
    probe.parse(":me!user@host JOIN #one")
    assert window_names(symbols, probe.memory) == ["Server", "#one"]
    probe.save("#one,#two", learned, "one echo")
    if part_pending:
        probe.parse(":me!user@host PART #one :bye")
        assert window_names(symbols, probe.memory) == ["Server"]
        probe.save("#two", learned, "confirmed channel parted while another is pending")
    probe.parse(":me!user@host JOIN #two")
    expected = "#two" if part_pending else "#one,#two"
    probe.save(expected, learned, "all remaining echoes")
    if not part_pending:
        probe.parse(":me!user@host PART #one :bye")
        probe.save("#two", learned, "first of two confirmed channels parted")
    probe.run("_force_disconnect")
    probe.connect("#two")
    probe.save("#two", learned, "reconnected before echo")
    probe.parse(":me!user@host JOIN #two")
    probe.parse(":me!user@host PART #two :last channel")
    assert window_names(symbols, probe.memory) == ["Server"]
    probe.save("", learned, "last channel parted")
    probe.run("_force_disconnect")
    probe.connect("")
    probe.save("", learned, "reconnect after last PART")
    return 1


def manual_and_reordered(symbols, base, folder):
    probe = Session(symbols, base, folder)
    probe.connect("#one,#two")
    probe.command("/query friend")
    assert window_names(symbols, probe.memory) == ["Server", "friend"], "pending JOIN opened a window"
    probe.command("/join #ThReE")
    probe.command("/join #THREE")
    assert b"JOIN #ThReE\r\n" in probe.wire.sent, "manual /join sent no JOIN"
    probe.save("#one,#two,#three", False, "manual JOIN with another spelling", unordered=True)
    probe.parse(":me!user@host JOIN #tWo")
    assert set(window_names(symbols, probe.memory)) == {"Server", "friend", "#tWo"}
    probe.save("#one,#two,#three", False, "second replay echo arrives first", unordered=True)
    probe.parse(":irc.test 473 me #ONE :Invite only channel")
    probe.save("#two,#three", False, "rejected pending JOIN", unordered=True)
    probe.parse(":me!user@host JOIN #three")
    probe.save("#two,#three", False, "manual echo and query interleaved", unordered=True)
    probe.parse(":me!user@host PART #TWO :bye")
    probe.save("#three", False, "case-insensitive PART", unordered=True)
    probe.parse(":me!user@host PART #three :last channel")
    assert window_names(symbols, probe.memory) == ["Server", "friend"]
    probe.save("", False, "query survives last channel PART")
    probe.run("_force_disconnect")
    probe.connect("")
    return 1


def manual_without_autojoin(symbols, base, folder):
    probe = Session(symbols, base, folder)
    probe.memory[symbols["_autojoin"]] = 0
    probe.connect("")
    probe.command("/join #new,&local")
    probe.memory[symbols["_auth_profile"]] = 2
    probe.command("/login Auth AUTH me secret")
    probe.parse(":irc.test 900 me account :You are now logged in")
    probe.parse(":other!user@host PART &local")
    probe.parse(":op!user@host KICK #new other :bye")
    probe.run("_idle_poll")
    probe.check("#new,&local", True, "manual JOIN list during login with autojoin disabled")
    probe.parse(":irc.test 477 me &local :A registered nick is required")
    probe.parse(":me!user@host JOIN #new")
    probe.parse(":irc.test 477 me #new :Only registered users can send messages")
    assert window_names(symbols, probe.memory) == ["Server", "#new"]
    probe.save("#new", True, "477 releases only the pending channel")
    probe.parse(":op!user@host KICK #new me :bye")
    probe.save("", True, "own KICK removes the last joined channel")
    return 1


def full_reservations(symbols, base, folder):
    names = ["#" + chr(97 + i) * 20 for i in range(9)]
    all_channels = ",".join(names)
    assert len(all_channels) == 197
    probe = Session(symbols, base, folder, channels=all_channels)
    probe.connect(all_channels)
    probe.memory[symbols["_auth_profile"]] = 2
    probe.command("/login Auth AUTH me secret")
    probe.parse(":irc.test 900 me account :You are now logged in")
    probe.run("_idle_poll")
    probe.check(all_channels, True, "automatic save of nine reservations")
    probe.save(all_channels, True, "nine reservations at full CFG capacity")
    for name in reversed(names[1:]):
        probe.parse(f":me!user@host JOIN {name}")
    assert window_names(symbols, probe.memory) == ["Server", *reversed(names[1:])]
    probe.save(all_channels, True, "eight echoes arrive in reverse order", unordered=True)
    probe.parse(f":irc.test 473 me {names[0]} :Invite only channel")
    probe.save(",".join(names[1:]), True, "last reservation rejected", unordered=True)
    replacement = "#" + "z" * 20
    probe.command("/join " + replacement)
    expected = ",".join([*names[1:], replacement])
    assert len(expected) == 197
    probe.save(expected, True, "rejected reservation slot reused", unordered=True)
    probe.parse(f":me!user@host JOIN {replacement}")
    windows = window_names(symbols, probe.memory)
    assert len(windows) == 10 and set(windows[1:]) == {*names[1:], replacement}
    probe.save(expected, True, "all nine echoes confirmed", unordered=True)
    bookmark = bytes(probe.storage.files[probe.bookmark]).split(b"|")[3]
    assert len(bookmark) == 43 and all(len(name) == 21 for name in bookmark.split(b",")), (
        "bookmark truncated a channel name", bookmark)
    assert len(text(probe.memory, symbols["_autojoin_channels"])) == 197
    return 1


def echo_before_login_save(symbols, base, folder, fault=None):
    probe = Session(symbols, base, folder)
    probe.connect("#one,#two")
    probe.memory[symbols["_auth_profile"]] = 2
    probe.command("/login Auth AUTH me secret")
    probe.parse(":irc.test 900 me account :You are now logged in")
    assert probe.memory[symbols["_auth_mode"]] == 3, "login was not confirmed"
    if fault:
        previous_cfg = bytes(probe.storage.files[probe.cfg])
        probe.storage.calls.clear()
        probe.storage.fault = fault
        probe.run("_idle_poll")
        assert bytes(probe.storage.files[probe.cfg]) == previous_cfg, "failed save replaced CFG"
        assert probe.memory[symbols["_auth_mode"]] == 4, "failed save lost retry state"
        assert text(probe.memory, symbols["_autojoin_channels"]) == "#one,#two"
        if fault == ("write", 0):
            assert bytes(probe.storage.files[probe.bookmark]) == probe.original_bookmark
        else:
            assert bytes(probe.storage.files[probe.bookmark]).split(b"|")[3] == b"#one,#two"
    probe.parse(":me!user@host JOIN #one")
    assert window_names(symbols, probe.memory) == ["Server", "#one"]
    if fault:
        probe.storage.fault = None
        probe.save("#one,#two", True, "first retry after one echo")
    else:
        probe.run("_idle_poll")
        probe.check("#one,#two", True, "first automatic login save after one echo")
        probe.save("#one,#two", True, "manual save after first automatic save with one echo")
    before = len(probe.wire.sent)
    probe.command("/part #one")
    assert bytes(probe.wire.sent[before:]) == b"PART #one\r\n", "manual PART was not sent"
    assert window_names(symbols, probe.memory) == ["Server"]
    probe.save("#two", True, "manual PART before server echo while another JOIN is pending")
    probe.parse(":me!user@host PART #one")
    probe.save("#two", True, "manual PART after server echo while another JOIN is pending")
    probe.run("_force_disconnect")
    probe.connect("#two")
    return 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, base = load(args.folder)
    checks = sum(exercise(symbols, base, args.folder, learned, part_pending)
                 for learned in (False, True) for part_pending in (False, True))
    checks += exercise(symbols, base, args.folder, True, True, fault=True)
    checks += manual_and_reordered(symbols, base, args.folder)
    checks += manual_without_autojoin(symbols, base, args.folder)
    checks += full_reservations(symbols, base, args.folder)
    checks += sum(echo_before_login_save(symbols, base, args.folder, fault)
                  for fault in (None, ("write", 0), ("write", 1)))
    print(f"{target_kind(symbols)}: {checks} linked JOIN replay/save/PART/reconnect scenarios; "
          "automatic and repeated manual saves preserve CFG/RAM/bookmark; bookmark failure retries; SP/IX/IY intact")


if __name__ == "__main__":
    main()
