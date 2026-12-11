#!/usr/bin/env python3
"""Compare linked inbox capture file bytes, state, calls, stack and ABI against the previous C build."""

import argparse
import random
import tempfile
from pathlib import Path

from test_audit_fixes_cpu import abi, execute, load, string
from test_autologin_cpu import target_kind
from test_inbox_cpu import EXISTS, FAULT, LENGTH, install, sample, word
from test_startup_config_cpu import run

STACK_BASE, STACK_TOP, MARK = 0xFD00, 0xFF58, 0xA5
FILE_BYTES = 13 * 65


def make_text(rng):
    tokens = []
    for _ in range(rng.randint(0, 40)):
        n = rng.choice(
            (
                rng.randint(1, 5),
                rng.randint(6, 20),
                rng.randint(30, 45),
                rng.randint(58, 66),
                rng.randint(100, 140),
            )
        )
        tokens.append(bytes(rng.randint(33, 126) for _ in range(n)))
    text = b" " * rng.randint(1, 4) if rng.random() < 0.2 else b""
    for i, token in enumerate(tokens):
        text += (b" " * rng.choice((1, 1, 1, 2, 3)) if i else b"") + token
    if rng.random() < 0.1:
        text += b" " * rng.randint(1, 3)
    kind = rng.random()
    if kind < 0.10:
        text = b"\x01ACTION " + text + b"\x01"
    elif kind < 0.13:
        text = b"\x01VERSION " + text + b"\x01"
    elif kind < 0.15:
        text = b"\x01ACTIO" + text
    elif kind < 0.18 and text:
        cut = rng.randrange(len(text))
        text = text[:cut] + b"\x01" + text[cut:]
    return text[:511]


def make_seed(rng):
    """A full 13-row file whose oldest count, or the row total, may be corrupt."""
    data = bytearray(FILE_BYTES)
    head = rng.randrange(13)
    heights, left = [], 13
    while left:
        h = rng.randint(1, left)
        heights.append(h)
        left -= h
    slot = head
    for h in heights:
        for i in range(h):
            row = (slot + i) % 13
            data[row * 65] = h if i == 0 else 0
            data[row * 65 + 1 : row * 65 + 65] = bytes(
                rng.randint(32, 126) for _ in range(64)
            )
        slot = (slot + h) % 13
    corrupt = rng.random()
    if corrupt < 0.15:
        data[head * 65] = 0
    elif corrupt < 0.30:
        data[head * 65] = rng.randint(14, 255)
    rows = 13 if rng.random() < 0.7 else rng.choice((rng.randint(14, 242), rng.randint(243, 255)))
    return bytes(data), head, rows


def make_case(rng, index):
    fault = 0 if rng.random() < 0.8 else rng.randint(1, 6)
    flags = rng.choice((8, 8, 8, 0, 1, 9))
    if rng.random() < 0.05:
        flags |= 2
    return dict(
        index=index,
        text=make_text(rng),
        fault=fault,
        flags=flags,
        channel=rng.choice(("#", "&", "#", ""))
        + "".join(rng.choice("abcXYZ019_-") for _ in range(rng.randint(1, 50))),
        nick="".join(rng.choice("abcXYZ019_-") for _ in range(rng.randint(1, 50))),
        hour=rng.randint(0, 23),
        minute=rng.randint(0, 59),
        reset=rng.random() < 0.15,
        seed=make_seed(rng) if rng.random() < 0.15 else None,
        hostile=rng.random() < 0.3,
    )


