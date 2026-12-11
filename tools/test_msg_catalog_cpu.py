#!/usr/bin/env python3
"""Print every message-catalog entry through the linked main_print/main_puts.

HOSTPYTHON tools/test_msg_catalog_cpu.py FOLDER [--catalog build/msg_catalog.tsv]

tools/msg_catalog.py replaces cold screen strings with their SPECTALK.DAT
offsets (below CAT_LIMIT) and writes build/msg_catalog.tsv. Printing reads
them from RAM only and never calls esxDOS (emulated at RST 8, which must stay
silent) nor touches the esx_* globals of an interrupted transaction:
- 128K: the copy that SPCTLK9 preloads into banks 1/3/7.
- 48K: the copy that SPCTLK11 entry 4 (run here from SPECTALK.OVL, reading the
  DAT through esxDOS at startup) puts in divMMC bank 14; a short DAT leaves
  it uncached. Uncached, or once bank 14 loses its signature, catalog references print empty.
- Next (FOLDER with next-resident.img): next_dat_copy, replaced by its stream
  semantics; test_next_data_cpu covers its MMU copy.
- Spectranext: the copy that SPCTLK8 entry 5 (run here from SPECTALK.OVL as
  the mapped overlay, reading the DAT through the XFS entries at startup)
  puts in the free tail of the server log SRAM page, under a model of the
  cartridge ROM mapping and Page B. Printing must work outside an overlay
  (ROM paged in and out again) and inside one (ROM held, the overlay's page
  selected again), leave every SRAM page as it was and never call XFS. A
  short DAT, no DAT handle or no server log page leave it unpublished, and
  then catalog references print empty and no page is entered. The texts the user must read
  to answer a prompt or leave a wait (tools/msg_catalog.py, RESIDENT_TEXT and RESIDENT_CONSTANTS)
  are not catalog entries there and print whole without the page.
The glyph and row renderers are stubbed: the characters that reach them must
spell the entry (after BPE expansion for 'bpe' entries). main_puts2 prints two
references through the one cat_buf. A 'raw' entry (notification text) must
also come out whole from nb_init into temp_input and from notify into
notif_buf.
"""
import argparse
from pathlib import Path
import re

import z80

ROOT = Path(__file__).resolve().parents[1]
HARNESS, DONE = 0x5000, 0x5040
DAT_HANDLE = 6
DICT_OFFSET, DICT_SIZE, TOKEN = 409, 148, 0x87
SENTINEL = bytes.fromhex("09341278569abc")      # handle, buf, count, result
DAT_PORTS = (0x11, 0x13, 0x17)
RING = 0xF500
CAT_BANK, CAT_WINDOW, CAT_DAT, CAT_SIZE = 14, 0x3800, 0x0200, 0x05B8
SIG_ADDR, SIG = 0x3DE0, b"IBXZ"
# Spectranext (include/memory_map.inc): DAT offset o of MM_SPXN_CAT_DAT.. sits
# at MM_SPXN_CAT_HI * 256 + o of the server log page, after its rows.
SPXN_VECTORS = {0x3FF9: "pagein", 0x007C: "pageout", 0x3E36: "setb", 0x3E87: "pushb", 0x3E8A: "popb"}
SPXN_WORK, SPXN_SRVLOG = 0xD2, 0xC4
SPXN_CAT_DAT, SPXN_CAT_SIZE, SPXN_CAT_HI, SPXN_ROWS = 0x0200, 0x0800, 0x22, 845


def parse_atlas(data):
    assert data[:4] == b"STOA" and data[4] == 1
    entries = [data[8 + i * 4:12 + i * 4] for i in range(data[5])]
    return [data[int.from_bytes(e[:2], "little"):][:int.from_bytes(e[2:], "little")]
            for e in entries]


def dmc_bank(dat=None, *, number=CAT_BANK):
    bank = bytearray([0xA5]) * 0x2000
    bank[SIG_ADDR - 0x2000:SIG_ADDR - 0x2000 + 4] = SIG
    bank[0x1DF9] = number
    if dat is not None:
        bank[CAT_WINDOW - 0x2000:CAT_WINDOW - 0x2000 + CAT_SIZE] = dat[CAT_DAT:CAT_DAT + CAT_SIZE]
    return bank


