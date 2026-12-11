#!/usr/bin/env python3
"""Compare linked history implementations, every state byte and exact Z80 cycles.

HOSTPYTHON tools/test_history_shrink_cpu.py BASELINE_BUILD CANDIDATE_BUILD
Only the CPU runs; there are no firmware hooks or hardware I/O.
"""
import argparse
from collections import defaultdict
from pathlib import Path
import random

import z80

from test_audit_fixes_cpu import load

FIELDS = {"_history": 128, "_hist_head": 1, "_hist_count": 1,
          "_hist_pos": 1, "_search_pattern": 64, "_line_buffer": 128,
          "_line_len": 1, "_cursor_pos": 1}
SP = 0xFF50
INPUT = 0x5000


class Linked:
    def __init__(self, folder):
        self.symbols, self.image = load(folder)
        self.memory = bytearray(self.image)
        self.cycles = defaultdict(list)

    def reset(self):
        self.memory = bytearray(self.image)
        for name, size in FIELDS.items():
            start = self.symbols[name]
            self.memory[start:start + size] = bytes((i * 17 + 91) & 255 for i in range(size))
        for name, value in (("_hist_head", 0), ("_hist_count", 0), ("_hist_pos", 255),
                            ("_line_len", 0), ("_cursor_pos", 0)):
            self.memory[self.symbols[name]] = value
        self.memory[self.symbols["_search_pattern"] + 63] = 0
        self.memory[self.symbols["_search_pattern"] + 64] = 0xA7
        self.edit(b"")

    def edit(self, text):
        start = self.symbols["_line_buffer"]
        self.memory[start:start + len(text) + 1] = text + b"\0"
        self.memory[self.symbols["_line_len"]] = len(text)
        self.memory[self.symbols["_cursor_pos"]] = len(text) // 2

    def corrupt_draft(self):
        start = self.symbols["_search_pattern"]
        self.memory[start:start + 64] = b"D" * 64

    def call(self, action, text=b"", declared=None):
        machine = z80.Z80Machine()
        if action == "add":
            self.memory[INPUT:INPUT + len(text) + 1] = text + b"\0"
            arguments = INPUT.to_bytes(2, "little") + bytes((len(text) if declared is None else declared,))
        else:
            arguments = b""
        self.memory[SP:SP + 2 + len(arguments)] = b"\0\0" + arguments
        machine.set_memory_block(0, self.memory)
        entry = "_history_add" if action == "add" else "_history_nav_" + action
        machine.pc, machine.sp = self.symbols[entry], SP
        machine.ix, machine.iy = 0x1234, 0x5678
        machine.iff1 = machine.iff2 = 0
        machine.set_breakpoint(0)
        machine.ticks_to_stop = 100_000
        machine.run()
        assert machine.pc == 0, (action, "did not return", hex(machine.pc))
        assert machine.sp == SP + 2 + len(arguments), (action, "SP", hex(machine.sp))
        assert (machine.ix, machine.iy) == (0x1234, 0x5678), (action, "IX/IY")
        self.cycles[action].append(100_000 - machine.ticks_to_stop)
        self.memory = bytearray(machine.memory)

    def state(self):
        result = {name: bytes(self.memory[self.symbols[name]:self.symbols[name] + size])
                  for name, size in FIELDS.items()}
        after = self.symbols["_search_pattern"] + 64
        result["_draft_guard"] = bytes(self.memory[after:after + 1])
        return result


