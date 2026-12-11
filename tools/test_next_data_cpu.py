"""Check linked Next DAT bounds/page copies and all eight UART baud outputs.

HOSTPYTHON tools/test_next_data_cpu.py BUILD_FOLDER
Uses sjasmplus/z88dk-ticks and matching Next resident/map artifacts. DAT read,
seek, copy and MMU save/restore opcodes run unchanged except the MMU input and
map instruction: a fixed initial page is supplied and an ASM hook materializes
deterministic 8K page contents. This tests selection/copy logic, not physical MMU.
The baud test executes the linked routine with emulated NextReg and UART ports.
Instruction timing and hardware validation remain outside this gate.
"""

import argparse
from pathlib import Path
import tempfile

import z80

from test_audit_fixes_cpu import abi, execute, jump, load
from test_autologin_cpu import target_kind


PAGE_SIZE = 8192
DESTINATION = 0x2000
TRACE = 0x5000
DIVISORS = (243, 248, 256, 260, 269, 278, 286, 234)


def word(memory, address, value=None):
    if value is None:
        return int.from_bytes(memory[address:address + 2], "little")
    memory[address:address + 2] = value.to_bytes(2, "little")


def page_bytes(page, size):
    result = bytearray((page * 37 + (offset >> 8) * 29 + (offset & 255) * 17) & 255
                       for offset in range(PAGE_SIZE))
    if page == 24:
        result[:2] = size.to_bytes(2, "little")
    return bytes(result)


def dat_fixture(symbols, memory, size, initial_page=17):
    sample = bytearray(memory)
    sample[:PAGE_SIZE] = page_bytes(initial_page, size)
    sample[DESTINATION:DESTINATION + PAGE_SIZE] = b"\xA5" * PAGE_SIZE
    begin, mapping = symbols["next_dat_window_begin"], symbols["next_dat_map"]
    assert sample[mapping:mapping + 4] == bytes.fromhex("ed9250c9"), "MMU0 opcode changed"
    read_call = b"\xcd" + symbols["nextreg_read"].to_bytes(2, "little")
    assert read_call in sample[begin:mapping], "next_dat_window_begin must call nextreg_read"
    nr = symbols["nextreg_read"]
    inputs = [at for at in range(nr, nr + 10)
              if sample[at:at + 2] == bytes.fromhex("ed78")]
    assert len(inputs) == 1, "MMU read missing/ambiguous"
    # IN flags are overwritten before either caller uses flags; input A is real.
    sample[inputs[0]:inputs[0] + 2] = bytes((0x3E, initial_page))
    jump(sample, mapping, 0x4300)
    word(sample, symbols["next_dat_size"], size)
    sample[symbols["next_dat_saved_mmu"]] = 0xCD
    sample[symbols["next_dat_page"]] = 0xCD
    extra = f"""push af
    push bc
    push de
    push hl
    ld ($4206),a
    ld hl,($4208)
    ld (hl),a
    inc hl
    ld ($4208),hl
    ld c,a
    add a,a
    add a,a
    add a,c
    add a,a
    add a,a
    add a,a
    sub c
    sub c
    sub c
    ld c,a
    ld hl,0
    ld b,32
map_row:
    ld a,c
map_byte:
    ld (hl),a
    add a,17
    inc l
    jr nz,map_byte
    inc h
    ld a,c
    add a,29
    ld c,a
    djnz map_row
    ld a,($4206)
    cp 24
    jr nz,map_done
    ld hl,{size}
    ld (0),hl
map_done:
    pop hl
    pop de
    pop bc
    pop af
    ret
"""
    return sample, extra


def dat_run(sample, body, extra, directory):
    body = f"ld hl,{TRACE}\nld ($4208),hl\n" + body + """
    ld a,i
    jp po,probe_di
    ld a,1
    jr probe_iff
probe_di:
    xor a
probe_iff:
    ld ($4214),a
"""
    # Every executed Next opcode is hooked; keep this fixture's sole MMU model.
    result = execute(sample, body, extra, directory, "z80", cycles=10000000)
    abi(result)
    assert result[0x4214] == 0, "DAT returned with interrupts enabled"
    trace_end = word(result, 0x4208)
    assert TRACE <= trace_end <= TRACE + 32, "unexpected MMU map count"
    return result, list(result[TRACE:trace_end])


