#!/usr/bin/env python3
"""Run the Classic 128K overlay cache on the linked TAP with banked 0x7FFD models.

HOSTPYTHON tools/test_classic_bank_cache_cpu.py build/SpecTalkZX.tap

z88dk-ticks has no 0x7FFD paging, so this uses the `z80` module
(`HOSTPYTHON -m pip install z80`). esxDOS is emulated at RST 8 over the
SPECTALK.OVL next to the TAP. Startup keeps SPECTALK.OVL/DAT open; later
F_OPENs fail, as after an NMI browser left another current directory, and a
kept handle must never be closed. While a cache bank is paged in, every memory
access above 0xC000 (opcode fetch, stack or data) must belong to the slot
being copied, esxDOS must never be called, and an NMI must stack below
0xC000. The TAP must be the trimmed build output, so that crt_init clears
BSS from filler instead of from zeros carried in the image. A 48K whose divMMC
banks SPCTLK10 claimed caches the same images through port 0xE3.
"""
import argparse
from pathlib import Path
import re

try:
    import z80
except ImportError as error:  # pragma: no cover - environment guard
    raise SystemExit("this check needs the z80 module: HOSTPYTHON -m pip install z80") from error

RING = 0xF500
# This model covers the ten standard slots. Extended divMMC has a separate SPCTLK11 record.
BANK_IDS = int(re.search(r"OVL_BANK_IDS\s+EQU\s+(\d+)", (Path(__file__).resolve().parents[1] / "asm/overlay_loader.asm").read_text())[1])
RING_SIZE = 2048
BOUNCE = 0x5B80
HARNESS = 0x5000
FILLER = 0xA5
OVL_HANDLE = 5
DAT_HANDLE = 6
SD_LOAD = [0x9F, 0x9D, 0x9F, 0x9D]      # rewind, header, seek, payload: no open/close
CACHE_IDS = (*range(8), 9)
CACHE_TABLE_SIZE = 2 * BANK_IDS                # id 10 has no cache-length record


def decode_128(port):
    return (port & 0x8002) == 0


def decode_plus3(port):
    return (port & 0xC002) == 0x4000


# name: (0x7FFD decoder, initially locked, bank aliases, cache expected);
# an alias of None is a bank that ignores writes and reads 0xFF.
MODELS = {
    "48K": (None, False, {}, False),
    "128K/+2": (decode_128, False, {}, True),
    "+2A/+3": (decode_plus3, False, {}, True),
    "locked 48 mode": (decode_128, True, {}, False),
    "bank 6 = bank 4": (decode_128, False, {6: 4}, False),
    "bank 4 = bank 0": (decode_128, False, {4: 0}, False),
    "bank 6 = bank 0": (decode_128, False, {6: 0}, False),
    "bank 6 unwritable": (decode_128, False, {6: None}, False),
}


def load_tap(path):
    data, offset, blocks = path.read_bytes(), 0, []
    while offset < len(data):
        size = int.from_bytes(data[offset:offset + 2], "little")
        blocks.append(data[offset + 2:offset + 2 + size])
        offset += size + 2
    assert offset == len(data) and blocks[-1][0] == 255
    return blocks[-1][1:-1]


def parse_atlas(data):
    assert data[:4] == b"STOA" and data[4] == 1
    count = data[5]
    payloads = []
    for ovl_id in range(count):
        entry = 8 + ovl_id * 4
        offset = int.from_bytes(data[entry:entry + 2], "little")
        size = int.from_bytes(data[entry + 2:entry + 4], "little")
        payloads.append(data[offset:offset + size])
    return payloads


