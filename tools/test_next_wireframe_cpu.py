#!/usr/bin/env python3
"""Run the native ABOUT kernel with synthetic MMU/NextReg and sprite I/O.

Pass a matching Next build folder for linked SPCTLK2; without it, assemble the
same production kernel and delta decoder directly. Hardware timing is excluded.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

import z80

from gen_next_nex import parse_atlas, parse_map
from next_earth import (FIRST_BANK, FRAME_SIZE, FRAME_BUFFER_PAGE, PAGE_SIZE,
                        STARFIELD_BANK, WIRE_BUFFER, WIRE_SIZE, earth_assets,
                        pack_earth, pack_earth_nex, pack_starfield, wire_frames)
from test_next_about_palette_cpu import expected_palette

ROOT = Path(__file__).resolve().parents[1]
STAR_PAGES = range(STARFIELD_BANK * 2, STARFIELD_BANK * 2 + 6)
DIRTY_PAGE = b'\xA5' * PAGE_SIZE
LAYER2_REGS = (0x12, 0x14, 0x16, 0x17, 0x70, 0x71)


def kernel_source():
    """earth_next.asm plus the delta decoder for sjasmplus; the caller defines
    _frame_idx, _earth_ready, _current_theme and the resident indicator symbols."""
    from next_banner import copper_inc, glass_inc  # PIL only needed here
    source = (ROOT / 'overlay/earth_next.asm').read_text()
    for name, text in (('../include/memory_map.inc', (ROOT / 'include/memory_map.inc').read_text()),
                       ('next_copper.inc', copper_inc()), ('next_copper_glass.inc', glass_inc())):
        source = source.replace(f'INCLUDE "{name}"', text)
    source = re.sub(r'(?m)^EXTERN \w+\n', '', source)
    common = (ROOT / 'overlay/earth_delta_codec.inc').read_text()
    decoder = common[common.index('\nearth_apply_delta:'):common.index('\nIFNDEF SPECTALK_NEXT', common.index('\nearth_apply_delta:'))]
    return re.sub(r'(?im)^\s*defc (\w+)\s*=', r'\1 equ', source) + decoder


def kernel(folder, temporary):
    if folder:
        symbols = parse_map(folder / 'SPCTLK2.map')
        payload = folder / 'SPCTLK2.OVL'
        code = payload.read_bytes() if payload.exists() else parse_atlas((folder / 'SPECTALK.OVL').read_bytes())[1]
        return symbols, code
    source = ('org $2000\n_frame_idx equ $F000\n_earth_ready equ $F001\n'
              '_current_theme equ $F002\n_next_ind_on equ $F003\n_status_bar_dirty equ $F004\n'
              '_next_ind_hide equ $F005\n' + kernel_source())
    assembly, binary, symbols = (temporary / ('kernel.' + suffix) for suffix in ('asm', 'bin', 'sym'))
    assembly.write_text(source)
    result = subprocess.run(['sjasmplus', '--nologo', '--dirbol', '--raw=' + str(binary),
                             '--sym=' + str(symbols), str(assembly)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    return ({name: int(value, 16) for name, value in
             re.findall(r'(\w+): EQU 0x([0-9A-Fa-f]+)', symbols.read_text())}, binary.read_bytes())


class Next:
    """I/O boundary only: production arithmetic, decoder and uploads run on CPU."""
    def __init__(self, symbols, code, packed, theme):
        self.s = symbols
        self.cpu = z80.Z80Machine()
        self.m = self.cpu.memory
        self.m[0x2000:0x2000 + len(code)] = code
        self.m[symbols['_current_theme']] = theme
        self.m[symbols['_next_ind_hide']] = 0xC9  # resident sprite-127 hide: RET stub
        self.line = 0
        self.cpu.ix, self.cpu.iy = 0x1234, 0x5678
        self.cpu.alt_af, self.cpu.alt_bc, self.cpu.alt_de, self.cpu.alt_hl = 0x1234, 0x2345, 0x3456, 0x4567
        self.cpu.iff1 = self.cpu.iff2 = 0
        self.pages = {FIRST_BANK * 2 + n: packed[n * PAGE_SIZE:(n + 1) * PAGE_SIZE]
                      for n in range(len(packed) // PAGE_SIZE)}
        self.pages.update(dict.fromkeys(STAR_PAGES, DIRTY_PAGE))
        self.regs = {0x50: 255, 0x52: 10, 7: 2, 0x15: 0xC1, 0x43: 3, 0x4B: 0xE3,
                     0x12: 9, 0x14: 0xE3, 0x16: 7, 0x17: 5, 0x70: 0x10, 0x71: 1}
        self.initial_regs = self.regs.copy()
        self.clip, self.clip_index = [10, 200, 3, 150], 2
        self.access = 0xA7                 # starts with Layer 2 visible
        self.copper = []
        self.m[0x4000:0x6000] = DIRTY_PAGE
        self.patterns = bytearray(32768)
        self.attributes = [[0xA5] * 4 for _ in range(128)]
        self.palette = {0x60: bytearray(512), 0x50: bytearray(512)}
        self.palette_index = self.palette_half = 0
        self.selector = self.pattern_pointer = self.sprite_index = 0
        self.attribute = []
        self.cpu.set_output_callback(self.output)
        self.cpu.set_input_callback(self.input)
        self.next_ops = {}
        for offset in range(len(code) - 3):
            if code[offset:offset + 2] in (b'\xed\x91', b'\xed\x92'):
                self.next_ops[0x2000 + offset] = code[offset:offset + 4]
                self.cpu.set_breakpoint(0x2000 + offset)
        self.cpu.set_breakpoint(0x6003)

    def write_reg(self, register, value):
        if register in (0x50, 0x52):
            address = 0 if register == 0x50 else 0x4000
            self.pages[self.regs[register]] = bytes(self.m[address:address + PAGE_SIZE])
            self.m[address:address + PAGE_SIZE] = self.pages.get(value, b'\xA5' * PAGE_SIZE)
        elif register == 0x1C:
            assert value == 1
            self.clip_index = 0
        elif register == 0x18:
            self.clip[self.clip_index] = value
            self.clip_index = (self.clip_index + 1) % 4
        elif register == 0x15 and (value & 1) > (self.regs[0x15] & 1):
            assert self.line >= 192, ('sprites shown inside the display', self.line)
        elif register == 0x40:
            self.palette_index, self.palette_half = value, 0
        elif register == 0x44:
            self.palette[self.regs[0x43] & 0x70][self.palette_index * 2 + self.palette_half] = value
            self.palette_half ^= 1
            if not self.palette_half:
                self.palette_index = (self.palette_index + 1) % 256
        elif register == 0x60:
            self.copper.append(value)
        self.regs[register] = value

    def output(self, port, value):
        if port == 0x243B:
            self.selector = value
        elif port == 0x253B:
            self.write_reg(self.selector, value)
        elif port == 0x303B:
            self.pattern_pointer, self.sprite_index = value * 256, value & 127
            self.attribute = []
        elif port == 0x123B:
            self.access = value
        elif port & 255 == 0x5B:
            self.patterns[self.pattern_pointer] = value
            self.pattern_pointer += 1
        elif port & 255 == 0x57:
            self.attribute.append(value)
            if (len(self.attribute) == 4 and not value & 0x40) or len(self.attribute) == 5:
                self.attributes[self.sprite_index] = self.attribute
                self.attribute = []
                self.sprite_index = (self.sprite_index + 1) % 128
        else:
            raise AssertionError(('unexpected OUT', hex(port), value))

    def input(self, port):
        if port == 0x123B:
            return self.access
        assert port == 0x253B, ('unexpected IN', hex(port))
        if self.selector == 0x1C:
            return self.clip_index
        if self.selector == 0x18:
            return self.clip[self.clip_index]
        if self.selector == 0x1E:  # raster advances one line per read of 312; $1F reads the same line
            self.line = (self.line + 1) % 312
            return self.line >> 8
        if self.selector == 0x1F:
            return self.line & 255
        return self.regs.get(self.selector, 0)

    def run(self, name, budget=10_000_000):
        cpu = self.cpu
        self.m[0x6000:0x6003] = b'\xcd' + self.s[name].to_bytes(2, 'little')
        cpu.pc, cpu.sp, cpu.ticks_to_stop = 0x6000, 0xFF58, budget
        while True:
            events = cpu.run()
            assert not events & cpu._TICKS_LIMIT_HIT, ('tick limit', hex(cpu.pc))
            if not events & cpu._BREAKPOINT_HIT:
                continue
            if cpu.pc == 0x6003:
                break
            operation = self.next_ops[cpu.pc]
            self.write_reg(operation[2], cpu.a if operation[1] == 0x92 else operation[3])
            cpu.pc += 3 if operation[1] == 0x92 else 4
        assert (cpu.sp, cpu.ix, cpu.iy, cpu.iff1, cpu.iff2) == (0xFF58, 0x1234, 0x5678, 0, 0)
        assert (cpu.alt_af, cpu.alt_bc, cpu.alt_de, cpu.alt_hl) == (0x1234, 0x2345, 0x3456, 0x4567)
        assert all(self.regs[reg] == self.initial_regs[reg] for reg in (7, 0x50, 0x52))
        assert bytes(self.m[0x4000:0x6000]) == b'\xA5' * PAGE_SIZE
        return budget - cpu.ticks_to_stop  # NextReg opcodes above are simulated.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path, nargs='?')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='next-wire-cpu-') as directory:
        symbols, code = kernel(args.folder, Path(directory))
        packed = pack_earth()
        stored = pack_earth_nex()
        colour, palette, _ = earth_assets()
        wire = wire_frames()
        mono = [bytes((value >> bit) & 1 for value in frame for bit in range(7, -1, -1))
                for frame in wire]
        stars, star_palette = pack_starfield()
        logo = packed[6912:8192] + packed[PAGE_SIZE + FRAME_SIZE:PAGE_SIZE + 7936]
        for theme in (4, 1, 2, 3):
            machine = Next(symbols, code, stored, theme)
            # Run the production cold entry from the actual NEX layout, with
            # omitted output pages dirty. Every byte must match the old image.
            startup = machine.run('next_earth_expand', 40_000_000)
            assert b''.join(machine.pages[FIRST_BANK * 2 + page]
                            for page in range(len(packed) // PAGE_SIZE)) == packed
            assert all(machine.pages[n] == DIRTY_PAGE for n in STAR_PAGES)
            assert machine.patterns == bytes(32768)
            staged_head = machine.pages[FRAME_BUFFER_PAGE][:FRAME_SIZE]
            flat = theme in (2, 4)
            expected = mono if flat else colour
            about_copper = code[symbols['next_copper_about'] - 0x2000:
                                symbols['next_copper_about_end'] - 0x2000]
            main_copper = code[symbols['next_copper_main'] - 0x2000:
                               symbols['next_copper_main_end'] - 0x2000]
            ticks = []
            for frame in range(49):
                elapsed = machine.run('next_earth_open' if frame == 0 else 'next_earth_tick')
                if frame:
                    ticks.append(elapsed)
                machine.m[symbols['_earth_ready']] = 1
                base = frame % 2 * 25
                assert machine.patterns[base * 256:(base + 25) * 256] == expected[frame % 48], (theme, frame)
                assert machine.m[symbols['_frame_idx']] == (frame + 1) % 48
                assert machine.access == (0 if flat else 2)
                assert machine.patterns[50 * 256:61 * 256] == logo, (theme, frame, 'logo')
                for sprite in range(25):
                    assert machine.attributes[sprite] == [120 + sprite % 5 * 16, 56 + sprite // 5 * 16, 0, 128 + base + sprite]
                for sprite in range(22):
                    assert machine.attributes[sprite + 25] == [72 + sprite % 11 * 16, 136 + sprite // 11 * 16, 0x50,
                                                              0xC0 | ((100 + sprite) >> 1), 0x80 | ((sprite & 1) << 6)]
                scratch = machine.pages[FRAME_BUFFER_PAGE]
                assert scratch[:FRAME_SIZE] == (staged_head if flat else expected[frame % 48])
                if flat:
                    assert scratch[WIRE_BUFFER - 0x4000:WIRE_BUFFER - 0x4000 + WIRE_SIZE] == wire[frame % 48]
                # The cold decoder owns the whole staging page; playback must
                # leave bytes beyond its frame/mono workspace untouched.
                if frame == 0:
                    scratch_tail = scratch[WIRE_BUFFER - 0x4000 + WIRE_SIZE:]
                assert scratch[WIRE_BUFFER - 0x4000 + WIRE_SIZE:] == scratch_tail
            assert machine.palette[0x60] == expected_palette(palette, theme)
            if flat:
                assert max(ticks) < 280_000, ('wireframe upload budget', theme, max(ticks))
                assert machine.palette[0x50] == bytes(512)
                assert all(machine.pages[n] == DIRTY_PAGE for n in STAR_PAGES)
                assert all(machine.regs[reg] == machine.initial_regs[reg] for reg in LAYER2_REGS)
                assert machine.clip == [10, 200, 3, 150] and machine.clip_index == 2
            else:
                assert machine.palette[0x50] == expected_palette(star_palette, theme, True)
                assert b''.join(machine.pages[n] for n in STAR_PAGES) == stars
            if theme == 1:
                assert machine.regs[0x41] == 0xE2
                expected_copper = bytearray(about_copper)
                expected_copper[symbols['next_copper_star_43'] - symbols['next_copper_about']] = 0x6F
                expected_copper[symbols['next_copper_banner_43'] - symbols['next_copper_about']] = 0x6B
                assert bytes(machine.copper) == expected_copper
            else:
                assert not machine.copper
            for iteration in range(2):
                machine.copper.clear()
                machine.run('next_earth_close')
                assert all(machine.regs[reg] == value for reg, value in machine.initial_regs.items())
                assert machine.clip == [10, 200, 3, 150] and machine.clip_index == 2
                assert machine.access == 0xA7
                assert machine.attributes == [[0] * 4 for _ in range(128)]
                if theme == 1:
                    assert machine.regs[0x41] == 0xE3
                    assert bytes(machine.copper) == main_copper
                else:
                    assert not machine.copper
                if iteration == 0:
                    machine.run('next_earth_open')
                    assert machine.access == (0 if flat else 2)
                    assert machine.patterns[:FRAME_SIZE] == expected[0]
            print(f'Theme {theme}: startup {startup} T; tick {min(ticks)}..{max(ticks)} T, mean {sum(ticks)/len(ticks):.1f}; NextReg opcode costs excluded')
    print('Native ABOUT CPU: 4 themes × 48 frames + wrap, exact transparent mono/colour pixels, palettes, '
          'sprites/logo/starfield, MMU/CPU/SP/IX/IY/alternate registers/DI, close/reopen PASS; HW PENDING')


if __name__ == '__main__':
    main()
