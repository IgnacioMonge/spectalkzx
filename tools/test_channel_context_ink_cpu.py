"""Compare the linked channel ink helper with its C baseline and edge-case oracle.

HOSTPYTHON tools/test_channel_context_ink_cpu.py FOLDER --record baseline.bin
HOSTPYTHON tools/test_channel_context_ink_cpu.py FOLDER --compare baseline.bin
"""
import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import load
from test_autologin_cpu import target_kind
from test_theme_cpu import ALTO, LEGACY, execute, fixture

INKS = (2, 5, 6, 4, 3, 7)


def hash_ink(name):
    total = 0
    for value in name.split(b"\0", 1)[0]:
        if value > 32 and value != 64:
            value |= 32
            total += (value ^ (value >> 3)) & 7
    return total % 6


def cases():
    # Reach every accumulator residue, then try every byte, including NUL.
    prefixes = [next(bytes([v]) for v in range(33, 256)
                     if hash_ink(bytes([v])) == residue) for residue in range(6)]
    for prefix in prefixes:
        for value in range(256):
            yield 1, 1, 1, prefix + bytes([value]) + b"Z"
    names = (b"", b"Server", b"#gentoo", b"#libera", b"ana", b"ANA",
             b" @ana\t", bytes(range(1, 33)), b"A\0ignored", b"z" * 255,
             bytes(range(128, 256)), b"\xff" * 28)
    for theme in range(1, 5):
        for slot in (0, 1, 3, 255):
            for colour in (0, 1, 255):
                for name in names:
                    yield theme, slot, colour, name


def check(folder):
    symbols, memory = load(folder)
    records = (*LEGACY, ALTO)
    cpu = "z80n" if target_kind(symbols) == "next" else "z80"
    outputs = bytearray()
    groups = {}
    for theme, slot, colour, name in cases():
        groups.setdefault((theme, slot, colour), []).append(name)
    with tempfile.TemporaryDirectory(prefix="channel-ink-") as temporary:
        for (theme, slot, colour), names in groups.items():
            for start in range(0, len(names), 64):
                sample = fixture(memory, symbols, records[theme - 1], theme)
                sample[symbols["_current_channel_idx"]] = slot
                sample[symbols["_nick_color_mode"]] = colour
                body, expected, cursor = [], bytearray(), 0x2000
                for index, name in enumerate(names[start:start + 64]):
                    sample[cursor:cursor + len(name) + 1] = name + b"\0"
                    body.append(f"    ld hl,{cursor}\n    call {symbols['_channel_context_ink']}\n    ld a,l\n    ld ({0x1900 + index}),a")
                    cursor += len(name) + 1
                    assert cursor < 0x4000, "fixture string overflow"
                    record = records[theme - 1]
                    expected.append(record[9] & 7 if slot == 0 else
                                    record[2] & 7 if colour == 0 else INKS[hash_ink(name)])
                result = execute(sample, "\n".join(body), Path(temporary), cpu)
                actual = result[0x1900:0x1900 + len(expected)]
                assert actual == expected, (theme, slot, colour, start, actual, expected)
                assert result[0x2000:0xFF00] == sample[0x2000:0xFF00], "helper wrote outside its stack"
                outputs.extend(actual)
    return outputs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--record", type=Path)
    mode.add_argument("--compare", type=Path)
    args = parser.parse_args()
    result = check(args.folder)
    if args.record:
        args.record.write_bytes(result)
    if args.compare:
        assert result == args.compare.read_bytes(), "C baseline output differs"
    print(f"Channel ink: {len(result)} cases PASS; all byte/residue transitions, four themes, SP/IX/IY and no memory writes")


if __name__ == "__main__":
    main()