class Spectrum:
    def __init__(self, memory, banks, model, symbols, ovl_file, cwd_moved=True):
        self.decode, self.locked, self.alias, _ = MODELS[model]
        self.symbols, self.ovl_file = symbols, ovl_file
        self.m = z80.Z80Machine()
        self.m.set_memory_block(0, bytes(memory))
        self.banks = {bank: bytearray(data) for bank, data in banks.items()}
        self.cur = 0
        self.outs, self.violations, self.esx_calls = [], [], []
        self.allowed = range(0)
        self.pos = 0
        self.cwd_moved, self.seek_fails = cwd_moved, False
        self.nmi_at, self.nmi_stack = None, []
        self.m.set_output_callback(self.out)
        self.m.set_read_callback(self.read)
        self.m.set_write_callback(self.write)

    def phys(self, bank):
        return self.alias.get(bank, bank)

    def out(self, port, value):
        self.outs.append((port, value))
        if (port & 0xF002) == 0x1000 and self.decode is decode_plus3:
            self.violations.append(("0x1FFD write", port, value))
        if self.decode is None or not self.decode(port) or self.locked:
            return
        if self.phys(self.cur) is not None:
            self.banks[self.phys(self.cur)][:] = self.m.memory[0xC000:0x10000]
        self.cur = value & 7
        self.locked = bool(value & 0x20)
        bank = self.phys(self.cur)
        self.m.memory[0xC000:0x10000] = self.banks[bank] if bank is not None else bytes([0xFF]) * 0x4000
        marks = self.m.READ_MARK | self.m.WRITE_MARK
        if self.cur:
            self.m.mark_addrs(0xC000, 0x4000, marks)
        else:
            self.m.unmark_addrs(0xC000, 0x4000, marks)

    def read(self, addr):
        if addr not in self.allowed:
            self.violations.append(("read", hex(addr), self.cur))
        return self.m.memory[addr]

    def write(self, addr, value):
        if addr not in self.allowed:
            self.violations.append(("write", hex(addr), self.cur))
        self.m.memory[addr] = value

    def word(self, addr):
        return self.m.memory[addr] | self.m.memory[addr + 1] << 8

    def ret(self):
        self.m.pc = self.word(self.m.sp)
        self.m.sp = (self.m.sp + 2) & 0xFFFF

    def rst8(self):
        m = self.m
        if self.cur:
            self.violations.append(("esxDOS with bank paged", self.cur))
        call = self.word(m.sp)
        code = m.memory[call]
        m.memory[m.sp] = (call + 1) & 0xFF
        m.memory[m.sp + 1] = (call + 1) >> 8
        self.ret()
        self.esx_calls.append(code)
        error = 0
        if code == 0x9A:                                # F_OPEN
            name = bytes(m.memory[m.ix:m.ix + 13]).split(b"\0")[0]
            handle = {b"SPECTALK.OVL": OVL_HANDLE, b"SPECTALK.DAT": DAT_HANDLE}.get(name)
            if handle and not self.cwd_moved:
                m.a = handle
                if handle == OVL_HANDLE:
                    self.pos = 0
            else:
                m.a, error = 5, 1
        elif code == 0x9D:                              # F_READ
            assert m.a == OVL_HANDLE
            chunk = self.ovl_file[self.pos:self.pos + m.bc]
            m.memory[m.ix:m.ix + len(chunk)] = chunk
            self.pos += len(chunk)
            m.bc = len(chunk)
        elif code == 0x9F:                              # F_SEEK, mode SET
            assert m.a in (OVL_HANDLE, DAT_HANDLE) and m.ixl == 0
            if self.seek_fails:
                error = 1
            elif m.a == OVL_HANDLE:
                self.pos = m.bc << 16 | m.de
        elif code == 0x9B:                              # F_CLOSE
            if m.a in (OVL_HANDLE, DAT_HANDLE):
                self.violations.append(("startup resource closed", m.a))
            error = 0 if m.a else 1
        else:
            raise AssertionError(f"unexpected esxDOS call {code:#04x}")
        m.f = (m.f & 0xFE) | error

    def run(self, stops, stubs=()):
        m = self.m
        for addr in (0x0008, *stops, *stubs):
            m.set_breakpoint(addr)
        m.ticks_to_stop = 20_000_000
        while True:
            events = m.run()
            assert not events & m._TICKS_LIMIT_HIT, f"tick limit at {m.pc:#06x}"
            if not events & m._BREAKPOINT_HIT:
                continue                                # end of a video frame
            if m.pc == 0x0008:
                self.rst8()
            elif m.pc in stubs:
                self.ret()
            elif m.pc == self.nmi_at and not self.cur:
                m.step_over_breakpoint()                # the unpaged half of a chunk
            elif m.pc == self.nmi_at:
                # NMI on the first paged LDIR; exercise a handler that uses
                # alternate HL and AF but restores both before RETN.
                m.clear_breakpoint(self.nmi_at)
                self.nmi_at = None
                sp = (m.sp - 2) & 0xFFFF
                if sp >= 0xC000:
                    self.violations.append(("NMI stacked into the paged bank", hex(sp)))
                m.memory[sp:sp + 2] = m.pc.to_bytes(2, "little")
                handler = bytes.fromhex('f5d9e521efbee1d9f1ed45')
                m.memory[0x66:0x66 + len(handler)] = handler
                m.sp, m.pc = sp, 0x66
                self.nmi_stack.append(sp)
            else:
                self.ticks = 20_000_000 - m.ticks_to_stop
                return m.pc

    def snapshot(self):
        banks = {bank: bytearray(data) for bank, data in self.banks.items()}
        if self.phys(self.cur) is not None:
            banks[self.phys(self.cur)][:] = self.m.memory[0xC000:0x10000]
        return bytearray(self.m.memory), banks


