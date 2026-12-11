"""Spectranext ROM results through the linked driver trampolines.

The linked spxn_rom.asm, XFS adapter and net_poll run unchanged; only the
cartridge HLCALL/IXCALL entries are simulated. Pins the raw-F contract of
driver API 0.13.0 (ROM_CARRY bit 0, ROM_ZERO bit 6) and the mount primer
before XFS mkdir. The cartridge ROM itself is not exercised.
"""

import argparse
from pathlib import Path

import z80

from test_audit_fixes_cpu import load

HLCALL, IXCALL, END = 0x3FFA, 0x3FFD, 0x1000
POLLFD, OPENDIR, MKDIR, CLOSEDIR, SETMOUNTPOINT = 0x3E24, 0x3EAE, 0x3EB7, 0x3EDB, 0x3EE7
NET_OPEN, POLLIN = 1, 4


class Rom:
    def __init__(self, folder, flags):
        self.s, image = load(folder)
        assert "_spxn_rom_hlcall" in self.s, "Spectranext artifacts required"
        self.cpu = z80.Z80Machine()
        self.cpu.memory[:] = image
        self.m, self.flags, self.calls = self.cpu.memory, flags, []
        self.m[self.s["_spxn_rom_held"]] = 0
        for address in (HLCALL, IXCALL, END):
            self.cpu.set_breakpoint(address)

    def word(self, address):
        return int.from_bytes(self.m[address : address + 2], "little")

    def call(self, name, hl=0):
        cpu = self.cpu
        cpu.pc, cpu.sp, cpu.hl, cpu.ix, cpu.iy = (
            self.s[name],
            0xFF56,
            hl,
            0x1234,
            0x5678,
        )
        self.m[0xFF56:0xFF58] = END.to_bytes(2, "little")
        for _ in range(2000):
            if cpu.pc == END:
                assert (cpu.sp, cpu.ix, cpu.iy) == (0xFF58, 0x1234, 0x5678), (
                    "SP/IX/IY changed"
                )
                return cpu.hl
            if cpu.pc in (HLCALL, IXCALL):
                entry = cpu.hl if cpu.pc == HLCALL else cpu.ix
                self.calls.append(entry)
                a, bc, f = self.flags(entry)
                cpu.bc, cpu.af = bc, (a << 8) | f
                cpu.pc = self.word(cpu.sp)
                cpu.sp += 2
            else:
                cpu.ticks_to_stop = 100000
                cpu.run()
        raise AssertionError(("CPU did not return", name, hex(cpu.pc)))


def poll(folder):
    # F: 0x44 = Z set, 0xA8 and 0x02 = noise without C or Z, 0x45 = C set.
    for flags, expected in ((0x44, 0), (0xA8, POLLIN), (0x02, POLLIN), (0x45, None)):
        run = Rom(folder, lambda entry, flags=flags: (0, POLLIN, flags))
        run.m[run.s["_net_state"]] = NET_OPEN
        result = run.call("_net_poll")
        assert run.calls == [POLLFD], run.calls
        if expected is None:
            assert result & 0x8000 and run.m[run.s["_net_state"]] != NET_OPEN, (
                hex(flags),
                result,
            )
        else:
            assert result == expected, (hex(flags), result)


def mkdir(folder):
    for opendir_flags, expected in (
        (0x00, [SETMOUNTPOINT, OPENDIR, CLOSEDIR, MKDIR]),
        (0x01, [SETMOUNTPOINT, OPENDIR, MKDIR]),
    ):
        run = Rom(
            folder, lambda entry, f=opendir_flags: (7, 0, f if entry == OPENDIR else 0)
        )
        run.call("_esx_mkdir", hl=0x5000)
        assert run.calls == expected, [hex(entry) for entry in run.calls]
        assert run.word(run.s["_spxn_regs"] + 5) == 0x5000, "mkdir lost its path"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    poll(args.folder)
    mkdir(args.folder)
    print(
        "Spectranext ROM flags: POLLFD raw-F zero/carry/noise and the mkdir mount primer PASS"
    )
