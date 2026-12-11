"""Spanish glyphs: display codes 128..134 hold Ñ á é í ó ú ¿ in both fonts.

Run: HOSTPYTHON tools/test_spanish_glyphs.py [--root CHECKOUT]
Source-level (no build): the approved glyph art against src/font_alt.bin and
bpe_build.py, the size and BPE-token contracts in the sources, and the source
_utf8_to_ascii executed with sjasmplus + z88dk-ticks. Pixels are checked by
tools/test_render_cpu.py.
"""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

CODES = "Ñáéíóú¿"  # display codes 128..134, in this order
FIRST_CODE = 128
# Art approved from a local mockup on 2026-11-15 (lowercase, Ñ and ¿), rows 0..5.
ART = {
    "spectalk": {
        "Ñ": ".##. ###. #.#. #.#. #.#. #.#.",
        "á": "..#. ##.. ..#. .##. #.#. .##.",
        "é": "..#. .#.. #.#. ###. #... .##.",
        "í": "..#. .#.. .... ##.. .#.. ###.",
        "ó": "..#. .#.. #.#. #.#. #.#. .#..",
        "ú": "..#. .#.. #.#. #.#. #.#. ###.",
        "¿": ".#.. .... .#.. #... #.#. .#..",
    },
    "bow": {
        "Ñ": ".#.# ###. #.#. #.#. #.#. #.#.",
        "á": "..#. ##.. ..#. ###. #.#. ###.",
        "é": "..#. ##.. #.#. ###. #... ###.",
        "í": "..#. .#.. .... ##.. .#.. ###.",
        "ó": "..#. ##.. #.#. #.#. #.#. ###.",
        "ú": "..#. .#.. #.#. #.#. #.#. ###.",
        "¿": ".#.. .... .#.. ##.. #.#. ###.",
    },
}


def pack(art: str) -> bytes:
    rows = [int(r.replace(".", "0").replace("#", "1"), 2) for r in art.split()]
    assert len(rows) == 6
    return bytes((rows[i] << 4) | rows[i + 1] for i in range(0, 6, 2))


def packed(font: str) -> bytes:
    return b"".join(pack(ART[font][c]) for c in CODES)


def between(source: str, start: str, end: str) -> str:
    begin = source.index(start)
    return source[begin : source.index(end, begin)]


def run_utf8(source: str, data: bytes, passes: int) -> bytes:
    kernel = between(
        source,
        "_utf8_to_ascii:",
        "; =============================================================================\n; void sntp_process_response",
    )
    calls = "    ld hl,0x6000\n    call _utf8_to_ascii\n" * passes
    out = run(
        "    ld sp,0xff00\n" + calls + "    jp 0\n" + kernel, {0x6000: data + b"\0"}
    )
    return out[0x6000 : out.index(0, 0x6000)]


def run_notif(source: str, data: bytes) -> bytes:
    """Run the source notif_draw on DATA; return the Ikkle glyph indexes it blits."""
    kernel = between(source, "_notif_draw:", "; void ikkle_draw")
    stubs = """
_notif_clear:
    ret
___sdcc_enter_ix:
    pop hl
    push ix
    ld ix,0
    add ix,sp
    jp (hl)
ikkle_packed equ 0x7100
ikkle_blit_de_hl:
    push hl
    ld hl,(0x7000)
    ld (hl),d
    inc hl
    ld (0x7000),hl
    pop hl
    ret
"""
    program = "    ld sp,0x7f02\n    call _notif_draw\n    jp 0\n" + stubs + kernel
    # Args at 0x7f02: start_col 0, str 0x6000, attr 0x47; blit log at 0x7002.
    setup = {0x7F02: b"\x00\x00\x60\x47", 0x7000: b"\x02\x70", 0x6000: data + b"\0"}
    setup[0x7100] = bytes(n for k in range(128) for n in (k, 0xEE))
    out = run(program, setup)
    return out[0x7002 : int.from_bytes(out[0x7000:0x7002], "little")]