DMC_SIG = 0x3DE0
DMC_SLOTS = {0: (11, 0x2000), 1: (11, 0x2800), 2: (11, 0x3000), 3: (14, 0x2000),
             4: (14, 0x2800), 5: (14, 0x3000), 6: (15, 0x2000), 7: (15, 0x2800),
             9: (15, 0x3000)}


class DivmmcSpectrum(Spectrum):
    """48K plus the claimed divMMC banks: port 0xE3 maps bank n at 0x2000."""

    def __init__(self, memory, banks, model, symbols, ovl_file, cwd_moved=True):
        super().__init__(memory, banks, "48K", symbols, ovl_file, cwd_moved)
        self.rom = bytes(self.m.memory[0x2000:0x4000])
        self.dmc_bank, self.dmc_outs = None, []

    def out(self, port, value):
        if port & 0xFF != 0xE3:
            return super().out(port, value)
        assert value & 0x80 or value == 0, value
        self.dmc_outs.append(value)
        if self.dmc_bank is None:
            assert bytes(self.m.memory[0x2000:0x4000]) == self.rom, "write into ROM"
        else:
            self.banks[self.dmc_bank][:] = self.m.memory[0x2000:0x4000]
        self.dmc_bank = ("dmc", value & 0x3F) if value & 0x80 else None
        self.m.memory[0x2000:0x4000] = self.banks[self.dmc_bank] if self.dmc_bank else self.rom

    def snapshot(self):
        assert self.dmc_bank is None, "returned with a divMMC bank mapped"
        return super().snapshot()


def fresh_banks():
    return {bank: bytearray([FILLER]) * 0x4000 for bank in range(8)}


def routine(machine, symbols, address):
    """Call address from HARNESS on machine; return L."""
    m = machine.m
    m.memory[HARNESS:HARNESS + 3] = b"\xCD" + address.to_bytes(2, "little")
    m.pc, m.sp = HARNESS, symbols["TAR__register_sp"]
    m.iff1 = m.iff2 = 0
    machine.esx_calls.clear()
    assert machine.run((HARNESS + 3,)) == HARNESS + 3
    return m.hl & 0xFF


def probe(model, image, symbols, ovl_file):
    machine = Spectrum(image, fresh_banks(), model, symbols, ovl_file, cwd_moved=False)
    flag = symbols.get("_ovl_bank_ok")
    if flag is not None:
        machine.allowed = range(flag, flag + 1)
    machine.m.pc = symbols["__crt_org_code"]
    assert machine.run((symbols["_main"],)) == symbols["_main"]
    assert not machine.violations, (model, machine.violations)
    assert machine.cur == 0, (model, "crt_init left a cache bank paged")
    writes = [value for port, value in machine.outs]
    if MODELS[model][0] is not None:
        assert all(port == 0x7FFD for port, _ in machine.outs), machine.outs
        assert writes == [0x14, 0x16, 0x14, 0x16, 0x10], (model, writes)
    if flag is not None:
        expected = 0xFF if MODELS[model][3] else 0
        assert machine.m.memory[flag] == expected, (model, machine.m.memory[flag])
    # main's first file access: both resources open while the cwd is the launch one.
    routine(machine, symbols, symbols["_resources_open"])
    memory = machine.m.memory
    assert machine.esx_calls == [0x9A, 0x9A, 0x9F], (model, machine.esx_calls)
    assert [memory[symbols[name]] for name in ("_ovl_keep", "_dat_keep", "_esx_handle")] == \
        [OVL_HANDLE, DAT_HANDLE, DAT_HANDLE], model
    assert not machine.violations, (model, machine.violations)
    return machine.snapshot()


