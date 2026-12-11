#!/usr/bin/env python3
"""Look up every command through the linked user_cmd_find().

HOSTPYTHON tools/test_cmd_lookup_cpu.py FOLDER

tools/cmd_table.py moves the '!' and '/' command tables of src/user_cmds.c to
SPECTALK.DAT (Classic and native Next). Every name and alias must return the
action the source table gives it (recipe constant, or the linked address of a
resident handler patched in after the link), the other domain and near misses
must return 0, in every way a page can arrive:
- 128K: the DAT copy in banks 1/3/7; esxDOS stays silent.
- 48K: the bank-13 copy that SPCTLK11 entry 4 makes at startup (run here from
  SPECTALK.OVL); esxDOS stays silent.
- No RAM copy (48K without divMMC RAM or 128K without the DAT preload), or
  bank 13 lost its signature: pages come from SPECTALK.DAT through esxDOS.
  Without a DAT handle the lookup still ends, with 0.
- Next (FOLDER with next-resident.img): next_dat_copy.
- Spectranext: the copy in the server log SRAM page (cartridge model of
  test_msg_catalog_cpu); XFS stays silent. Without that page every page comes
  from SPECTALK.DAT through the XFS entries, and the DAT is closed again.
  Without a DAT handle, after a failed seek or with a short read the page is
  invalid: nothing is found, no stale or foreign bytes are parsed as a page
  and no file is touched once the DAT could not be bound.
"""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cmd_table                                        # noqa: E402
import test_msg_catalog_cpu as cat                      # noqa: E402

NAME, RESULT = 0x5100, 0x5180
CMD_BANK = 13
MISSES = (b"", b"x", b"helpx", b"hel", b"msgs", b"ms", b"zz", b"0", b"h\x80")


class Machine(cat.Machine):
    """esxDOS fails for any handle but the DAT's, as for an unopened file;
    seek_ok and read_limit make a seek fail or a read come back short, and
    seeks_ok lets that many seeks succeed before the next ones fail."""
    seek_ok, read_limit, seeks_ok = True, None, None

    def rst8(self):
        m = self.m
        # Classic esxDOS may use the Printer Buffer, including on an error.
        cache = self.s["_input_cache_char"]
        m.memory[cache:cache + 128] = b"?" * 128
        code = m.memory[self.word(m.sp)]
        if code == 0x9F and self.seeks_ok is not None:
            self.seek_ok, self.seeks_ok = self.seeks_ok > 0, self.seeks_ok - 1
        if m.a == cat.DAT_HANDLE and (code != 0x9F or self.seek_ok):
            if code == 0x9D and self.read_limit is not None:
                m.bc = min(m.bc, self.read_limit)
            return super().rst8()
        at = self.word(m.sp)
        m.memory[m.sp:m.sp + 2] = (at + 1).to_bytes(2, "little")
        self.ret()
        self.esx.append(("fail", m.memory[at], m.a))
        m.f |= 1


def expected_table(folder, symbols):
    platform = "spectranext" if "_spxn_overlay_page" in symbols else "classic"
    chains = cmd_table.parse(str(cat.ROOT / "src" / "user_cmds.c"), platform)
    table = []
    for prefix, records in chains:
        for names, action in records:
            value = symbols[action] if isinstance(action, str) else action
            words, p = [], 0
            while p < len(names):
                word = bytearray()
                while not names[p] & 0x80:
                    word.append(names[p])
                    p += 1
                word.append((names[p] & 0x7F) | 0x20)
                p += 1
                words.append(bytes(word))
            table.append((prefix, words, value))
    return chains, table


