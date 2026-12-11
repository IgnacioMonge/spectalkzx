"""Native Next overlay_exec() is re-entrant and exact AT matching survives.

The linked dispatcher and wait_for_response run unchanged against two synthetic
overlay pages. Only UART, keyboard, frame and MMU1 register I/O are simulated;
real NextZXOS paging and hardware timing are not established.
"""

import argparse
from pathlib import Path

from test_esp_handshake_cpu import Handshake
from test_memory_map import asm_map

ROM = 0xFF
STUB, ACTIVE_SEEN, PAGE_SEEN, INNER_RAN = 0x4300, 0x4310, 0x4311, 0x4312


def le(value):
    return value.to_bytes(2, "little")


def page(code):
    image = bytearray(8192)
    image[: len(code)] = code
    image[8190:] = le(len(code))
    return image


class Nesting(Handshake):
    def __init__(self, folder):
        super().__init__(folder)
        s = self.s
        self.outer, self.inner = (
            asm_map()["MM_NEXT_OVL_PAGE"],
            asm_map()["MM_NEXT_OVL_PAGE"] + 1,
        )
        record = (
            b"\x3a"
            + le(s["_next_overlay_active"])
            + b"\x32"
            + le(ACTIVE_SEEN)
            + b"\x3a"
            + le(s["next_overlay_page"])
            + b"\x32"
            + le(PAGE_SEEN)
            + b"\xc9"
        )
        call_exec = b"\xc5\xcd" + le(s["_overlay_exec"])
        # Entry 0 runs inner entry 0; entry 1 asks for a missing inner entry.
        outer = (
            le(2)
            + le(0x2006)
            + le(0x200F)
            + b"\x01\x01\x00"
            + call_exec
            + b"\x18\x07"
            + b"\x01\x01\x05"
            + call_exec
            + record
        )
        # The inner entry crosses a ROM window as frame_wait() does.
        inner = (
            le(1)
            + le(0x2004)
            + b"\xcd"
            + le(STUB)
            + b"\x3e\x5a\x32"
            + le(INNER_RAN)
            + b"\xc9"
        )
        self.pages = {
            self.outer: page(outer),
            self.inner: page(inner),
            ROM: bytearray(self.m[0x2000:0x4000]),
        }
        self.m[STUB : STUB + 7] = (
            b"\xcd"
            + le(s["_next_overlay_suspend"])
            + b"\xcd"
            + le(s["_next_overlay_restore"])
            + b"\xc9"
        )
        self.mmu1, self.mapped, self.errors = ROM, [], 0
        for name in ("_next_overlay_active", "next_overlay_page"):
            self.m[s[name]] = 0
        for address, hook in (
            (s["nextreg_read"], self.read_mmu1),
            (s["next_mmu1_write"], self.write_mmu1),
            (s["_overlay_exit_full"], lambda: None),
            (s["_ui_err"], self.error),
        ):
            self.hooks[address] = hook
            self.cpu.set_breakpoint(address)

    def read_mmu1(self):
        assert (self.cpu.af >> 8) == 0x51, "unexpected nextreg_read"
        self.cpu.af = (self.mmu1 << 8) | (self.cpu.af & 0xFF)

    def write_mmu1(self):
        self.mmu1 = (self.cpu.af >> 8) & 0xFF
        self.mapped.append(self.mmu1)
        self.m[0x2000:0x4000] = self.pages[self.mmu1]

    def error(self):
        self.errors += 1

    def state(self):
        return (
            self.m[self.s["_next_overlay_active"]],
            self.m[self.s["next_overlay_page"]],
            self.mmu1,
        )


def nesting(folder):
    run = Nesting(folder)
    run.call("_overlay_exec", parameters=bytes((0, 0)))
    assert run.m[INNER_RAN] == 0x5A, "inner entry did not run"
    assert (run.m[ACTIVE_SEEN], run.m[PAGE_SEEN]) == (1, run.outer), (
        "outer overlay lost its state"
    )
    assert run.mapped == [run.outer, run.inner, ROM, run.inner, run.outer, ROM], (
        run.mapped
    )
    assert run.state() == (0, run.outer, ROM) and not run.errors

    run = Nesting(folder)
    run.call("_overlay_exec", parameters=bytes((0, 1)))
    assert (run.m[ACTIVE_SEEN], run.m[PAGE_SEEN]) == (1, run.outer), (
        "failed nested call broke the outer overlay"
    )
    assert run.mapped == [run.outer, run.inner, run.outer, ROM], run.mapped
    assert run.state() == (0, run.outer, ROM) and run.errors == 1

    run = Nesting(folder)
    run.call("_overlay_exec", parameters=bytes((10, 0)))
    assert run.state() == (0, 0, ROM) and run.errors == 1 and not run.mapped


def exact_at(folder):
    ok = Nesting(folder).s["_S_OK"]
    for reply, frames, expected in (
        (b"OK\r\n", 30, 1),
        (b"SEND OK\r\n", 5, 0),
        (b"ERROR\r\n", 30, 0),
        (b"FAIL\r\n", 30, 0),
        (b"ERASED\r\nOK\r\n", 30, 1),
    ):
        run = Nesting(folder)
        run.queue(1, reply)
        result = run.call("_wait_for_response", parameters=le(ok) + le(frames))
        assert result == expected, (reply, result)
        assert (run.frames < frames) == (reply != b"SEND OK\r\n"), (reply, run.frames)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    nesting(args.folder)
    exact_at(args.folder)
    print(
        "Next overlay_exec: nested, failed-nested and bad-id calls restore page/MMU1; AT replies match whole lines"
    )