def call(state, model, symbols, ovl_file, ovl_id, entry, prepare=None, nmi=False, forbid_pump=False,
         cls=Spectrum):
    memory, banks = state
    machine = cls(memory, banks, model, symbols, ovl_file)
    m = machine.m
    if nmi:
        start = symbols["ovl_bank_ldir"]
        code = bytes(m.memory[start:symbols["ovl_bank_ldir_end"]])
        machine.nmi_at = start + code.index(b"\xED\xB0")
        m.set_breakpoint(machine.nmi_at)
    top = symbols["TAR__register_sp"]
    m.memory[RING:RING + RING_SIZE] = bytes([FILLER]) * RING_SIZE
    if prepare:
        prepare(m.memory)
    scratch = bytes(m.memory[BOUNCE + 64:0x5C00])     # render/BPE/parser scratch
    code = bytes((0x21, ovl_id, entry, 0xE5, 0xCD)) + symbols["_overlay_exec"].to_bytes(2, "little")
    code += bytes((0xC3,)) + (HARNESS + len(code) + 3).to_bytes(2, "little")
    m.memory[HARNESS:HARNESS + len(code)] = code
    done = HARNESS + len(code)
    m.pc, m.sp, m.ix, m.iy = HARNESS, top, 0x1234, 0x4321
    m.iff1 = m.iff2 = 0
    port = 0x14 | (ovl_id & 8) >> 2
    slot = 0xC000 + (ovl_id & 7) * 0x800
    machine.allowed = range(slot, slot + 2048)
    stubs = tuple(symbols[name] for name in ("_overlay_exit_full", "_ui_err"))
    stops = (symbols["ovl_enter"], done)
    if forbid_pump:
        stops += (symbols["_net_pump_rx"],)
    else:
        stubs += (symbols["_net_pump_rx"],)
    pc = machine.run(stops, stubs)
    assert not forbid_pump or pc != symbols["_net_pump_rx"], 'Inbox loader refilled the drained RX ring'
    assert not machine.violations, (model, ovl_id, machine.violations[:8])
    assert machine.cur == 0, (model, ovl_id, "returned with a cache bank paged")
    assert m.memory[BOUNCE + 64:0x5C00] == scratch, (model, ovl_id, "bounce overflow")
    assert all(port_ == 0x7FFD for port_, _ in machine.outs), machine.outs
    assert {value for _, value in machine.outs} <= {0x10, port}, (ovl_id, machine.outs)
    assert all((value & 0xE8) == 0 and value & 0x10 for _, value in machine.outs)
    result = {
        "pc": pc, "hl": m.hl, "sp": m.sp, "ix": m.ix, "iy": m.iy,
        "esx": machine.esx_calls, "outs": machine.outs, "slot": slot, "port": port,
        "ticks": machine.ticks, "nmi": machine.nmi_stack,
        "dmc": getattr(machine, "dmc_outs", []), "iff1": m.iff1,
    }
    return machine.snapshot(), result


def masked(memory, symbols, sp):
    """Bank 0 view minus state the SD and cache paths own differently."""
    view = bytearray(memory)
    for name, size in (("_esx_handle", 1), ("_esx_buf", 2), ("_esx_count", 2),
                       ("_esx_result", 2), ("ovl_bank_len", CACHE_TABLE_SIZE),
                       ("obc_src_port", 1), ("obc_dst_port", 1), ("obc_sp", 2)):
        if name not in symbols:
            continue
        start = symbols[name]
        view[start:start + size] = bytes(size)
    stack_low = symbols["TAR__register_sp"] - 512
    view[stack_low:sp] = bytes(sp - stack_low)                 # dead stack below SP
    view[HARNESS:HARNESS + 16] = bytes(16)
    return view


