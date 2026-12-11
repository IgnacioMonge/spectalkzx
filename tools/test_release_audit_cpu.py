#!/usr/bin/env python3
"""Linked CPU checks for the 1.5.0 pre-release audit fixes (resident ASM).

snapshot: snapshot_autojoin_channels() never stores part of a channel name.
scratch:  the status-bar network scratch stays clear of the BPE return stack.
scroll:   the chat scroll keeps interrupts off while a paged overlay runs
          (Spectranext cartridge mapped, native Next overlay page mapped).
split:    split_end() finishes a wrap still printing in the other pane before
          it restores the full-width layout.
welcome:  cmd_connect() adopts the nick confirmed by 001, so a self JOIN under
          a truncated nick still opens its window.
autojoin: a second end of MOTD does not send the autojoin JOIN again.
needreg:  477 for a channel we are in keeps its window.
topic:    "/topic #chan " queries the topic instead of clearing it.
help:     !help restarts the shared auto-close counter.
cancel:   the split-view paging cancel line leaves current_attr alone.
query:    /query refuses a channel name.
save:     the idle login save waits while a search is queued or running, and
          ends a history browse, whose draft it overwrites.
search:   a search sends a PONG for the lines its drain dropped, then its
          command; it is refused while a cancelled /names still waits for
          its end.
channels: channels= retains nine full supported names; the bookmark/search
          snapshot keeps whole names within 63 bytes. nickpass= keeps 63.
profile:  !save rewrites a learned-login bookmark with the live channel
          list when connected (from the bookmark selector too) and with the
          stored one for a login just confirmed; offline it leaves that
          bookmark alone. Leftover scratch never reaches it.
identify: /id sends the typed password whole and keeps it only when it fits
          (63 characters), so the stored one is never a cut copy.
mode:     a MODE line without modes notifies "(unknown)" in plain text (the
          notification builder does not expand BPE tokens).
part:     "PART :#chan", the channel as the trailing parameter, leaves the
          channel as "PART #chan" does, with no reason.
ctcp:     after a CTCP reply, VERSION/PING/TIME requests get none until the
          per-second tick has run the cooldown out; ACTION still shows.
atlas:    Spectranext reports "Overlay load failed" for a SPECTALK.OVL of
          another target (no bootstrap after the header) instead of running
          its first payload as the bootstrap.
nickcolor: a saved nickcolor= survives the startup apply_theme(); without
          one, and after every theme change, the theme's own choice applies,
          always 0 or 1 (the value !save writes).
more:     the MORE prompt ends as BREAK does (cancel line, flush, search
          cancelled) after HELP_TIMEOUT_FRAMES frames without a key; native
          Next runs its SPCTLK7 entry 8 under z88dk-ticks.
login:    a login the server has not confirmed gives way, on disconnect or
          to an /id too long to store, to the login it replaced (none if
          there was none), also after a second attempt; a confirmed one stays,
          and a login that replaced it while none was pending never returns.
switcher: while a wrap defers the selector rebuild, no key acts on its old
          labels, and opening the selector (or trying to, with one window)
          ends history browsing, whose draft shares its scratch (host C of
          the main-loop block of this checkout's src/spectalk.c, so it runs
          on every target).

Usage: tools/test_release_audit_cpu.py BUILD_FOLDER
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

import z80

import spxn_page_model
from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import (AUTH_LEARNED, AUTH_LEGACY, AUTH_PENDING, AUTH_SAVE, UI_STUBS,
                                auth_fixture, capture_with_nop, captured, install_send_capture,
                                load_config_fixture, overlay_entry, stub, target_kind)

SP = 0xFF50


def ret(machine, drop=0, hl=None):
    """Return from a hooked routine, dropping callee-popped argument bytes."""
    memory = machine.memory
    machine.pc = memory[machine.sp] | memory[machine.sp + 1] << 8
    machine.sp += 2 + drop
    if hl is not None:
        machine.hl = hl


def cstring(machine, address):
    memory = machine.memory
    end = address
    while memory[end]:
        end += 1
    return bytes(memory[address:end])


class Wire:
    """Python stand-ins for the transport, waits and keyboard of one target."""

    def __init__(self, symbols, lines=()):
        self.sent, self.lines, self.symbols = bytearray(), list(lines), symbols
        table = {
            ("_net_send_string", "_uart_send_string"): self.send_string,
            ("_net_send_line", "_uart_send_line"): self.send_line,
            ("_net_send_byte", "_ay_uart_send"): self.send_byte,
            ("_net_send_crlf", "_uart_send_crlf"): self.send_crlf,
            ("_try_read_line_nodrain",): self.read_line,
            ("_classic_net_connect", "_net_connect"): lambda m: ret(m, 5, 1),
            ("_classic_net_start_stream",): lambda m: ret(m, 0, 1),
            ("_in_inkey", "_net_take_closed"): lambda m: ret(m, 0, 0),
            ("_overlay_exec_rx", "_overlay_exec"): lambda m: ret(m, 2),
            ("_force_disconnect", "_classic_clock_init", "_clock_init", "_sntp_udp_fallback",
             "_clock_sync_fallback", "_classic_net_prepare", "_frame_wait_drain", "_net_frame_wait",
             "_frame_wait", "_net_pump_rx", "_uart_drain_to_buffer"): ret,
        }
        self.hooks = {symbols[name]: action for names, action in table.items()
                      for name in names if name in symbols}

    def send_string(self, machine):
        self.sent += cstring(machine, machine.hl)
        ret(machine)

    def send_line(self, machine):
        self.sent += cstring(machine, machine.hl) + b"\r\n"
        ret(machine)

    def send_byte(self, machine):
        self.sent.append(machine.l)
        ret(machine)

    def send_crlf(self, machine):
        self.sent += b"\r\n"
        ret(machine)

    def read_line(self, machine):
        if not self.lines:
            return ret(machine, 0, 0)
        line = self.lines.pop(0)
        machine.set_memory_block(self.symbols["_rx_line"], line + b"\0")
        machine.set_memory_block(self.symbols["_rx_last_len"], len(line).to_bytes(2, "little"))
        ret(machine, 0, 1)


# Second byte of the ED-prefixed Z80N opcodes. The z80 module has none of them
# and would run each as a two-byte NOP, so on a native Next build call() stops
# at every one it is about to execute. It runs the four the resident C code
# uses itself (add hl/de/bc,a and swapnib: no flags change; z80n_shim() checks
# them against z88dk-ticks) and stops the check at any other, instead of going
# on with a wrong CPU.
Z80N = frozenset((0x23, 0x24, 0x27, 0x28, 0x29, 0x2A, 0x2B, 0x2C, 0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36,
                  0x8A, 0x90, 0x91, 0x92, 0x93, 0x94, 0x95, 0x98, 0xA4, 0xA5, 0xAC, 0xB4, 0xB7, 0xBC))
Z80N_ADD_A = {0x31: "hl", 0x32: "de", 0x33: "bc"}
GUARD_Z80N = False


class Z80NOpcode(AssertionError):
    pass


def call(memory, entry, ticks=4_000_000, sample=None, hl=0, wire=None):
    """Run entry until it returns to address 0; sample(machine) every slice."""
    image = bytearray(memory[:65536])
    image[SP:SP + 2] = b"\0\0"
    machine = z80.Z80Machine()
    machine.set_memory_block(0, image)
    hooks = wire.hooks if wire else {}
    for address in hooks:
        machine.set_breakpoint(address)
    guard = {at for at in range(0xFFFF) if image[at] == 0xED and image[at + 1] in Z80N} if GUARD_Z80N else ()
    for address in guard:
        machine.set_breakpoint(address)
    machine.set_output_callback(lambda port, value: None)
    machine.set_input_callback(lambda port: 0xFF)
    machine.pc, machine.sp, machine.ix, machine.iy = entry, SP, 0x1234, 0x5678
    machine.hl = hl
    machine.iff1 = machine.iff2 = 0
    machine.set_breakpoint(0)
    spent = 0
    while machine.pc != 0:
        if machine.pc in hooks:
            hooks[machine.pc](machine)
            continue
        if machine.pc in guard:
            opcode = machine.memory[machine.pc + 1]
            if opcode in Z80N_ADD_A:
                pair = Z80N_ADD_A[opcode]
                setattr(machine, pair, (getattr(machine, pair) + machine.a) & 0xFFFF)
            elif opcode == 0x23:
                machine.a = (machine.a << 4 | machine.a >> 4) & 0xFF
            else:
                raise Z80NOpcode(f"Z80N opcode ED {opcode:02X} at ${machine.pc:04X}")
            machine.pc += 2
            continue
        machine.ticks_to_stop = 64
        machine.run()
        spent += 64
        assert spent < ticks, "routine did not return"
        if sample:
            sample(machine)
    assert machine.sp == SP + 2, "stack not balanced"
    return machine, bytearray(machine.memory)


def z80n_shim(memory):
    """The four Z80N opcodes call() runs must leave what z88dk-ticks leaves."""
    code = bytes((0x21, 0xD7, 0x9C, 0xE5, 0xF1,             # ld hl,$9CD7 / push hl / pop af: A=$9C F=$D7
                  0x21, 0xF0, 0x12, 0x11, 0xF0, 0xFF, 0x01, 0xFF, 0x00,
                  0xED, 0x31, 0xED, 0x32, 0xED, 0x33,       # add hl,a / add de,a / add bc,a
                  0xED, 0x23,                               # swapnib
                  0x22, 0x10, 0x42, 0xED, 0x53, 0x12, 0x42, 0xED, 0x43, 0x14, 0x42,
                  0xF5, 0xE1, 0x22, 0x16, 0x42, 0xC9))      # push af / pop hl / ld ($4216),hl / ret
    with tempfile.TemporaryDirectory(prefix="release-audit-z80n-") as temporary:
        reference = execute(bytearray(memory), "call $4300", "defb " + ",".join(str(byte) for byte in code),
                            Path(temporary), "z80n")
    sample = bytearray(memory)
    sample[0x4300:0x4300 + len(code)] = code
    _, shimmed = call(sample, 0x4300)
    wanted = bytes((0x8C, 0x13, 0x8C, 0x00, 0x9B, 0x01, 0xD7, 0xC9))    # HL DE BC, then F and A
    assert bytes(reference[0x4210:0x4218]) == wanted, ("z88dk-ticks", bytes(reference[0x4210:0x4218]).hex())
    assert bytes(shimmed[0x4210:0x4218]) == wanted, ("call() Z80N opcodes", bytes(shimmed[0x4210:0x4218]).hex())
    print("z80n: add hl/de/bc,a and swapnib run in call() as in z88dk-ticks")


def snapshot(symbols, memory):
    base, pattern = symbols["_channels"], symbols["_search_pattern"]
    cases = (
        ["#abcdefgh"] * 7,                       # 69 bytes wanted, 63 fit
        ["#" + "x" * 20, "&" + "y" * 20, "#" + "z" * 20, "#tail"],
        ["#" + "a" * 28, "#" + "b" * 28, "#c"],  # the second one cannot fit, the third could
        ["#one", "#two"],
    )
    for names in cases:
        sample = bytearray(memory)
        sample[base:base + 320] = bytes(320)
        string(sample, base, "Server")
        sample[base + 30] = 0x03
        for slot, name in enumerate(names, 1):
            string(sample, base + slot * 32, name)
            sample[base + slot * 32 + 30] = 0x01
        sample[pattern - 1] = 0xA5
        sample[pattern:pattern + 64] = b"\xEE" * 64
        sample[pattern + 64] = 0x5A
        sample[symbols["_connection_state"]] = 3
        machine, result = call(sample, symbols["_snapshot_autojoin_channels"])
        assert (machine.ix, machine.iy) == (0x1234, 0x5678), "snapshot changed IX/IY"
        assert (result[pattern - 1], result[pattern + 64]) == (0xA5, 0x5A), "snapshot wrote outside search_pattern"
        text = bytes(result[pattern:pattern + 64])
        assert 0 in text, "snapshot left search_pattern unterminated"
        items = text[:text.index(0)].decode().split(",")
        expected, room = [], 63
        for name in names:
            need = len(name) + (1 if expected else 0)
            if need > room:
                break
            expected.append(name)
            room -= need
        assert items == expected, ("partial channel stored", names, items)
    print(f"snapshot: {len(cases)} channel sets keep whole names within 63 bytes")


def scratch(symbols, memory):
    short, stack, pointer = symbols["_net_short_buf"], symbols["bpe_rstack"], symbols["bpe_rsp"]
    sample = bytearray(memory)
    sample[stack:pointer] = bytes(range(0xB0, 0xC0))
    sample[pointer:pointer + 2] = (stack + 4).to_bytes(2, "little")
    string(sample, symbols["_network_name"], "")
    string(sample, symbols["_irc_server"], "irc.examplenet.org")
    # pagination_pause() redraws the status bar while main_puts holds pending operands.
    machine, result = call(sample, symbols["_extract_network_short"], hl=symbols["_irc_server"])
    assert machine.hl == short and bytes(result[short:short + 11]) == b"examplenet\0", "network short name changed"
    assert result[stack:pointer + 2] == sample[stack:pointer + 2], "network short name overwrote pending BPE operands"
    assert short + 12 <= stack or short >= pointer + 2, "status scratch overlaps the BPE return stack"
    print("scratch: network short name leaves 16 BPE stack bytes and its pointer intact")


def scroll(symbols, memory, kind):
    flag = {"spectranext": "_spxn_rom_held", "next": "_next_overlay_active"}.get(kind)
    for held in ((0, 1) if flag else (0,)):
        for split in (0, 1):
            sample = bytearray(memory)
            sample[0x4000:0x5B00] = bytes((i * 7 + 3) & 0xFF for i in range(0x1B00))
            sample[symbols["_pane_split"]] = split
            sample[symbols["_pane_x0"]] = 32 * split
            sample[symbols["_pane_w"]] = 32 if split else 64
            if flag:
                sample[symbols[flag]] = held
            enabled = []
            machine, result = call(sample, symbols["_scroll_main_zone"], sample=lambda m: enabled.append(m.iff1))
            assert not machine.iff1, "scroll returned with interrupts enabled"
            if held:
                assert not any(enabled), (kind, "scroll enabled interrupts while the overlay page is mapped")
            elif kind != "next":
                # Without an overlay the scroll still services IM1 (Classic frame accounting).
                assert any(enabled), (kind, "scroll no longer opens its interrupt window")
            if kind != "next":      # the zxnDMA copy is not emulated here
                row = lambda r, x: 0x5800 + r * 32 + x
                first = 16 if split else 0
                for r in range(4 if split else 3, 19):
                    assert result[row(r, first):row(r, 32)] == sample[row(r + 1, first):row(r + 1, 32)], \
                        ("scroll attributes", held, split, r)
    print(f"scroll: {kind} keeps DI with a paged overlay mapped" if flag else f"scroll: {kind} interrupt window unchanged")


def split_end(symbols, memory, folder, kind):
    base = symbols["_channels"]
    for wrap_pane in (0, 1):
        sample = bytearray(memory)
        if spxn_page_model.paged_split(symbols):    # split_off runs from the Inbox page
            spxn_page_model.install(sample, symbols, folder)
        sample[symbols["_net_pump_rx"]] = 0xC9
        sample[base:base + 320] = bytes(320)
        for slot, (name, flags) in enumerate((("Server", 3), ("#left", 1), ("#right", 1))):
            string(sample, base + slot * 32, name)
            sample[base + slot * 32 + 30] = flags
        text = symbols["_rx_line"]
        string(sample, text, "tail of a long chat message that still has three rows to print in its pane " * 2)
        for name, value in (("_channel_count", 3), ("_current_channel_idx", 1), ("_overlay_mode", 0),
                            ("_pane_split", 1), ("_pane_focus", 0), ("_pane_cur", wrap_pane),
                            ("_pane_x0", 32 * wrap_pane), ("_pane_w", 31 + wrap_pane),
                            ("_main_line", 10), ("_main_col", 3), ("_wrap_indent", 3),
                            ("_deferred_wrap_active", 1), ("_pagination_active", 0)):
            sample[symbols[name]] = value
        sample[symbols["_pane_win"]:symbols["_pane_win"] + 2] = bytes((1, 2))
        sample[symbols["_pane_saved"]:symbols["_pane_saved"] + 5] = bytes((4, 0, 0, 0xFF, 0xFF))
        sample[symbols["_deferred_wrap_p"]:symbols["_deferred_wrap_p"] + 2] = text.to_bytes(2, "little")
        machine, result = call(sample, symbols["_split_end"], ticks=40_000_000)
        state = {name: result[symbols[name]] for name in
                 ("_deferred_wrap_active", "_pane_split", "_pane_x0", "_pane_w", "_pane_cur",
                  "_wrap_indent", "_main_line", "_main_col", "_pane_req")}
        assert state == {"_deferred_wrap_active": 0, "_pane_split": 0, "_pane_x0": 0, "_pane_w": 64,
                         "_pane_cur": 0, "_wrap_indent": 0, "_main_line": 3, "_main_col": 0,
                         "_pane_req": 0}, ("split_end left a wrap or pane state behind", wrap_pane, state)
        assert (machine.ix, machine.iy) == (0x1234, 0x5678), "split_end changed IX/IY"
        if spxn_page_model.paged_split(symbols):
            spxn_page_model.check(result, symbols, entered=True)
    print("split: split_end drains a pending wrap in either pane, then restores 64 columns")


def session(symbols, memory, names=()):
    """Registered IRC session as nick "me" with the given extra windows."""
    sample = bytearray(memory)
    base = symbols["_channels"]
    sample[base:base + 320] = bytes(320)
    for slot, (name, flags) in enumerate((("Server", 3), *((name, 1) for name in names))):
        string(sample, base + slot * 32, name)
        sample[base + slot * 32 + 30] = flags
    for name, value in (("_channel_count", 1 + len(names)), ("_current_channel_idx", 0),
                        ("_connection_state", 3), ("_overlay_mode", 0)):
        sample[symbols[name]] = value
    sample[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = base.to_bytes(2, "little")
    string(sample, symbols["_irc_nick"], "me")
    string(sample, symbols["_irc_server"], "irc.test")
    string(sample, symbols["_irc_port"], "6667")
    return sample


def parse(symbols, memory, line, wire):
    buffer = symbols["_rx_line"]
    memory = bytearray(memory)
    string(memory, buffer, line)
    return call(memory, symbols["_parse_irc_message"], ticks=40_000_000, hl=buffer, wire=wire)[1]


def window_names(symbols, memory):
    base = symbols["_channels"]
    return [bytes(memory[base + i * 32:base + i * 32 + 30]).split(b"\0")[0].decode()
            for i in range(memory[symbols["_channel_count"]])]


def welcome(symbols, memory):
    for confirmed in ("longnicknam", "longnickname12345"):
        sample = session(symbols, memory)
        sample[symbols["_connection_state"]] = 1
        string(sample, symbols["_irc_nick"], "longnickname12345")
        wire = Wire(symbols, [f":irc.test 001 {confirmed} :Welcome to the test network {confirmed}".encode()])
        _, result = call(sample, symbols["_cmd_connect"], ticks=200_000_000, wire=wire)
        assert result[symbols["_connection_state"]] == 3, "001 did not complete registration"
        nick = bytes(result[symbols["_irc_nick"]:symbols["_irc_nick"] + 18]).split(b"\0")[0].decode()
        assert nick == confirmed, ("cmd_connect kept the unconfirmed nick", nick, confirmed)
        assert b"NICK longnickname12345\r\n" in wire.sent and b"USER " in wire.sent
        joined = parse(symbols, result, f":{confirmed}!user@host JOIN #retro", Wire(symbols))
        assert window_names(symbols, joined) == ["Server", "#retro"], "self JOIN under the confirmed nick opened no window"
    print("welcome: cmd_connect adopts the 001 nick; a self JOIN under it opens its window")


def autojoin(symbols, memory):
    sample = session(symbols, memory)
    sample[symbols["_autojoin"]] = 1
    string(sample, symbols["_autojoin_channels"], "#a,#b")
    sample[symbols["_autojoin_defer_flags"]] = 0
    wire = Wire(symbols)
    _, first = call(sample, symbols["_h_motd_done"], ticks=40_000_000, wire=wire)
    assert wire.sent.count(b"JOIN #a,#b\r\n") == 1, ("first end of MOTD", bytes(wire.sent))
    _, second = call(first, symbols["_h_motd_done"], ticks=40_000_000, wire=wire)
    assert wire.sent.count(b"JOIN #a,#b\r\n") == 1, "a second end of MOTD sent the autojoin again"
    print("autojoin: one JOIN per session across two ends of MOTD")


def needreg(symbols, memory):
    text = "You need to be identified to a registered account to message this channel"
    wire = Wire(symbols)
    joined = parse(symbols, session(symbols, memory, ["#modded", "#other"]),
                   f":irc.test 477 me #modded :{text}", wire)
    assert window_names(symbols, joined) == ["Server", "#modded", "#other"], "477 closed a joined channel"
    outside = session(symbols, memory, ["#other"])
    refused = parse(symbols, outside, f":irc.test 477 me #closed :{text}", wire)
    assert window_names(symbols, refused) == ["Server", "#other"]
    cursor = lambda image: (image[symbols["_main_line"]], image[symbols["_main_col"]])
    assert cursor(refused) != cursor(outside), "477 refusal was not shown"   # no font in this image
    banned = parse(symbols, session(symbols, memory, ["#other"]), ":irc.test 474 me #closed :banned", wire)
    assert window_names(symbols, banned) == ["Server", "#other"] and not wire.sent
    print("needreg: 477 keeps a joined window and still shows the refusal")


def topic(symbols, memory):
    for typed, expected in (("#retro ", b"TOPIC #retro\r\n"), ("#retro   ", b"TOPIC #retro\r\n"),
                            ("#retro", b"TOPIC #retro\r\n"),
                            ("#retro new text", b"TOPIC #retro :new text\r\n")):
        sample = session(symbols, memory, ["#retro"])
        buffer = symbols["_temp_input"]
        string(sample, buffer, typed)
        wire = Wire(symbols)
        call(sample, symbols["_cmd_topic"], ticks=40_000_000, hl=buffer, wire=wire)
        assert bytes(wire.sent) == expected, ("/topic", typed, bytes(wire.sent))
    print("topic: a trailing space after the channel queries the topic")


def help_timer(symbols, memory):
    sample = session(symbols, memory)
    timer = symbols["_sw_timeout"]
    sample[timer:timer + 2] = (4500).to_bytes(2, "little")     # left by an auto-close
    _, result = call(sample, symbols["_sys_help"], ticks=4_000_000, wire=Wire(symbols))
    assert result[symbols["_overlay_mode"]] == 1, "help did not open"
    assert result[timer:timer + 2] == b"\0\0", "help inherited an expired auto-close counter"
    print("help: !help restarts the auto-close counter")


def cancel(symbols, memory):
    for split in (0, 1):
        sample = session(symbols, memory, ["#left", "#right"])
        for name, value in (("_pane_split", split), ("_pane_x0", 0), ("_pane_w", 31 if split else 64),
                            ("_current_attr", 0x45)):
            sample[symbols[name]] = value
        sample[symbols["_theme_attrs"] + 15] = 0x42
        text = symbols["_temp_input"]
        string(sample, text, "Cancelled")
        _, result = call(sample, symbols["_pagination_cancel_line"], ticks=4_000_000, hl=text)
        assert result[symbols["_current_attr"]] == 0x45, ("cancel line changed current_attr", split)
        assert result[0x5800 + 19 * 32] == 0x42, ("cancel line colour", split)
    print("cancel: the paging cancel line keeps current_attr in both layouts")


def query(symbols, memory):
    for typed, names in (("#retro", ["Server"]), ("&local", ["Server"]), ("ana", ["Server", "ana"])):
        sample = session(symbols, memory)
        text = symbols["_temp_input"]
        string(sample, text, typed)
        _, result = call(sample, symbols["_cmd_query"], ticks=40_000_000, hl=text, wire=Wire(symbols))
        assert window_names(symbols, result) == names, ("/query", typed, window_names(symbols, result))
    print("query: /query opens nick windows only")


def idle_save(symbols, memory):
    # search_pattern holds a search's argument from start_search_command() on (search_pending_type),
    # its filter while search_mode is set, and history_draft while hist_pos is not -1.
    for mode, paging, browsing, saves in ((1, 1, 0, 0), (0, 1, 0, 0), (1, 1, 1, 0), (0, 0, 1, 1), (0, 0, 0, 1)):
        sample = session(symbols, memory)
        sample[symbols["_auth_mode"]] = 3      # AUTH_SAVE
        sample[symbols["_search_mode"]] = mode
        sample[symbols["_search_pending_type"]] = paging     # PEND_LIST, queued or running
        sample[symbols["_hist_pos"]] = 2 if browsing else 0xFF
        string(sample, symbols["_search_pattern"], "filter")
        calls = []
        wire = Wire(symbols)
        wire.hooks[symbols["_cmd_save"]] = lambda machine: (calls.append(1), ret(machine))
        _, result = call(sample, symbols["_idle_poll"], ticks=4_000_000, wire=wire)
        assert len(calls) == saves, ("idle login save", mode, paging, browsing, len(calls))
        assert result[symbols["_hist_pos"]] == (0xFF if saves or not browsing else 2), \
            ("the save left history browsing on its overwritten draft", mode, paging, browsing)
    print("save: the idle login save waits for a search and ends a history browse")


def search_send(symbols, memory):
    # PEND_LIST, PEND_WHO, PEND_SEARCH_CHAN, PEND_SEARCH_USER
    for kind, pattern, command in ((1, "#retro", b"LIST #retro"), (2, "ana", b"WHO ana"),
                                   (3, "retro", b"LIST *retro*"), (4, "ana", b"WHO ana")):
        sample = session(symbols, memory)
        sample[symbols["_search_pending_type"]] = kind
        string(sample, symbols["_search_pattern"], pattern)
        wire = Wire(symbols)
        call(sample, symbols["_send_pending_search_command"], ticks=4_000_000, wire=wire)
        assert bytes(wire.sent) == b"PONG irc.test\r\n" + command + b"\r\n", \
            ("a search must answer a PING its drain may have dropped, then send its command", kind, bytes(wire.sent))
    print("search: a search sends a PONG for the lines its drain dropped, then its command")


def search_progress(symbols, memory):
    # Just before expiry, only numerics for the outstanding LIST or WHO extend the wait.
    for mode in (1, 2):
        for line, expected in ((b"PING :token", 250), (b":other!u@h PRIVMSG #retro :hello", 250),
                               (b":s 321 me Channel :Users", 0 if mode == 1 else 250),
                               (b":s 322 me #other 3 :topic", 0 if mode == 1 else 250),
                               (b":s 352 me #c user host server nick H :0 Name", 0 if mode == 2 else 250)):
            sample = session(symbols, memory)
            sample[symbols["_rb_head"]] = 1  # enter the linked RX loop; Wire supplies a complete line
            sample[symbols["_search_mode"]] = mode
            sample[symbols["_search_flush_state"]] = 2
            sample[symbols["_pagination_active"]] = 1
            sample[symbols["_pagination_timeout"]] = 250
            string(sample, symbols["_search_pattern"], "unmatched")
            wire = Wire(symbols, [line])
            _, result = call(sample, symbols["_process_irc_data"], wire=wire)
            assert not wire.lines and result[symbols["_pagination_timeout"]] == expected, (mode, line)
    print("search: only replies to the outstanding query refresh the response timeout")


def search_refused(symbols, memory):
    # A manual /names cancelled at MORE still waits for its 366: its end would stop the new search's paging.
    for waiting, queued in ((1, 0), (0, 1)):
        sample = session(symbols, memory)
        for name, value in (("_names_pending", waiting), ("_names_was_manual", waiting), ("_post_cancel_quiet", 0),
                            ("_search_pending_type", 0), ("_pagination_active", 0)):
            sample[symbols[name]] = value
        text = symbols["_temp_input"]
        string(sample, text, "#retro")
        _, result = call(sample, symbols["_cmd_list"], ticks=40_000_000, hl=text, wire=Wire(symbols))
        state = (result[symbols["_search_pending_type"]], result[symbols["_pagination_active"]])
        assert state == (queued, queued), ("/list while a cancelled /names waits for its end", waiting, state)
    print("search: none starts while a cancelled /names waits for its end")


def field(symbols, memory, name, size=64):
    return bytes(memory[symbols[name]:symbols[name] + size]).split(b"\0")[0].decode("latin-1")


def channels(symbols, memory, folder, kind):
    six = "#zxspectrum,#retrocomputing,#spectrumnext,#speccy,#amstradcpc,#c64"     # 66 characters
    exact = "#" + "a" * 20 + ",#" + "b" * 20 + ",#" + "c" * 18                     # 63: fits whole
    comma = "#" + "a" * 20 + ",#" + "b" * 20 + ",#" + "c" * 18 + ",#next"         # cut lands on the comma
    nine = ",".join("#" + chr(97 + i) * 20 for i in range(9))
    cases = ((six, six.rsplit(",", 1)[0]), (exact, exact), (comma, exact),
             ("#one,#two", "#one,#two"), (nine, ",".join(nine.split(",")[:2])))
    with tempfile.TemporaryDirectory(prefix="release-audit-") as temporary:
        for line, expected in cases:
            result = load_config_fixture(symbols, memory, folder, Path(temporary),
                                         "z80n" if kind == "next" else "z80",
                                         f"nick=me\r\nchannels={line}\r\nautojoin=1\r\n")
            assert field(symbols, result, "_autojoin_channels", 198) == line, ("channels= reload", line)
            assert field(symbols, result, "_search_pattern") == expected, ("channels= snapshot", expected)
        for password in ("n" * 40, "n" * 80):       # nickpass= keeps what /id can store
            result = load_config_fixture(symbols, memory, folder, Path(temporary),
                                         "z80n" if kind == "next" else "z80",
                                         f"nick=me\r\nnickpass={password}\r\n")
            assert field(symbols, result, "_nickserv_pass") == password[:63], ("nickpass= reload", len(password))
    print("channels: all nine names reload; the smaller snapshot contains whole names only")


def profile(symbols, memory, kind):
    config = (3, 1)                              # SPCTLK4 entry 1
    store = (3, 3) if kind == "spectranext" else (2, 2)      # bookmark store group, save entry
    prefix = "#stored,#list,#abcdefghijklmnopqrst,#abcdefghijklmnopqrsu"
    stored = prefix + ",#anotherlongchannel"
    cases = (                # state, UI mode, auth_mode, auth_profile, bookmark channel field
        (1, 0, 2, 2, None), (1, 6, 2, 2, None),              # offline: the bookmark is not rewritten
        (3, 0, 2, 2, b"#live"), (3, 6, 2, 2, b"#live"), (3, 3, 2, 2, b"#live"),
        (3, 0, 3, 2, prefix.encode()), (1, 0, 3, 2, prefix.encode()),     # AUTH_SAVE: login just confirmed
        (3, 0, 2, 0, None), (3, 0, 0, 2, None), (1, 0, 0, 2, None),         # no profile, or no learned login
    )
    for state, mode, auth, slot, expected in cases:
        sample = session(symbols, memory, ["#live"] if state == 3 else [])
        for name, value in (("_connection_state", state), ("_overlay_mode", mode),
                            ("_auth_mode", auth), ("_auth_profile", slot), ("_bookmark_sel", 0)):
            sample[symbols[name]] = value
        string(sample, symbols["_autojoin_channels"], stored)
        pattern = symbols["_search_pattern"]
        sample[pattern:pattern + 4] = b"\x01\x02x\0"           # left there by !theme or the switcher
        seen = []
        wire = Wire(symbols)

        def loaded(machine):
            target = tuple(machine.memory[machine.sp + 2:machine.sp + 4])
            seen.append((target, cstring(machine, pattern), machine.memory[symbols["_bookmark_sel"]]))
            if target == config:
                machine.memory[symbols["_config_dirty"]] = 0  # successful CFG replacement
            machine.set_memory_block(symbols["_overlay_slot"], b"\1")
            ret(machine, 2)
        wire.hooks[symbols["_overlay_exec"]] = loaded
        _, result = call(sample, symbols["_cmd_save"], ticks=40_000_000, wire=wire)
        case = (state, mode, auth, slot)
        assert seen and seen[-1][0] == config, ("config save", case, seen)
        saved = [(target, text, selected) for target, text, selected in seen[:-1]]
        assert saved == ([] if expected is None else [(store, expected, slot - 1)]), ("learned-login bookmark", case, seen)
        assert result[symbols["_bookmark_sel"]] == 0, ("bookmark selection not restored", case)
        assert result[symbols["_auth_mode"]] == (2 if auth else 0), ("login mode after save", case)
    print("profile: a learned-login bookmark gets the live or the confirmed list, and is left alone offline")


def identify(symbols, memory, folder):
    cases = (                # login mode before, typed text, password kept, login mode after
        (2, "x" * 30, "x" * 30, 0), (0, "y" * 63, "y" * 63, 0),
        (2, "z" * 64, "previous", 2), (2, "z" * 80, "previous", 2), (0, "w" * 80, "previous", 0),
        (1, "p" * 30, "p" * 30, 0),             # a pending /login is replaced, as before
        (1, "q" * 80, "", 0),                   # ... or gives way to the login before it (none here)
    )
    for before, typed, kept, after in cases:
        sample = session(symbols, memory)
        entry = overlay_entry(sample, folder, symbols, 6, 5)
        string(sample, symbols["_overlay_slot"], typed)
        string(sample, symbols["_nickserv_nick"], "")
        string(sample, symbols["_nickserv_pass"], "previous")
        sample[symbols["_auth_mode"]] = before
        wire = Wire(symbols)
        _, result = call(sample, entry, ticks=40_000_000, wire=wire)
        case = (before, len(typed))
        assert bytes(wire.sent) == b"PRIVMSG NickServ :IDENTIFY " + typed.encode() + b"\r\n", ("/id sent", case, bytes(wire.sent))
        assert field(symbols, result, "_nickserv_pass") == kept, ("/id kept a cut or wrong password", case)
        assert result[symbols["_auth_mode"]] == after, ("/id left the wrong login mode", case)
    print("identify: /id sends the typed password and keeps it only whole")


def mode_unknown(symbols, memory):
    sample = session(symbols, memory, ["#retro"])
    sample[symbols["_current_channel_idx"]] = 1
    result = parse(symbols, sample, ":op!user@host MODE #retro :", Wire(symbols))
    built = bytes(result[symbols["_temp_input"]:symbols["_temp_input"] + 128])
    shown = bytes(result[symbols["_notif_buf"]:symbols["_notif_buf"] + 64])
    # Catalog fragments (" sets mode ", " on ") are empty here: no DAT is loaded.
    assert b"(unknown)" in built and b"(unknown)" in shown, ("MODE notification text", built[:48], shown[:48])
    print("mode: an empty MODE notifies plain text")


SOURCE = Path(__file__).resolve().parents[1]


def defines(names):
    text = "".join((SOURCE / name).read_text(errors="replace") for name in
                   ("include/spectalk.h", "include/spectalk_contract.h", "src/spectalk.c",
                    "src/irc_handlers.c"))
    values = dict(re.findall(r"^#define (\w+)[ \t]+(\S+)", text, re.M))
    return "".join(f"#define {name} {values[name]}\n" for name in names)


def host_c(program, label):
    with tempfile.TemporaryDirectory(prefix="release-audit-host-") as temporary:
        binary = Path(temporary) / label
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-x", "c", "-", "-o", str(binary)],
                       input=program, text=True, check=True)
        result = subprocess.run([str(binary)], capture_output=True, text=True)
        assert result.returncode == 0, (label, result.stdout.strip())
        return result.stdout


def switcher():
    source = (SOURCE / "src/spectalk.c").read_text(errors="replace")
    function = lambda name: source[source.index(f"static void {name}(void)\n{{"):][:source[source.index(
        f"static void {name}(void)\n{{"):].index("\n}\n") + 3]
    at = source.index("            // Channel switcher overlay (non-blocking, state-based)")
    block = source[at:source.index("            // ENTER/BREAK with empty input during PM notification", at)]
    program = defines(("KEY_LEFT", "KEY_RIGHT", "KEY_ENTER", "KEY_BACKSPACE", "CH_FLAG_ACTIVE",
                       "CH_FLAG_UNREAD", "CH_FLAG_MENTION", "SWITCHER_TIMEOUT_FRAMES",
                       "KEY_TRUE_VIDEO", "KEY_INV_VIDEO")) + r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef struct { char name[30]; uint8_t flags, users; } ChannelInfo;
ChannelInfo channels[10];
char search_pattern[64];
#define sw_map ((uint8_t *)search_pattern)
#define sw_flags_snap ((uint8_t *)(search_pattern + 10))
uint8_t deferred_wrap_active, sw_active, sw_dirty, sw_sel, sw_first, sw_count, sw_released, current_channel_idx;
uint16_t sw_timeout;
int8_t hist_pos;
int acted = -1, parted = -1;
uint8_t pane_split, split_entry, focus_actions;
static void split_action(uint8_t entry) { split_entry = entry; focus_actions++; }
/* switcher_rebuild_map (ASM): live windows in slot order; the cursor stays on
   its slot, or goes to the first label when that slot is no longer live. */
static void switcher_rebuild_map(void) {
    uint8_t i, n = 0, old = sw_count ? sw_map[sw_sel] : current_channel_idx;
    sw_sel = 0;
    for (i = 0; i < 10; i++) if (channels[i].flags & CH_FLAG_ACTIVE) {
        if (i == old) sw_sel = n;
        sw_map[n++] = i;
    }
    sw_count = n;
}
/* SPCTLK6 entry 1 rebuilds the map from the live windows and clears the dirty bits. */
static void overlay_exec(uint8_t id, uint8_t entry) { if (id == 5 && entry == 1) { switcher_rebuild_map(); sw_dirty = 0; } }
static uint8_t in_inkey(void) { return 0; }
static void switch_or_notify(uint8_t slot) { acted = slot; }
static void switcher_part(uint8_t slot) { parted = slot; }
static void switcher_close(void) { sw_active = 0; }
""" + function("switcher_render") + function("switcher_open") + """
static uint8_t frame(uint8_t c, uint8_t input_enabled) {
""" + block + r"""    return c;
}
static void windows(const char *const *names) {
    uint8_t i;
    memset(channels, 0, sizeof(channels));
    for (i = 0; names[i]; i++) { strcpy(channels[i].name, names[i]); channels[i].flags = CH_FLAG_ACTIVE; }
}
#define CHECK(condition, text) do { if (!(condition)) { puts(text); return 1; } } while (0)
int main(void) {
    static const char *const four[] = { "Server", "#a", "#b", "#c", 0 };
    static const char *const three[] = { "Server", "#b", "#c", 0 };
    static const uint8_t keys[] = { KEY_ENTER, KEY_BACKSPACE, '3', '2', KEY_LEFT, KEY_RIGHT, 7, KEY_TRUE_VIDEO };
    unsigned k;
    pane_split = 1;
    for (k = 0; k < sizeof(keys); k++) {
        windows(four);
        sw_active = sw_dirty = deferred_wrap_active = 0;
        sw_sel = 3;
        frame(7, 1);                              /* open on #c */
        CHECK(sw_active && sw_count == 4, "switcher did not open");
        frame(0, 1);
        CHECK(!sw_dirty, "first render did not run");
        sw_released = 1;
        sw_sel = 3;
        windows(three);                           /* remote close of #a shifts #b and #c down */
        sw_dirty = 1;                             /* switcher_invalidate() */
        deferred_wrap_active = 1;                 /* a long message is still wrapping */
        acted = parted = -1;
        CHECK(frame(keys[k], 1) == 0 && !focus_actions, "a stale selector acted on a key");
        CHECK(acted < 0 && parted < 0, "a key acted on the stale selector map while a wrap deferred its rebuild");
        CHECK(sw_active && sw_sel == 3 && (sw_dirty & 1), "a key moved or closed the stale selector");
        deferred_wrap_active = 0;
        frame(KEY_ENTER, 1);                      /* the rebuilt labels are live again */
        CHECK(acted == 0 && !sw_active, "ENTER after the rebuild did not open the window under the cursor");
    }
    for (k = 0; k < 2; k++) {                     /* opens with four windows; refused with one */
        windows(four);
        if (k) channels[1].flags = channels[2].flags = channels[3].flags = 0;
        sw_active = sw_dirty = deferred_wrap_active = 0;
        hist_pos = 1;                             /* UP twice: the draft is in search_pattern */
        frame(7, 1);
        CHECK(sw_active == !k, "EDIT did not open the selector as before");
        CHECK(hist_pos == -1, "the selector map overwrote the history draft and DOWN would still restore it");
    }
    windows(four);
    frame(7, 1);
    frame(0, 1);
    frame(KEY_RIGHT, 1);
    CHECK(sw_sel == 1, "could not highlight #a");
    pane_split = 0;
    CHECK(frame(KEY_TRUE_VIDEO, 1) == 0 && !focus_actions, "focus key acted in full width");
    pane_split = 1;
    CHECK(frame(KEY_TRUE_VIDEO, 1) == 0 && focus_actions == 1 && split_entry == 6, "focus key must act exactly once");
    CHECK(frame(KEY_INV_VIDEO, 1) == 0 && focus_actions == 1, "selector acted on the split toggle");
    CHECK(sw_active && sw_sel == 1, "video key closed the selector or changed its highlighted tab");
    frame(KEY_ENTER, 1);
    CHECK(!sw_active && acted == 1, "ENTER lost the selected tab after the focus key");
    puts("ok");
    return 0;
}
"""
    host_c(program, "switcher")
    print("switcher: a deferred selector rebuild leaves keys inert until the labels are live; "
          "opening it ends history browsing")


