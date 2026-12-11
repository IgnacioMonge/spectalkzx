#!/usr/bin/env python3
"""Linked Z80 CPU verification for _st_copy_n (__z88dk_callee) and _st_copy_n_reg."""

import argparse
from pathlib import Path
import z80

from test_audit_fixes_cpu import load


SRC_ADDR = 0x4000
DST_GUARD = 0x4400
DST_ADDR = DST_GUARD + 1
SP_CALLER = 0xFF58


def make_sources(limit: int) -> list[bytes]:
    lengths = [0]
    if limit >= 2:
        lengths.append(1)
    if limit >= 3:
        lengths.append(limit - 1)
    if limit >= 1:
        lengths.append(limit)
    lengths.append(limit + 5)
    seen = set()
    out = []
    for n in lengths:
        if n in seen:
            continue
        seen.add(n)
        out.append(bytes((ord("A") + (i % 26) for i in range(n))))
    return out


def expected_copy(src: bytes, limit: int) -> bytes | None:
    if limit == 0:
        return None
    copied = src[: limit - 1]
    return copied + b"\0"


def run_callee(base: bytearray, entry: int, dst: int, src: int, limit: int) -> tuple[z80.Z80Machine, bytearray]:
    mem = bytearray(base)
    m = z80.Z80Machine()
    # Caller pushes: max_len (1B), src (2B), dst (2B); CALL pushes ret (2B).
    frame = (
        b"\x00\x00"
        + dst.to_bytes(2, "little")
        + src.to_bytes(2, "little")
        + bytes((limit,))
    )
    sp_entry = SP_CALLER - len(frame)
    mem[sp_entry:SP_CALLER] = frame
    mem[SP_CALLER] = 0x5A  # caller byte above stack must survive
    m.set_memory_block(0, mem)
    m.pc, m.sp, m.ix, m.iy = entry, sp_entry, 0x1234, 0x5678
    m.set_breakpoint(0)
    m.ticks_to_stop = 200000
    m.run()
    return m, bytearray(m.memory)


def run_reg(base: bytearray, entry: int, dst: int, src: int, limit: int) -> tuple[z80.Z80Machine, bytearray]:
    mem = bytearray(base)
    m = z80.Z80Machine()
    sp_entry = SP_CALLER - 2
    mem[sp_entry:SP_CALLER] = b"\x00\x00"
    m.set_memory_block(0, mem)
    m.pc, m.sp, m.ix, m.iy = entry, sp_entry, 0x1234, 0x5678
    m.hl, m.de = src, dst
    m.a = limit
    m.set_breakpoint(0)
    m.ticks_to_stop = 200000
    m.run()
    return m, bytearray(m.memory)


def verify_folder(folder: Path) -> None:
    s, base = load(folder)
    assert "_st_copy_n_cleanup" not in s, "_st_copy_n_cleanup should be removed"
    callee_entry = s["_st_copy_n"]
    reg_entry = s["_st_copy_n_reg"]

    cases = 0
    for limit in (0, 1, 2, 16, 255):
        for src in make_sources(limit):
            sample = bytearray(base)
            sample[SRC_ADDR : SRC_ADDR + len(src) + 1] = src + b"\0"
            span = max(limit, 4) + 2
            sample[DST_GUARD : DST_GUARD + span] = b"\xA5" * span

            want = expected_copy(src, limit)
            for name, runner, entry in (
                ("callee", run_callee, callee_entry),
                ("reg", run_reg, reg_entry),
            ):
                m, out = runner(sample, entry, DST_ADDR, SRC_ADDR, limit)
                assert m.pc == 0, f"{name} limit={limit} len={len(src)}: bad pc={m.pc:#x}"
                assert m.sp == SP_CALLER, f"{name} limit={limit} len={len(src)}: sp={m.sp:#x} != {SP_CALLER:#x}"
                assert m.ix == 0x1234 and m.iy == 0x5678, f"{name}: IX/IY clobbered"
                assert out[DST_GUARD] == 0xA5, f"{name}: leading guard clobbered"
                if want is None:
                    assert out[DST_ADDR : DST_ADDR + 4] == b"\xA5" * 4, f"{name}: max_len=0 wrote dst"
                else:
                    assert out[DST_ADDR : DST_ADDR + len(want)] == want, (
                        f"{name} limit={limit} src_len={len(src)}: bad copy"
                    )
                    tail_pos = DST_ADDR + len(want)
                    assert out[tail_pos] == 0xA5, f"{name} limit={limit}: wrote past terminator"
                if name == "callee":
                    assert out[SP_CALLER] == 0x5A, "callee modified byte above stack frame"
                cases += 1
    print(f"st_copy_n CPU checks: {cases} callee/reg cases PASS (SP/IX/IY/guards OK)")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    verify_folder(args.folder)


if __name__ == "__main__":
    main()