def load_tap(path):
    data, offset, blocks = path.read_bytes(), 0, []
    while offset < len(data):
        size = int.from_bytes(data[offset:offset + 2], "little")
        blocks.append(data[offset + 2:offset + 2 + size])
        offset += size + 2
    return blocks[-1][1:-1]


def expand(data, dictionary):
    out = bytearray()
    for byte in data:
        if byte >= TOKEN:
            pair = dictionary[(byte - TOKEN) * 2:(byte - TOKEN) * 2 + 2]
            out += expand(pair, dictionary)
        else:
            out.append(byte)
    return bytes(out)


class Machine:
    def __init__(self, image, symbols, dat, banked, next_dat=False, dmc=None):
        self.s, self.dat, self.banked = symbols, dat, banked
        self.next_dat, self.pos, self.dmc, self.dmc_cur = next_dat, 0, dmc, None
        self.m = z80.Z80Machine()
        self.m.set_memory_block(0, bytes(image))
        self.m.set_output_callback(self.out)
        self.banks = {bank: bytearray(0x4000) for bank in range(8)}
        for index, port in enumerate(DAT_PORTS):
            chunk = dat[index * 0x4000:(index + 1) * 0x4000]
            self.banks[port & 7][:len(chunk)] = chunk
        self.cur, self.esx, self.glyphs, self.newlines, self.copies = 0, [], [], 0, []
        self.rom = bytes(self.m.memory[0x2000:0x4000])

    def out(self, port, value):
        if port & 0xFF == 0xE3:
            assert self.dmc is not None and (value == 0 or value & 0x80), (hex(port), value)
            if self.dmc_cur is not None:
                self.dmc[self.dmc_cur][:] = self.m.memory[0x2000:0x4000]
            self.dmc_cur = value & 0x0F if value else None
            self.m.memory[0x2000:0x4000] = self.dmc[self.dmc_cur] if value else self.rom
            return
        if not self.banked or port & 0x8002:
            return
        self.banks[self.cur][:] = self.m.memory[0xC000:0x10000]
        self.cur = value & 7
        self.m.memory[0xC000:0x10000] = self.banks[self.cur]

    def word(self, addr):
        return self.m.memory[addr] | self.m.memory[addr + 1] << 8

    def ret(self):
        self.m.pc = self.word(self.m.sp)
        self.m.sp = (self.m.sp + 2) & 0xFFFF

    def rst8(self):
        m = self.m
        at = self.word(m.sp)
        code = m.memory[at]
        m.memory[m.sp:m.sp + 2] = (at + 1).to_bytes(2, "little")
        self.ret()
        assert self.cur == 0 and self.dmc_cur is None, "esxDOS with a bank paged"
        if code == 0x9F:                                    # F_SEEK SET
            assert m.ixl == 0
            self.pos = m.bc << 16 | m.de
            self.esx.append(("seek", m.a, self.pos))
        elif code == 0x9D:                                  # F_READ
            self.esx.append(("read", m.a, m.bc))
            assert m.a == DAT_HANDLE
            chunk = self.dat[self.pos:self.pos + m.bc]
            m.memory[m.ix:m.ix + len(chunk)] = chunk
            self.pos += len(chunk)
            m.bc = len(chunk)
        else:
            raise AssertionError(f"unexpected esxDOS call {code:#04x}")
        m.f &= 0xFE

    def glyph(self, col, char):
        self.glyphs.append((col, char))

    def run(self, body):
        m, s = self.m, self.s
        m.memory[HARNESS:HARNESS + len(body)] = body
        m.pc, m.sp, m.iff1, m.iff2 = HARNESS, 0xFF00, 0, 0
        stubs = {
            s["_print_str64_char"]: lambda: self.glyph(m.memory[s["_g_ps64_col"]], m.l),
            s["main_space_inline"]: lambda: self.glyph(m.b, 0x20),
            s["mputc_no_wrap"]: self.putc,
            s["_main_newline"]: self.newline,
        }
        if "plf_regs" in s:                 # register entry: A = row, DE = text
            stubs[s["plf_regs"]] = lambda: self.row(self.m.de)
        if self.next_dat:
            stubs[s["next_dat_copy"]] = self.next_copy
        stubs.update(self.target_stubs())
        for addr in (0x0008, DONE, *stubs):
            m.set_breakpoint(addr)
        m.ticks_to_stop = 5_000_000
        while True:
            events = m.run()
            assert not events & m._TICKS_LIMIT_HIT, f"tick limit at {m.pc:#06x}"
            if not events & m._BREAKPOINT_HIT:
                continue
            if m.pc == DONE:
                return
            if m.pc == 0x0008:
                self.rst8()
                continue
            stubs[m.pc]()
            self.ret()

    def target_stubs(self):
        return {}

    def next_copy(self):
        m = self.m
        offset = m.hl - 2                                   # after the stream length
        chunk = self.dat[offset:offset + m.bc]
        m.memory[m.de:m.de + len(chunk)] = chunk
        self.copies.append((offset, m.bc))

    def putc(self):
        self.glyph(self.m.a, self.m.b)
        self.m.memory[self.s["_main_col"]] = self.m.a + 1

    def row(self, ptr=None):
        m, s = self.m, self.s
        if ptr is None:
            ptr = m.memory[m.sp + 3] | m.memory[m.sp + 4] << 8
        start, pairs = m.memory[s["_plf_start_byte"]] * 2, m.memory[s["_plf_pair_count"]]
        for index, char in enumerate(m.memory[ptr:ptr + 2 * pairs]):
            self.glyph(start + index, char)

    def newline(self):
        self.newlines += 1
        self.m.memory[self.s["_main_col"]] = 0

    def text(self):
        cols = [col for col, _ in self.glyphs]
        assert cols == list(range(len(cols))), ("glyphs out of order", self.glyphs)
        return bytes(char for _, char in self.glyphs)


