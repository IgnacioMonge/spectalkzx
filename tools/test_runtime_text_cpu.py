#!/usr/bin/env python3
"""Runtime text never indexes the BPE dictionary.

HOSTPYTHON tools/test_runtime_text_cpu.py FOLDER

main_puts expands bytes 0x87..0xD0 as BPE tokens. Only resident BPE constants
(__CODE_head..__DATA_head) and catalog text in cat_buf carry tokens. Text the
program builds or receives at runtime (server data in BSS, the input line in
the CHANS workspace) must print the same whatever the dictionary holds: glyph
codes 0x80..0x86 stay, a UTF-8 lead or Latin-1 byte prints '?', continuation
bytes are dropped (asm/spectalk_asm/50_main_output.asm: puts_high).

The linked main_print runs on the resident image of FOLDER (Classic TAP or
next-resident.img); glyph and row renderers are stubbed and record the
characters they receive. Every case runs with the real dictionary and with a
scrambled one: runtime text must not change, a resident constant must.
"""
import argparse
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_msg_catalog_cpu as cat                      # noqa: E402

CASES = (
    (b"x\xc3\xa9y", b"x?y"),                             # UTF-8 e-acute
    (b"caf\xe9!", b"caf?!"),                             # Latin-1 e-acute
    (bytes(range(0x87, 0xC0)) + b"k", b"k"),             # continuation bytes / C1
    (bytes(range(0xC0, 0xD8)), b"?" * 24),
    (b"\xd8\xe0\xf0\xff", b"????"),
    (b"a" + bytes(range(0x80, 0x87)) + b"b", b"a" + bytes(range(0x80, 0x87)) + b"b"),
    (b"#\xc3\xb1and\xc3\xba", b"#?and?"),                # channel-name style
)
SCRAMBLED = b"*" * cat.DICT_SIZE                        # every token: "**"


def prepare(image, symbols, dat, next_dat, scramble):
    sample = bytearray(image)
    s = symbols
    sample[s["bpe_dict"]:s["bpe_dict"] + cat.DICT_SIZE] = \
        SCRAMBLED if scramble else dat[cat.DICT_OFFSET:cat.DICT_OFFSET + cat.DICT_SIZE]
    for name, value in (("_overlay_mode", 0), ("_main_col", 0), ("_wrap_indent", 0),
                        ("_main_line", 5), ("_current_attr", 0x47)):
        sample[s[name]] = value
    for name, value in (("_dat_ram", 0), ("_dmc_bank_ok", 0)):
        if name in s and not next_dat:
            sample[s[name]] = value
    return sample


def show(image, symbols, dat, next_dat, address, text, scramble, force_slow=False):
    sample = prepare(image, symbols, dat, next_dat, scramble)
    if force_slow:
        # The glyph fixture's plf_regs hook expects main_puts to set pair_count;
        # main_print's whole-row ASCII shortcut deliberately skips that setup.
        sample[symbols["_wrap_indent"]] = 1
    sample[address:address + len(text) + 1] = text + b"\0"
    machine = cat.Machine(sample, symbols, dat, False, next_dat, None)
    machine.run(cat.harness(symbols, [address], "_main_print"))
    assert machine.newlines == 1, (address, text, machine.newlines)
    assert machine.esx == [], ("esxDOS while printing", machine.esx)
    return machine.text()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    symbols = {m[1]: int(m[2], 16) for line in (folder / "SpecTalkZX.map").read_text().splitlines()
               if (m := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))}
    dat = (folder / "SPECTALK.DAT").read_bytes()
    next_dat = (folder / "next-resident.img").exists()
    resident = (folder / "next-resident.img").read_bytes() if next_dat else \
        cat.load_tap(folder / "SpecTalkZX.tap")
    image = bytearray(0x10000)
    origin = symbols["__crt_org_code"]
    image[origin:origin + len(resident)] = resident

    buffers = [("rx_line (BSS)", symbols["_rx_line"]), ("line_buffer (CHANS)", symbols["_line_buffer"])]
    for label, address in buffers:
        assert not symbols["__CODE_head"] <= address < symbols["__DATA_head"], label
        for text, want in CASES:
            for scramble in (False, True):
                got = show(image, symbols, dat, next_dat, address, text, scramble)
                assert got == want, (label, text, scramble, got, want)
    print(f"Runtime text in {', '.join(b for b, _ in buffers)}: {len(CASES)} non-ASCII cases print"
          " without the dictionary")

    copyright_text = re.search(r'S_COPYRIGHT\[\] = "([^"]*)"',
                               (cat.ROOT / "src" / "spectalk.c").read_text()).group(1).encode()
    if "_SB_COPYRIGHT" not in symbols:
        from test_classic_bank_cache_cpu import parse_atlas
        overlay_symbols = {m[1]: int(m[2], 16) for line in (folder / "SPCTLK11.map").read_text().splitlines()
                           if (m := re.match(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)", line))}
        payload = parse_atlas((folder / "SPECTALK.OVL").read_bytes())[10]
        image[0xF500:0xF500 + len(payload)] = payload
        stored = overlay_symbols["_startup_copyright"]
        data = bytes(image[stored:image.index(0, stored)])
        assert data == copyright_text, (data, copyright_text)
        for scramble in (False, True):
            got = show(image, symbols, dat, next_dat, stored, data, scramble, force_slow=True)
            assert got == copyright_text, (hex(stored), scramble, got, copyright_text)
        print(f"SP11 ASCII copyright ({len(data)} B) prints independently of the dictionary")
        return
    stored = symbols["_SB_COPYRIGHT"]
    data = bytes(image[stored:image.index(0, stored)])
    assert any(byte >= 0x87 for byte in data), "SB_COPYRIGHT holds no BPE token"
    assert symbols["__CODE_head"] <= stored < symbols["__DATA_head"]
    real = show(image, symbols, dat, next_dat, stored, data, False)
    scrambled = show(image, symbols, dat, next_dat, stored, data, True)
    assert real == copyright_text, (real, copyright_text)
    assert scrambled != real, "resident constants must still expand through the dictionary"
    print(f"Resident BPE constant SB_COPYRIGHT ({len(data)} B stored) expands to {real.decode()!r}")


if __name__ == "__main__":
    main()