class Model:
    def __init__(self, state):
        self.state = {name: bytearray(value) for name, value in state.items()}

    def copy(self, dest, source, capacity):
        text = bytes(source).split(b"\0", 1)[0][:capacity - 1] + b"\0"
        self.state[dest][:len(text)] = text

    def edit(self, text):
        self.state["_line_buffer"][:len(text) + 1] = text + b"\0"
        self.state["_line_len"][0] = len(text)
        self.state["_cursor_pos"][0] = len(text) // 2

    def corrupt_draft(self):
        self.state["_search_pattern"][:] = b"D" * 64

    def call(self, action, text=b"", declared=None):
        s = self.state
        head, count, pos = (s[name][0] for name in ("_hist_head", "_hist_count", "_hist_pos"))
        if action == "add":
            length = len(text) if declared is None else declared
            if not length or text[:length] == b" " * length:
                return
            value = text[:31] + b"\0"
            s["_history"][head * 32:head * 32 + len(value)] = value
            s["_hist_head"][0] = (head + 1) & 3
            s["_hist_count"][0] = min(count + 1, 4)
            s["_hist_pos"][0] = 255
            return
        if action == "up":
            if count == 0:
                return
            if pos == 255:
                self.copy("_search_pattern", s["_line_buffer"], 64)
            pos = min((-1 if pos == 255 else pos) + 1, count - 1)
        else:
            if pos == 255:
                return
            pos = (pos - 1) & 255
        s["_hist_pos"][0] = pos
        if pos == 255:
            self.copy("_line_buffer", s["_search_pattern"], 64)
        else:
            slot = ((head - 1 - pos) & 3) * 32
            self.copy("_line_buffer", s["_history"][slot:slot + 32], 128)
        length = s["_line_buffer"].index(0)
        s["_line_len"][0] = s["_cursor_pos"][0] = length


def check(baseline, candidate):
    checked = 0
    randomizer = random.Random(0x485354)

    def scenario(events):
        nonlocal checked
        baseline.reset()
        candidate.reset()
        model = Model(baseline.state())
        assert baseline.state() == candidate.state()
        for event in events:
            action, *arguments = event
            for implementation in (baseline, candidate, model):
                if action == "edit":
                    implementation.edit(*arguments)
                elif action == "draft-no-nul":
                    implementation.corrupt_draft()
                else:
                    implementation.call(action, *arguments)
            expected = {name: bytes(value) for name, value in model.state.items()}
            for label, implementation in (("baseline", baseline), ("candidate", candidate)):
                actual = implementation.state()
                for name, value in expected.items():
                    assert actual[name] == value, (label, checked, event, name, actual[name], value)
            checked += 1

    scenario([("up",), ("down",), ("add", b""), ("add", b"ignored", 0),
              ("add", b" " * 127), ("down",), ("up",)])
    scenario([("add", b"one"), ("edit", b"draft"), ("up",),
              ("draft-no-nul",), ("down",), ("down",)])
    for draft_length in (0, 1, 31, 32, 62, 63, 64, 65, 126, 127):
        for count in (1, 2, 3, 4, 5, 8, 11):
            for command_length in (1, 30, 31, 32, 63, 64, 127):
                events = [("add", bytes((65 + i,)) * command_length) for i in range(count)]
                events += [("edit", b"d" * draft_length)]
                events += [("up",)] * 7 + [("down",)] * 7
                events += [("up",), ("add", b" "), ("add", b"\t"), ("down",),
                           ("edit", b"new draft"), ("up",), ("down",)]
                scenario(events)
    events = []
    for _ in range(800):
        action = randomizer.choice(("add", "edit", "up", "down", "up", "down"))
        if action in ("add", "edit"):
            length = randomizer.randrange(128)
            text = bytes(randomizer.choice(b" abCD!\t") for _ in range(length))
            events.append((action, text))
        else:
            events.append((action,))
    scenario(events)
    print(f"History: {checked} state comparisons; every history/draft/input byte, ring order, saturation, empty/space/tab input, draft truncation/unterminated scratch/canary, SP/IX/IY OK")
    for action in ("add", "up", "down"):
        before, after = baseline.cycles[action], candidate.cycles[action]
        assert len(before) == len(after)
        print(f"{action}: {len(before)} calls, T-states {sum(before)} -> {sum(after)}; max {max(before)} -> {max(after)}")
    assert sum(map(sum, candidate.cycles.values())) < sum(map(sum, baseline.cycles.values())), "no aggregate CPU saving"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    check(Linked(args.baseline), Linked(args.candidate))


if __name__ == "__main__":
    main()