def part_trailing(symbols, memory, folder):
    base = symbols["_channels"]
    font = symbols["font_lut"]
    dat = (folder / "SPECTALK.DAT").read_bytes()[:symbols["_bpe_dict_end"] - font]
    for nick in ("me", "ana"):
        seen = {}
        for line in ("PART #retro", "PART :#retro", "PART #retro :bye now"):
            sample = session(symbols, memory, ["#retro", "#other"])
            sample[font:font + len(dat)] = dat          # the font draws what is printed
            sample[symbols["_current_channel_idx"]] = 1
            sample[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = (base + 32).to_bytes(2, "little")
            sample[base + 32 + 28:base + 32 + 30] = (5).to_bytes(2, "little")
            for name, value in (("_show_traffic", 1), ("_show_timestamps", 0), ("_main_line", 10), ("_main_col", 0)):
                sample[symbols[name]] = value
            result = parse(symbols, sample, f":{nick}!user@host {line}", Wire(symbols))
            seen[line] = (window_names(symbols, result), result[base + 32 + 28], bytes(result[0x4000:0x5B00]))
        plain, trailing, reason = seen["PART #retro"], seen["PART :#retro"], seen["PART #retro :bye now"]
        if nick == "me":
            assert plain[0] == ["Server", "#other"], plain
        else:
            assert plain[:2] == (["Server", "#retro", "#other"], 4), plain
        assert trailing == plain, ("PART :#chan was ignored or printed a reason", nick, trailing[:2], plain[:2])
        if nick != "me":
            assert reason[2] != plain[2], "the PART reason no longer shows"
    print("part: PART :#chan leaves the channel as PART #chan does")


def nick_colour(symbols, memory, folder, kind):
    cpu = "z80n" if kind == "next" else "z80"
    dat = (folder / "SPECTALK.DAT").read_bytes()
    start, end = symbols["font_lut"], symbols["_bpe_dict_end"]
    themes = dat[symbols["_theme_raw"] - start:]
    auto = lambda theme: int((themes[(theme - 1) * 25 + 11] & 7) != (themes[(theme - 1) * 25 + 2] & 7))
    assert {auto(theme) for theme in (1, 2, 3, 4)} == {0, 1}, "fixture needs a coloured and a mono theme"
    mode = symbols["_nick_color_mode"]
    # 0x4300 drops the two callee bytes of overlay_exec(); 0x4320 is the UI stub of the fixture.
    stubs = "    pop hl\n    pop bc\n    push hl\n    ret\n    defs $4320-$,0\n    ret\n"
    with tempfile.TemporaryDirectory(prefix="release-audit-nick-") as temporary:
        directory = Path(temporary)
        for theme in (1, 2, 3, 4):
            for saved in (None, 0, 1):
                config = f"nick=me\r\ntheme={theme}\r\n" + ("" if saved is None else f"nickcolor={saved}\r\n")
                sample = load_config_fixture(symbols, memory, folder, directory, cpu, config)
                sample[start:end] = dat[:end - start]
                for name in ("_draw_banner", "_draw_status_bar_real", "_redraw_input_full"):
                    sample[symbols[name]] = 0xC9
                sample[symbols["_overlay_exec"]:symbols["_overlay_exec"] + 3] = b"\xc3\x00\x43"
                started = execute(sample, f"call {symbols['_apply_theme']}", stubs, directory, cpu)
                wanted = auto(theme) if saved is None else saved
                assert started[mode] == wanted, ("startup nick colours", theme, saved, started[mode], wanted)
                other = theme % 4 + 1
                started = bytearray(started)
                string(started, 0x1900, str(other))
                changed = execute(started, f"ld hl,$1900\ncall {symbols['_cmd_theme']}", stubs, directory, cpu)
                assert changed[symbols["_current_theme"]] == other, ("!theme", theme, other)
                assert changed[mode] == auto(other), ("!theme kept the old nick colours", theme, saved, other)
    print("nickcolor: a saved nickcolor= survives startup; no key and !theme take the theme's choice")


def more_timeout(symbols, memory, folder, kind):
    cpu = "z80n" if kind == "next" else "z80"
    text = defines(("HELP_TIMEOUT_FRAMES", "POST_CANCEL_QUIET_FRAMES", "KEY_BREAK"))
    frames, quiet, key_break = (int(value, 0) for value in re.findall(r" (\w+)$", text, re.M))
    stubs = {"_in_inkey": 0x4380, "_frame_wait": 0x4310, "_pagination_cancel_line": 0x4330,
             "_flush_all_rx_buffers": 0x4340, "_cancel_search_state": 0x4350,
             "_irc_send_cmd_internal": 0x4360}
    for name in ("_notif_center", "_notif_clear", "_draw_status_bar_real", "_clear_main",
                 "_net_pump_rx", "_uart_drain_to_buffer"):
        stubs[name] = 0x4320
    extra = f"""\
    defs $4310-$,0
    ld hl,($4200)           ; $4310 frame_wait: count, give up well past the timeout
    inc hl
    ld ($4200),hl
    ld de,{frames + 50}
    or a
    sbc hl,de
    jp nc,0
    ret
    defs $4320-$,0
    ret                     ; $4320 UI and receive pumps
    defs $4330-$,0
    ld a,1                  ; $4330 cancel line
    ld ($4202),a
    ret
    defs $4340-$,0
    ld a,1                  ; $4340 flush
    ld ($4203),a
    ret
    defs $4350-$,0
    ld a,1                  ; $4350 search cancelled
    ld ($4204),a
    ret
    defs $4360-$,0
    ld ($4206),de           ; $4360 private sender: DE=cmd, BC=p1, HL=p2
    ld ($4208),bc
    ld ($420A),hl
    ld hl,$420F
    inc (hl)
    ret
    defs $4380-$,0
    ld hl,$420E             ; $4380 in_inkey: the key at $420C on the second call only
    inc (hl)
    ld a,(hl)
    cp 2
    ld hl,0
    ret nz
    ld a,($420C)
    ld l,a
    ret
"""
    # key 0 never comes: the timeout. A PONG goes out whenever lines were dropped unread.
    for key, lost, pong, broke in ((0, 0, True, True), (key_break, 0, True, True),
                                   (0x20, 1, True, False), (0x20, 0, False, False)):
        sample = session(symbols, memory)
        for name, value in (("_pagination_active", 1), ("_search_data_lost", lost), ("_buffer_pressure", 0),
                            ("_post_cancel_quiet", 0), ("_main_line", 7), ("_main_col", 3)):
            sample[symbols[name]] = value
        sample[symbols["_rb_head"]:symbols["_rb_head"] + 2] = sample[symbols["_rb_tail"]:symbols["_rb_tail"] + 2]
        for name, address in stubs.items():
            jump(sample, symbols[name], address)
        entry = overlay_entry(sample, folder, symbols, 6, 8) if kind == "next" else symbols["_pagination_pause"]
        with tempfile.TemporaryDirectory(prefix="release-audit-more-") as temporary:
            result = execute(sample, f"ld a,{key}\nld ($420C),a\ncall {entry}", extra, Path(temporary), cpu,
                             cycles=400_000_000)
        abi(result)
        waited = int.from_bytes(result[0x4200:0x4202], "little")
        case = (key, lost)
        if not key:
            assert waited <= frames, f"the MORE prompt was still waiting after {waited} frames without a key"
            assert waited == frames, ("MORE prompt timeout", waited, frames)
        assert result[0x4202:0x4205] == (b"\1\1\1" if broke else b"\0\0\0"), \
            ("cancel, flush and search end on BREAK and the timeout only", case, bytes(result[0x4202:0x4205]))
        if broke:
            assert result[symbols["_post_cancel_quiet"]] == quiet and result[symbols["_main_col"]] == 64, \
                ("BREAK state", case)
        command, server, trailing = (int.from_bytes(result[at:at + 2], "little") for at in (0x4206, 0x4208, 0x420A))
        sent = (bytes(result[command:command + 5]), server, trailing, result[0x420F]) if command else None
        assert sent == ((b"PONG\0", symbols["_irc_server"], 0, 1) if pong else None), \
            ("one PONG goes out when, and only when, the prompt dropped lines unread", case, sent)
    print(f"more: the MORE prompt ends as BREAK does after {frames} frames without a key; "
          "BREAK, the timeout and lost data send a PONG")


def pending_login(symbols, memory, folder, kind):
    cpu = "z80n" if kind == "next" else "z80"
    pass_at, nick_at, mode_at = (symbols[name] for name in ("_nickserv_pass", "_nickserv_nick", "_auth_mode"))
    assert (nick_at, mode_at) == (pass_at + 64, pass_at + 96), \
        "nickserv_pass, nickserv_nick and auth_mode are no longer the one block AUTH_LOGIN_SIZE copies"
    service, command = "Auth@services.test", "AUTH me secret"
    confirmed = (service.encode(), command.encode(), AUTH_LEARNED)
    trying = (b"ana", b"login works now", AUTH_PENDING)

    def state(result):
        return (bytes(result[nick_at:nick_at + 32]).split(b"\0", 1)[0],
                bytes(result[pass_at:pass_at + 64]).split(b"\0", 1)[0], result[mode_at])

    def run(sample, body):
        install_send_capture(sample, symbols)
        result = execute(sample, "ld hl,$5500\nld ($4200),hl\n" + body, capture_with_nop(symbols), directory, cpu)
        abi(result)
        return bytearray(result)

    def entry(sample, number, text):            # SPCTLK7 entry 5 is /id, 7 is /login
        address = overlay_entry(sample, folder, symbols, 6, number)
        string(sample, symbols["_overlay_slot"], text)
        stub(sample, symbols, UI_STUBS, 0x4320)
        return run(sample, f"call {address}")

    def disconnect(sample):
        sample[symbols["_disconnecting_in_progress"]] = 0
        close = "_net_close" if "_net_close" in symbols else "_classic_net_close"
        for name in (close, "_notif_cancel_current", "_esx_funlink", "_input_cache_invalidate"):
            if name in symbols:
                jump(sample, symbols[name], 0x4320)
        return run(sample, f"call {symbols['_force_disconnect']}")

    with tempfile.TemporaryDirectory(prefix="release-audit-login-") as temporary:
        directory = Path(temporary)
        # A pending login, and a second attempt while it waits, give way on
        # disconnect to the confirmed login the first one replaced.
        sample = auth_fixture(memory, symbols, mode=AUTH_LEARNED, service=service, payload=command)
        pending = entry(sample, 7, "ana login works now")
        assert captured(pending) == b"PRIVMSG ana :login works now\r\n", captured(pending)
        assert state(pending) == trying, state(pending)
        retried = entry(pending, 7, "bob second try")
        assert state(retried) == (b"bob", b"second try", AUTH_PENDING), state(retried)
        after = disconnect(retried)
        assert state(after) == confirmed, ("a disconnect replaced the confirmed login", confirmed,
                                           "by", state(after))
        assert after[symbols["_config_dirty"]] == 0, "bringing the confirmed login back marked the configuration dirty"

        # An /id too long to store, typed while a login waits, drops it the same way.
        dropped = entry(entry(sample, 7, "ana login works now"), 5, "q" * 80)
        assert state(dropped) == confirmed, ("an /id too long to store left", state(dropped))

        # With no login before the pending one none comes back, whatever an
        # older attempt left in the backup.
        empty = auth_fixture(memory, symbols, mode=AUTH_LEGACY, service="", payload="")
        string(empty, symbols["_auth_backup"], "stale")
        after = disconnect(entry(empty, 7, "ana login works now"))
        assert state(after) == (b"", b"", AUTH_LEGACY), ("no login before the pending one, yet", state(after))

        # A login the server confirmed stays after a disconnect.
        string(sample, 0x5000, ":irc.test 900 me account :You are now logged in")
        accepted = run(entry(sample, 7, "ana login works now"), f"ld hl,$5000\ncall {symbols['_parse_irc_message']}")
        assert state(accepted) == trying[:2] + (AUTH_SAVE,), state(accepted)
        assert state(disconnect(accepted)) == trying[:2] + (AUTH_SAVE,), "a disconnect undid a confirmed login"

        # A bookmark load or a new endpoint leaves no login pending (as
        # bm_apply_line() and cmd_connect() do), so the backup taken on the
        # server before never comes back.
        moved = entry(sample, 7, "ana login works now")
        string(moved, nick_at, "New@services.test")
        string(moved, pass_at, "AUTH new")
        moved[mode_at] = AUTH_LEARNED
        assert state(disconnect(moved)) == (b"New@services.test", b"AUTH new", AUTH_LEARNED), \
            "a disconnect brought back the login of the server before"
    print("login: a pending login gives way to the one it replaced on disconnect or a long /id; a confirmed one stays")


def ctcp_cooldown(symbols, memory):
    base = symbols["_channels"]
    sample = session(symbols, memory, ["#retro"])
    wire = Wire(symbols)
    replied = parse(symbols, sample, ":ana!user@host PRIVMSG me :\x01VERSION\x01", wire)
    assert bytes(wire.sent).startswith(b"NOTICE ana :\x01VERSION "), ("VERSION reply", bytes(wire.sent))
    for request in ("\x01PING 123\x01", "\x01TIME\x01", "\x01VERSION\x01"):
        wire = Wire(symbols)
        parse(symbols, replied, f":bob!user@host PRIVMSG me :{request}", wire)
        assert not wire.sent, ("a CTCP request right after a reply was answered", request, bytes(wire.sent))
    cooldown = symbols["_ctcp_reply_cd"]
    seconds = int(re.search(r"^#define CTCP_REPLY_SECONDS (\d+)", defines(("CTCP_REPLY_SECONDS",)), re.M)[1])
    assert replied[cooldown] == seconds, ("CTCP cooldown", replied[cooldown])

    channel = bytearray(replied)
    channel[symbols["_current_channel_idx"]] = 1
    channel[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = (base + 32).to_bytes(2, "little")
    channel[symbols["_main_line"]], channel[symbols["_main_col"]] = 10, 0
    shown = parse(symbols, channel, ":ana!user@host PRIVMSG #retro :\x01ACTION waves\x01", Wire(symbols))
    assert (shown[symbols["_main_line"]], shown[symbols["_main_col"]]) != (10, 0), "ACTION hidden by the CTCP cooldown"

    expired = bytearray(replied)
    expired[cooldown] = 0
    wire = Wire(symbols)
    parse(symbols, expired, ":bob!user@host PRIVMSG me :\x01PING 123\x01", wire)
    assert bytes(wire.sent) == b"NOTICE bob :\x01PING 123\x01\r\n", ("PING after the cooldown", bytes(wire.sent))

    source = (SOURCE / "src/spectalk.c").read_text(errors="replace")
    at = source.index("            while (tick_accum >= second_ticks) {")
    tick = source[at:source.index("                if (has_other_mention()) status_bar_dirty = 1;", at)] + "            }\n"
    host_c(defines(("CTCP_REPLY_SECONDS",)) + r"""
#include <stdint.h>
#include <stdio.h>
#define second_ticks 50
uint16_t tick_accum;
uint8_t time_second, away_reply_cd, ctcp_reply_cd;
static void inbox_draw(void) {}
static void second(void) {
    tick_accum = second_ticks;
""" + tick + r"""}
int main(void) {
    unsigned left;
    ctcp_reply_cd = CTCP_REPLY_SECONDS;
    for (left = CTCP_REPLY_SECONDS; left; left--) {
        if (ctcp_reply_cd != left) { puts("the per-second tick does not run the CTCP cooldown out"); return 1; }
        second();
    }
    second();
    if (ctcp_reply_cd) { puts("the CTCP cooldown does not stop at zero"); return 1; }
    puts("ok");
    return 0;
}
""", "ctcp_tick")
    print(f"ctcp: one CTCP reply per {seconds} clock ticks; ACTION still shows")


def foreign_atlas(symbols, memory, folder):
    from overlay_atlas_probe import build_atlas
    from types import SimpleNamespace
    ring = symbols["_ring_buffer"]
    atlases = {"spectranext": (folder / "SPECTALK.OVL").read_bytes(),
               "classic": build_atlas(b"\xc9" * 2048 * 11, [600] * 11, 2048, 64),
               "next": build_atlas(b"\xc9" * 8190 * 10, [600] * 10, 8190, 64)}
    for name, atlas in atlases.items():
        sample = bytearray(memory)
        sample[symbols["_spxn_work_page"]] = 5          # already reserved: no ROM call
        sample[symbols["_overlay_mode"]] = 0
        sample[0x1000:0x1008] = b"\x21\x02\x00\xe5\xcd" + symbols["_overlay_exec"].to_bytes(2, "little") + b"\xc9"
        events = []

        def fread(machine):
            memory_ = machine.memory
            buffer = memory_[symbols["_esx_buf"]] | memory_[symbols["_esx_buf"] + 1] << 8
            count = memory_[symbols["_esx_count"]] | memory_[symbols["_esx_count"] + 1] << 8
            machine.set_memory_block(buffer, atlas[:count])
            machine.set_memory_block(symbols["_esx_result"], min(count, len(atlas)).to_bytes(2, "little"))
            ret(machine)

        def bootstrap(machine):
            events.append("bootstrap")
            machine.f |= 1                                  # report a failed fill
            ret(machine)

        def opened(machine):
            machine.set_memory_block(symbols["_esx_handle"], b"\x01")
            ret(machine)

        hooks = {symbols["_net_pump_rx"]: ret, symbols["_ovl_open"]: opened,
                 symbols["_esx_fread"]: fread, symbols["_esx_fclose"]: ret,
                 symbols["_input_cache_invalidate"]: ret, symbols["_overlay_exit_full"]: ret,
                 symbols["_ui_err"]: lambda machine: (events.append(cstring(machine, machine.hl)), ret(machine)),
                 ring + 64: bootstrap}
        call(sample, 0x1000, wire=SimpleNamespace(hooks=hooks))
        expected = ["bootstrap"] if name == "spectranext" else []
        assert events == expected + [b"Overlay load failed"], (f"Spectranext loading a {name} atlas", events)
    print("atlas: Spectranext refuses a Classic or native Next SPECTALK.OVL before its bootstrap")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    kind = target_kind(symbols)
    switcher()
    nick_colour(symbols, memory, args.folder, kind)
    more_timeout(symbols, memory, args.folder, kind)
    pending_login(symbols, memory, args.folder, kind)
    # The z80 module has no Z80N opcodes, which the native Next code uses.
    # There call() runs the four the resident C code needs (z80n_shim) and
    # stops at any other: a check whose path reaches one is reported as not
    # run; the rest count like those of the other two targets.
    global GUARD_Z80N
    GUARD_Z80N = kind == "next"
    if GUARD_Z80N:
        z80n_shim(memory)
    not_run = []
    for check, more in ((snapshot, ()), (scratch, ()), (scroll, (kind,)), (split_end, (args.folder, kind)), (welcome, ()),
                        (autojoin, ()), (needreg, ()), (topic, ()), (help_timer, ()), (cancel, ()), (query, ()),
                        (idle_save, ()), (search_send, ()), (search_progress, ()), (search_refused, ()), (profile, (kind,)),
                        (identify, (args.folder,)),
                        (mode_unknown, ()),
                        (part_trailing, (args.folder,)), (ctcp_cooldown, ())):
        try:
            check(symbols, memory, *more)
        except Z80NOpcode as stop:
            not_run.append(f"{check.__name__} ({stop})")
    channels(symbols, memory, args.folder, kind)
    if kind == "spectranext":
        foreign_atlas(symbols, memory, args.folder)
    # Every check runs on every target today: one that starts to reach another
    # Z80N opcode must not drop out of the Next run unseen.
    assert not not_run, ("stopped at Z80N code call() does not run", not_run)
    print(f"Release audit CPU checks PASS on {kind} (HW PENDING)")


if __name__ == "__main__":
    main()