def read_cases(symbols, memory, directory):
    cases = (
        (0, 0, 0), (0, 0, 1), (32, 0, 0), (32, 32, 0xFFFF),
        (32, 33, 7), (32, 0xFFFF, 0xFFFF), (32, 0, 0xFFFF),
        (32, 31, 2), (32, 5, 7), (8190, 8188, 8),
        (8191, 8189, 8), (9000, 8189, 4),
        (20000, 8190, 8192), (20000, 8189, 8192),
        (20000, 16381, 4), (32766, 24573, 4),
        (32766, 32760, 0xFFFF), (32766, 24574, 8192),
    )
    for size, position, count in cases:
        sample, extra = dat_fixture(symbols, memory, size)
        for name, value in (("next_dat_position", position), ("_esx_count", count),
                            ("_esx_buf", DESTINATION), ("_esx_result", 0xBEEF)):
            word(sample, symbols[name], value)
        result, trace = dat_run(sample, f"call {symbols['_dat_fread']}\nld ($4200),bc", extra, directory)
        copied = min(count, max(0, size - position))
        assert copied <= PAGE_SIZE, "fixture would overwrite the probe"
        context = (size, position, count)
        assert word(result, 0x4200) == copied, (context, "BC byte count")
        assert word(result, symbols["_esx_result"]) == copied, (context, "esx_result")
        assert word(result, symbols["next_dat_position"]) == position + copied, (context, "position")
        assert word(result, symbols["_esx_count"]) == count, (context, "request changed")
        assert word(result, symbols["_esx_buf"]) == DESTINATION, (context, "destination changed")
        physical = b"".join(page_bytes(page, size) for page in range(24, 28))
        expected = physical[position + 2:position + 2 + copied] + b"\xA5" * (PAGE_SIZE - copied)
        assert result[DESTINATION:DESTINATION + PAGE_SIZE] == expected, (context, "copy/truncation/guard")
        assert result[:PAGE_SIZE] == page_bytes(17, size), (context, "MMU0 restore")
        if copied:
            first, last = (position + 2) // PAGE_SIZE, (position + 1 + copied) // PAGE_SIZE
            pages = list(range(24 + first, 25 + last))
            assert trace == pages + [17], (context, "page boundary selection", trace)
            assert result[symbols["next_dat_saved_mmu"]] == 17
            assert result[symbols["next_dat_page"]] == pages[-1]
        else:
            assert not trace, (context, "zero read mapped MMU0")
            assert result[symbols["next_dat_saved_mmu"]] == 0xCD
            assert result[symbols["next_dat_page"]] == 0xCD
    print(f"DAT fread: {len(cases)} count/EOF/out-of-range/max/truncation/8K cases, exact bytes/position/BC/result, DI and ABI PASS")


def open_and_seek(symbols, memory, directory):
    for size in (0, 1, 536, 8190, 8191, 8192, 32766, 32767, 65535):
        for initial in (17, 75):
            sample, extra = dat_fixture(symbols, memory, size, initial)
            word(sample, symbols["next_dat_position"], 0xBEEF)
            word(sample, symbols["next_dat_size"], 0xAAAA)
            result, trace = dat_run(sample, f"ei\ncall {symbols['_dat_open']}", extra, directory)
            assert word(result, symbols["next_dat_size"]) == (size if size <= 32766 else 0), size
            assert word(result, symbols["next_dat_position"]) == 0
            assert trace == [24, initial], (size, initial, trace)
            assert result[:PAGE_SIZE] == page_bytes(initial, size)
    for size in (0, 1, 8190, 32766):
        for offset in sorted({0, max(0, size - 1), size, size + 1, 65535}):
            sample, extra = dat_fixture(symbols, memory, size)
            previous = min(17, size)
            word(sample, symbols["next_dat_position"], previous)
            result, trace = dat_run(sample, f"ld hl,{offset}\ncall {symbols['_dat_fseek_set']}\nld ($4200),hl", extra, directory)
            accepted = offset <= size
            assert result[0x4200] == accepted, (size, offset, "seek result")
            assert word(result, symbols["next_dat_position"]) == (offset if accepted else previous)
            assert not trace, "seek mapped a data page"
    sequential_reads(symbols, memory, directory)
    print("DAT open/seek: length cap32766, invalid lengths, inclusive EOF seek, two saved MMUs and sequential reads PASS")