def spxn_page(dat=None):
    """The server log page: its rows, then the DAT copy when dat is given."""
    page = bytearray([0xA5]) * 0x1000
    if dat is not None:
        at = SPXN_CAT_HI * 256 + SPXN_CAT_DAT - 0x2000
        page[at:at + SPXN_CAT_SIZE] = dat[SPXN_CAT_DAT:SPXN_CAT_DAT + SPXN_CAT_SIZE]
    return page


class SpxnMachine(Machine):
    """Cartridge model: ROM mapping, Page B over SRAM pages, XFS as a DAT stream.

    $2000-$2FFF shows the page Page B selects only while the ROM is paged in;
    otherwise it is filled with RST $38, which fails the run. held: the
    caller is an overlay, so the ROM is in and Page B selects its page."""

    def __init__(self, image, symbols, dat, pages, held=False, dat_ok=True, seek_ok=True,
                 read_limit=None):
        super().__init__(image, symbols, dat, False)
        self.seek_ok, self.read_limit = seek_ok, read_limit
        self.pages = {SPXN_WORK: bytearray([0xFF]) * 0x1000}
        self.pages.update({page: bytearray(data) for page, data in pages.items()})
        self.rom_in, self.page_b, self.shown = int(held), SPXN_WORK, None
        self.held, self.dat_ok, self.paging = held, dat_ok, []
        self.sync()

    def sync(self):
        memory = self.m.memory
        want = self.page_b if self.rom_in else None
        if want == self.shown:
            return
        if self.shown is not None:
            self.pages[self.shown][:] = memory[0x2000:0x3000]
        assert want is None or want in self.pages, f"Page B selects unknown page {want:#04x}"
        memory[0x2000:0x3000] = self.pages[want] if want is not None else bytes([0xFF]) * 0x1000
        self.shown = want

    def page(self, name):
        m = self.m
        self.paging.append(name)
        if name == "pagein":
            self.rom_in += 1
        elif name == "pageout":
            self.rom_in -= 1
            assert self.rom_in >= 0, "PAGEOUT without PAGEIN"
        elif name == "setb":
            self.page_b = m.a
        elif name == "pushb":       # the previous page stays on the caller's stack
            back = self.word(m.sp)
            m.memory[m.sp:m.sp + 2] = bytes((0, self.page_b))
            m.sp = (m.sp - 2) & 0xFFFF
            m.memory[m.sp:m.sp + 2] = back.to_bytes(2, "little")
            self.page_b = m.a
        else:                       # popb
            back = self.word(m.sp)
            self.page_b = m.memory[m.sp + 3]
            m.sp = (m.sp + 2) & 0xFFFF
            m.memory[m.sp:m.sp + 2] = back.to_bytes(2, "little")
        assert name in ("pagein", "pageout") or self.rom_in, f"{name} with the ROM paged out"
        self.sync()

    def xfs(self, name):
        m, s = self.m, self.s
        if name == "open":
            m.memory[s["_esx_handle"]] = DAT_HANDLE if self.dat_ok else 0
            self.pos, m.hl = 0, 0
        elif name == "seek":
            if self.dat_ok and self.seek_ok:
                self.pos, m.hl = m.hl, 1
            else:
                m.hl, name = 0, "seek failed"
        elif name == "read":
            count = self.word(s["_esx_count"]) if self.dat_ok else 0
            if self.read_limit is not None:
                count = min(count, self.read_limit)
            chunk = self.dat[self.pos:self.pos + count]
            buf = self.word(s["_esx_buf"])
            assert not 0x2000 <= buf < 0x3000, "XFS read into the Page B window"
            m.memory[buf:buf + len(chunk)] = chunk
            self.pos += len(chunk)
            m.memory[s["_esx_result"]:s["_esx_result"] + 2] = len(chunk).to_bytes(2, "little")
            m.bc = len(chunk)
        self.esx.append((name if self.dat_ok else "fail", self.pos))

    def unmapped(self):
        raise AssertionError("code ran in the Page B window while it was unmapped")

    def target_stubs(self):
        s = self.s
        stubs = {addr: (lambda name=name: self.page(name)) for addr, name in SPXN_VECTORS.items()}
        for symbol, name in (("_dat_open", "open"), ("_esx_fseek_set", "seek"),
                             ("_esx_fread", "read"), ("_esx_fclose", "close")):
            stubs[s[symbol]] = lambda name=name: self.xfs(name)
        stubs[0x0038] = self.unmapped
        return stubs

    def settle(self):
        """After a run: the mapping is the caller's again; return every page."""
        assert self.rom_in == int(self.held), ("ROM mapping changed", self.rom_in)
        assert not self.held or self.page_b == SPXN_WORK, "the overlay's page is not selected again"
        assert self.m.memory[self.s["_spxn_rom_held"]] == int(self.held), "ROM-held flag changed"
        self.rom_in = 0
        self.sync()
        return self.pages


