#!/usr/bin/env python3
"""Run the Classic 128K startup preload on the linked TAP with banked 0x7FFD models.

HOSTPYTHON tools/test_classic_preload_cpu.py build/SpecTalkZX.tap

The machine boots through crt_init and resources_open (the bank cache test's
probe), then calls config_load. Its SPCTLK9 must copy every cacheable overlay
to its bank 4/6 slot and SPECTALK.DAT to banks 1/3/7, turning one ring step
per SD block of an 8-dot ring over `loading...` in the bow font, before it
reads the configuration. A machine whose banks 1/3/7
fail the probe keeps today's behaviour. esxDOS is emulated at RST 8 over the
SPECTALK.OVL and SPECTALK.DAT next to the TAP.
"""

import argparse
import itertools
from pathlib import Path
import re

import test_classic_bank_cache_cpu as cache
from test_classic_bank_cache_cpu import (
    BANK_IDS,
    DAT_HANDLE,
    FILLER,
    HARNESS,
    MODELS,
    OVL_HANDLE,
    RING,
    Spectrum,
    call,
    load_tap,
    parse_atlas,
    probe,
)

BLOCK = 2048
# Ring cells clockwise from the top: (col, row, first dot scanline, wide mask).
RING_CELLS = (
    (15, 10, 2, 0x3C),
    (16, 10, 4, 0xF0),
    (16, 11, 2, 0x3C),
    (16, 12, 0, 0xF0),
    (15, 12, 2, 0x3C),
    (14, 12, 0, 0x0F),
    (14, 11, 2, 0x3C),
    (14, 10, 4, 0x0F),
)
TRAIL = (0x47, 0x07, 0x05, 0x01, 0x01, 0x01, 0x01, 0x01)  # by distance behind the head
TEXT_ROW, TEXT_COL = 14, 13
FONT_ALT = Path(__file__).resolve().parents[1] / "src/font_alt.bin"
DAT_PORTS = (0x11, 0x13, 0x17)
PROBE_PORTS = (0x14, 0x16) + DAT_PORTS
CACHED_IDS = [ovl_id for ovl_id in range(BANK_IDS) if ovl_id != 8]

CFG_HANDLE = 7
CFG_PATHS = (b"/SYS/CONFIG/SPECTALK.CFG", b"/CFG/SPECTALK.CFG")


def crt_probe_passes(alias):
    """crt_init proves banks 4 and 6: both writable, distinct and apart from bank 0."""
    phys = [alias.get(bank, bank) for bank in (4, 6)]
    return None not in phys and 0 not in phys and phys[0] != phys[1]


# Every alias b -> a among banks 0, 1, 3, 4, 6 and 7, and every unwritable bank.
SWEEP = [{b: a} for b, a in itertools.permutations((0, 1, 3, 4, 6, 7), 2) if b]
SWEEP += [{b: None} for b in (1, 3, 4, 6, 7)]
for alias in SWEEP:
    MODELS[f"alias {alias}"] = (cache.decode_128, False, alias, crt_probe_passes(alias))
PRELOADED = ("128K/+2", "+2A/+3")
SKIPPED = ("48K", "locked 48 mode", *(f"alias {alias}" for alias in SWEEP))


