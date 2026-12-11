"""Compare the run-based ring reader and shared wrap renderer with a baseline.

HOSTPYTHON tools/test_rx_line_cpu.py BASE_FOLDER CANDIDATE_FOLDER

Both folders hold linked sets of one target. Two checks, CPU only, HW PENDING:
- random NUL-free IRC data through _try_read_line_nodrain gives the same lines and state;
- wrapped messages from every row end on the same screen, cursor and colours.
"""

import argparse
from pathlib import Path
import random

import z80

from profile_chat_cpu import Profile
from test_audit_fixes_cpu import load
from test_theme_cpu import ALTO

RING = 2048
LINE_MAX = 510
BUDGET = 20_000_000


class Reader:
    """_try_read_line_nodrain with nothing else of the program involved."""

    def __init__(self, folder):
        self.s, memory = load(folder)
        self.cpu = z80.Z80Machine()
        self.cpu.memory[:] = memory
        self.m = self.cpu.memory
        self.cpu.set_breakpoint(0x1000)
        self.m[self.s["_rx_overflow"]] = 0
        self.word("_rb_head", 0)
        self.word("_rb_tail", 0)
        self.word("_rx_pos", 0)

    def word(self, name, value=None):
        address = self.s[name]
        if value is None:
            return int.from_bytes(self.m[address : address + 2], "little")
        self.m[address : address + 2] = value.to_bytes(2, "little")

    def place(self, data):
        ring, head = self.s["_ring_buffer"], self.word("_rb_head")
        for byte in data:
            self.m[ring + head] = byte
            head = (head + 1) % RING
        self.word("_rb_head", head)

    def read(self):
        cpu = self.cpu
        cpu.pc, cpu.sp, cpu.ticks_to_stop = (
            self.s["_try_read_line_nodrain"],
            0xFF56,
            BUDGET,
        )
        self.m[0xFF56:0xFF58] = (0x1000).to_bytes(2, "little")
        cpu.ix, cpu.iy = 0x1234, 0x5678
        while cpu.pc != 0x1000 or cpu.sp != 0xFF58:
            assert not cpu.run() & cpu._TICKS_LIMIT_HIT
        assert (cpu.sp, cpu.ix, cpu.iy) == (0xFF58, 0x1234, 0x5678)
        line, pos = self.s["_rx_line"], self.word("_rx_pos")
        result = cpu.hl & 255
        if result:
            length = self.word("_rx_last_len")
            text = bytes(self.m[line : line + length + 1])
            assert text[-1] == 0
            assert 0 < length <= LINE_MAX and pos == 0
        else:
            text = bytes(self.m[line : line + pos])
            assert pos <= LINE_MAX
        return (
            result,
            text,
            self.word("_rb_tail"),
            pos,
            self.m[self.s["_rx_overflow"]],
        ), BUDGET - cpu.ticks_to_stop


def wire_line(rng):
    length = rng.choice(
        (0, 1, 2, 53, 54, 200, 508, 509, 510, 511, 512, 513, 600, rng.randrange(700))
    )
    body = bytearray(rng.randrange(32, 127) for _ in range(length))
    for _ in range(rng.randrange(4)):
        if body:
            body[rng.randrange(len(body))] = rng.choice(
                (1, 2, 3, 7, 9, 11, 12, 13, 13, 14, 15, 0x80, 0xFF)
            )
    # NUL is an internal gap on every target; test_rx_keepalive_cpu covers it.
    return bytes(body) + rng.choice((b"\r\n", b"\n", b"\r\r\n"))


def check_reader(base, candidate, seed=1234, rounds=150, allow_equal=False):
    lines = 0
    rng = random.Random(seed)
    for _ in range(rounds):
        old, new = Reader(base), Reader(candidate)
        start = rng.choice((0, 1, RING - 60, RING - 1, rng.randrange(RING)))
        for reader in (old, new):
            reader.word("_rb_head", start)
            reader.word("_rb_tail", start)
        for _ in range(rng.randrange(1, 5)):
            data = b"".join(wire_line(rng) for _ in range(rng.randrange(1, 4)))
            for chunk_start in range(0, len(data), RING - 1):
                chunk = data[chunk_start : chunk_start + RING - 1]
                cut = rng.randrange(len(chunk) + 1)
                for piece in (chunk[:cut], chunk[cut:]):
                    old.place(piece)
                    new.place(piece)
                    while True:
                        a, _ = old.read()
                        b, _ = new.read()
                        assert a == b, (
                            "ring reader differs",
                            a[0],
                            a[2:],
                            b[0],
                            b[2:],
                            a[1][:40],
                            b[1][:40],
                        )
                        lines += a[0]
                        if not a[0]:
                            break
    # Cost of one ordinary 54-byte line, CR and LF included.
    costs = []
    for folder in (base, candidate):
        reader = Reader(folder)
        reader.place(b"x" * 54 + b"\r\n")
        state, cost = reader.read()
        assert state[0] == 1 and state[1] == b"x" * 54 + b"\0"
        costs.append(cost)
    print(
        f"ring reader: {rounds} rounds, {lines} lines identical; 54 B line {costs[0]} -> {costs[1]} T"
    )
    assert costs[1] < costs[0] or (allow_equal and costs[1] == costs[0]), costs


