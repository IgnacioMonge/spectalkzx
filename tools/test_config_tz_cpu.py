#!/usr/bin/env python3
"""tz= and tzlast= of the cold configuration parser (src/config_apply.c).

HOSTPYTHON tools/test_config_tz_cpu.py BUILD            checks one build
HOSTPYTHON tools/test_config_tz_cpu.py BASE CANDIDATE   also compares them

Calls SPCTLK9's linked cfg_tz_apply() for every key and value below, from two
different starting zones, and reads sntp_tz and sntp_tz_last back. The folder
needs SpecTalkZX.map, SPCTLK9.map, the resident image, SPECTALK.OVL and
SPECTALK.DAT. Native Next runs too: the routine has no Z80N opcodes.
"""

import argparse
from pathlib import Path

import z80

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry

SP, KEY, VALUE, RTC = 0xFF50, 0x5800, 0x5810, 127
VALUES = (["rtc", "rt", "r", "rx", "RTC", "", " ", "+", "-", "+-", "-+3", "+-3", "--3", "++3",
           "x", "1x", "-1x", "012", "-012", "0012", "13", "-13", "+13", "127", "-127", "255",
           "256", "-256", "65535", "65536", "65548", "-65548", "99999", "3 ", " 3", "3,4"]
          + [sign + str(n) for sign in ("", "+", "-", "+-") for n in range(0, 15)])
EXPECTED = {            # (key, value) from (0x55, 0x66): well-defined cases
    ("tz", "rtc"): (RTC, 0x66), ("tz", "0"): (0, 0), ("tz", "12"): (12, 12),
    ("tz", "-12"): (0xF4, 0xF4), ("tz", "+5"): (5, 5), ("tz", "+-5"): (0xFB, 0xFB),
    ("tz", "13"): (0x55, 0x66), ("tz", "-13"): (0x55, 0x66), ("tz", "256"): (0x55, 0x66),
    ("tz", "-0"): (0, 0), ("tzlast", "rtc"): (0x55, 0), ("tzlast", "7"): (0x55, 7),
    ("tzlast", "-7"): (0x55, 0xF9), ("tzlast", "13"): (0x55, 0x66),
    ("tzlast", "+12"): (0x55, 12),
}


def results(folder):
    symbols, base = load(folder)
    overlay_entry(base, folder, symbols, 8, 0)
    overlay = parse_map(folder / "SPCTLK9.map")
    entry, pointer = overlay["_cfg_tz_apply"], overlay["_cfg_vp"]
    tz, last = symbols["_sntp_tz"], symbols["_sntp_tz_last"]
    out = {}
    for key in ("tz", "tzlast"):
        for value in VALUES:
            for start in ((0x55, 0x66), (RTC, 0xF4)):
                memory = bytearray(base)
                string(memory, KEY, key)
                string(memory, VALUE, value)
                memory[pointer:pointer + 2] = VALUE.to_bytes(2, "little")
                memory[tz], memory[last] = start
                memory[SP:SP + 2] = b"\0\0"
                machine = z80.Z80Machine()
                machine.set_memory_block(0, memory)
                machine.set_breakpoint(0)
                machine.pc, machine.sp, machine.hl = entry, SP, KEY
                machine.ix, machine.iy = 0x1234, 0x5678
                machine.iff1 = machine.iff2 = 0
                spent = 0
                while machine.pc != 0:
                    machine.ticks_to_stop = 64
                    machine.run()
                    spent += 64
                    assert spent < 200_000, (key, value)
                after = machine.memory
                assert machine.sp == SP + 2 and (machine.ix, machine.iy) == (0x1234, 0x5678), (key, value)
                assert bytes(after[VALUE:VALUE + len(value) + 1]) == value.encode() + b"\0"
                changed = [n for n in range(0x5C00, 0x10000)        # 32 bytes of stack allowed
                           if after[n] != memory[n] and n not in (tz, last) and not SP - 32 <= n < SP]
                assert not changed, (key, value, hex(changed[0]))
                out[key, value, start] = (after[tz], after[last])
    for (key, value), expected in EXPECTED.items():
        assert out[key, value, (0x55, 0x66)] == expected, (key, value, out[key, value, (0x55, 0x66)])
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("candidate", type=Path, nargs="?")
    args = parser.parse_args()
    base = results(args.folder)
    if args.candidate is None:
        print(f"Config tz/tzlast: {len(base)} linked calls, {len(EXPECTED)} fixed outcomes, "
              "no stray write, SP/IX/IY PASS")
        return
    candidate = results(args.candidate)
    different = [case for case in base if base[case] != candidate[case]]
    assert not different, different[:5]
    print(f"Config tz/tzlast: {len(base)} linked calls give the same zones in both builds PASS")


if __name__ == "__main__":
    main()
