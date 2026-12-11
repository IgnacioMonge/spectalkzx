#!/usr/bin/env python3
"""Linked >512-byte CFG roundtrips and staged-write fault injection.

HOSTPYTHON tools/test_config_persistence_cpu.py BUILD
Runs the real serializer, transaction and cold parser. Only filesystem/UI
wrappers are replaced; test_spxn_xfs_write_cpu.py separately runs the XFS ROM ABI.
"""
import argparse
from pathlib import Path

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_c_to_asm_leaves_cpu import hooked_run, run_memory, word


def text(memory, address):
    return bytes(memory[address:]).split(b"\0", 1)[0].decode("latin-1")


class Files:
    def __init__(self, symbols, kind, path, old=b"previous CFG\r\n", fault=None):
        self.s, self.kind, self.files = symbols, kind, {path: bytearray(old)}
        self.path, self.fault, self.calls, self.active = path, fault, {}, None
        self.pos, self.error, self.writes = 0, 0, []

    def fail(self, operation):
        n = self.calls.get(operation, 0)
        self.calls[operation] = n + 1
        self.error = 5 if self.fault == (operation, n) else 0
        return bool(self.error)

    def result(self, m, value):
        p = self.s["_esx_result"]
        m.memory[p:p + 2] = value.to_bytes(2, "little")

    def open(self, m, create=False):
        path = text(m.memory, m.hl)
        failed = self.fail("create" if create else "open")
        if not failed and (create or path in self.files):
            if create:
                self.files[path] = bytearray()
            self.active, self.pos = path, 0
            m.memory[self.s["_esx_handle"]] = 4
            self.result(m, 0)
        else:
            self.active = None
            self.error = self.error or 2
            m.memory[self.s["_esx_handle"]] = 0
            self.result(m, 5 if self.error == 2 else self.error)

    def write(self, m):
        p, count = word(m.memory, self.s["_esx_buf"]), word(m.memory, self.s["_esx_count"])
        assert count <= 512 and self.active is not None
        assert p == self.s["_overlay_slot"]
        data = bytes(m.memory[p:p + count])
        failed = self.fail("write")
        accepted = max(0, count - 1) if failed else count
        self.files[self.active][self.pos:self.pos + accepted] = data[:accepted]
        self.pos += accepted
        self.writes.append(data)
        self.result(m, accepted)

    def read(self, m):
        p, count = word(m.memory, self.s["_esx_buf"]), word(m.memory, self.s["_esx_count"])
        data = b"" if self.fail("read") else self.files[self.active][self.pos:self.pos + count]
        m.memory[p:p + len(data)] = data
        self.pos += len(data)
        self.result(m, len(data))

    def close(self, m):
        failed = self.fail("close")
        if not failed:
            self.active = None
        m.hl = int(failed)

    def unlink(self, m):
        path = text(m.memory, m.hl)
        ok = not self.fail("unlink") and path in self.files
        if ok:
            del self.files[path]
        self.result(m, int(ok))

    def rename(self, m):
        source = text(m.memory, m.hl)
        dest = text(m.memory, word(m.memory, self.s["_esx_buf"]) if self.kind == "spectranext" else m.de)
        ok = not self.fail("rename") and source in self.files
        ok &= self.kind == "spectranext" or dest not in self.files
        if ok:
            self.files[dest] = self.files.pop(source)
        self.result(m, int(ok))
        m.hl = int(ok)

    def commit(self, m):
        self.result(m, int(not self.fail("commit")))

    def seek(self, m):
        self.pos = m.hl
        m.hl = int(not self.fail("seek"))

    def seek_end(self, m):
        size = len(self.files[self.active])
        p = self.s["_spxn_regs"]
        m.memory[p + 3:p + 5] = b"\0\0"
        m.memory[p + 5:p + 7] = size.to_bytes(2, "little")
        self.pos = size
        m.hl = 255 if self.fail("seek_end") else 0

    def hooks(self, extra):
        s = self.s | extra
        callbacks = {"_esx_fopen": self.open, "_esx_fcreate": lambda m: self.open(m, True),
                     "_esx_freplace": lambda m: self.open(m, True), "_esx_fwrite": self.write,
                     "_esx_fread": self.read, "_esx_fclose": self.close, "_esx_funlink": self.unlink,
                     "_esx_frename": self.rename, "_esx_commit": self.commit,
                     "_esx_fseek_set": self.seek, "_esx_fseek_end": self.seek_end,
                     "_spxn_rom_error": lambda m: setattr(m, "hl", self.error)}
        return {s[name]: callback for name, callback in callbacks.items() if name in s}