def harness(symbols, refs, entry):
    if entry == "_notify":                                         # callee (msg, attr)
        code = b"\x3E\x47\xF5\x33"                                 # ld a,$47 / push af / inc sp
        code += b"\x21" + refs[0].to_bytes(2, "little") + b"\xE5"
    elif entry == "_main_puts2":
        code = b"\x21" + refs[1].to_bytes(2, "little") + b"\xE5"      # ld hl,b / push hl
        code += b"\x21" + refs[0].to_bytes(2, "little") + b"\xE5"     # ld hl,a / push hl
    else:
        code = b"\x21" + refs[0].to_bytes(2, "little")
    code += b"\xCD" + symbols[entry].to_bytes(2, "little")
    return code + b"\xC3" + DONE.to_bytes(2, "little")


def prepare(image, symbols, dat, banked, next_dat, dmc_flag=0, spxn=None):
    image = bytearray(image)
    s = symbols
    image[s["bpe_dict"]:s["bpe_dict"] + DICT_SIZE] = dat[DICT_OFFSET:DICT_OFFSET + DICT_SIZE]
    for name, value in (("_overlay_mode", 0), ("_main_col", 0), ("_wrap_indent", 0),
                        ("_main_line", 5), ("_current_attr", 0x47), ("_notif_enabled", 1)):
        image[s[name]] = value
    image[s["_notif_timeout"]:s["_notif_timeout"] + 2] = b"\0\0"
    image[s["_temp_input"]:s["_temp_input"] + 128] = bytes(128)
    image[s["_notif_buf"]:s["_notif_buf"] + 64] = bytes(64)
    if spxn is not None:        # spxn: (catalog page or 0, inside an overlay)
        image[s["_cat_page"]], image[s["_spxn_rom_held"]] = spxn
        image[s["_spxn_overlay_page"]], image[s["_spxn_page_ready"]] = SPXN_WORK, 1
        image[s["_srvlog_page"]] = SPXN_SRVLOG
        image[s["_inbox_sel"]] = 0
    elif not next_dat:
        image[s["_dat_keep"]] = DAT_HANDLE
        image[s["_dat_ram"]] = 1 if banked else 0
        image[s["_dat_len"]:s["_dat_len"] + 2] = len(dat).to_bytes(2, "little")
        if "_dmc_bank_ok" in s:
            image[s["_dmc_bank_ok"]] = dmc_flag
    image[s["_esx_handle"]:s["_esx_handle"] + 7] = SENTINEL
    return image


