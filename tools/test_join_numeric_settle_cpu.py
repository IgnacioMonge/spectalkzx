"""Join-failure numerics release hidden JOIN_PENDING reservations.

HOSTPYTHON tools/test_join_numeric_settle_cpu.py FOLDER
Feeds linked parse_irc_message one server numeric with a reserved slot and an
active window, stubbing only the printing default handler.
"""

import argparse
from pathlib import Path
from test_audit_fixes_cpu import load
from test_c_to_asm_leaves_cpu import put, run

JOIN_PENDING, ACTIVE = 0x40, 0x01
PENDING_SLOT, ACTIVE_SLOT = 3, 4


def slot(s, index):
    return s["_channels"] + 32 * index


def feed(s, base, line):
    memory = bytearray(base)
    for index, name, flags in (
        (PENDING_SLOT, b"#linux", JOIN_PENDING),
        (ACTIVE_SLOT, b"#retro", ACTIVE),
    ):
        put(memory, slot(s, index), name)
        memory[slot(s, index) + 30] = flags
    put(memory, 0x3000, line)
    calls = []
    hooks = {s["_h_numeric_default"]: lambda m: calls.append(m.pc)}
    result, _ = run(memory, s["_parse_irc_message"], 0x3000, hooks)
    return (
        result[slot(s, PENDING_SLOT) + 30],
        result[slot(s, ACTIVE_SLOT) + 30],
        len(calls),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    s, base = load(parser.parse_args().folder)
    for number in (437, 470, 479):
        # The reservation is released and the numeric is still printed.
        assert feed(s, base, f":srv {number} me #linux ##linux :refused".encode()) == (
            0,
            ACTIVE,
            1,
        ), number
        # 437 may name a nick; an unreserved name or an open window changes nothing.
        assert feed(s, base, f":srv {number} me bob :busy".encode()) == (
            JOIN_PENDING,
            ACTIVE,
            1,
        ), number
        assert feed(s, base, f":srv {number} me #retro :busy".encode()) == (
            JOIN_PENDING,
            ACTIVE,
            1,
        ), number
    # Unrelated numerics keep the reservation.
    assert feed(s, base, b":srv 482 me #linux :not op") == (JOIN_PENDING, ACTIVE, 1)
    print(
        "Join numerics 437/470/479: reservation released, nick/open window untouched, SP/IX/IY PASS"
    )


if __name__ == "__main__":
    main()
