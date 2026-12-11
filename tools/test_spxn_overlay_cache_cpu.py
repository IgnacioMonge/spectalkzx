#!/usr/bin/env python3
"""Exercise the linked Spectranext loader/cache with paged SRAM and faulted I/O.

The atlas bootstrap is the real one from the matched build. Tiny executable
payloads make loader faults independent of help/config rendering and DAT I/O.
"""
import argparse
from pathlib import Path
import tempfile

import test_audit_fixes_cpu as linked_cpu
from test_audit_fixes_cpu import abi, execute, jump, load


CTRL = 0x3D00
# Real images reach a full 4 KiB page, too long for the gap below CTRL.
REAL_IMAGE = 0x0400


def word(m, address, value):
    m[address:address + 2] = value.to_bytes(2, "little")


class PagedMemory(bytearray):
    def __init__(self, source):
        super().__init__(source)
        self.pages = dict(getattr(source, "pages", {}))
        self.skip_entry = getattr(source, "skip_entry", None)


class StackMeter:
    """Observe SP immediately before/after every possible stack instruction.

    Breakpoints cover original code plus the bootstrap and payload addresses
    populated by the loader. No product bytes or stack sentinels are changed.
    """
    def __init__(self, measure=True):
        self.last = None
        self.measure = measure

    def run(self, memory, start, end, directory, cpu="z80", cycles=1000000):
        import z80
        assert cpu == "z80"
        machine = z80.Z80Machine()
        machine.set_memory_block(0, bytes(memory[:65536]))
        pages = dict(getattr(memory, "pages", {}))
        current = memory[0x3D0D]
        machine.pc, machine.sp, machine.ticks_to_stop = start, 0xFF58, cycles
        # PUSH/POP, CALL/RET/RST, SP loads and SP increments/decrements. Index
        # prefixes are marked as well, since PC points at the prefix byte.
        opcodes = {0x31, 0x33, 0x3B, 0xC0, 0xC1, 0xC4, 0xC5, 0xC7,
                   0xC8, 0xC9, 0xCC, 0xCD, 0xCF, 0xD0, 0xD1, 0xD4,
                   0xD5, 0xD7, 0xD8, 0xDC, 0xDD, 0xDF, 0xE0, 0xE1,
                   0xE4, 0xE5, 0xE7, 0xE8, 0xEC, 0xED, 0xEF, 0xF0,
                   0xF1, 0xF4, 0xF5, 0xF7, 0xF8, 0xF9, 0xFC, 0xFD, 0xFF}
        for address, opcode in enumerate(memory[:65536]):
            if self.measure and opcode in opcodes:
                machine.set_breakpoint(address)
        # The real bootstrap is copied from the fixture atlas at $3000.
        for offset, opcode in enumerate(memory[0x3000:0x3140]):
            if self.measure and opcode in opcodes:
                machine.set_breakpoint(0xF500 + offset)
        # Tiny fixture payloads all have identical stack-instruction positions.
        for offset in range(64):
            if self.measure and any(memory[0x3200 + i * 64 + offset] in opcodes for i in range(10)):
                machine.set_breakpoint(0x2000 + offset)
        machine.set_breakpoint(end)
        machine.set_breakpoint(0x3E36)
        machine.set_breakpoint(0x3E87)
        machine.set_breakpoint(0x3E8A)
        if memory.skip_entry is not None:
            machine.set_breakpoint(memory.skip_entry)
        low, low_pc = machine.sp, start
        product_low, product_pc = machine.sp, start
        product_ldir = 0

        def product_pc_range(pc):
            return 0x2000 <= pc < 0x3000 or 0x5DC0 <= pc < 0xF000 or 0xF540 <= pc < 0xF640
        while True:
            events = machine.run()
            assert not events & machine._TICKS_LIMIT_HIT, ("stack probe timeout", hex(machine.pc))
            if not events & machine._BREAKPOINT_HIT:
                continue
            if machine.pc == end:
                break
            instruction_pc = machine.pc
            if self.measure and bytes(machine.memory[instruction_pc:instruction_pc + 2]) == b'\xed\xb0' and product_pc_range(instruction_pc):
                product_ldir += 1
            if instruction_pc == memory.skip_entry:
                machine.pc = int.from_bytes(machine.memory[machine.sp:machine.sp + 2], 'little')
                machine.sp += 2
                continue
            if instruction_pc in (0x3E36, 0x3E87, 0x3E8A):
                def getword(address):
                    return int.from_bytes(machine.memory[address:address + 2], "little")
                destination = getword(machine.sp)
                machine.sp += 2
                page = machine.a
                if instruction_pc == 0x3E87:
                    # PUSHPAGEB leaves the old page word on the caller's stack.
                    machine.sp -= 2
                    machine.memory[machine.sp:machine.sp + 2] = current.to_bytes(2, 'little')
                elif instruction_pc == 0x3E8A:
                    page = getword(machine.sp) & 255
                    machine.sp += 2
                pages[current] = bytes(machine.memory[0x2000:0x3000])
                machine.set_memory_block(0x2000, pages.get(page, bytes(4096)))
                current = page
                machine.memory[0x3D0D] = page
                machine.pc = destination
                low = min(low, machine.sp)
                continue
            if machine.sp < low:
                low, low_pc = machine.sp, machine.pc
            if product_pc_range(instruction_pc) and machine.sp < product_low:
                product_low, product_pc = machine.sp, instruction_pc
            machine.step_over_breakpoint()
            if machine.sp < low:
                low, low_pc = machine.sp, machine.pc
            if (product_pc_range(instruction_pc) or product_pc_range(machine.pc)) and machine.sp < product_low:
                product_low, product_pc = machine.sp, instruction_pc
        self.last = {"minimum_sp": low, "stack_bytes": 0xFF58 - low,
                     "at_pc": low_pc, "product_minimum_sp": product_low,
                     "product_stack_bytes": 0xFF58 - product_low,
                     "product_at_pc": product_pc,
                     "product_ldir_iterations": product_ldir}
        assert (machine.sp, machine.ix, machine.iy, machine.iff1, machine.iff2) == (
            0xFF58, 0x1234, 0x5678, 0, 0), "meter ABI/DI"
        pages[current] = bytes(machine.memory[0x2000:0x3000])
        result = PagedMemory(machine.memory)
        result.pages = pages
        result.skip_entry = memory.skip_entry
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--startup-only", action="store_true", help="check actual startup reservation order")
    parser.add_argument("--baseline", action="store_true", help="check immutable old-loader fixture and stack-meter A/A")
    args = parser.parse_args()
    s, memory = load(args.folder)
    assert args.baseline or args.startup_only or "spxn_cache_help" in s, "build has no Spectranext overlay cache"
    atlas = (args.folder / "SPECTALK.OVL").read_bytes()
    assert atlas[:4] == b"STOA"
    header = bytearray(atlas[:320])
    lengths = [31 + i for i in range(10)]
    for i, length in enumerate(lengths):
        word(header, 8 + 4 * i, 0x3200 + i * 64)
        word(header, 10 + 4 * i, length)
        # Each entry returns its image id and a distinct HL through the real
        # trampoline. It writes only resident fixture state, never the image.
        image = bytearray((1, 0, 4, 0x20, 0x3E, i, 0x32, 0x10, 0x3D,
                           0xCD, s['_overlay_rx_release'] & 255, s['_overlay_rx_release'] >> 8,
                           0x21, i, 0xA0, 0xC9))
        memory[0x3200 + i * 64:0x3200 + i * 64 + length] = image.ljust(length, b"\xA5")
    memory[0x3000:0x3140] = header
    callbacks = {
        "_ovl_open": 0x4300, "_esx_fread": 0x4340,
        "_esx_fseek_set": 0x43C0, "_esx_fclose": 0x4400,
        "_input_cache_invalidate": 0x4440, "_net_pump_rx": 0x4480,
        "_overlay_exit_full": 0x44C0, "_ui_err": 0x4500,
    }
    for name, target in callbacks.items():
        jump(memory, s[name], target)
    for address, target in ((0x3FF9, 0x4540), (0x007C, 0x4580),
                            (0x3E9F, 0x45C0), (0x3E36, 0x4640)):
        jump(memory, address, target)
    extra = f"""
    ld hl,$3000
    ld ($3D20),hl
    ld a,8
    ld ({s['_esx_handle']}),a
    ld hl,$3D01
    inc (hl)
    ret
    defs $4340-$,0
    ld hl,$3D02
    inc (hl)
    ld bc,({s['_esx_count']})
    ld hl,($3D22)
    add hl,bc
    ld ($3D22),hl
    ld a,($3D2A)
    or a
    jr z,read_fault_check
    dec a
    ld ($3D2A),a
    jr nz,read_fault_check
    inc a
    ld ($3D06),a
read_fault_check:
    ld a,($3D06)
    or a
    jr z,read_complete
    dec bc
read_complete:
    ld ({s['_esx_result']}),bc
    ld a,b
    or c
    ret z
    ld hl,($3D20)
    ld de,({s['_esx_buf']})
    ldir
    ld ($3D20),hl
    ret
    defs $43C0-$,0
    ld ($3D20),hl
    ld hl,$3D03
    inc (hl)
    ld a,($3D07)
    xor 1
    ld l,a
    ret
    defs $4400-$,0
    ld hl,$3D04
    inc (hl)
    xor a
    ld ({s['_esx_handle']}),a
    ret
    defs $4440-$,0
    ld hl,$3D05
    inc (hl)
    ret
    defs $4480-$,0
    ret
    defs $4490-$,0
    pop hl              ; sys_puts_print's two-pointer callee ABI
    pop bc
    pop bc
    jp (hl)
    defs $44C0-$,0
    jp {s['_overlay_rx_release']}
    defs $4500-$,0
    ld hl,$3D08
    inc (hl)
    ret
    defs $4540-$,0
    ld a,1
    ld ($3D0B),a
    ret
    defs $4580-$,0
    xor a
    ld ($3D0B),a
    ret
    defs $45C0-$,0
    cp $53
    jr z,reserve_owner_ok
    cp $49
    jr nz,reserve_fail
reserve_owner_ok:
    ld hl,$3D09
    inc (hl)
    ld a,($3D0A)
    ld b,a
    ld a,($3D00)
    cp b
    jr z,reserve_fail
    ld a,b
    inc a
    ld ($3D0A),a
    add a,$C2
    or a
    ret
reserve_fail:
    scf
    ret
    defs $4640-$,0
    ret
"""

    def fixture(available=3):
        m = PagedMemory(memory)
        m[CTRL:CTRL + 0x30] = bytes(0x30)
        m[CTRL] = available
        m[0x3D0D] = 0xC3
        m[s['_overlay_mode']] = 3
        if '_spxn_inbox_page' in s:
            m[s['_spxn_inbox_page']] = 0xD0  # Inbox already owns its essential page.
        return m

    def call(image, entry=0):
        return f"ld hl,{image + (entry << 8)}\npush hl\ncall {s['_overlay_exec']}"

    with tempfile.TemporaryDirectory(prefix="spxn-cache-cpu-") as temporary:
        directory = Path(temporary)

        def probe(m, body):
            body += "\nld a,i\npush af\npop hl\nld ($4206),hl"
            result = execute(PagedMemory(m), body, extra, directory, "z80", cycles=10000000)
            abi(result)
            assert not result[0x4206] & 4, "loader enabled interrupts"
            assert result[0x3D0B] == result[s['_spxn_rom_held']] == 0, "ROM mapping leaked"
            return result

        meter = StackMeter()
        system_run = linked_cpu.run
        linked_cpu.run = StackMeter(measure=False).run
        if args.startup_only or not args.baseline:
            # Work page, Inbox and (on newer builds) server log precede the two caches.
            startup_pages = 3 if '_srvlog_page' in s else 2
            for available in range(startup_pages + 3):
                state = fixture(available)
                state[s['inbox_ram_page']] = 0
                before_inbox = None
                for image, entry, skip_ui in ((8, 0, True), (0, 1, True), (0, 1, True), (9, 1, False)):
                    pair = 8 + image * 4
                    offset = int.from_bytes(atlas[pair:pair + 2], 'little')
                    length = int.from_bytes(atlas[pair + 2:pair + 4], 'little')
                    assert length <= 4096
                    state[0x3000:0x3140] = header
                    word(state, 0x3000 + pair, REAL_IMAGE)
                    word(state, 0x3000 + pair + 2, length)
                    payload = atlas[offset:offset + length]
                    state[REAL_IMAGE:REAL_IMAGE + length] = payload
                    state.skip_entry = int.from_bytes(payload[2 + 2 * entry:4 + 2 * entry], 'little') if skip_ui else None
                    state = probe(state, call(image, entry))
                    if image == 0:
                        before_inbox = state[0x3D0A]
                inbox_page = state[s['inbox_ram_page']]
                print(f"Startup SRAM={available}: beforeInbox={before_inbox}, reserved={state[0x3D0A]}, Inbox={inbox_page:02x}")
                assert bool(inbox_page) == (available >= 2), "optional cache displaced essential Inbox"
                if '_spxn_inbox_page' in s:
                    assert before_inbox == min(available, 1), "cache allocated before Inbox initialization"
                    assert state[s['spxn_cache_help']:s['spxn_cache_help'] + 3] == bytes(3), "deferred cache was published"
                if '_srvlog_page' in s:
                    log_page = state[s['_srvlog_page']]
                    assert bool(log_page) == (available >= 3), "server log reservation order"
                    assert not log_page or log_page != inbox_page
                if inbox_page:
                    length = int.from_bytes(atlas[46:48], 'little')
                    assert int.from_bytes(state[s['inbox_ram_code_len']:s['inbox_ram_code_len'] + 2], 'little') == length
                    assert state.pages[inbox_page][:length] == atlas[int.from_bytes(atlas[44:46], 'little'):int.from_bytes(atlas[44:46], 'little') + length]
                # Optional pages are considered only after that essential
                # reservation. The table distinguishes no cache from no Inbox.
                for image in (0, 4):
                    pair = 8 + image * 4
                    offset = int.from_bytes(atlas[pair:pair + 2], 'little')
                    length = int.from_bytes(atlas[pair + 2:pair + 4], 'little')
                    payload = atlas[offset:offset + length]
                    assert length <= 4096
                    state[0x3000:0x3140] = header
                    word(state, 0x3000 + pair, REAL_IMAGE)
                    word(state, 0x3000 + pair + 2, length)
                    state[REAL_IMAGE:REAL_IMAGE + length] = payload
                    state.skip_entry = int.from_bytes(payload[4:6], 'little') if image == 0 else None
                    state = probe(state, call(image, 1))
                cached = 0
                if 'spxn_cache_help' in s:
                    cached = sum(bool(int.from_bytes(state[s[name] + 1:s[name] + 3], 'little'))
                                 for name in ('spxn_cache_help', 'spxn_cache_config'))
                if '_spxn_inbox_page' in s:
                    assert cached == max(0, min(available - startup_pages, 2))
                    assert state[0x3D0A] == min(available, startup_pages + 2), "total SRAM allocation bound"
                    assert state[s['inbox_ram_page']] == inbox_page
                print(f"Post-startup totalSRAM={available}: reserved={state[0x3D0A]}, Inbox={bool(inbox_page)}, optionalCaches={cached}")
            if args.startup_only:
                linked_cpu.run = system_run
                return

        if args.baseline:
            # Run the unchanged loader twice before adding candidate-only
            # expectations. The observer must leave the full snapshot equal.
            source = fixture(1)
            body = call(0) + "\n" + call(0)
            expected = probe(source, body)
            original_run = linked_cpu.run
            try:
                linked_cpu.run = meter.run
                measured = probe(source, body)
            finally:
                linked_cpu.run = original_run
            assert measured == expected[:65536], "SP observer changed the baseline snapshot"
            assert measured[0x3D01] == 2 and measured[0x3D02] == 4
            assert measured[0x3D0A] == 1, "baseline work-page reuse"
            print("Baseline linked loader / SP observer A/A PASS", meter.last)
            linked_cpu.run = system_run
            return

        for available in (0, 1, 2, 3):
            m = fixture(available)
            result = probe(m, "\n".join(call(i) for i in (0, 4, 2, 0, 4, 2)))
            if not available:
                assert result[0x3D01:0x3D04] == bytes(3), "I/O without a work page"
                assert result[0x3D08] == 6
                continue
            hits = min(available - 1, 2)
            assert result[0x3D0A] == available, "allocation bound"
            assert result[0x3D09] == 3, "optional reservations retried"
            assert result[0x3D01] == 6 - hits
            assert result[0x3D02] == 2 * (6 - hits)
            assert result[0x3D08] == 0
            assert result[0x3D10] == 2
            for name, i, cached in (("spxn_cache_help", 0, available >= 2),
                                     ("spxn_cache_config", 4, available >= 3)):
                slot = s[name]
                assert int.from_bytes(result[slot + 1:slot + 3], "little") == (lengths[i] if cached else 0)
                assert result[slot] != 0
            print(f"SRAM pages={available}: opens={result[0x3D01]}, reads={result[0x3D02]}, reserved={result[0x3D0A]}")

        # A fresh cache fill and a plain miss overwrite the ring. A hit keeps
        # live queued bytes but discards scratch's partial line through LF.
        for image in (0, 2):
            source = fixture()
            word(source, s['_rb_head'], 12)
            word(source, s['_rb_tail'], 2)
            word(source, s['_rx_pos'], 7)
            filled = probe(source, call(image))
            assert int.from_bytes(filled[s['_rb_tail']:s['_rb_tail'] + 2], "little") == 12
            assert filled[s['_rx_overflow']] == 1
            assert int.from_bytes(filled[s['_rx_pos']:s['_rx_pos'] + 2], "little") == 0
        cold = probe(fixture(), call(0))
        for label, source in (("cold", fixture()), ("hot", cold)):
            original_run = linked_cpu.run
            try:
                linked_cpu.run = meter.run
                measured = probe(source, call(0))
            finally:
                linked_cpu.run = original_run
            assert measured == probe(source, call(0))[:65536], (label, "SP observer A/A")
            assert meter.last['product_ldir_iterations'] == (lengths[0] if label == 'cold' else 0), (label, "payload copy count")
            print(label + " loader SP peak/copy count", meter.last)
        before = bytes(cold[0x3D01:0x3D06])
        word(cold, s['_rb_head'], 12)
        word(cold, s['_rb_tail'], 2)
        word(cold, s['_rx_pos'], 7)
        cold[s['_rx_overflow']] = 0
        ring = bytes(cold[s['_ring_buffer']:s['_ring_buffer'] + 2048])
        hot = probe(cold, call(0) + f"\nld l,0\ncall {s['_overlay_call']}")
        assert bytes(hot[0x3D01:0x3D06]) == before, "hit/call performed atlas I/O or staging invalidation"
        print(f"Hit I/O benefit: cold reads={cold[0x3D02]}, cold bytes={int.from_bytes(cold[0x3D22:0x3D24], 'little')}; reopen+call reads/bytes=0")
        assert bytes(hot[s['_ring_buffer']:s['_ring_buffer'] + 2048]) == ring, "hit overwrote ring"
        assert int.from_bytes(hot[s['_rb_tail']:s['_rb_tail'] + 2], "little") == 2
        assert hot[s['_rx_overflow']] == 1, "hit ignored overlay_slot/rx_line alias"
        assert int.from_bytes(hot[s['_spxn_overlay_len']:s['_spxn_overlay_len'] + 2], "little") == lengths[0]
        invalid = probe(hot, call(0, 1))
        assert invalid[0x3D10] == hot[0x3D10] and invalid[0x3D01:0x3D06] == hot[0x3D01:0x3D06]

        for length in (0, 3, 4097, 65535):
            m = PagedMemory(hot)
            word(m, s['_spxn_overlay_len'], length)
            m[0x3D10] = 0xFF
            checked = probe(m, f"ld l,0\ncall {s['_overlay_call']}")
            assert checked[0x3D10] == 0xFF, ("call length", length)

        # Measure atlas traffic with the matched real SP1/SP5 byte lengths.
        # Theme's message entry and the RTC seed avoid unrelated DAT/UI I/O;
        # actual help/config rendering is exercised by persistent_images below.
        for image, entry in ((0, 2), (4, 1)):
            source = fixture()
            pair = 8 + image * 4
            offset = int.from_bytes(atlas[pair:pair + 2], "little")
            length = int.from_bytes(atlas[pair + 2:pair + 4], "little")
            assert length <= 4096
            word(source, 0x3000 + pair, REAL_IMAGE)
            word(source, 0x3000 + pair + 2, length)
            source[REAL_IMAGE:REAL_IMAGE + length] = atlas[offset:offset + length]
            source[s['_search_pattern']:s['_search_pattern'] + 2] = bytes((0, 1))
            jump(source, s['_sys_puts_print'], 0x4490)
            first = probe(source, call(image, entry))
            assert first[0x3D02] == 1 + (length + 511) // 512
            assert int.from_bytes(first[0x3D22:0x3D24], "little") == 320 + length
            reopened = probe(first, call(image, entry))
            assert first[0x3D01:0x3D05] == reopened[0x3D01:0x3D05], "real cached image repeated atlas I/O"
            assert first[0x3D22:0x3D24] == reopened[0x3D22:0x3D24]
            print(f"Real SP{image + 1}: cold reads={first[0x3D02]}, bytes={320 + length}; warm reads/bytes=0")

        for failure in ("short-header", "seek", "short-payload", "late-short-payload", "magic", "header-length", "count", "offset", "length", "entry"):
            m = fixture()
            word(m, s['_rb_head'], 12)
            word(m, s['_rb_tail'], 2)
            if failure == "short-header": m[0x3D06] = 1
            elif failure == "seek": m[0x3D07] = 1
            elif failure == "short-payload":
                # Fail only the second read by replacing the read fixture's flag
                # through the seek callback's otherwise unused byte.
                jump(m, s['_esx_fseek_set'], 0x4700)
            elif failure == "late-short-payload":
                word(m, 0x300A, 1025)
                m[0x3D2A] = 3  # header and first chunk succeed; second chunk is short
                m[0x3200 + lengths[0]:0x3601] = b"\xA5" * (1025 - lengths[0])
            elif failure == "magic": m[0x3000] = 0
            elif failure == "header-length": word(m, 0x3006, 63)
            elif failure == "count": m[0x3005] = 15
            elif failure == "offset": word(m, 0x3008, 319)
            elif failure == "length": word(m, 0x300A, 4097)
            elif failure == "entry": word(m, 0x3202, 0x2000 + lengths[0])
            fault_extra = extra
            if failure == "short-payload":
                fault_extra += f"""
    defs $4700-$,0
    ld ($3D20),hl
    ld a,1
    ld ($3D06),a
    ld l,a
    ret
"""
                failed = execute(m, call(0), fault_extra, directory, "z80", cycles=10000000)
                abi(failed)
            else:
                failed = probe(m, call(0))
            assert failed[0x3D08] == 1, failure
            assert int.from_bytes(failed[s['_rb_tail']:s['_rb_tail'] + 2], "little") == 12, (failure, "failed fill retained overwritten ring")
            assert failed[s['_rx_overflow']] == 1, (failure, "failed fill lost discard state")
            assert failed[s['spxn_cache_help'] + 1:s['spxn_cache_help'] + 3] == bytes(2), failure
            # Retry the same reservation with corrected immutable source bytes.
            failed[0x3000:0x3140] = header
            failed[0x3200:0x3240] = memory[0x3200:0x3240]
            failed[0x3D06:0x3D08] = bytes(2)
            jump(failed, s['_esx_fseek_set'], 0x43C0)
            recovered = probe(failed, call(0))
            assert recovered[0x3D08] == 1 and recovered[0x3D10] == 0, failure
            assert recovered[0x3D09] == 2, "failed fill allocated a replacement page"
            assert int.from_bytes(recovered[s['spxn_cache_help'] + 1:s['spxn_cache_help'] + 3], "little") == lengths[0], failure
        print("Cache: cold/hot/alternation, bounded allocation/fallback, ring/partial line, entry bounds and failed-fill recovery passed")
        linked_cpu.run = system_run
        persistent_images(args.folder, s, directory)