def print_refs(image, symbols, dat, refs, entry="_main_print", banked=False, next_dat=False,
               dmc=None, dmc_flag=None, spxn=None):
    if spxn is not None:        # spxn: (server log page or None, inside an overlay)
        page, held = spxn
        sample = prepare(image, symbols, dat, False, False, spxn=(SPXN_SRVLOG if page else 0, int(held)))
        machine = SpxnMachine(sample, symbols, dat, {SPXN_SRVLOG: page or spxn_page()}, held)
        machine.run(harness(symbols, refs, entry))
        m, s = machine.m, symbols
        assert bytes(m.memory[s["_esx_handle"]:s["_esx_handle"] + 7]) == SENTINEL, "esx_* touched"
        assert machine.esx == [], ("XFS while printing", machine.esx)
        assert machine.settle()[SPXN_SRVLOG] == (page or spxn_page()), "printing wrote to the SRAM page"
        fetches = machine.paging.count("setb") // 2 if held else machine.paging.count("pagein")
        want = ["setb", "setb"] if held else ["pagein", "setb", "pageout"]
        assert machine.paging == want * fetches and (fetches > 0) == bool(page), machine.paging
        return machine
    flag = (0 if dmc is None else 3) if dmc_flag is None else dmc_flag
    machine = Machine(prepare(image, symbols, dat, banked, next_dat, flag), symbols, dat, banked,
                      next_dat, dmc)
    machine.run(harness(symbols, refs, entry))
    m, s = machine.m, symbols
    assert bytes(m.memory[s["_esx_handle"]:s["_esx_handle"] + 7]) == SENTINEL, "esx_* touched"
    assert machine.esx == [], ("esxDOS while printing", machine.esx)
    assert machine.cur == 0 and machine.dmc_cur is None, "returned with a bank paged"
    return machine


def fill_cache(image, symbols, dat, payload):
    """Run SPCTLK11 entry 4 from the ring; return the machine with bank 14."""
    sample = prepare(image, symbols, dat, False, False, 1)
    sample[RING:RING + len(payload)] = payload
    assert int.from_bytes(payload[:2], "little") >= 5, "SPCTLK11 entry count"
    entry = int.from_bytes(payload[10:12], "little")
    machine = Machine(sample, symbols, dat, False, dmc={CAT_BANK: dmc_bank(), 13: dmc_bank(number=13)})
    machine.run(b"\xCD" + entry.to_bytes(2, "little") + b"\xC3" + DONE.to_bytes(2, "little"))
    assert machine.dmc_cur is None, "returned with a divMMC bank mapped"
    return machine