def lookup(image, symbols, dat, name, system, mode):
    spxn = mode.get("spxn")     # (server log page or None, DAT handle present)
    sample = cat.prepare(image, symbols, dat, mode.get("banked", False), mode.get("next_dat", False),
                         mode.get("dmc_flag", 0),
                         (cat.SPXN_SRVLOG if spxn[0] else 0, 0) if spxn else None)
    if "dat_keep" in mode:
        sample[symbols["_dat_keep"]] = mode["dat_keep"]
    sample[NAME:NAME + len(name) + 1] = name + b"\0"
    code = b"\x21" + system.to_bytes(2, "little") + b"\xE5"          # ld hl,system / push hl
    code += b"\x21" + NAME.to_bytes(2, "little") + b"\xE5"           # ld hl,name / push hl
    code += b"\xCD" + symbols["_user_cmd_find"].to_bytes(2, "little")
    code += b"\x22" + RESULT.to_bytes(2, "little")                   # ld (RESULT),hl
    code += b"\xC3" + cat.DONE.to_bytes(2, "little")
    dmc = mode.get("dmc")
    if "stale" in mode:         # what the previous lookup left in cat_buf
        sample[symbols["cat_buf"]:symbols["cat_buf"] + 40] = mode["stale"]
    if spxn:
        machine = cat.SpxnMachine(sample, symbols, dat, {cat.SPXN_SRVLOG: spxn[0] or cat.spxn_page()},
                                  dat_ok=spxn[1], **mode.get("xfs", {}))
    else:
        machine = Machine(sample, symbols, dat, mode.get("banked", False), mode.get("next_dat", False),
                          {k: bytearray(v) for k, v in dmc.items()} if dmc else None)
        for name_, value_ in mode.get("sd", {}).items():
            setattr(machine, name_, value_)
    machine.run(code)
    if not spxn and not machine.next_dat:
        cache = symbols["_input_cache_char"]
        # A 128K bank copy also borrows the cache for its temporary NMI stack.
        expected = b"\xff" * 128 if machine.esx or machine.banked else sample[cache:cache + 128]
        assert machine.m.memory[cache:cache + 128] == expected, ("input cache after lookup", machine.esx)
    if spxn:
        assert machine.settle()[cat.SPXN_SRVLOG] == (spxn[0] or cat.spxn_page()), "SRAM page written"
        assert not machine.esx or machine.esx[-1][0] in ("close", "fail"), ("DAT left bound", machine.esx)
    assert machine.cur == 0 and machine.dmc_cur is None, "returned with a bank paged"
    assert bytes(machine.m.memory[NAME:NAME + len(name) + 1]) == name + b"\0", "name modified"
    return machine.word(RESULT), machine