def persistent_images(folder, s, directory):
    """Re-enter actual cached SP1/SP5 without restoring their mutable bytes."""
    from test_audit_fixes_cpu import string
    from test_autologin_cpu import overlay_entry
    from test_config_screen_cpu import recorder
    from test_help_reload_cpu import (install_io, expected_screen, SCRIPT, PAYLOAD,
                                      SEGMENT_SIZE)
    from test_theme_cpu import LEGACY, execute as screen_execute, fixture as screen_fixture

    atlas = (folder / "SPECTALK.OVL").read_bytes()
    dat = (folder / "SPECTALK.DAT").read_bytes()
    # Loader-only I/O stubs live in screen RAM; do not inherit those jumps into
    # the real renderer fixture, which clears and redraws that same RAM.
    _, memory = load(folder)
    start, end = s['font_lut'], s['_bpe_dict_end']
    base = bytearray(memory)
    base[start:end] = dat[:end - start]

    def cached(m, image):
        overlay_entry(m, folder, s, image, 0)
        length = int.from_bytes(atlas[10 + image * 4:12 + image * 4], "little")
        slot = s['spxn_cache_help' if image == 0 else 'spxn_cache_config']
        m[slot] = m[s['_spxn_overlay_page']] = 0xC4
        word(m, slot + 1, length)
        m[s['_spxn_work_page']] = 0xC3
        m[s['_spxn_page_ready']] = 1
        for address in (0x3FF9, 0x007C, 0x3E36, s['_net_pump_rx']):
            jump(m, address, 0x1A00)
        m[0x1A00] = 0xC9
        jump(m, s['_ovl_open'], 0)  # Any atlas miss fails the ABI/completion check.
        return m

    # Config writes cfg_col on each render and reads current resident values.
    m = cached(bytearray(base), 4)
    m[s['_current_theme']] = 1
    m[s['_overlay_mode']] = 3
    string(m, s['_irc_nick'], "FirstNick")
    jump(m, s['_print_str64'], 0x4300)
    body = f"""ld hl,$3800
ld ($4200),hl
ld hl,4
push hl
call {s['_overlay_exec']}
ld hl,($4200)
ld ($4210),hl
ld a,'S'
ld ({s['_irc_nick']}),a
ld a,1
ld ({s['_autoconnect']}),a
ld hl,4
push hl
call {s['_overlay_exec']}
"""
    result = execute(m, body, recorder(s), directory, "z80", cycles=10000000)
    abi(result)
    split = int.from_bytes(result[0x4210:0x4212], "little")
    end_capture = int.from_bytes(result[0x4200:0x4202], "little")

    def calls(start_capture, end_capture):
        rows = []
        pos = start_capture
        while pos < end_capture:
            stop = result.index(0, pos + 2)
            rows.append((result[pos], result[pos + 1], result[pos + 2:stop].decode()))
            pos = stop + 1
        assert pos == end_capture
        return rows

    first, second = calls(0x3800, split), calls(split, end_capture)
    assert [(r, c) for r, c, _ in first] == [(r, c) for r, c, _ in second], "cached cfg_col drift"
    assert (7, 14, "FirstNick") in first and (7, 14, "SirstNick") in second
    assert (9, 14, "off") in first and (9, 14, "on") in second

    # Use the shipped DAT and independently locate its line/page starts. The
    # second open retains SP1's writable pointers/segment/extent from page 1.
    m = screen_fixture(base, s, LEGACY[0], 1)
    m = cached(m, 0)
    source = (Path(__file__).resolve().parents[1] / 'src/SPECTALK_HELP.txt').read_bytes()
    lines = source.decode('ascii').splitlines()
    pages = (source.count(b'\n') + 11) // 12
    assert pages > 1
    help_offset = dat.index(source.splitlines()[0] + b'\n')
    segments = [dat[start:start + SEGMENT_SIZE]
                for start in range(help_offset, len(dat), SEGMENT_SIZE)]
    positions = [segment for segment, payload in enumerate(segments)
                 for _ in payload.split(b'\0', 1)[0].splitlines()]
    attempts = []
    boundaries = []
    for page in (1, 0):
        first = positions[page * 12]
        last = positions[min(page * 12 + 11, len(positions) - 1)]
        reads = [(segment, segments[segment], 0)
                 for segment in range(first, last + 1)]
        if first != len(segments) - 1:
            reads.insert(0, (len(segments) - 1, segments[-1], 0))
        attempts.extend(reads)
        boundaries.append(SCRIPT + len(attempts) * 6)
    for segment, payload in enumerate(segments):
        start = PAYLOAD + segment * SEGMENT_SIZE
        m[start:start + len(payload)] = payload
    script_end, extra = install_io(m, s, 'spectranext', attempts, help_offset)
    assert script_end == boundaries[-1]
    ring_start = s['_ring_buffer']
    ring = bytes((i * 37 + 11) & 255 for i in range(2048))
    m[ring_start:ring_start + len(ring)] = ring
    word(m, s['_rb_head'], 85)
    word(m, s['_rb_tail'], 17)
    m[s['_overlay_mode']] = 1
    # Only initial setup loads the page fixture. Reuse the resulting image on
    # reopening. The execution harness clears its I/O cursor scratch each run.
    cursor = SCRIPT
    for page, boundary in zip((1, 0), boundaries):
        m[s['_help_page']] = page
        word(m, s['_rx_pos'], 77)
        m[s['_rx_overflow']] = 0
        expected = expected_screen(m, s, lines[page * 12:(page + 1) * 12],
                                   page, 1, directory, 'z80', pages)
        body = f"""    ld hl,{cursor}
    ld ($1810),hl
    ld hl,0
    push hl
    call {s['_overlay_exec']}
"""
        result = screen_execute(m, body, directory, 'z80', extra, cycles=10000000)
        assert result[0x1815] == 0, ('cached help DAT operation', page)
        assert int.from_bytes(result[0x1810:0x1812], 'little') == boundary, ('cached help DAT sequence', page)
        assert result[0x4000:0x5B00] == expected[0x4000:0x5B00], ('cached help pixels', page)
        assert result[ring_start:ring_start + len(ring)] == ring, ('cached help overwrote ring', page)
        assert int.from_bytes(result[s['_rb_head']:s['_rb_head'] + 2], 'little') == 85
        assert int.from_bytes(result[s['_rb_tail']:s['_rb_tail'] + 2], 'little') == 17
        assert int.from_bytes(result[s['_rx_pos']:s['_rx_pos'] + 2], 'little') == 0
        assert result[s['_rx_overflow']] == 1, ('cached help lost partial-line discard', page)
        cursor = boundary
        m = bytearray(result)
    print("Cached real SP1/SP5: indexed help page 1->0 exact pixels, ring preserved and partial line discarded; config values changed with identical row/column layout PASS")


if __name__ == "__main__":
    main()