class Binary:
    def __init__(self, folder, directory, ram):
        self.symbols, self.memory = load(folder)
        assert target_kind(self.symbols) == "classic"
        self.folder, self.directory, self.ram = folder, directory, ram
        self.cpu = "z80"
        self.max_stack = 0
        self.probes = {}
        self.state = sample(self.symbols, self.memory)
        if ram:
            ram_sym = "_ovl_bank_ok" if "_ovl_bank_ok" in self.symbols else "_dmc_bank_ok"
            self.memory[self.symbols[ram_sym]] = 255

    def probe(self, hostile):
        if hostile not in self.probes:
            scratch = bytearray(self.memory)
            extra = install(scratch, self.symbols, self.folder, hostile=hostile)
            execute(
                scratch,
                f"ld hl,$5000\ncall {self.symbols['_inbox_capture']}",
                extra,
                self.directory,
                self.cpu,
                cycles=4000000,
            )
            self.probes[hostile] = (self.directory / "probe.bin").read_bytes()
        return self.probes[hostile]

    def capture(self, case):
        s = self.symbols
        if case["reset"]:
            self.state = sample(s, self.memory)
        m = bytearray(self.state)
        if self.ram:
            ram_sym = "_ovl_bank_ok" if "_ovl_bank_ok" in s else "_dmc_bank_ok"
            m[s[ram_sym]] = 255
        if case["seed"] is not None:
            data, head, rows = case["seed"]
            m[0:FILE_BYTES] = data
            word(m, LENGTH, FILE_BYTES)
            m[EXISTS] = 1
            m[s["_inbox"] : s["_inbox"] + 3] = bytes((head, rows, 0))
        m[s["_inbox_flags"]] = case["flags"]
        m[FAULT] = case["fault"]
        m[0x5818] = 0
        string(m, 0x5000, case["channel"])
        string(m, 0x5040, case["nick"])
        m[0x5200 : 0x5200 + len(case["text"]) + 1] = case["text"] + b"\0"
        m[s["_time_hour"]], m[s["_time_minute"]] = case["hour"], case["minute"]
        m[s["_esx_handle"]] = 0x42
        m[s["_status_bar_dirty"]] = 0
        m[STACK_BASE:STACK_TOP] = bytes([MARK]) * (STACK_TOP - STACK_BASE)
        # The probe calls install() for the hostile variant; keep its stubs in place.
        install(m, s, self.folder, hostile=case["hostile"])
        code = self.probe(case["hostile"])
        m[0x4000 : 0x4000 + len(code)] = code
        result = bytearray(run(m, 0x4000, 0, self.directory, self.cpu, 4000000))
        del result[65536:]
        abi(result)
        lowest = next(
            (a for a in range(STACK_BASE, STACK_TOP) if result[a] != MARK), STACK_TOP
        )
        self.max_stack = max(self.max_stack, STACK_TOP - lowest)
        assert lowest >= STACK_TOP - 512, (
            "stack reserve exceeded",
            self.folder,
            case["index"],
        )
        self.state = result
        return observe(result, s)


def observe(m, s):
    return dict(
        file=bytes(m[0:FILE_BYTES]),
        inbox=bytes(m[s["_inbox"] : s["_inbox"] + 6]),
        flags=m[s["_inbox_flags"]],
        dirty=m[s["_status_bar_dirty"]],
        handle=m[s["_esx_handle"]],
        context=bytes(m[s["_pkt_usr"] : s["_pkt_usr"] + 16]),
        mock=bytes(m[0x5800:0x5808]),
        calls=m[0x5818],
        cache=bytes(m[0x5B00:0x5B80]),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--cases", type=int, default=600)
    parser.add_argument("--seed", type=int, default=20261101)
    args = parser.parse_args()
    total = 0
    with tempfile.TemporaryDirectory(prefix="inbox-capture-") as temporary:
        for ram in (False, True):
            rng = random.Random(args.seed + ram)
            binaries = [
                Binary(folder, Path(temporary) / f"{name}{int(ram)}", ram)
                for name, folder in (("base", args.baseline), ("cand", args.candidate))
            ]
            for binary in binaries:
                binary.directory.mkdir()
            captured = early = failed = 0
            for index in range(args.cases):
                case = make_case(rng, index)
                base, cand = (binary.capture(case) for binary in binaries)
                for key in base:
                    assert base[key] == cand[key], (
                        key,
                        "ram" if ram else "sd",
                        case,
                        base[key],
                        cand[key],
                    )
                assert base["handle"] == 0x42 and base["context"][:2] == (
                    0x5040
                ).to_bytes(2, "little")
                if base["dirty"] == 0:
                    early += 1
                elif base["flags"] & 2:
                    failed += 1
                else:
                    captured += 1
                total += 1
            print(
                f"{'RAM' if ram else 'SD'} mode: {args.cases} paired cases "
                f"({captured} stored, {failed} failed safely, {early} early returns); "
                f"file bytes, state, flags, calls, DAT handle, parser context, input cache and SP/IX/IY identical PASS"
            )
            print(
                "Observed stack bytes (baseline/candidate):",
                binaries[0].max_stack,
                binaries[1].max_stack,
                "; reserve 512 B PASS",
            )
    print(f"Inbox capture: {total} paired linked C/ASM cases PASS")


if __name__ == "__main__":
    main()