class Machine(Spectrum):
    """Startup resources and an optional SPECTALK.CFG readable by handle, an optional
    DAT F_READ fault, and no access above $C000 with a bank paged outside the copier."""

    def __init__(
        self,
        memory,
        banks,
        model,
        symbols,
        ovl_file,
        dat_file,
        fail_read=None,
        config=None,
    ):
        super().__init__(memory, banks, model, symbols, ovl_file)
        self.files = {OVL_HANDLE: ovl_file, DAT_HANDLE: dat_file, CFG_HANDLE: config}
        self.at = {OVL_HANDLE: 0, DAT_HANDLE: 0, CFG_HANDLE: 0}
        self.fail_read, self.dat_reads = fail_read, 0
        self.fail_codes, self.written = set(), bytearray()
        self.copier = (range(symbols["ovl_bank_ldir"], symbols["ovl_bank_ldir_end"])
                       if "ovl_bank_ldir" in symbols else range(0))

    def check(self, addr, kind):
        if self.cur and addr >= 0xC000 and self.m.pc not in self.copier:
            self.violations.append((kind, hex(addr), hex(self.m.pc), self.cur))

    def read(self, addr):
        self.check(addr, "read")
        return self.m.memory[addr]

    def write(self, addr, value):
        self.check(addr, "write")
        self.m.memory[addr] = value

    def rst8(self):
        m = self.m
        call_at = self.word(m.sp)
        code = m.memory[call_at]
        if code == 0x9A:  # F_OPEN: only the configuration paths are served here
            name = bytes(m.memory[m.ix : m.ix + 32]).split(b"\0")[0]
            if self.files[CFG_HANDLE] is None or name not in CFG_PATHS:
                return super().rst8()
        elif code not in (0x9D, 0x9E, 0x9F, 0xAD, 0xB0):
            return super().rst8()
        if self.cur:
            self.violations.append(("esxDOS with bank paged", self.cur))
        m.memory[m.sp : m.sp + 2] = (call_at + 1).to_bytes(2, "little")
        self.ret()
        self.esx_calls.append(code)
        handle, error = m.a, 0
        if code == 0x9A:
            m.a, self.at[CFG_HANDLE] = CFG_HANDLE, 0
        elif code in (0x9E, 0xAD, 0xB0):  # F_WRITE, F_UNLINK, F_RENAME
            error = int(code in self.fail_codes)
            if code == 0x9E and not error:
                self.written += m.memory[m.ix : m.ix + m.bc]
        elif code == 0x9F:  # F_SEEK, mode SET
            assert handle in self.files, handle
            assert m.ixl == 0
            self.at[handle] = m.bc << 16 | m.de
        else:  # F_READ
            self.dat_reads += handle == DAT_HANDLE
            if handle == DAT_HANDLE and self.dat_reads == self.fail_read:
                m.a, error = 5, 1
            else:
                data = self.files[handle][self.at[handle] : self.at[handle] + m.bc]
                m.memory[m.ix : m.ix + len(data)] = data
                self.at[handle] += len(data)
                m.bc = len(data)
        m.f = (m.f & 0xFE) | error


def boot(model, image, symbols, ovl_file, dat_file, fail_read=None, config=None):
    """crt_init and resources_open, then config_load with its SPCTLK9."""
    memory, banks = probe(model, image, symbols, ovl_file)
    if config is not None:
        memory[symbols["_has_esxdos"]] = 1  # main's esx_detect, after crt_init's clear
    machine = Machine(
        memory, banks, model, symbols, ovl_file, dat_file, fail_read, config
    )
    machine.before = machine.snapshot()
    m = machine.m
    m.memory[HARNESS : HARNESS + 3] = b"\xcd" + symbols["_config_load"].to_bytes(
        2, "little"
    )
    m.pc, m.sp, m.ix, m.iy = HARNESS, symbols["TAR__register_sp"], 0x1234, 0x4321
    m.iff1 = m.iff2 = 0
    stops = (HARNESS + 3, symbols["_overlay_exit_full"], symbols["_ui_err"])
    assert machine.run(stops, (symbols["_net_pump_rx"],)) == HARNESS + 3, (
        model,
        "SPCTLK9 failed",
    )
    assert not machine.violations, (model, machine.violations[:8])
    assert machine.cur == 0, (model, "config_load left a bank paged")
    assert (m.ix, m.iy) == (0x1234, 0x4321), model
    assert all(port == 0x7FFD for port, _ in machine.outs), (model, machine.outs[:8])
    assert all((value & 0xE8) == 0 and value & 0x10 for _, value in machine.outs), model
    return machine


def peek(machine, name, size=1):
    address = machine.symbols[name]
    return int.from_bytes(machine.m.memory[address : address + size], "little")


def lengths(machine):
    table = machine.symbols["ovl_bank_len"]
    return [
        int.from_bytes(machine.m.memory[table + 2 * n : table + 2 * n + 2], "little")
        for n in range(BANK_IDS)
    ]


def probed_banks(machine):
    """Banks 1-7 before config_load plus the 1/3/7 probe's markers where they land."""
    banks = {n: bytearray(machine.before[1][n]) for n in range(1, 8)}
    if "_ovl_bank_ok" not in machine.symbols or not machine.before[0][machine.symbols["_ovl_bank_ok"]]:
        return banks  # no OUTs without banks 4 and 6
    offset = machine.symbols["_dat_ram"] - 0xC000
    for port in PROBE_PORTS:
        bank = machine.phys(port & 7)
        if bank in banks:  # bank 0 is live memory, None ignores writes
            banks[bank][offset] = port
    return banks