def spxn_fill(image, symbols, dat, payload, srvlog=True, dat_ok=True):
    """Run SPCTLK8 entry 5 as the mapped overlay; return the machine."""
    s = symbols
    sample = prepare(image, symbols, dat, False, False, spxn=(0, 1))
    sample[s["_srvlog_page"]] = SPXN_SRVLOG if srvlog else 0
    assert int.from_bytes(payload[:2], "little") >= 6, "SPCTLK8 entry count"
    entry = int.from_bytes(payload[12:14], "little")
    work = bytearray(payload).ljust(0x1000, b"\xff")
    machine = SpxnMachine(sample, symbols, dat, {SPXN_WORK: work, SPXN_SRVLOG: spxn_page()}, True, dat_ok)
    machine.run(b"\xCD" + entry.to_bytes(2, "little") + b"\xC3" + DONE.to_bytes(2, "little"))
    assert machine.m.memory[s["_inbox_sel"]] == 0, "the row copier is left on the server log"
    assert machine.settle()[SPXN_WORK] == work, "the fill wrote to its own page"
    return machine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--catalog", type=Path)
    args = parser.parse_args()
    folder = args.folder
    symbols = {m[1]: int(m[2], 16) for line in (folder / "SpecTalkZX.map").read_text().splitlines()
               if (m := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))}
    dat = (folder / "SPECTALK.DAT").read_bytes()
    dictionary = dat[DICT_OFFSET:DICT_OFFSET + DICT_SIZE]
    next_dat = (folder / "next-resident.img").exists()
    resident = (folder / "next-resident.img").read_bytes() if next_dat else \
        load_tap(folder / "SpecTalkZX.tap")
    image = bytearray(0x10000)
    origin = symbols["__crt_org_code"]
    image[origin:origin + len(resident)] = resident
    entries, raw = [], []
    catalog = args.catalog or folder / "msg_catalog.tsv"
    for line in catalog.read_text(encoding="utf-8").splitlines():
        offset, kind, text = line.split("\t", 2)
        text = text.encode("ascii").decode("unicode_escape").encode("latin-1")
        stored = dat[int(offset):dat.index(b"\0", int(offset))]
        assert (expand(stored, dictionary) if kind == "bpe" else stored) == text, (offset, text)
        entries.append((int(offset), text))
        if kind == "raw":
            raw.append((int(offset), text))
    assert raw and entries and all(offset < 0x0800 for offset, _ in entries)

    def cstr(machine, name):
        data = bytes(machine.m.memory[symbols[name]:symbols[name] + 128])
        return data[:data.index(0)]

    def check_all(label, **mode):
        for offset, text in entries:
            machine = print_refs(image, symbols, dat, [offset], **mode)
            assert machine.text() == text and machine.newlines == 1, (offset, text, machine.text())
            if next_dat:
                assert machine.copies == [(offset, 40)], machine.copies
        (a, ta), (b, tb) = entries[0], entries[-1]
        machine = print_refs(image, symbols, dat, [a, b], "_main_puts2", **mode)
        assert machine.text() == ta + tb and machine.newlines == 0, machine.text()
        for offset, text in raw:
            machine = print_refs(image, symbols, dat, [offset], "_nb_init", **mode)
            assert cstr(machine, "_temp_input") == text, ("nb_init", offset, text)
            machine = print_refs(image, symbols, dat, [offset], "_notify", **mode)
            assert cstr(machine, "_notif_buf") == text, ("notify", offset, text)
        print(f"{label}: {len(entries)} catalog entries printed via main_print without esxDOS;"
              f" main_puts2 reuses cat_buf; {len(raw)} raw ones whole through nb_init and notify")

    if next_dat:
        check_all("Next DAT pages", next_dat=True)
        return
    # Both TAP targets must show this feedback even without their catalog bank.
    cartridge = "_spxn_overlay_page" in symbols
    modes = ({"spxn": (None, False)}, {"spxn": (None, True)}) if cartridge else ({"dmc_flag": 0},)
    needed = (b"Disconnect (y/n)?", b"Retry (y/n)?", b" Timeout!", b"Initializing...", b"FAIL",
              b"Press any key to retry...")
    resident_strings = {expand(m[1], dictionary): origin + m.start(1)
                        for m in re.finditer(rb"(?<=\x00)([^\x00]{2,40})\x00", resident)}
    for text in needed:
        assert text not in [value for _, value in entries], ("still a catalog entry", text)
        assert text in resident_strings, ("not resident", text)
        for mode in modes:
            machine = print_refs(image, symbols, dat, [resident_strings[text]], "_main_puts", **mode)
            assert machine.text() == text, (text, mode, machine.text())
    print("All six prompt, timeout and startup-retry texts print without the catalog bank")
    if cartridge:
        assert all(SPXN_CAT_DAT <= o and dat.index(b"\0", o) < SPXN_CAT_DAT + SPXN_CAT_SIZE
                   for o, _ in entries)
        assert symbols["_cmd_dat_end"] <= SPXN_CAT_DAT + SPXN_CAT_SIZE, "command tables outside the copy"
        payload = parse_atlas((folder / "SPECTALK.OVL").read_bytes())[7]
        machine = spxn_fill(image, symbols, dat, payload)
        page = machine.pages[SPXN_SRVLOG]
        assert page == spxn_page(dat), "the page must hold DAT 512..2559 at $2400 and keep its rows"
        assert machine.m.memory[symbols["_cat_page"]] == SPXN_SRVLOG
        chunks = SPXN_CAT_SIZE // 512
        assert machine.esx == [("open", 0), ("seek", SPXN_CAT_DAT)] + \
            [("read", SPXN_CAT_DAT + 512 * (i + 1)) for i in range(chunks)] + \
            [("close", SPXN_CAT_DAT + SPXN_CAT_SIZE)], machine.esx
        for cut in (SPXN_CAT_DAT + 100, SPXN_CAT_DAT + 1024 + 1, SPXN_CAT_DAT + SPXN_CAT_SIZE - 1):
            short = spxn_fill(image, symbols, dat[:cut], payload)
            assert short.m.memory[symbols["_cat_page"]] == 0, "short read must not publish"
            assert short.esx[-1][0] == "close", short.esx
        for mode in (dict(srvlog=False), dict(dat_ok=False)):
            refused = spxn_fill(image, symbols, dat, payload, **mode)
            assert refused.m.memory[symbols["_cat_page"]] == 0, mode
            assert refused.pages[SPXN_SRVLOG] == spxn_page(), mode
            assert [e[0] for e in refused.esx] == ([] if "srvlog" in mode else ["fail"]), refused.esx
        print("Spectranext: SPCTLK8 entry 5 copies DAT 512..2559 to the server log page tail and"
              " publishes it; a short DAT, no DAT handle or no page leave it unpublished")
        check_all("Spectranext SRAM page, outside an overlay", spxn=(page, False))
        check_all("Spectranext SRAM page, inside an overlay", spxn=(page, True))
        for held in (False, True):
            machine = print_refs(image, symbols, dat, [entries[-1][0]], spxn=(None, held))
            assert machine.text() == b"" and machine.newlines == 1, (held, machine.text())
        print("Spectranext: without the page copy catalog references print empty and no page is entered")
        return
    if "_ovl_bank_ok" in symbols:
        check_all("128K banks", banked=True)
        for mode in (dict(banked=False),):
            machine = print_refs(image, symbols, dat, [entries[-1][0]], **mode)
            assert machine.text() == b"" and machine.newlines == 1, (mode, machine.text())
        print("128K: without preloaded DAT banks, catalog references print empty")
        return

    assert all(CAT_DAT <= o and dat.index(b"\0", o) < CAT_DAT + CAT_SIZE for o, _ in entries)
    payload = parse_atlas((folder / "SPECTALK.OVL").read_bytes())[10]
    machine = fill_cache(image, symbols, dat, payload)
    bank = machine.dmc[CAT_BANK]
    assert bank == dmc_bank(dat), "bank 14 must hold DAT 512.. at $3800 and nothing else"
    assert machine.m.memory[symbols["_dmc_bank_ok"]] == 3
    kinds = [e[0] for e in machine.esx]
    assert kinds[:5] == ["seek", "seek", "read", "read", "read"], machine.esx
    assert kinds[5:7] == ["seek", "seek"] and set(kinds[7:]) == {"read"}, machine.esx
    cmd_start = machine.esx[6][2]                   # command tables: tools/cmd_table.py
    for cut in (CAT_DAT + 100, CAT_DAT + CAT_SIZE - 1, cmd_start + 10):
        short = fill_cache(image, symbols, dat[:cut], payload)
        assert short.m.memory[symbols["_dmc_bank_ok"]] == 1, "short read must not cache"
    print("48K divMMC: SPCTLK11 entry 4 copies the catalog window to bank 14 and the command"
          " tables to bank 13, then sets bit 1; a short DAT leaves it unset")
    check_all("48K divMMC bank 14", dmc={CAT_BANK: bytearray(bank)})

    lost = dmc_bank(dat)
    lost[SIG_ADDR - 0x2000] ^= 0xFF
    offset = entries[-1][0]
    for mode in (dict(dmc={CAT_BANK: lost}), dict(dmc_flag=0), dict(dmc_flag=1)):
        machine = print_refs(image, symbols, dat, [offset], **mode)
        assert machine.text() == b"" and machine.newlines == 1, (mode, machine.text())
    print("48K: without the bank-14 copy, or once it lost its signature, catalog references print empty")


if __name__ == "__main__":
    main()