def run(program: str, setup: dict) -> bytes:
    with tempfile.TemporaryDirectory(prefix="spanish-cpu-") as temporary:
        tmp = Path(temporary)
        (tmp / "k.asm").write_text(
            "    org 0x8000\n    di\n" + program, encoding="latin-1"
        )
        result = subprocess.run(
            [
                "sjasmplus",
                "--nologo",
                "--dirbol",
                "--raw=" + str(tmp / "k.bin"),
                str(tmp / "k.asm"),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        memory = bytearray(65536)
        code = (tmp / "k.bin").read_bytes()
        memory[0x8000 : 0x8000 + len(code)] = code
        for address, value in setup.items():
            memory[address : address + len(value)] = value
        (tmp / "in.bin").write_bytes(memory)
        result = subprocess.run(
            [
                "z88dk-ticks",
                "-pc",
                "8000",
                "-start",
                "8000",
                "-end",
                "0000",
                "-counter",
                "1000000",
                "-output",
                str(tmp / "out.bin"),
                str(tmp / "in.bin"),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return (tmp / "out.bin").read_bytes()[:65536]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    root = parser.parse_args().root
    import sys

    sys.path.insert(0, str(root / "tools"))
    import bpe_build
    import bpe_compress

    def text(path: str) -> str:
        return (root / path).read_text(encoding="latin-1").replace("\r\n", "\n")

    # Glyph bytes: spectalk comes from bpe_build.py, bow from src/font_alt.bin.
    size = 288 + 3 * len(CODES)
    assert bpe_build.SPANISH_GLYPHS_PACKED == packed("spectalk"), (
        "spectalk glyphs differ from the approved art"
    )
    assert bpe_build.SOURCE_FONT_SIZE == 288 and bpe_build.FONT_PACKED_SIZE == size
    bow = (root / "src/font_alt.bin").read_bytes()
    assert len(bow) == size and bow[288:] == packed("bow"), (
        "bow glyphs differ from the approved art"
    )

    # Glyph codes end where BPE tokens begin; RAM, DAT and loader agree on sizes.
    token = bpe_compress.TOKEN_START
    assert token == FIRST_CODE + len(CODES) and token + bpe_compress.MAX_TOKENS <= 256
    bootstrap = size + bpe_build.THEME_RAW_SIZE + 2 * bpe_compress.MAX_TOKENS
    assert f"#define DAT_BOOTSTRAP_SIZE {bootstrap}\n" in text(
        "include/spectalk_contract.h"
    )
    assert re.search(rf"^#define FONT_SIZE {size}\b", text("src/font_load.c"), re.M)
    rendering = text("asm/spectalk_asm/30_rendering.asm")
    assert re.search(rf"^font64_packed:\n    defs {size}\b", rendering, re.M)
    assert f"ld c, 0x{token:02X}" in between(rendering, "_bpe_validate:", "bv_entry:")
    output = text("asm/spectalk_asm/50_main_output.asm")
    assert re.search(
        rf"cp 0x{token:02X}\n    jp nc, puts_high\b",
        between(output, "puts_opt_dispatch:", "puts_opt_emit:"),
    )
    # puts_high (714e084) sends constant/catalog tokens on to the expander.
    assert "jp nz, puts_bpe_expand" in between(output, "puts_high:", "puts_high_token:")
    assert not re.search(
        r"^\s+(jp|jr|ret)\b", between(output, "puts_high_token:", "puts_bpe_expand:"), re.M
    )
    expand = between(output, "puts_bpe_expand:", "puts_bpe_overflow_depth:")
    assert (
        f"cp 0x{token + bpe_compress.MAX_TOKENS:02X}\n" in expand
        and f"sub 0x{token:02X}\n" in expand
    )

    # The Ikkle notification bar has no accents: it folds the codes to plain
    # capitals (Ikkle index = char - 32); BPE-range bytes stay blank.
    blits = run_notif(rendering, bytes(range(FIRST_CODE, token)) + b"a\x87\xd0Z")
    assert blits == bytes(ord(c) - 32 for c in "NAEIOU?AZ"), blits

    # UTF-8, Latin-1 fallback, and a second pass (server notices and the
    # notification bar run _utf8_to_ascii twice) keep the display codes.
    lookup = text("asm/spectalk_asm/70_input_lookup.asm")
    code = {c: bytes((FIRST_CODE + i,)) for i, c in enumerate(CODES)}
    utf8 = "Ñ ñ á é í ó ú Á É Í Ó Ú ¿ ¡ ü ç".encode()
    expected = b" ".join(
        (
            code["Ñ"],
            b"\x7f",
            code["á"],
            code["é"],
            code["í"],
            code["ó"],
            code["ú"],
            b"A",
            b"E",
            b"I",
            b"O",
            b"U",
            code["¿"],
            b"!",
            b"u",
            b"c",
        )
    )
    latin1 = b"\xe1\xe9\xed\xf3\xfa\xd1\xf1 x"
    latin1_expected = b"".join(code[c] for c in "áéíóúÑ") + b"\x7f x"
    for passes in (1, 2):
        assert run_utf8(lookup, utf8, passes) == expected, passes
        assert run_utf8(lookup, latin1, passes) == latin1_expected, passes
    # Stray bytes: codes 128..134 pass through, other orphan continuations stay '?'.
    assert run_utf8(lookup, b"a\x80b\x87c", 1) == b"a\x80b?c"
    print("Spanish glyph contracts: OK (art, sizes, BPE base, UTF-8 two passes)")


if __name__ == "__main__":
    main()
