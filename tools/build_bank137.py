#!/usr/bin/env python3
"""Build the BANK137 diagnostic TAP (tools/probes/bank137.asm).

HOSTPYTHON tools/build_bank137.py

Checks that the probe's port and address constants equal include/memory_map.inc,
assembles with sjasmplus, requires the image to end below the 0xA000 I/O
buffers (so code, data and stack stay below 0xC000) and packs
build/bank137/BANK137.TAP with z88dk-appmake. Not part of the SpecTalkZX build.
"""

from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools/probes/bank137.asm"
OUT = ROOT / "build/bank137"
ORG, LIMIT = 0x8000, 0xA000
SHARED = (
    "MM_128_PORT_NORMAL",
    "MM_DMC_PORT_ESX",
    "MM_DMC_PORT_ALIAS7",
    "MM_DMC_PORT_DATA",
    "MM_DMC_SIG_ADDR",
    "MM_DMC_SIG0",
    "MM_DMC_SIG1",
    "MM_DMC_NMI_BANK",
)


def constants(text, pattern):
    return {name: int(value, 16) for name, value in re.findall(pattern, text, re.M)}


def build():
    source = SOURCE.read_text()
    probe = constants(source, r"^(MM_\w+)\s+EQU\s+\$([0-9A-Fa-f]+)")
    shared = constants(
        (ROOT / "include/memory_map.inc").read_text(),
        r"^defc\s+(MM_\w+)\s*=\s*\$([0-9A-Fa-f]+)",
    )
    for name in SHARED:
        assert probe[name] == shared[name], (name, hex(probe[name]), hex(shared[name]))
    OUT.mkdir(parents=True, exist_ok=True)
    binary, tap = OUT / "bank137.bin", OUT / "BANK137.TAP"
    subprocess.run(
        [
            "sjasmplus",
            "--nologo",
            f"--raw={binary.as_posix()}",
            f"--sym={(OUT / 'bank137.sym').as_posix()}",
            SOURCE.as_posix(),
        ],
        check=True,
        cwd=ROOT,
    )
    end = ORG + binary.stat().st_size
    assert end <= LIMIT, f"image ends at {end:#06x}, over the {LIMIT:#06x} buffers"
    tap.unlink(missing_ok=True)
    subprocess.run(
        [
            "z88dk-appmake",
            "+zx",
            "-b",
            str(binary),
            "--org",
            str(ORG),
            "--blockname",
            "BANK137",
            "--usraddr",
            str(ORG),
            "-o",
            str(tap),
        ],
        check=True,
        cwd=ROOT,
    )
    assert tap.stat().st_size > binary.stat().st_size
    print(
        f"{tap.relative_to(ROOT)}: {tap.stat().st_size} B, code {ORG:#06x}..{end - 1:#06x} (< {LIMIT:#06x})"
    )
    return binary, tap


if __name__ == "__main__":
    build()