def body_of(length, kind="plain"):
    if kind == "tokens":  # short word + full-width token: the most rows per byte
        return ("a " + "x" * 62 + " ") * 7
    return ("ordinary chat text " * 30)[:length]


def feed(profile, nickname, body):
    wire = f":{nickname}!u@host PRIVMSG #room :{body}\r\n".encode()
    head = profile.word(profile.s["_rb_head"])
    ring = profile.s["_ring_buffer"]
    if head + len(wire) >= RING:
        head = 0
        profile.word(profile.s["_rb_tail"], 0)
    profile.m[ring + head : ring + head + len(wire)] = wire
    profile.word(profile.s["_rb_head"], head + len(wire))


def run_messages(folder, line, timestamp, messages, *, theme=1, pagination=False):
    p = Profile(folder, "peer", 1, False, timestamp, False)
    s = p.s
    p.word(s["_rb_head"], 0)
    p.word(s["_rb_tail"], 0)
    p.m[s["_main_line"]] = line
    p.m[s["_current_theme"]] = theme
    if theme == 4:
        p.m[s["_theme_attrs"] : s["_theme_attrs"] + 20] = ALTO[:20]
    p.m[s["_pagination_active"]] = 1 if pagination else 0
    for name in ("_inbox_capture", "_mention_beep"):  # paged RAM and sound: not modelled
        p.m[s[name]] = 0xC9
    costs = 0
    for nickname, body in messages:
        feed(p, nickname, body)
        started = p.cpu.ticks_to_stop
        p.call("_process_irc_data")
        rows = 0
        while p.m[s["_deferred_wrap_active"]]:
            p.call("_deferred_wrap_step")
            p.call("_net_pump_rx")
            rows += 1
            assert rows < 40
        costs += started - p.cpu.ticks_to_stop
    assert p.word(s["_rb_head"]) == p.word(s["_rb_tail"])
    return (
        bytes(p.m[0x4000:0x5B00]),
        p.m[s["_main_line"]],
        p.m[s["_main_col"]],
        p.m[s["_wrap_indent"]],
        p.m[s["_channel_context_next_row"]],
    ), costs


def check_rendering(base, candidate):
    cases, saved, worst, bottom = 0, 0, 0, {}
    groups = [
        (line, stamp, [(nickname, body_of(length))], 1, False, f"{nickname} {length}")
        for line in (3, 9, 13, 14, 15, 16, 17, 18, 19)
        for stamp in ("off", "always", "same")
        for nickname in ("peer", "marta")
        for length in (5, 24, 44, 58, 60, 64, 70, 120, 180, 300, 450)
    ]
    groups += [
        (line, "always", [("peer", body_of(0, "tokens"))], 1, False, "tokens")
        for line in (3, 10, 19)
    ]
    groups += [
        (
            line,
            "always",
            [("peer", "hello self " * 25)],
            theme,
            False,
            f"mention theme {theme}",
        )
        for line in (16, 19)
        for theme in (1, 4)
    ]
    groups += [
        (line, "off", [("peer", body_of(180))], 1, True, "pagination")
        for line in (10, 19)
    ]
    groups += [
        (
            19,
            stamp,
            [("peer", body_of(n)) for n in (24, 180, 24, 300, 60, 24, 450, 5)],
            1,
            False,
            "sequence",
        )
        for stamp in ("off", "always", "same")
    ]
    for line, stamp, messages, theme, pagination, label in groups:
        old, old_cost = run_messages(
            base, line, stamp, messages, theme=theme, pagination=pagination
        )
        new, new_cost = run_messages(
            candidate, line, stamp, messages, theme=theme, pagination=pagination
        )
        assert old == new, (
            "final screen differs",
            line,
            stamp,
            label,
            old[1:],
            new[1:],
        )
        cases += 1
        saved = max(saved, old_cost - new_cost)
        worst = max(worst, new_cost - old_cost)
        if line == 19 and stamp == "always" and label.startswith("peer"):
            bottom[label] = (old_cost, new_cost)
    print(
        f"rendering: {cases} message groups identical; largest saving {saved} T, largest increase {worst} T"
    )
    for label, (old_cost, new_cost) in bottom.items():
        print(f"  from row 19, {label}: {old_cost} -> {new_cost} T")
    return bottom


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument(
        "--reader-only",
        action="store_true",
        help="Next and Spectranext: the rendering profile models Classic",
    )
    parser.add_argument("--same-budget", action="store_true",
                        help="allow equal receive time when both builds already contain the optimized reader")
    args = parser.parse_args()
    check_reader(args.base, args.candidate, allow_equal=args.same_budget)
    if not args.reader_only:
        check_rendering(args.base, args.candidate)
    print("Baseline parity holds on the linked CPU model. HW PENDING")


if __name__ == "__main__":
    main()
