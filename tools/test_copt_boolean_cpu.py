#!/usr/bin/env python3
"""Check boolean COPT firing, byte counts and all flags at every entry label."""

from pathlib import Path
import re
import subprocess
import tempfile

from test_copt_contract import RULES
from test_startup_config_cpu import run


def optimize(code):
    return subprocess.run(["z88dk-copt", "-mz80", str(RULES)], input=code,
                          text=True, capture_output=True, check=True).stdout


def assemble(code, directory):
    source, binary = directory / "probe.asm", directory / "probe.bin"
    source.write_text(code, encoding="ascii")
    subprocess.run(["z88dk-z80asm", "-b", "-o=" + str(binary), str(source)],
                   capture_output=True, text=True, check=True)
    return binary.read_bytes()


def main():
    with tempfile.TemporaryDirectory(prefix="spectalk-copt-boolean-") as name:
        directory = Path(name)
        routines, loops, buffers, expected_buffers = [], [], [], []
        # Include A=1: replacing the diamond with ld a,0 / jr / inc a loses F.
        inputs = bytes(v for a in (0, 1, 0xA5, 0xFF) for f in range(256) for v in (f, a))
        for condition, inverse in (("Z", "NZ"), ("NZ", "Z")):
            label = "l_bool_" + condition
            original = (f"\tjr\t{condition},{label}_false\n\tld\ta,0x01\n"
                        f"\tjr\t{label}_end\n{label}_false:\n\txor\ta,a\n{label}_end:\n")
            rewritten = optimize(original)
            expected = (f"\tld\ta,0x01\n\tjr\t{inverse},{label}_end\n"
                        f"{label}_false:\n\txor\ta,a\n{label}_end:\n")
            assert rewritten == expected, rewritten
            # SDCC also emits a space after XOR's comma (e.g. apply_theme).
            assert optimize(original.replace("xor\ta,a", "xor\ta, a")) == expected
            for operand in ("a,b", "a, b", "a,c", "a, c"):
                different_xor = original.replace("xor\ta,a", "xor\t" + operand)
                assert optimize(different_xor) == different_xor
            assert len(assemble(original, directory)) == 7
            assert len(assemble(rewritten, directory)) == 5
            # An entry between the branch and LD must not move past the LD.
            guarded = original.replace("\tld\ta,0x01", "entry:\n\tld\ta,0x01")
            assert optimize(guarded) == guarded
            # The rule requires the actual false and join labels, in order.
            for malformed in (original.replace(label + "_false:\n", "other:\n"),
                              original.replace(label + "_end:\n", "other:\n")):
                assert optimize(malformed) == malformed
            for entry in ("", "_false", "_end"):
                expected_buffers.append(bytes(v for a in (0, 1, 0xA5, 0xFF) for f in range(256)
                    for v in ((f, a) if entry == "_end" else
                              (0x44, 0) if entry == "_false" or
                              bool(f & 0x40) == (condition == "Z") else (f, 1))))
                pair = []
                for variant, code in (("old", original), ("new", rewritten)):
                    prefix = f"{label}_{variant}_{len(buffers)}"
                    routines.append(prefix + ":\n" + code.replace(label, prefix) + "\tret\n")
                    address = 0x8000 + len(buffers) * len(inputs)
                    pair.append(address)
                    buffers.append(address)
                    loop = prefix + "_loop"
                    loops.append(f"""    ld hl,$5000
    ld de,${address:04x}
{loop}:
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    push bc
    pop af
    call {prefix}{entry}
    push af
    pop bc
    ld a,c
    ld (de),a
    inc de
    ld a,b
    ld (de),a
    inc de
    ld a,h
    cp $58
    jr nz,{loop}
""")
                # Paired addresses remain adjacent for exact AF comparison below.
                assert pair[1] - pair[0] == len(inputs)
        code = assemble("    org $4000\n    di\n    ld sp,$ff00\n" + "".join(loops)
                        + "    jp 0\n" + "".join(routines), directory)
        assert 0x4000 + len(code) < 0x5000
        memory = bytearray(65536)
        memory[0x4000:0x4000 + len(code)] = code
        memory[0x5000:0x5800] = inputs
        result = run(memory, 0x4000, 0, directory, cycles=4000000)
        for old, new, expected in zip(buffers[::2], buffers[1::2], expected_buffers):
            assert result[old:old + len(inputs)] == result[new:new + len(inputs)] == expected, (old, new)
        # Exercise the real SDCC/copt pipeline, including its uppercase condition
        # and l_<function>_<number> labels, rather than only synthetic fixtures.
        source = directory / "compiler_probe.c"
        source.write_text("extern unsigned char value;\n"
                          "unsigned char zero(void) { return value == 0; }\n", encoding="ascii")
        listings = []
        for custom in (False, True):
            output = directory / ("custom.asm" if custom else "plain.asm")
            command = ["zcc", "+zx", "-vn", "-SO3", "-compiler=sdcc", "-clib=sdcc_iy",
                       "--opt-code-size", "--fomit-frame-pointer", "-a", str(source), "-o", str(output)]
            if custom:
                command.append("-custom-copt-rules=" + str(RULES))
            subprocess.run(command, cwd=directory, capture_output=True, text=True, check=True)
            listings.append(output.read_text())
        diamond = re.search(r"\tjr\tNZ,(l_zero_\d+)\n\tld\ta,0x01\n\tjr\t(l_zero_\d+)\n"
                            r"\1:\n\txor\ta,a\n\2:\n", listings[0])
        assert diamond, "SDCC boolean fixture no longer emits the expected diamond"
        optimized = optimize(diamond[0])
        assert optimized != diamond[0] and optimized in listings[1], "custom rule did not fire in compiler pipeline"
    print("Boolean COPT: Z/NZ fire, 7->5 bytes, all 256 F x 4 A x 3 entries PASS")


if __name__ == "__main__":
    main()