def check(label, image, symbols, dat, table, mode, esx):
    """esx: False = esxDOS must stay silent; True = pages come from the SD."""
    calls = 0
    for prefix, words, value in table:
        system = int(prefix == "!")
        for word in words:
            for typed in (word, word.upper(), word[:1].upper() + word[1:]):
                got, machine = lookup(image, symbols, dat, typed, system, mode)
                assert got == value, (label, prefix, typed, hex(got), hex(value))
                assert bool(machine.esx) == esx, (label, typed, machine.esx)
                calls += 1
            got, _ = lookup(image, symbols, dat, word, 1 - system, mode)
            other = [v for p, w, v in table if p != prefix and word in w]
            assert got == (other[0] if other else 0), (label, "other domain", prefix, word, hex(got))
    for system in (0, 1):
        for typed in MISSES:
            got, machine = lookup(image, symbols, dat, typed, system, mode)
            assert got == 0, (label, typed, system, hex(got))
            assert bool(machine.esx) == esx, (label, typed, machine.esx)
    print(f"{label}: {calls} spellings of {sum(len(w) for _, w, _ in table)} names/aliases found;"
          f" the other domain and {len(MISSES)} near misses are not")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    symbols = {m[1]: int(m[2], 16) for line in (folder / "SpecTalkZX.map").read_text().splitlines()
               if (m := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))}
    dat = (folder / "SPECTALK.DAT").read_bytes()
    next_dat = (folder / "next-resident.img").exists()
    resident = (folder / "next-resident.img").read_bytes() if next_dat else \
        cat.load_tap(folder / "SpecTalkZX.tap")
    image = bytearray(0x10000)
    origin = symbols["__crt_org_code"]
    image[origin:origin + len(resident)] = resident
    for gone in ("_sys_cmd_pool", "_irc_cmd_pool", "_USER_COMMANDS"):
        assert gone not in symbols, f"{gone} is still resident"

    chains, table = expected_table(folder, symbols)
    base, end = symbols["_cmd_dat_base"], symbols["_cmd_dat_end"]
    decoded, stop = cmd_table.read_chains(dat, base)
    assert stop == end, ("block end", stop, end)
    for (prefix, entries), (_, records) in zip(decoded, chains):
        assert len(entries) == len(records), prefix
    flat = [(p, [n for n in (a, b) if n], v) for p, entries in decoded for a, b, v in entries]
    assert flat == table, "DAT chains disagree with src/user_cmds.c and the map"
    print(f"DAT {base:#06x}..{end:#06x}: {len(table)} commands, every resident handler patched")

    if next_dat:
        check("Next DAT pages", image, symbols, dat, table, dict(next_dat=True), False)
        return
    if "_spxn_overlay_page" in symbols:
        page = cat.spxn_page(dat)
        check("Spectranext SRAM page", image, symbols, dat, table, dict(spxn=(page, True)), False)
        check("Spectranext, no SRAM page (XFS)", image, symbols, dat, table, dict(spxn=(None, True)), True)
        for typed, system in ((b"help", 1), (b"msg", 0), (b"nope", 0)):
            got, machine = lookup(image, symbols, dat, typed, system, dict(spxn=(None, False)))
            assert got == 0 and [e[0] for e in machine.esx] == ["fail"], (typed, machine.esx)
        print("No DAT handle: the lookup ends with 0 and touches no file after the failed bind")
        # A page that did not arrive whole is no page: every name misses, even
        # with the right page left in cat_buf by an earlier lookup.
        for label, xfs, calls in (("failed seek", dict(seek_ok=False), ["open", "seek failed", "close"]),
                                  ("short read", dict(read_limit=20), ["open", "seek", "read", "close"]),
                                  ("empty read", dict(read_limit=0), ["open", "seek", "read", "close"])):
            for prefix, words, value in table:
                system = int(prefix == "!")
                start = symbols["_cmd_dat_base"] if system else None
                for word in words:
                    stale = dat[start:start + 40] if start is not None else bytes(40)
                    got, machine = lookup(image, symbols, dat, word, system,
                                          dict(spxn=(None, True), xfs=xfs, stale=stale))
                    assert got == 0, (label, prefix, word, hex(got))
                    assert [e[0] for e in machine.esx] == calls, (label, word, machine.esx)
            print(f"XFS {label}: no command is found and the DAT is closed again")
        return
    if "_ovl_bank_ok" in symbols:
        check("128K banks", image, symbols, dat, table, dict(banked=True), False)
        check("No RAM copy (SD)", image, symbols, dat, table, dict(dmc_flag=0), True)
        return

    payload = cat.parse_atlas((folder / "SPECTALK.OVL").read_bytes())[10]
    sample = cat.prepare(image, symbols, dat, False, False, 1)
    sample[cat.RING:cat.RING + len(payload)] = payload
    entry = int.from_bytes(payload[10:12], "little")
    banks = {cat.CAT_BANK: cat.dmc_bank(), CMD_BANK: cat.dmc_bank(number=CMD_BANK)}
    machine = Machine(sample, symbols, dat, False, dmc=banks)
    machine.run(b"\xCD" + entry.to_bytes(2, "little") + b"\xC3" + cat.DONE.to_bytes(2, "little"))
    assert machine.m.memory[symbols["_dmc_bank_ok"]] == 3, "bank-13 copy must set bit 1"
    start = base & 0xFF00
    chunks = symbols["_cmd_dat_chunks"]
    bank13 = machine.dmc[CMD_BANK]
    want = cat.dmc_bank(number=CMD_BANK)
    want[0x1800:0x1800 + chunks * 488] = dat[start:start + chunks * 488]
    assert bank13 == want, "bank 13 must hold whole DAT pages from cmd_dat_base & $FF00 at $3800"
    assert machine.dmc[cat.CAT_BANK] == cat.dmc_bank(dat), "bank 14 holds the catalog"
    print(f"48K divMMC: SPCTLK11 entry 4 copies DAT {start:#06x}.. ({chunks} x 488 B) to bank 13")
    banks = {cat.CAT_BANK: machine.dmc[cat.CAT_BANK], CMD_BANK: bank13}
    check("48K divMMC bank 13", image, symbols, dat, table, dict(dmc=banks, dmc_flag=3), False)

    lost = bytearray(bank13)
    lost[cat.SIG_ADDR - 0x2000] ^= 0xFF
    check("48K, bank 13 lost its signature (SD)", image, symbols, dat, table,
          dict(dmc={cat.CAT_BANK: banks[cat.CAT_BANK], CMD_BANK: lost}, dmc_flag=3), True)
    check("No RAM copy (SD)", image, symbols, dat, table, dict(dmc_flag=0), True)
    for typed, system in ((b"help", 1), (b"msg", 0), (b"nope", 0)):
        got, machine = lookup(image, symbols, dat, typed, system, dict(dmc_flag=0, dat_keep=0))
        assert got == 0 and [e[0] for e in machine.esx] == ["fail"], (typed, machine.esx)
    print("No DAT handle: the lookup ends with 0 after one failed seek, without a read")
    # A page that did not arrive whole is no page: every name misses, even
    # with the right page left in cat_buf by an earlier lookup.
    # dat_open rewinds first. A failing seek fails there, which drops the handle, and again for the page.
    for label, sd, calls in (("failed seek", dict(seek_ok=False), ["fail", "fail"]),
                             ("failed page seek", dict(seeks_ok=1), ["seek", "fail"]),
                             ("short read", dict(read_limit=20), ["seek", "seek", "read"]),
                             ("empty read", dict(read_limit=0), ["seek", "seek", "read"])):
        for prefix, words, value in table:
            system = int(prefix == "!")
            start = symbols["_cmd_dat_base"] if system else None
            for word in words:
                stale = dat[start:start + 40] if start is not None else bytes(40)
                got, machine = lookup(image, symbols, dat, word, system, dict(dmc_flag=0, sd=sd, stale=stale))
                assert got == 0, (label, prefix, word, hex(got))
                assert [e[0] for e in machine.esx] == calls, (label, word, machine.esx)
        print(f"SD {label}: no command is found")


if __name__ == "__main__":
    main()