def preloaded_banks(machine, dat_file, payloads):
    banks = probed_banks(machine)
    for n, port in enumerate(DAT_PORTS):
        part = dat_file[n * 0x4000 : (n + 1) * 0x4000]
        banks[port & 7][: len(part)] = part
    for ovl_id in CACHED_IDS:
        offset = (ovl_id & 7) * BLOCK
        banks[4 if ovl_id < 8 else 6][offset : offset + len(payloads[ovl_id])] = (
            payloads[ovl_id]
        )
    return banks


def first_diff(actual, expected):
    return next(
        (hex(i), actual[i], expected[i])
        for i in range(len(actual))
        if actual[i] != expected[i]
    )


def assert_banks(machine, expected, label):
    banks = machine.snapshot()[1]
    for n in range(1, 8):
        assert banks[n] == expected[n], (label, n, first_diff(banks[n], expected[n]))


def pixel(row, col, scanline=0):
    return 0x4000 | (row & 0x18) << 8 | (row & 7) << 5 | col | scanline << 8


def expected_indicator(steps):
    """$4800..$5AFF after `steps` stored SD blocks: the ring with its head on
    cell steps & 7, `loading...` in the bow font, black everywhere else."""
    screen = bytearray(0x5B00 - 0x4800)
    attr = 0x5800 - 0x4800
    for cell, (col, row, scanline, wide) in enumerate(RING_CELLS):
        narrow = wide & (wide << 1) & (wide >> 1)
        for n, mask in enumerate((narrow, wide, wide, narrow)):
            screen[pixel(row, col, scanline + n) - 0x4800] = mask
        screen[attr + row * 32 + col] = TRAIL[(steps - cell) & 7]
    font = FONT_ALT.read_bytes()
    for line in range(6):
        nibbles = [
            font[(c - 32) * 3 + line // 2] >> (0 if line & 1 else 4) & 15
            for c in b"loading..."
        ]
        for n in range(5):
            screen[pixel(TEXT_ROW, TEXT_COL + n, 1 + line) - 0x4800] = (
                nibbles[2 * n] << 4 | nibbles[2 * n + 1]
            )
            screen[attr + TEXT_ROW * 32 + TEXT_COL + n] = 0x07
    return bytes(screen)


def assert_indicator(machine, steps, label):
    screen = bytes(machine.m.memory[0x4800:0x5B00])
    expected = expected_indicator(steps)
    assert screen == expected, (label, steps, "from $4800", first_diff(screen, expected))


def test_preload_128k(image, symbols, ovl_file, dat_file, payloads):
    for model in PRELOADED:
        machine = boot(model, image, symbols, ovl_file, dat_file)
        assert peek(machine, "_dat_ram") == 1, model
        assert peek(machine, "_dat_len", 2) == len(dat_file), model
        assert_banks(machine, preloaded_banks(machine, dat_file, payloads), model)
        assert lengths(machine) == [
            0 if n == 8 else len(payloads[n]) for n in range(BANK_IDS)
        ], model
        state = machine.snapshot()
        for ovl_id in CACHED_IDS:
            after, result = call(state, model, symbols, ovl_file, ovl_id, 0)
            assert result["pc"] == symbols["ovl_enter"] and result["esx"] == [], (
                model,
                ovl_id,
                result["esx"],
            )
            assert after[0][RING : RING + len(payloads[ovl_id])] == payloads[ovl_id], (
                model,
                ovl_id,
            )
        print(
            f"{model}: DAT {len(dat_file)} B in banks 1/3/7 and {len(CACHED_IDS)} overlays in "
            f"banks 4/6 before config_load ({machine.ticks} T); first overlay loads skip the SD PASS"
        )


def test_preload_progress(image, symbols, ovl_file, dat_file, payloads):
    steps = -(-len(dat_file) // BLOCK) + len(CACHED_IDS)
    machine = boot("128K/+2", image, symbols, ovl_file, dat_file)
    assert_indicator(machine, steps, "progress")
    # cls_fast + apply_theme leave the screen a machine without the preload gets.
    plain = boot("alias {7: 4}", image, symbols, ovl_file, dat_file)
    for each in (machine, plain):
        for name in ("_cls_fast", "_apply_theme"):
            m = each.m
            m.memory[HARNESS : HARNESS + 3] = b"\xcd" + symbols[name].to_bytes(
                2, "little"
            )
            m.pc, m.sp = HARNESS, symbols["TAR__register_sp"]
            stubs = (symbols["_net_pump_rx"],)
            assert each.run((HARNESS + 3,), stubs) == HARNESS + 3, name
    assert machine.m.memory[0x4000:0x5B00] == plain.m.memory[0x4000:0x5B00], (
        "ring left on screen"
    )
    print(
        f"ring: head on cell {steps & 7} after {steps} blocks, loading... in the bow font, "
        "cleared by cls_fast + apply_theme PASS"
    )


def test_preload_skipped(image, symbols, ovl_file, dat_file, payloads):
    for model in SKIPPED:
        machine = boot(model, image, symbols, ovl_file, dat_file)
        assert peek(machine, "_dat_ram") == 0, model
        assert lengths(machine) == [0] * BANK_IDS, (model, lengths(machine))
        before = machine.before[0]
        for start, end in ((0x4800, HARNESS), (HARNESS + 3, 0x5B00)):  # skip the call
            assert machine.m.memory[start:end] == before[start:end], (
                model,
                "ring or text drawn",
                hex(start),
            )
        if not MODELS[model][3]:
            assert machine.outs == [], (model, machine.outs[:8])
        assert_banks(machine, probed_banks(machine), model)
    print(
        f"skipped: {', '.join(SKIPPED)} keep the SD; only the probe byte changes PASS"
    )


def test_preload_short_dat(image, symbols, ovl_file, dat_file, payloads):
    lengths_cached = [0 if n == 8 else len(payloads[n]) for n in range(BANK_IDS)]
    for label, data, fault, blocks in (
        ("F_READ fault at DAT block 5", dat_file, 5, 4),
        (
            "DAT larger than banks 1/3/7",
            dat_file + bytes(0xC001 - len(dat_file)),
            None,
            0xC000 // BLOCK,
        ),
    ):
        machine = boot("128K/+2", image, symbols, ovl_file, data, fault)
        assert peek(machine, "_dat_ram") == 0, label
        assert lengths(machine) == lengths_cached, (label, "overlays still preload")
        assert_indicator(machine, len(CACHED_IDS) + blocks, label)
    # A short file is copied as it is: its reads then match the SD's short reads.
    short = dat_file[:30000]
    machine = boot("128K/+2", image, symbols, ovl_file, short)
    assert (peek(machine, "_dat_ram"), peek(machine, "_dat_len", 2)) == (1, len(short))
    assert_banks(machine, preloaded_banks(machine, short, payloads), "short DAT")
    assert_indicator(machine, len(CACHED_IDS) + -(-len(short) // BLOCK), "short DAT")
    print(
        "faults: an F_READ error or a DAT over 48 KiB leaves _dat_ram 0; a short DAT is copied as is; "
        "the ring turns once per stored block PASS"
    )


def test_preload_config(image, symbols, ovl_file, dat_file, payloads):
    """config_load still reads SPECTALK.CFG after the preload and installs font=bow."""
    fonts = []
    for model in ("128K/+2", "48K"):
        machine = boot(
            model, image, symbols, ovl_file, dat_file, config=b"font=bow\r\n"
        )
        assert (peek(machine, "_overlay_slot"), peek(machine, "_font_alt")) == (1, 1), (
            model
        )
        font = symbols["_font64_packed"]
        fonts.append(bytes(machine.m.memory[font : font + 309]))
    assert fonts[0] == fonts[1], "the preload changed the installed font"
    print(
        "config: SPECTALK.CFG read after the preload; font=bow installs the 48K's font PASS"
    )


def put(machine, name, value):
    address = machine.symbols[name]
    machine.m.memory[address : address + 2] = value.to_bytes(2, "little")


def resident(machine, name, hl=0):
    """Call a resident routine from HARNESS with HL = hl; IX/IY must survive."""
    m = machine.m
    m.memory[HARNESS : HARNESS + 3] = b"\xcd" + machine.symbols[name].to_bytes(
        2, "little"
    )
    m.pc, m.sp, m.hl = HARNESS, machine.symbols["TAR__register_sp"], hl
    m.ix, m.iy = 0x1234, 0x4321
    m.iff1 = m.iff2 = 0
    assert machine.run((HARNESS + 3,)) == HARNESS + 3, name
    assert (m.ix, m.iy) == (0x1234, 0x4321), (name, "IX/IY")
    assert machine.cur == 0 and not machine.violations, (name, machine.violations[:4])
    return m


def fread(machine, count, buf=RING):
    """esx_fread(count) into buf: (bytes read, BC, the bytes after them up to count + 2)."""
    m = machine.m
    put(machine, "_esx_buf", buf)
    put(machine, "_esx_count", count)
    m.memory[buf : buf + count + 2] = bytes([FILLER]) * (count + 2)
    resident(machine, "_esx_fread")
    n = peek(machine, "_esx_result", 2)
    return (
        bytes(m.memory[buf : buf + n]),
        m.bc,
        bytes(m.memory[buf + n : buf + count + 2]),
    )


def dat_read(machine, offset, count):
    resident(machine, "_dat_open")
    assert peek(machine, "_esx_handle") == DAT_HANDLE
    assert resident(machine, "_esx_fseek_set", offset).l == 1, offset
    return fread(machine, count)


def check_read(label, got, expected, count):
    data, bc, tail = got
    assert data == expected and bc == len(expected), (label, len(data), bc)
    assert tail == bytes([FILLER]) * (count + 2 - len(data)), (label, "overrun")


def test_dat_reads_match_sd(image, symbols, ovl_file, dat_file, payloads):
    from test_theme_cpu import dat_layout
    size = len(dat_file)
    earth_delta = dat_layout(symbols, dat_file)[1]  # EARTH_DELTA_OFFSET: 24 packets of 512 B
    cases = [
        (0, 557),
        (16380, 8),
        (16384, 2048),
        (32760, 2048),
        (size - 10, 64),
        (size, 16),
        (size + 5, 16),
        (earth_delta + 23 * 512, 512),
        (16383, 1),
        (32767, 2),
        (5, 0),
    ]
    for model in PRELOADED:
        machine = boot(model, image, symbols, ovl_file, dat_file)
        machine.esx_calls.clear()
        for offset, count in cases:
            got = dat_read(machine, offset, count)
            check_read(
                (model, offset, count), got, dat_file[offset : offset + count], count
            )
            end = min(offset + count, size) if offset <= size else offset
            assert peek(machine, "_dat_pos", 2) == end, (model, offset, count)
        # A second read without a seek continues where the first one stopped.
        dat_read(machine, 16000, 300)
        check_read((model, "next"), fread(machine, 500), dat_file[16300:16800], 500)
        assert machine.esx_calls == [], (model, machine.esx_calls)
    print(
        f"DAT reads: {len(cases) + 1} reads (bank crossings, EOF, past EOF, zero count) "
        "match the file with _esx_result = BC and no esxDOS call PASS"
    )


def test_dat_reads_nmi(image, symbols, ovl_file, dat_file, payloads):
    machine = boot("128K/+2", image, symbols, ovl_file, dat_file)
    start = symbols["ovl_bank_ldir"]
    code = bytes(machine.m.memory[start : symbols["ovl_bank_ldir_end"]])
    machine.nmi_at = start + code.index(b"\xed\xb0")
    machine.m.set_breakpoint(machine.nmi_at)
    machine.esx_calls.clear()
    check_read("NMI", dat_read(machine, 16000, 2048), dat_file[16000:18048], 2048)
    assert machine.nmi_stack, "no NMI on a paged LDIR"
    assert machine.outs[-1] == (0x7FFD, 0x10) and machine.esx_calls == []
    print("DAT reads: an NMI on the paged LDIR leaves the bytes and 0x7FFD = 0x10 PASS")


def test_other_handles_untouched(image, symbols, ovl_file, dat_file, payloads):
    config = b"font=bow\r\n"
    machine = boot("128K/+2", image, symbols, ovl_file, dat_file, config=config)
    m = machine.m
    dat_pos = peek(machine, "_dat_pos", 2)
    for handle, data, dat_ram in (
        (OVL_HANDLE, ovl_file, 1),
        (CFG_HANDLE, config, 1),
        (DAT_HANDLE, dat_file, 0),
    ):
        m.memory[symbols["_dat_ram"]] = dat_ram
        m.memory[symbols["_esx_handle"]] = handle
        machine.esx_calls.clear()
        assert resident(machine, "_esx_fseek_set", 3).l == 1
        check_read(handle, fread(machine, 5), data[3:8], 5)
        assert machine.esx_calls == [0x9F, 0x9D], (handle, machine.esx_calls)
        assert peek(machine, "_dat_pos", 2) == dat_pos, handle
    print(
        "other handles, and the DAT with _dat_ram 0, still seek and read through esxDOS PASS"
    )


def test_storage_results(image, symbols, ovl_file, dat_file, payloads):
    """fwrite and the funlink/frename tails it now shares keep their results."""
    machine = boot("128K/+2", image, symbols, ovl_file, dat_file)
    m = machine.m
    for fail in (False, True):
        machine.fail_codes = {0x9E, 0xAD, 0xB0} if fail else set()
        machine.written = bytearray()
        machine.esx_calls.clear()
        m.memory[symbols["_esx_handle"]] = CFG_HANDLE
        put(machine, "_esx_buf", RING)
        put(machine, "_esx_count", 6)
        m.memory[RING : RING + 6] = b"abcdef"
        resident(machine, "_esx_fwrite")
        assert (peek(machine, "_esx_result", 2), m.bc) == ((0, 0) if fail else (6, 6))
        assert machine.written == (b"" if fail else b"abcdef"), fail
        resident(machine, "_esx_funlink", RING)
        assert peek(machine, "_esx_result", 2) == (0 if fail else 1), fail
        assert resident(machine, "_esx_frename", RING).hl == (0 if fail else 1), fail
        assert machine.esx_calls == [0x9E, 0xAD, 0xB0], (fail, machine.esx_calls)
    print("fwrite, funlink and frename keep their results on success and on error PASS")


def test_caps_toggle(image, symbols, ovl_file, dat_file, payloads):
    """check_caps_toggle, shortened to fit the redirect: CAPS SHIFT + 2 flips caps
    lock once per press; releasing either key clears the latch."""
    machine = boot("48K", image, symbols, ovl_file, dat_file)
    keys = {}
    machine.m.set_input_callback(lambda port: keys.get(port, 0xFF))
    lock = peek(machine, "_caps_lock_mode")
    for caps, two, flip, latch in (
        (1, 1, 1, 1),  # press: flips and latches
        (1, 1, 0, 1),  # held: no repeat
        (1, 0, 0, 0),  # 2 released
        (1, 1, 1, 1),
        (0, 1, 0, 0),  # CAPS SHIFT released
    ):
        keys = {0xFEFE: 0xFF ^ caps, 0xF7FE: 0xFF ^ two << 1}
        resident(machine, "_check_caps_toggle")
        lock ^= flip
        state = (peek(machine, "_caps_lock_mode"), peek(machine, "_caps_latch"))
        assert state == (lock, latch), (caps, two, state)
    print(
        "caps toggle: CAPS SHIFT + 2 flips once per press, release clears the latch PASS"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tap", type=Path)
    parser.add_argument("--map", type=Path, default=Path("SpecTalkZX.map"))
    parser.add_argument("--ovl", type=Path)
    parser.add_argument("--dat", type=Path)
    args = parser.parse_args()
    symbols = {
        match[1]: int(match[2], 16)
        for line in args.map.read_text().splitlines()
        if (match := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))
    }
    resident = load_tap(args.tap)
    origin = symbols["__crt_org_code"]
    image = bytearray([FILLER]) * 0x10000
    image[origin : origin + len(resident)] = resident
    ovl_file = (args.ovl or args.tap.with_name("SPECTALK.OVL")).read_bytes()
    dat_file = (args.dat or args.tap.with_name("SPECTALK.DAT")).read_bytes()
    payloads = parse_atlas(ovl_file)
    for test in (
        test_preload_128k,
        test_preload_progress,
        test_preload_skipped,
        test_preload_short_dat,
        test_preload_config,
        test_dat_reads_match_sd,
        test_dat_reads_nmi,
        test_other_handles_untouched,
        test_storage_results,
        test_caps_toggle,
    ):
        test(image, symbols, ovl_file, dat_file, payloads)


if __name__ == "__main__":
    main()