STRINGS = (("_irc_server", 32), ("_irc_port", 6), ("_irc_nick", 18), ("_irc_pass", 24),
           ("_nickserv_pass", 64), ("_nickserv_nick", 32))
FLAGS = {"_current_theme": 4, "_beep_enabled": 0, "_keyclick_enabled": 1, "_nick_color_mode": 1,
         "_show_traffic": 1, "_show_channel_separators": 1, "_show_timestamps": 2,
         "_autoconnect": 1, "_autojoin": 1, "_notif_enabled": 1, "_count_sync_enabled": 0,
         "_autoaway_minutes": 60, "_bookmark_active_slot": 129, "_sntp_tz": 127,
         "_sntp_tz_last": 244, "_font_alt": 0}


def seeded(symbols, base, mode):
    sample = bytearray(base)
    values = {}
    for i, (name, size) in enumerate(STRINGS):
        values[name] = ("65535" if name == "_irc_port" else chr(97 + i) * (size - 1))
        if name == "_nickserv_pass" and mode == 2:
            values[name] = "AUTH " + "f" * (size - 6)
        string(sample, symbols[name], values[name])
    for name, value in FLAGS.items():
        sample[symbols[name]] = value
    channels = ["#" + chr(97 + i) * 20 for i in range(9)]
    values["_autojoin_channels"] = ",".join(channels)
    string(sample, symbols["_autojoin_channels"], values["_autojoin_channels"])
    for i in range(10):
        sample[symbols["_channels"] + i * 32:symbols["_channels"] + (i + 1) * 32] = bytes(32)
        if i:
            string(sample, symbols["_channels"] + i * 32, channels[i - 1])
            sample[symbols["_channels"] + i * 32 + 30] = 1
    friends = [chr(70 + i) * 17 for i in range(5)]
    ignores = [chr(80 + i) * 15 for i in range(5)]
    for i, value in enumerate(friends):
        string(sample, symbols["_friend_nicks"] + i * 18, value)
    for i, value in enumerate(ignores):
        string(sample, symbols["_ignore_list"] + i * 16, value)
    sample[symbols["_friend_count"]] = sample[symbols["_ignore_count"]] = 5
    sample[symbols["_config_dirty"]] = 1
    sample[symbols["_auth_mode"]] = mode
    sample[symbols["_overlay_mode"]] = 6
    return sample, values, friends, ignores


def ui_hooks(symbols):
    names = ("_main_puts", "_main_print", "_set_attr_sys", "_ui_err",
             "_input_cache_invalidate", "_overlay_rx_release")
    return {symbols[name]: lambda m: None for name in names}


