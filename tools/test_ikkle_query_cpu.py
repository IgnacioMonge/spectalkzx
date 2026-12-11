"""Check the Ikkle-4 personal-message marker (@ slot) and real renderer.

Use --candidate-font to exercise the source font in an older linked image.
This changes only font bytes in probe RAM and does not produce a new TAP.
"""
import argparse
from pathlib import Path
import re
import tempfile

from test_audit_fixes_cpu import load, string
from test_theme_cpu import execute, pixel_address, put_pixel


def source_font():
    source = (Path(__file__).resolve().parents[1] /
              "asm/spectalk_asm/30_rendering.asm").read_text()
    block = source.split("\nikkle_packed:", 1)[1].split("; =====", 1)[0]
    data = bytes(int(value, 16) for line in block.splitlines()
                 if line.lstrip().upper().startswith("DEFB")
                 for value in re.findall(r"0x([0-9a-fA-F]{2})", line.split(";", 1)[0]))
    assert len(data) == 128, "Ikkle font layout changed"
    assert data[64:66] == bytes.fromhex("4e4a"), "personal-message marker changed unexpectedly"
    assert all((byte & 0x11) == 0 for byte in data[64:66]), "marker lacks its blank right column"
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--candidate-font", action="store_true")
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    font = source_font()
    start = symbols["_ikkle_packed"]
    if args.candidate_font:
        old = memory[start:start + len(font)]
        assert old[:64] == font[:64] and old[66:] == font[66:], "unrelated glyphs changed"
        assert old[64:66] in (bytes.fromhex("f9f0"), font[64:66])
        memory[start:start + len(font)] = font
    else:
        assert memory[start:start + len(font)] == font, "linked font is stale; rebuild or use --candidate-font"

    cpu = "z80n" if "_next_uart_status" in symbols else "z80"
    with tempfile.TemporaryDirectory(prefix="ikkle-query-cpu-") as temporary:
        for col in (0, 1):
            for attr in (0x07, 0x38):
                for value in ("@ANA", "@ana"):
                    sample = bytearray(memory)
                    sample[0x4000:0x5800] = bytes([0xA5]) * 6144
                    # The shared blitter requires a cleared row, as its UI callers provide.
                    for y in range(16, 24):
                        at = 0x4000 + pixel_address(0, y)
                        sample[at:at + 32] = bytes(32)
                    sample[0x5800:0x5B00] = bytes([0xA5]) * 768
                    expected = bytearray(sample[0x4000:0x5800])
                    string(sample, 0x1900, value)
                    body = f"""    ld a,{attr}
    push af
    inc sp
    ld hl,$1900
    push hl
    ld hl,{2 | col << 8}
    push hl
    call {symbols['_ikkle_draw']}
    pop bc
    pop bc
    inc sp
"""
                    result = execute(sample, body, Path(temporary), cpu)
                    attrs = bytearray([0xA5]) * 768
                    for offset, char in enumerate(value.upper()):
                        glyph = font[(ord(char) - 32) * 2:(ord(char) - 32) * 2 + 2]
                        for dy in range(4):
                            bits = glyph[dy // 2] >> (4 if dy % 2 == 0 else 0) & 15
                            for dx in range(4):
                                put_pixel(expected, (col + offset) * 4 + dx, 18 + dy,
                                          bits >> (3 - dx) & 1)
                        attrs[64 + (col + offset) // 2] = attr
                    assert result[0x4000:0x5800] == expected, ("glyph, neighbour nibble or bounds", col, attr, value)
                    assert result[0x5800:0x5B00] == attrs, ("attribute bounds", col, attr, value)
    mode = "candidate source font in probe RAM" if args.candidate_font else "linked source font"
    print(f"Ikkle private marker: 8 cases PASS ({mode}); blank right column, nibble parities, polarities, case folding, bounds and SP/IX/IY")


if __name__ == "__main__":
    main()