def sequential_reads(symbols, memory, directory):
    sample, extra = dat_fixture(symbols, memory, 32)
    word(sample, symbols["_esx_buf"], DESTINATION)
    result, trace = dat_run(sample, f"""call {symbols['_dat_open']}
    ld hl,7
    ld ({symbols['_esx_count']}),hl
    call {symbols['_dat_fread']}
    ld ($4200),bc
    ld hl,$FFFF
    ld ({symbols['_esx_count']}),hl
    call {symbols['_dat_fread']}
    ld ($4202),bc
    call {symbols['_dat_fread']}
    ld ($4204),bc
""", extra, directory)
    assert [word(result, at) for at in (0x4200, 0x4202, 0x4204)] == [7, 25, 0]
    assert word(result, symbols["next_dat_position"]) == 32
    assert trace == [24, 17] * 3, trace


def baud(symbols, memory):
    core = "uart_set_baud" in symbols
    start = symbols["uart_set_baud" if core else "next_uart_set_baud_115200"]
    table = symbols["uart_baud_115200" if core else "next_uart_baud_115200"]
    encoded = (b"".join(divisor.to_bytes(2, "little") for divisor in DIVISORS) if core else
               bytes(byte for divisor in DIVISORS for byte in (divisor & 127, 128 | (divisor >> 7))))
    assert memory[table:table + 16] == encoded, "baud table differs from baseline divisors"
    for timing, divisor in enumerate(DIVISORS):
        trace, inputs = [], []

        def read_port(port):
            inputs.append(port)
            return timing | 0xF8 if port == 0x253B else 0x11

        cpu = z80.Z80Machine()
        cpu.memory[:] = memory
        cpu.pc, cpu.hl = start, table
        cpu.sp, cpu.ix, cpu.iy = 0xFF56, 0x1234, 0x5678
        cpu.iff1 = cpu.iff2 = not core
        cpu.memory[0xFF56:0xFF58] = (0x4100).to_bytes(2, "little")
        cpu.set_breakpoint(0x4100)
        cpu.set_input_callback(read_port)
        cpu.set_output_callback(lambda port, value: trace.append((port, value)))
        cpu.ticks_to_stop = 10000
        cpu.run()
        assert cpu.pc == 0x4100 and (cpu.sp, cpu.ix, cpu.iy) == (0xFF58, 0x1234, 0x5678)
        assert not cpu.iff1 and not cpu.iff2, "baud returned with interrupts enabled"
        assert inputs == ([0x253B, 0x243B] if core else [0x253B]), inputs
        # UartZX next_core_try selects the ESP UART and clears divisor bits 16..14 first.
        select = [(0x153B, 0x30)] if core else []
        expected = [(0x243B, 0x11), *select, (0x143B, divisor & 127), (0x143B, 128 | (divisor >> 7))]
        assert trace == expected, (timing, trace, expected)
    print("UART baud: eight linked baseline-equivalent divisor/port traces, high timing bits masked, DI and ABI PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    symbols, memory = load(folder)
    assert target_kind(symbols) == "next", "this gate requires native Next artifacts"
    with tempfile.TemporaryDirectory(prefix="next-data-cpu-") as temporary:
        directory = Path(temporary)
        read_cases(symbols, memory, directory)
        open_and_seek(symbols, memory, directory)
        baud(symbols, memory)
    print("Scope: synthetic 8K MMU pages and instrumented UART I/O; hardware/timing remain PENDING")


if __name__ == "__main__":
    main()