def channel_arguments(symbols, base, folder, loader):
    """SDCC warns about the 197-to-63 constant reduction: inspect its ABI."""
    sample = bytearray(base)
    overlay_entry(sample, folder, symbols, 8, 0)
    string(sample, symbols["_ring_buffer"], "channels=#one,#two\r\n")
    seen = []
    def capture(m):
        seen.append((word(m.memory, m.sp + 2), m.memory[m.sp + 4]))
        return 3
    hooked_run(sample, loader["_cfg_parse_buf"], hooks={loader["_cfg_channels"]: capture})
    assert seen == [(symbols["_autojoin_channels"], 197), (symbols["_search_pattern"], 63)], seen
    return "cfg_channels ABI197/63"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, base = load(args.folder)
    kind = target_kind(symbols)
    path = "/CFG/SPECTALK.CFG" if kind == "spectranext" else "/SYS/CONFIG/SPECTALK.CFG"
    writer_symbols = parse_map(args.folder / "SPCTLK4.map")
    loader_symbols = parse_map(args.folder / "SPCTLK9.map")
    abi_check = channel_arguments(symbols, base, args.folder, loader_symbols)
    checks = 0
    for mode, overlay_mode in ((0, 0), (0, 6), (2, 0), (2, 6)):
        sample, values, friends, ignores = seeded(symbols, base, mode)
        sample[symbols["_overlay_mode"]] = overlay_mode
        entry = overlay_entry(sample, args.folder, symbols, 3, 1)
        storage = Files(symbols, kind, path)
        before_ring = bytes(sample[symbols["_ring_buffer"]:symbols["_ring_buffer"] + 2048])
        hooks = storage.hooks(writer_symbols) | ui_hooks(symbols)
        saved = run_memory(sample, entry, hooks=hooks, ticks=10000000)
        data = bytes(storage.files[path])
        assert 512 < len(data) < 2046 and len(storage.writes) >= 2
        assert saved[symbols["_config_dirty"]] == 0
        assert b"channels=" + values["_autojoin_channels"].encode() + b"\r\n" in data
        assert b"friends=" + ",".join(friends).encode() + b"\r\n" in data
        assert b"ignores=" + ",".join(ignores).encode() + b"\r\n" in data
        if kind != "classic":
            assert bytes(saved[symbols["_ring_buffer"]:symbols["_ring_buffer"] + 2048]) == before_ring

        restored = bytearray(base)
        restored[symbols["_has_esxdos"]] = 1
        load_entry = overlay_entry(restored, args.folder, symbols, 8, 0)
        hooks = storage.hooks(loader_symbols) | ui_hooks(symbols)
        if "_font_load" in loader_symbols:
            hooks[loader_symbols["_font_load"]] = lambda m: setattr(m, "hl", 1)
        loaded = run_memory(restored, load_entry, hooks=hooks, ticks=10000000)
        for name, value in values.items():
            assert text(loaded, symbols[name]) == value, (name, text(loaded, symbols[name]), value)
        for name, value in FLAGS.items():
            assert loaded[symbols[name]] == value, (name, loaded[symbols[name]], value)
        for name, items, stride in (("_friend_nicks", friends, 18), ("_ignore_list", ignores, 16)):
            assert [text(loaded, symbols[name] + i * stride) for i in range(5)] == items
        assert loaded[symbols["_auth_mode"]] == mode
        assert text(loaded, symbols["_search_pattern"]) == ",".join(values["_autojoin_channels"].split(",")[:2])
        checks += 1

    faults = [("create", 0), ("open", 0), ("write", 0), ("write", 1), ("close", 0), ("rename", 0)]
    if kind == "spectranext":
        faults += [("commit", 0), ("read", 0), ("seek_end", 0)]
    for fault in faults:
        sample, _, _, _ = seeded(symbols, base, 2)
        entry = overlay_entry(sample, args.folder, symbols, 3, 1)
        old = b"previous CFG\r\n"
        storage = Files(symbols, kind, path, old, fault)
        after = run_memory(sample, entry, hooks=storage.hooks(writer_symbols) | ui_hooks(symbols),
                           ticks=10000000)
        assert bytes(storage.files[path]) == old, (kind, fault, storage.files)
        assert after[symbols["_config_dirty"]] == 1, fault
        checks += 1
    print(f"{kind}: {checks} linked CFG checks; max fields/lists roundtrip in {len(data)} bytes, failed writes preserve old CFG, {abi_check}, SP/IX/IY intact")


if __name__ == "__main__":
    main()