def check_model(model, image, symbols, ovl_file, payloads):
    cached = MODELS[model][3]
    state = probe(model, image, symbols, ovl_file)
    table = symbols["ovl_bank_len"]
    loads, ticks = 0, []
    for ovl_id, payload in enumerate(payloads):
        size = len(payload)
        use_cache = cached and ovl_id in CACHE_IDS
        first_state, first = call(state, model, symbols, ovl_file, ovl_id, 0)
        assert first["pc"] == symbols["ovl_enter"], (model, ovl_id, hex(first["pc"]))
        assert first["esx"] == SD_LOAD, (model, ovl_id, first["esx"])
        memory, banks = first_state
        base = 0x4000 if ovl_id == 8 else RING
        assert memory[base:base + size] == payload, (model, ovl_id)
        if not use_cache:
            assert first["outs"] == [], (model, ovl_id, first["outs"])
            assert memory[table:table + CACHE_TABLE_SIZE] == state[0][table:table + CACHE_TABLE_SIZE], \
                (model, ovl_id, "uncached load changed cache lengths")
            assert all(banks[n] == state[1][n] for n in range(1, 8)), \
                (model, ovl_id, "a bank changed without a cache")
        else:
            stored = int.from_bytes(memory[table + 2 * ovl_id:table + 2 * ovl_id + 2], "little")
            assert stored == size, (model, ovl_id, stored)
            bank = banks[first["port"] & 7]
            offset = first["slot"] - 0xC000
            assert bank[offset:offset + size] == payload, (model, ovl_id)
            # crt_init can leave its bank marker in the unused end of a slot.
            tail = slice(offset + size, offset + 2048)
            assert bank[tail] == state[1][first["port"] & 7][tail], (model, ovl_id, "cache store overrun")
        second_state, second = call(first_state, model, symbols, ovl_file, ovl_id, 0)
        assert second["pc"] == symbols["ovl_enter"], (model, ovl_id, hex(second["pc"]))
        assert second_state[0][base:base + size] == payload, (model, ovl_id)
        if not use_cache:
            assert second["esx"] == SD_LOAD, (model, ovl_id, second["esx"])
            assert second["outs"] == [], (model, ovl_id, second["outs"])
            assert second_state[0][table:table + CACHE_TABLE_SIZE] == memory[table:table + CACHE_TABLE_SIZE], \
                (model, ovl_id, "second uncached load changed cache lengths")
            assert all(second_state[1][n] == banks[n] for n in range(1, 8)), \
                (model, ovl_id, "second uncached load changed a bank")
            continue
        loads += 1
        ticks.append((second["ticks"], size))
        assert second["esx"] == [], (model, ovl_id, second["esx"])
        chunks = -(-size // 64)
        assert second["outs"] == [(0x7FFD, value) for _ in range(chunks)
                                  for value in (second["port"], 0x10)]
        memory = second_state[0]
        assert memory[RING:RING + size] == payload, (model, ovl_id)
        assert memory[RING + size:RING + RING_SIZE] == bytes([FILLER]) * (RING_SIZE - size)
        for key in ("hl", "sp", "ix", "iy"):
            assert first[key] == second[key], (model, ovl_id, key)
        # Same pre-state apart from the cache: the cached load must leave the
        # machine exactly as the SD load did, bar esxDOS variables.
        replay_state, replay = call((bytearray(state[0]), first_state[1]), model,
                                    symbols, ovl_file, ovl_id, 0,
                                    lambda mem, src=first_state[0]: mem.__setitem__(
                                        slice(table, table + CACHE_TABLE_SIZE), src[table:table + CACHE_TABLE_SIZE]))
        assert replay["esx"] == []
        assert masked(replay_state[0], symbols, replay["sp"]) == \
            masked(first_state[0], symbols, first["sp"]), (model, ovl_id)

    if cached:
        # ABOUT (overlay_mode 2) keeps the ring state; check the same equivalence.
        mode = symbols["_overlay_mode"]
        about = lambda mem: mem.__setitem__(mode, 2)
        sd_state, sd = call(state, model, symbols, ovl_file, 1, 0, about)

        def about_cached(mem, src=sd_state[0]):
            about(mem)
            mem[table:table + CACHE_TABLE_SIZE] = src[table:table + CACHE_TABLE_SIZE]
        hit_state, hit = call((bytearray(state[0]), sd_state[1]), model, symbols,
                              ovl_file, 1, 0, about_cached)
        assert sd["esx"] and hit["esx"] == [] and hit["pc"] == symbols["ovl_enter"]
        assert masked(hit_state[0], symbols, hit["sp"]) == masked(sd_state[0], symbols, sd["sp"])

        # An NMI on the paged LDIR, while storing and while fetching id 7 (whose
        # slot holds the stack addresses), leaves every image and the ring intact.
        cache, size = symbols["_input_cache_char"], len(payloads[7])
        stored_state, stored = call(state, model, symbols, ovl_file, 7, 0, nmi=True)
        fetched_state, fetched = call(stored_state, model, symbols, ovl_file, 7, 0, nmi=True)
        assert stored["nmi"] and fetched["nmi"] and fetched["esx"] == []
        for memory, banks in (stored_state, fetched_state):
            assert memory[cache:cache + 128] == b"\xFF" * 128, (model, "input cache")
            assert banks[4][0x3800:0x3800 + size] == payloads[7], (model, "cached id 7")
        assert fetched_state[0][RING:RING + size] == payloads[7]
        assert fetched["pc"] == symbols["ovl_enter"]

    # A cached image with a bad entry fails like the SD path and stays cached.
    memory, banks = first_state = call(state, model, symbols, ovl_file, 3, 0)[0]
    failed_state, failed = call(first_state, model, symbols, ovl_file, 3, 200)
    assert failed["pc"] != symbols["ovl_enter"]
    assert int.from_bytes(failed_state[0][symbols["ovl_loaded_len"]:][:2], "little") == 0
    assert failed["esx"] == ([] if cached else failed["esx"])
    again = call(failed_state, model, symbols, ovl_file, 3, 0)[1]
    assert again["pc"] == symbols["ovl_enter"]
    assert again["esx"] == ([] if cached else SD_LOAD)
    # An id past the atlas never pages a bank.
    beyond = call(state, model, symbols, ovl_file, len(payloads), 0)[1]
    assert beyond["pc"] != symbols["ovl_enter"] and beyond["outs"] == []
    # SPECTALK.OVL missing at startup: loads fail without opening it by name.
    def no_ovl(mem):
        mem[symbols["_ovl_keep"]] = 0
    missing = call(state, model, symbols, ovl_file, 3, 0, no_ovl)[1]
    assert missing["pc"] != symbols["ovl_enter"] and missing["esx"] == [], missing["esx"]
    return loads, ticks


def check_divmmc(image, symbols, ovl_file, payloads):
    """The first load stores each image in its divMMC slot, the second fetches it."""
    memory, banks = probe("48K", image, symbols, ovl_file)
    memory[symbols["_dmc_bank_ok"]] = 1
    for n in (11, 12, 13, 14, 15):
        banks["dmc", n] = bytearray([FILLER]) * 0x2000
        banks["dmc", n][DMC_SIG - 0x2000:DMC_SIG - 0x1FFC] = b"IBXZ"
        banks["dmc", n][0x1DF9] = n
    state, table = (memory, banks), symbols["ovl_bank_len"]
    dmc = lambda banks: {key: bytes(data) for key, data in banks.items() if isinstance(key, tuple)}
    for ovl_id, payload in enumerate(payloads):
        size = len(payload)
        first_state, first = call(state, "48K", symbols, ovl_file, ovl_id, 0, cls=DivmmcSpectrum)
        assert first["pc"] == symbols["ovl_enter"] and first["esx"] == SD_LOAD, (ovl_id, first["esx"])
        expected = dmc(state[1])
        if ovl_id in DMC_SLOTS:
            stored = int.from_bytes(first_state[0][table + 2 * ovl_id:table + 2 * ovl_id + 2], "little")
            bank, base = DMC_SLOTS[ovl_id]
            assert stored == size and first["dmc"] == [0x80 | bank, 0], (ovl_id, stored, first["dmc"])
            slot = bytearray(expected["dmc", bank])
            slot[base - 0x2000:base - 0x2000 + size] = payload
            expected["dmc", bank] = bytes(slot)
        else:
            assert first["dmc"] == [], (ovl_id, first["dmc"])
            assert first_state[0][table:table + CACHE_TABLE_SIZE] == memory[table:table + CACHE_TABLE_SIZE], \
                (ovl_id, "uncached load changed cache lengths")
        assert dmc(first_state[1]) == expected, (ovl_id, "divMMC banks")
        second_state, second = call(first_state, "48K", symbols, ovl_file, ovl_id, 0, cls=DivmmcSpectrum)
        assert second["pc"] == symbols["ovl_enter"], (ovl_id, hex(second["pc"]))
        assert second["esx"] == ([] if ovl_id in DMC_SLOTS else SD_LOAD), (ovl_id, second["esx"])
        assert second["dmc"] == first["dmc"] and dmc(second_state[1]) == expected
        assert second_state[0][table:table + CACHE_TABLE_SIZE] == first_state[0][table:table + CACHE_TABLE_SIZE], \
            (ovl_id, "second load changed cache lengths")
        base = 0x4000 if ovl_id == 8 else RING
        assert second_state[0][base:base + size] == payload, ovl_id
        for key in ("hl", "sp", "ix", "iy"):
            assert first[key] == second[key], (ovl_id, key)
    print("48K divMMC: ids 0-7 and 9 stored in banks 11/14/15 on the SD load and fetched "
          "without esxDOS; ids 8 and 10 SD only PASS")


def check_divmmc_faults(image, symbols, ovl_file, payloads):
    """Faulted linked fetches must revoke stale slots and bound repeat work."""
    for ovl_id, bank in ((0, 11), (3, 14), (6, 15), (10, 16), (10, 10)):
        memory, banks = probe("48K", image, symbols, ovl_file)
        memory[symbols["_dmc_bank_ok"]] = 5 if bank == 10 else 1
        memory[symbols["_dmc_extended"]] = int(bank == 16)
        banks["dmc", bank] = bytearray([FILLER]) * 8192
        signature = DMC_SIG - 0x2000
        banks["dmc", bank][signature:signature + 4] = b"IBXZ"
        banks["dmc", bank][0x1DF9] = bank
        slot = symbols["ovl_ext_len"] if ovl_id == 10 else symbols["ovl_bank_len"] + 2 * ovl_id
        port, payload = 0x80 | bank, payloads[ovl_id]

        def load(state, cls=DivmmcSpectrum, prepare=None):
            return call(state, "48K", symbols, ovl_file, ovl_id, 0, prepare, cls=cls)

        def length(state):
            return int.from_bytes(state[0][slot:slot + 2], "little")

        def valid(state, result):
            assert result["pc"] == symbols["ovl_enter"] and not result["iff1"], ovl_id
            assert state[0][RING:RING + len(payload)] == payload, ovl_id
            assert (result["sp"], result["ix"], result["iy"]) == (healthy["sp"], 0x1234, 0x4321)

        cached, healthy = load((memory, banks))
        assert length(cached) == len(payload) and healthy["dmc"] == [port, 0]
        hit, result = load(cached)
        valid(hit, result)
        assert result["esx"] == [] and result["dmc"] == [port, 0]
        cached[1]["dmc", bank][signature] ^= 255

        class Fault(DivmmcSpectrum):
            failure = None
            repair = False

            def rst8(self):
                code = self.m.memory[self.word(self.m.sp)]
                if self.repair:
                    self.banks["dmc", bank][signature:signature + 4] = b"IBXZ"
                if self.failure == "seek" and code == 0x9F and self.pos == 64:
                    self.seek_fails = True
                if code == 0x9D and self.failure == ("header" if self.pos == 0 else "payload"):
                    self.m.bc -= 1
                super().rst8()

        # A transient failed fetch can still publish a fully successful recache.
        Fault.repair = True
        recovered, result = load(cached, Fault)
        valid(recovered, result)
        assert result["dmc"] == [port, 0] * 9 and length(recovered) == len(payload)
        hit, result = load(recovered)
        valid(hit, result)
        assert result["esx"] == [] and result["dmc"] == [port, 0]
        Fault.repair = False

        # Permanent failures cost eight fetches + eight stores only once.
        failed, result = load(cached)
        valid(failed, result)
        assert result["esx"] == SD_LOAD and result["dmc"] == [port, 0] * 16
        assert length(failed) == 0x8000, (ovl_id, "failed store remained published", length(failed))
        for _ in range(2):
            failed, result = load(failed)
            valid(failed, result)
            assert result["esx"] == SD_LOAD and result["dmc"] == [], ovl_id

        # No SD error may leave the pre-failure image trusted. Once the bank
        # returns, the next request must read SD rather than execute poison.
        for failure in ("open", "header", "atlas", "seek", "payload"):
            Fault.failure = failure
            atlas = bytearray(ovl_file)
            if failure == "atlas":
                atlas[0] = 0
            prepare = (lambda mem: mem.__setitem__(symbols["_ovl_keep"], 0)) if failure == "open" else None
            broken, result = call(cached, "48K", symbols, atlas, ovl_id, 0, prepare, cls=Fault)
            assert result["pc"] != symbols["ovl_enter"] and not result["iff1"], (ovl_id, failure)
            assert length(broken) == 0, (ovl_id, failure, "stale cache", length(broken))
            broken[0][symbols["_ovl_keep"]] = OVL_HANDLE
            broken[1]["dmc", bank][signature:signature + 4] = b"IBXZ"
            base = 0x1000 if ovl_id == 10 else DMC_SLOTS[ovl_id][1] - 0x2000
            broken[1]["dmc", bank][base + len(payload) - 1] ^= 255
            repaired, result = load(broken)
            valid(repaired, result)
            assert result["esx"] == SD_LOAD and result["dmc"] == [port, 0], (ovl_id, failure)
            assert length(repaired) == len(payload)
    print("divMMC cache faults: standard/extended slots; bounded hard failures, SD errors, exact recovered payload and transient recache PASS")


def check_resources(state, symbols, ovl_file):
    """esx_fclose keeps the startup handles; a failed rewind keeps ownership."""
    handle, keep = symbols["_esx_handle"], symbols["_dat_keep"]
    for active, calls, result in ((DAT_HANDLE, [], 0), (OVL_HANDLE, [], 0),
                                  (0x33, [0x9B], 0), (0, [0x9B], 1)):
        machine = Spectrum(state[0], state[1], "48K", symbols, ovl_file)
        machine.m.memory[handle] = active
        assert routine(machine, symbols, symbols["_esx_fclose"]) == result, active
        assert machine.esx_calls == calls and not machine.violations, (active, machine.esx_calls)
    machine = Spectrum(state[0], state[1], "48K", symbols, ovl_file)
    machine.seek_fails = True
    routine(machine, symbols, symbols["_dat_open"])
    memory = machine.m.memory
    assert machine.esx_calls == [0x9F] and memory[handle] == 0 and memory[keep] == DAT_HANDLE


def check_copy_kernel(image, symbols, ovl_file):
    """Both copy legs preserve shadow HL and return carry clear, including NMI."""
    start, end = symbols['ovl_bank_ldir'], symbols['ovl_bank_ldir_end']
    ldir = start + bytes(image[start:end]).index(b'\xED\xB0')
    for model in ('128K/+2', '+2A/+3'):
        for port in (0x10, 0x14, 0x16):
            for fetching in (False, True):
                for size in (1, 63, 64):
                    for carry in (0, 1):
                        machine = Spectrum(image, fresh_banks(), model, symbols, ovl_file)
                        m = machine.m
                        source, dest = ((0xC200, 0x5300) if fetching else (0x5200, 0xC200))
                        if port == 0x10:
                            source, dest = 0x5200, 0x5300
                        data = bytes((i * 37 + 11) & 255 for i in range(size))
                        if fetching and port != 0x10:
                            machine.banks[port & 7][0x200:0x200 + size] = data
                        else:
                            m.memory[source:source + size] = data
                        m.hl, m.de, m.bc, m.af = source, dest, size, port << 8 | carry
                        m.ix, m.iy = 0x1234, 0x4321
                        m.alt_af, m.alt_de, m.alt_hl = 0x2468, 0x1357, 0x9ABC
                        machine.allowed = range(0xC200, 0xC200 + size)
                        if port != 0x10:
                            machine.nmi_at = ldir
                            m.set_breakpoint(ldir)
                        routine(machine, symbols, start)
                        assert not machine.violations, machine.violations
                        assert (m.hl, m.de, m.bc) == (source + size, dest + size, 0)
                        assert (m.sp, m.ix, m.iy) == (symbols['TAR__register_sp'], 0x1234, 0x4321)
                        assert (m.alt_af, m.alt_de, m.alt_hl) == (0x2468, 0x1357, 0x9ABC)
                        assert not m.f & 1 and not m.iff1 and machine.cur == 0
                        expected = [] if port == 0x10 else [(0x7FFD, port), (0x7FFD, 0x10)]
                        assert machine.outs == expected, (port, machine.outs)
                        actual = (machine.banks[port & 7][0x200:0x200 + size]
                                  if not fetching and port != 0x10 else m.memory[dest:dest + size])
                        assert actual == data
    print('Copy kernel: 72 direction/port/length/carry cases; zero bank-0 OUTs, two paged OUTs, shadow registers, SP/IX/IY, DI and NMI PASS')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tap", type=Path)
    parser.add_argument("--map", type=Path, default=Path("SpecTalkZX.map"))
    parser.add_argument("--ovl", type=Path)
    args = parser.parse_args()
    symbols = {match[1]: int(match[2], 16)
               for line in args.map.read_text().splitlines()
               if (match := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))}
    resident = load_tap(args.tap)
    origin = symbols["__crt_org_code"]
    assert origin + len(resident) == symbols["__data_compiler_tail"], \
        "untrimmed TAP: it carries zeroed BSS, so crt_init's clear goes untested"
    image = bytearray([FILLER]) * 0x10000
    image[origin:origin + len(resident)] = resident
    ovl_file = (args.ovl or args.tap.with_name("SPECTALK.OVL")).read_bytes()
    payloads = parse_atlas(ovl_file)
    assert len(payloads) == ovl_file[5] == 11 and len(payloads) > BANK_IDS
    assert tuple(DMC_SLOTS) == CACHE_IDS
    check_copy_kernel(image, symbols, ovl_file)
    check_resources(probe("48K", image, symbols, ovl_file), symbols, ovl_file)
    if "_dmc_bank_ok" in symbols:
        check_divmmc(image, symbols, ovl_file, payloads)
        check_divmmc_faults(image, symbols, ovl_file, payloads)
    print("resources: kept handles survive esx_fclose; transient and handle-0 closes are real")
    for model in MODELS:
        loads, ticks = check_model(model, image, symbols, ovl_file, payloads)
        cost = ""
        if ticks:
            worst = max(ticks)
            cost = f"; cached overlay_exec up to {worst[0]}T for {worst[1]}B (uncontended)"
        print(f"{model}: probe {'cache' if MODELS[model][3] else 'SD only'}; "
              f"{loads} cached loads match their SD loads{cost}")
    # 128K with _dat_ram == 1 also caches id 10 (SPCTLK11) in bank 6 $D000.
    sp11 = payloads[10]
    for model in ("128K/+2", "+2A/+3"):
        st = probe(model, image, symbols, ovl_file)
        st[0][symbols["_dat_ram"]] = 1
        first_st, first = call(st, model, symbols, ovl_file, 10, 0)
        assert first["pc"] == symbols["ovl_enter"] and first["esx"] == SD_LOAD
        assert first["port"] == 0x16 and first["slot"] == 0xD000
        assert first_st[1][6][0x1000:0x1000 + len(sp11)] == sp11
        assert int.from_bytes(first_st[0][symbols["ovl_ext_len"]:symbols["ovl_ext_len"] + 2], "little") == len(sp11)
        second_st, second = call(first_st, model, symbols, ovl_file, 10, 0)
        assert second["pc"] == symbols["ovl_enter"] and second["esx"] == []
        assert second_st[0][RING:RING + len(sp11)] == sp11
    print("128K id 10 (SPCTLK11): cached in bank 6 $D000 when _dat_ram == 1, SD-only when _dat_ram == 0 PASS")


if __name__ == "__main__":
    main()
