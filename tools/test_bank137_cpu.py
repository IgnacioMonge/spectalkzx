#!/usr/bin/env python3
"""CPU check of the BANK137 diagnostic TAP under 0x7FFD and divMMC paging models.

HOSTPYTHON tools/test_bank137_cpu.py

Builds the probe (tools/build_bank137.py) and runs it on the `z80` module:
128K banks at 0xC000 through 0x7FFD, divMMC banks at 0x2000 through port 0xE3
(32/64 KiB boards alias, a board without RAM leaves the ROM), esxDOS at RST 8
over one in-memory file, keys fed at getkey. Screen text is read back through a
test font whose glyph rows all hold the character code. This checks the
probe's own logic only; whether real esxDOS and the NMI browser keep the banks
is what the TAP measures on the machine.
"""

import re

import z80

from build_bank137 import OUT, build

FILLER = 0xA5
DMC_SIG = 0x3DE0


class Machine:
    def __init__(
        self, image, symbols, has128=True, dmc_kib=128, alias128=None, esx_fault=None
    ):
        m = self.m = z80.Z80Machine()
        self.rom = bytearray(0x4000)
        for code in range(32, 128):
            self.rom[0x3C00 + code * 8 : 0x3C00 + code * 8 + 8] = bytes([code]) * 8
        m.set_memory_block(0, bytes(self.rom))
        m.set_memory_block(0x8000, image)
        self.symbols, self.has128, self.dmc_kib = symbols, has128, dmc_kib
        self.alias128 = alias128 or {}
        self.banks = {bank: bytearray([FILLER]) * 0x4000 for bank in range(8)}
        self.dmc = {bank: bytearray([FILLER]) * 0x2000 for bank in range(dmc_kib // 8)}
        m.set_memory_block(0xC000, bytes(self.banks[0]))
        self.cur, self.mapped = 0, None
        self.esx_fault, self.file, self.esx_codes = esx_fault, None, []
        m.mark_addrs(0, 0x4000, m.WRITE_MARK)
        m.set_write_callback(self.write)
        m.set_output_callback(self.out)
        m.set_input_callback(lambda port: 0xFF)

    def write(self, addr, value):
        if self.mapped is not None and addr >= 0x2000:
            self.m.memory[addr] = value  # divMMC RAM; the ROM ignores writes

    def phys128(self, bank):
        return self.alias128.get(bank, bank)

    def out(self, port, value):
        m = self.m
        if port & 0xFF == 0xE3:
            assert value == 0 or value & 0x80, hex(value)
            if not self.dmc_kib:
                return
            if self.mapped is not None:
                self.dmc[self.mapped][:] = m.memory[0x2000:0x4000]
            self.mapped = (value & 0x0F) % len(self.dmc) if value & 0x80 else None
            m.memory[0x2000:0x4000] = (
                self.dmc[self.mapped] if self.mapped is not None else self.rom[0x2000:]
            )
        elif port & 0x8002 == 0:
            assert value & 0xF8 == 0x10, hex(value)  # ROM 1, normal screen, unlocked
            if not self.has128:
                return
            self.banks[self.phys128(self.cur)][:] = m.memory[0xC000:0x10000]
            self.cur = value & 7
            m.memory[0xC000:0x10000] = self.banks[self.phys128(self.cur)]

    def rst8(self):
        m = self.m
        assert self.mapped is None and self.cur == 0, "esxDOS called with a bank paged"
        ret = m.memory[m.sp] | m.memory[m.sp + 1] << 8
        code = m.memory[ret]
        m.pc, m.sp = ret + 1, m.sp + 2
        self.esx_codes.append(code)
        error = 0
        name = bytes(m.memory[m.ix : m.ix + 12]).split(b"\0")[0]
        if code == 0x9A:  # F_OPEN
            assert name == b"BANK137.BIN"
            if m.b & 0x0C:
                self.file = b""
            error = 0 if self.file is not None else 5
            m.a = 3
        elif code == 0x9E:  # F_WRITE
            if self.esx_fault == "write":
                error = 5
            else:
                self.file += bytes(m.memory[m.ix : m.ix + m.bc])
        elif code == 0x9D:  # F_READ
            data = bytearray(self.file[: m.bc])
            if self.esx_fault == "read":
                data[100] ^= 1
            m.memory[m.ix : m.ix + len(data)] = data
            m.bc = len(data)
        elif code == 0x9B:  # F_CLOSE
            pass
        elif code == 0xAD:  # F_UNLINK
            assert name == b"BANK137.BIN"
            self.file = None
        else:
            raise AssertionError(f"unexpected esxDOS call {code:#04x}")
        if error:
            m.a = error
        m.f = (m.f | 1) if error else (m.f & ~1)

    def run(self, keys, hooks=None):
        m, hooks = self.m, hooks or {}
        getkey = self.symbols["getkey"]
        for addr in (0x0008, getkey):
            m.set_breakpoint(addr)
        m.pc = 0x8000
        m.ticks_to_stop = 200_000_000
        pressed = 0
        while True:
            events = m.run()
            assert not events & m._TICKS_LIMIT_HIT, f"tick limit at {m.pc:#06x}"
            if not events & m._BREAKPOINT_HIT:
                continue
            if m.pc == 0x0008:
                self.rst8()
                continue
            assert m.pc == getkey and self.mapped is None and self.cur == 0
            assert m.sp < 0xC000, hex(m.sp)
            hooks.get(pressed, lambda machine: None)(self)
            if pressed == len(keys):
                return
            m.a = ord(keys[pressed])
            pressed += 1
            m.pc = m.memory[m.sp] | m.memory[m.sp + 1] << 8
            m.sp += 2

    def text(self, row):
        base = 0x4000 + ((row & 0x18) << 8) + ((row & 7) << 5)
        return "".join(
            chr(b) if b >= 32 else " " for b in self.m.memory[base : base + 32]
        ).rstrip()


def symbols():
    table = {}
    for line in (OUT / "bank137.sym").read_text().splitlines():
        if match := re.match(r"^(\w+): EQU 0x([0-9A-Fa-f]+)$", line):
            table[match[1]] = int(match[2], 16)
    return table


def log(machine):
    return [machine.text(row) for row in range(4, 16) if machine.text(row)]


def detail(machine):
    return [machine.text(row) for row in range(16, 22) if machine.text(row)]


OK_LINE = "V B:OOOOO D:OOOOOOOOOOO"


def nmi_snapshot(machine):
    """The model the first hardware photo fits: the NMI copies $4000..$FFFF into divMMC banks 5..10."""
    for index, bank in enumerate(range(5, 11)):
        start = 0x4000 + index * 0x2000
        machine.dmc[bank][:] = machine.m.memory[start:start + 0x2000]


def main():
    binary, _ = build()
    image, table = binary.read_bytes(), symbols()

    full = Machine(image, table)
    full.run("FVEV")
    assert full.text(1) == "128K:YES  DIVMMC:128K", full.text(1)
    assert log(full) == ["1 FILL", f"2 {OK_LINE}", "3 ESX OK", f"4 {OK_LINE}"], log(full)
    assert detail(full) == [] and full.file is None, (detail(full), full.file)
    assert full.esx_codes == [0x9A, 0x9E, 0x9B, 0x9A, 0x9D, 0x9B, 0xAD], full.esx_codes
    assert full.m.memory[0xC001:0x10000] == bytearray([FILLER]) * 0x3FFF, "bank 0 beyond its probe byte"
    assert all(full.dmc[d][DMC_SIG - 0x2000:DMC_SIG - 0x1FFC] == b"IBXZ" and
               full.dmc[d][0x3DF9 - 0x2000] == d for d in range(5, 16))
    print("128K + divMMC 128 KiB: detection, fill, verify, esxDOS I/O, log PASS")

    snap = Machine(image, table)
    snap.run("FVEV", {3: nmi_snapshot})
    assert log(snap)[3] == "4 V B:OOOOO D:######OOOOO", log(snap)
    assert [line.split()[0] for line in detail(snap)] == [f"D{b}" for b in range(5, 11)], detail(snap)
    assert detail(snap)[2] == "D7 F3 31 F0 BF 21 00 5B 06", detail(snap)[2]
    print("NMI RAM-snapshot model: banks 5-10 reported, bank 7 dump shows the probe code PASS")

    def corrupt(machine):
        machine.banks[3][0x0123] ^= 1
        machine.dmc[9][0x0ABC] ^= 0x80
        machine.dmc[12][DMC_SIG - 0x2000] ^= 1
        machine.dmc[13][0x3DF9 - 0x2000] = 0
    bad = Machine(image, table)
    bad.run("FV", {1: corrupt})
    assert log(bad) == ["1 FILL", "2 V B:OXOOO D:OOOOXOOSSOO"], log(bad)
    assert [line.split()[0] for line in detail(bad)] == ["B3", "D9", "D12", "D13"], detail(bad)
    assert detail(bad)[0] == "B3 56 57 54 55 52 53 50 51", detail(bad)[0]
    print("corrupted 128K byte, divMMC byte, signature and NMI bank: reported apart PASS")

    for kib, label in ((64, "64K"), (32, "32K"), (0, "NONE")):
        board = Machine(image, table, has128=False, dmc_kib=kib)
        board.run("FV")
        assert board.text(1) == f"128K:NO  DIVMMC:{label}", board.text(1)
        assert log(board) == ["1 FILL", "2 V B:- D:-"], log(board)
        assert all(data == bytearray([FILLER]) * 0x2000 for data in board.dmc.values()), (kib, "alias not restored")
    print("48K with divMMC 64/32 KiB or no RAM: nothing filled, alias byte restored PASS")

    aliased = Machine(image, table, alias128={6: 4})
    aliased.run("FV")
    assert aliased.text(1) == "128K:NO  DIVMMC:128K", aliased.text(1)
    assert log(aliased) == ["1 FILL", "2 V B:- D:OOOOOOOOOOO"], log(aliased)
    print("aliased 128K banks: 128K skipped PASS")

    for fault, line in (("write", "1 ESX ERR 2 05"), ("read", "1 ESX ERR 6 EE")):
        failing = Machine(image, table, esx_fault=fault)
        failing.run("E")
        assert log(failing) == [line], (fault, log(failing))
    print("esxDOS write error and read-back mismatch: step and code reported PASS")

    wrap = Machine(image, table)
    wrap.run("F" * 13)
    assert wrap.text(4) == "D FILL" and wrap.text(5) == "2 FILL", (wrap.text(4), wrap.text(5))
    print("log wraps to its first row after twelve lines PASS")


if __name__ == "__main__":
    main()
