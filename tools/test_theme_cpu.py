#!/usr/bin/env python3
"""Check all four themes in fresh linked artifacts with sjasmplus/z88dk-ticks.

HOSTPYTHON tools/test_theme_cpu.py build/classic [--screenshots DIR]
Requires the matching map, TAP/resident image, DAT and packed OVL. Only unrelated
UI redraws and overlay release/dispatch are stubbed; no storage/network I/O runs.
Screenshots contain actual CPU-rendered pixels, including a 64-column/17-row proof.
"""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from test_audit_fixes_cpu import jump, load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_startup_config_cpu import run


def linked_machine(memory, target, stops, tail=b''):
    """CALL target at 0x1000 under the z80 module, with breakpoints on the return and on stops."""
    import z80
    done = 0x1003 + len(tail)
    memory[0x1000:done] = b'\xcd' + target.to_bytes(2, 'little') + tail
    machine = z80.Z80Machine()
    machine.set_memory_block(0, bytes(memory))
    machine.ix, machine.iy = 0x1234, 0x5678
    machine.iff1 = machine.iff2 = 0
    for address in (done, *stops):
        machine.set_breakpoint(address)
    return machine


def linked_run(machine, stops, on_stop, sp=0xFF58, tail=b'', ticks=10_000_000):
    """Run the CALL once; on_stop(machine, name, sp) returns True when it redirected PC itself.
    Asserts the SP/IX/IY/IFF contract on return."""
    machine.pc, machine.sp, machine.ticks_to_stop = 0x1000, sp, ticks
    while True:
        events = machine.run()
        assert not events & machine._TICKS_LIMIT_HIT, ('tick limit', hex(machine.pc))
        if not events & machine._BREAKPOINT_HIT:
            continue
        if machine.pc == 0x1003 + len(tail):
            break
        if not on_stop(machine, stops[machine.pc], machine.sp):
            machine.step_over_breakpoint()
    assert (machine.sp, machine.ix, machine.iy, machine.iff1, machine.iff2) == (
        0xFF58, 0x1234, 0x5678, 0, 0), ('ABI', machine.sp, machine.ix, machine.iy)
    return machine


LEGACY = tuple(bytes.fromhex(value) for value in (
    "473907464407292829070343454605423a3e3c004042567461",
    "44200444440444444404044404440444202020004040404040",
    "57280d0e0c0f3939390f0b0e0f0e0d0a2a2e2c014040404040",
))
ALTO = bytes.fromhex("38073838383838383838383838383807070747074040404040")
from bpe_build import NEXT_THEME1_INPUT  # noqa: E402
CHAT = (
    "20:41 marta> Buenas! Alguien por aqui con un Spectrum?",
    "      nico> +2A encendido, cinta lista y cafe servido.",
    "20:42 ignacio> Yo desde SpecTalkZX. Que tal se lee?",
    "      marta> Muy bien. Tiene aire de escritorio clasico.",
    "      nico> Ese titulo a rayas me recuerda al primer Mac.",
    "20:43 sara> Hola! Llego a tiempo para la partida?",
    "      ignacio> Claro. Hoy toca Manic Miner.",
    "20:44 marta> El salto de la pantalla 8 sigue ganandome.",
    "      nico> A mi me gana la primera, no os preocupeis.",
    "      sara> :D",
    "20:45 ignacio> He subido la captura al canal.",
    "      marta> Genial, la guardo para la proxima quedada.",
    "20:46 sara> Traigo un joystick. Quien pone el monitor?",
    "      nico> Yo! Y un cable que esta vez funciona.",
    "      ignacio> Perfecto. Sabado a las 18:00?",
    "20:47 marta> Hecho. Nos vemos en #retro!",
    "      sara> Hasta el sabado! :)",
)


def dat_layout(symbols, dat):
    """(Earth, Earth deltas, What's New logo) DAT offsets, laid out as tools/bpe_build.py does."""
    earth = symbols.get("_bpe_dict_end", symbols["bpe_dict"] + 222) - symbols["font_lut"]
    if "_cmd_dat_base" in symbols:  # message catalog and command tables follow the header
        earth = symbols["_cmd_dat_end"]
    if target_kind(symbols) == "next" and "_bpe_dict_end" in symbols:
        return earth, None, earth  # Native Next keeps Earth pixels in separate NEX banks.
    delta = (earth + 587 + 44 + 528 + 511) & ~511  # frame0, attr0, logo, then 512-byte aligned packets
    cursor = delta
    for _ in range(24):
        frame_len = int.from_bytes(dat[cursor:cursor + 2], 'little')
        if not 1 <= frame_len <= 508:
            return earth, delta, delta + 24 * 512  # published padded format
        attr_at = cursor + 2 + frame_len
        cursor = attr_at + 1 + dat[attr_at]
    return earth, delta, cursor


def execute(memory, body, directory, cpu, extra="", cycles=3000000):
    # Probes/stubs stay below paged overlays ($2000), leaving all ULA RAM usable.
    source, binary = directory / "probe.asm", directory / "probe.bin"
    source.write_text(f"""    org $1000
    di
    ld sp,$FF58
    ld ix,$1234
    ld iy,$5678
{body}
    ld ($1800),sp
    ld ($1802),ix
    ld ($1804),iy
    ld a,$A5
    ld ($1806),a
    jp 0
    defs $1400-$,0
{extra}
""")
    assembled = subprocess.run(["sjasmplus", "--nologo", "--dirbol", "--raw=" + str(binary), str(source)],
                               capture_output=True, text=True, timeout=30)
    assert assembled.returncode == 0, assembled.stdout + assembled.stderr
    code = binary.read_bytes()
    assert len(code) <= 0x800, "probe overlaps results/strings"
    memory[0x1000:0x1000 + len(code)] = code
    memory[0x1800:0x1900] = bytes(0x100)
    result = run(memory, 0x1000, 0, directory, cpu, cycles)
    assert result[0x1800:0x1807] == bytes.fromhex("58ff34127856a5"), "probe failed to finish or changed SP/IX/IY"
    return result


def set_live_palette(memory, symbols, record):
    address = symbols["_theme_attrs"]
    if address != symbols["_theme_raw"]:
        memory[address:address + 20] = record[:20]
        return
    # Set up the same permutation as the real selector, keeping all four
    # originals intact for subsequent apply_theme() calls in this fixture.
    where = next(address + i * 25 for i in range(4)
                 if memory[address + i * 25 + 20] == record[20])
    live = memory[address:address + 25]
    memory[where:where + 25], memory[address:address + 25] = live, record


def fixture(memory, symbols, record, theme):
    sample = bytearray(memory)
    sample[0x4000:0x5800] = bytes(6144)
    sample[0x5800:0x5B00] = bytes([0xA5]) * 768
    set_live_palette(sample, symbols, record)
    sample[symbols["_current_theme"]] = theme
    return sample


def rows(record, theme):
    top, bottom = ((record[0], record[0]) if theme == 4 else
                   (record[0] | 0x40, record[0] & 0xBF))
    return bytes([top]) * 32 + bytes([bottom]) * 32 + bytes([record[5]]) * 608 + \
        bytes([record[1]]) * 32 + bytes([record[7]]) * 64


def pixel_address(x, y):
    return ((y & 0xC0) << 5) | ((y & 7) << 8) | ((y & 0x38) << 2) | (x >> 3)


def put_pixel(bitmap, x, y, bit=1):
    address, mask = pixel_address(x, y), 1 << (7 - (x & 7))
    bitmap[address] = (bitmap[address] | mask) if bit else (bitmap[address] & ~mask)


def text(bitmap, dat, value, x, y, scale=1, *, font_offset):
    for ch in value:
        start = font_offset + (ord(ch) - 32) * 3
        packed = dat[start:start + 3]
        assert len(packed) == 3
        for dy in range(6):
            bits = (packed[dy // 2] >> (4 if dy % 2 == 0 else 0)) & 15
            for dx in range(4):
                for yy in range(scale):
                    put_pixel(bitmap, x + dx, y + dy * scale + yy, (bits >> (3 - dx)) & 1)
        x += 4


def print_call(symbols, name, row, col, address, attr):
    return f"""    ld a,{attr}
    push af
    inc sp
    ld hl,{address}
    push hl
    ld hl,{row | col << 8}
    push hl
    call {symbols[name]}
"""


def attributes(symbols, memory, records, directory, cpu):
    for theme, record in enumerate(records, 1):
        sample = fixture(memory, symbols, record, theme)
        result = execute(sample, f"    call {symbols['_reapply_screen_attributes']}", directory, cpu)
        assert result[0x5800:0x5B00] == rows(record, theme), ("screen attributes", theme)
        assert result[0x4000:0x5800] == bytes(6144), ("attribute repaint wrote pixels", theme)
        assert result[symbols["_force_status_redraw"]] == 1
        for value in (theme,) if theme != 1 else (0, 1, 5, 255):
            sample = fixture(memory, symbols, record, value)
            for name in ("_draw_banner", "_draw_status_bar_real", "_redraw_input_full"):
                sample[symbols[name]] = 0xC9
            result = execute(sample, f"    call {symbols['_apply_theme']}", directory, cpu)
            assert result[symbols["_current_theme"]] == theme, ("theme clamp", value)
            assert result[symbols["_theme_attrs"]:symbols["_theme_attrs"] + 20] == record[:20]
            assert result[symbols["_nick_color_mode"]] == ((record[11] & 7) != (record[2] & 7))
            assert result[0x5800:0x5B00] == rows(record, theme), ("apply theme", value)
    print("DAT/apply/repaint: four records, invalid-ID clamp, mono nick policy and exact ULA attributes OK")


def headers(symbols, memory, dat, records, directory, cpu):
    font_offset = symbols.get("_font64_packed", symbols["font64_packed"]) - symbols["font_lut"]
    for theme, record in enumerate(records, 1):
        sample = fixture(memory, symbols, record, theme)
        string(sample, 0x1900, "AZ!")
        body = print_call(symbols, "_print_big_str", 7, 1, 0x1900, record[0])
        result = execute(sample, body, directory, cpu)
        expected = bytearray(6144)
        text(expected, dat, "AZ!", 4, 58, 2, font_offset=font_offset)
        assert result[0x4000:0x5800] == expected, ("big glyph bitmap/parity", theme)
        top, bottom = (record[0], record[0]) if theme == 4 else (record[0] | 64, record[0] & 191)
        attrs = bytearray([0xA5]) * 768
        attrs[7 * 32:7 * 32 + 2] = bytes([top]) * 2
        attrs[8 * 32:8 * 32 + 2] = bytes([bottom]) * 2
        assert result[0x5800:0x5B00] == attrs, ("big glyph attributes", theme)

        sample = fixture(memory, symbols, record, theme)
        string(sample, 0x1900, "AZ!")
        result = execute(sample, f"    ld hl,$1900\n    call {symbols['_overlay_header']}\n    ld ($1808),hl", directory, cpu)
        assert result[0x1808:0x180A] == b"\6\0", ("overlay body start row", theme)
        expected = bytearray(6144)
        text(expected, dat, "AZ!", 4, 26, 2, font_offset=font_offset)
        for x in range(256):
            put_pixel(expected, x, 40)
        assert result[0x4000:0x5800] == expected, ("overlay header bitmap", theme)
        attrs = bytearray([0xA5]) * 768
        attrs[3 * 32:20 * 32] = bytes([record[5]]) * (17 * 32)
        attrs[3 * 32:4 * 32] = bytes([top]) * 32
        attrs[4 * 32:5 * 32] = bytes([bottom]) * 32
        attrs[5 * 32:6 * 32] = bytes([record[13]]) * 32
        assert result[0x5800:0x5B00] == attrs, ("overlay header attributes", theme)
    print("Big text/overlay headers: exact glyph pixels, both nibble parities; Alto BRIGHT=0, legacy BRIGHT split OK")


# BridgeZX badge: four 4-px bars on pixel rows 4..13 (the height of the e),
# one pixel left every two scanlines, black paper and one BRIGHT ink per cell.
BADGE_BARS = bytes(4) + bytes((0x0F, 0x0F, 0x1E, 0x1E, 0x3C, 0x3C, 0x78, 0x78, 0xF0, 0xF0)) + bytes(2)


def default_banner_reference(symbols, memory, record, banked=False):
    from PIL import Image

    root = Path(__file__).resolve().parents[1]
    logo = (root / "release/ula_banner.txt").read_text(encoding="ascii").split()
    assert len(logo) == 17 and all(len(row) == 112 for row in logo)
    bitmap = bytearray(6144)
    for y in range(16):
        for x in range(112):
            put_pixel(bitmap, x, y, logo[y][x] == "#")
    attrs = bytearray([record[0] | 64]) * 32 + bytearray([record[0] & 191]) * 32
    attrs[0:8] = bytes([0x07]) * 8
    attrs[8:14] = bytes([0x05]) * 6
    attrs[32:40] = bytes([0x47]) * 8
    attrs[40:46] = bytes([0x45]) * 6
    font = memory[symbols["_ikkle_packed"]:symbols["_ikkle_packed"] + 128]
    version = re.search(r'^#define VERSION "([^"]+)"', (root / "include/spectalk_contract.h").read_text(), re.M)[1]
    caption = "IRC Client for " + ("Spectranext" if target_kind(symbols) == "spectranext" else "ZX Spectrum")
    lower = "VERSION " + version + (" (128K)" if banked else "")
    assert 28 + max(len(caption), len(lower)) <= 54, "caption overlaps badge"
    for row, value, attr in ((0, caption, 0x07), (1, lower, 0x45)):
        for col, char in enumerate(value.upper(), 28):
            glyph = font[(ord(char) - 32) * 2:(ord(char) - 32) * 2 + 2]
            for dy in range(4):
                bits = glyph[dy // 2] >> (4 if dy % 2 == 0 else 0)
                for dx in range(4):
                    # The caption shares the x-height top (y=4), the version its baseline.
                    put_pixel(bitmap, col * 4 + dx, (4, 10)[row] + dy, bits >> (3 - dx) & 1)
            attrs[row * 32 + col // 2] = attr
    for y in range(16):
        for col in range(28, 32):
            bitmap[pixel_address(col * 8, y)] = BADGE_BARS[y]
    for x in range(256):
        put_pixel(bitmap, x, 16, x >= 112 or logo[16][x] == "#")
    for i in range(4):
        attrs[28 + i] = attrs[60 + i] = (record[21 + i] & 7) | 0x40
    return bitmap, attrs


def banner(symbols, memory, dat, records, folder, directory, cpu):
    font_offset = symbols.get("_font64_packed", symbols["font64_packed"]) - symbols["font_lut"]
    for theme, record in enumerate(records, 1):
        sample = fixture(memory, symbols, record, theme)
        sample[symbols["_overlay_rx_release"]] = 0xC9
        if "_ovl_bank_ok" in symbols:
            sample[symbols["_ovl_bank_ok"]] = 0
        entry = overlay_entry(sample, folder, symbols, 0, 1)
        result = execute(sample, f"    call {entry}", directory, cpu)
        if theme == 1:
            default = result
        if theme == 1 and target_kind(symbols) != "next":
            for banked in ((False, True) if "_ovl_bank_ok" in symbols else (False,)):
                variant = bytearray(sample)
                if "_ovl_bank_ok" in symbols:
                    variant[symbols["_ovl_bank_ok"]] = 255 if banked else 0
                rendered = execute(variant, f"    call {entry}", directory, cpu)
                expected, expected_attrs = default_banner_reference(
                    symbols, memory, record, banked and "_ovl_bank_ok" in symbols)
                assert rendered[0x4000:0x5800] == expected, ("default source logo, Ikkle captions, badge/separator/bounds", banked)
                assert rendered[0x5800:0x5840] == expected_attrs, ("default white/cyan split and caption/badge colours", banked)
                assert rendered[0x5840:0x5B00] == bytes([0xA5]) * 704, "default banner attribute overflow"
            continue
        if theme != 4:
            expected_attrs = bytearray([record[0] | 64]) * 32 + bytearray([record[0] & 191]) * 32
            # Native Next theme 1 shows its banner on Layer 2: rows 0..1 stay blank.
            layer2 = theme == 1 and target_kind(symbols) == "next"
            if layer2:
                assert not any(any(result[0x4000 + (line & 7) * 256 + (line >> 3) * 32:][:32])
                               for line in range(16)), "Next theme 1 ULA banner rows not blank"
            elif record[21] != 0x40:
                for i in range(4):
                    expected_attrs[28 + i] = expected_attrs[60 + i] = (record[21 + i] & 7) | 0x40
            assert result[0x5800:0x5840] == expected_attrs, ("all 64 legacy banner attributes/rainbow", theme)
            if "_ovl_bank_ok" not in symbols:
                continue  # only Classic 128K detects 128K paging and draws " (128K)"
            sample = fixture(memory, symbols, record, theme)
            sample[symbols["_overlay_rx_release"]] = 0xC9
            sample[symbols["_ovl_bank_ok"]] = 255
            banked = execute(sample, f"    call {overlay_entry(sample, folder, symbols, 0, 1)}", directory, cpu)
            for line in range(16):  # " (128K)" occupies columns 45..51 = bytes 22..25 of both banner rows
                base = 0x4000 + (line & 7) * 256 + (line >> 3) * 32
                assert banked[base:base + 22] == result[base:base + 22], ("128K suffix moved the subtitle", theme, line)
                assert banked[base + 26:base + 32] == result[base + 26:base + 32], ("128K suffix reached the badge", theme, line)
            assert banked[0x4000:0x5800] != result[0x4000:0x5800], ("128K suffix not drawn", theme)
            assert banked[0x5800:0x5B00] == result[0x5800:0x5B00], ("128K suffix changed attributes", theme)
            continue
        version = re.search(r'^#define VERSION "([^"]+)"', (Path(__file__).resolve().parents[1] / "include/spectalk_contract.h").read_text(), re.M)[1]
        title = "SPECTALKZX " + version
        x0 = (256 - 4 * len(title)) // 2
        expected = bytearray(6144)
        for y in range(2, 14, 2):
            for x in range(256):
                put_pixel(expected, x, y)
        for y in range(1, 15):
            for x in range(3, 18):
                put_pixel(expected, x, y, 0)
            for x in range(x0 - 5, x0 + 4 * len(title) + 5):
                put_pixel(expected, x, y, 0)
        for y in range(2, 13):
            for x in range(5, 16):
                if y in (2, 12) or x in (5, 15):
                    put_pixel(expected, x, y)
        text(expected, dat, title, x0, 2, 2, font_offset=font_offset)
        for x in range(256):
            put_pixel(expected, x, 15)
        assert result[0x4000:0x5800] == expected, "Alto banner differs from full-width stripe reference"
        assert result[0x5800:0x5840] == bytes([0x38]) * 64, "Alto banner changed BRIGHT/paper"
        assert result[0x5840:0x5B00] == bytes([0xA5]) * (768 - 64), "banner overflowed its attribute rows"
        alto = result
    print("Real SPCTLK1 banner: default 101-pixel source logo/Ikkle captions, white/cyan cells, badge, exact Alto stripes/title, bounds and conditional Classic 128K suffix OK")
    return alto, default


def separator_row(symbols, theme):
    """y=16 bytes after a banner: ULA theme 1 notches it for the p descender."""
    if theme == 4:
        return bytes(32)
    if theme == 1 and target_kind(symbols) != "next":
        return b"\xff\xf9\xcf" + b"\xff" * 29
    return b"\xff" * 32


def banner_transitions(symbols, memory, dat, records, folder, directory, cpu, alto):
    for theme, record in enumerate(records[:3], 1):
        sample = fixture(memory, symbols, record, theme)
        sample[symbols["_overlay_rx_release"]] = 0xC9
        entry = overlay_entry(sample, folder, symbols, 0, 1)
        previous = bytearray(execute(sample, f"    call {entry}", directory, cpu))
        assert previous[0x4040:0x4060] == separator_row(symbols, theme)
        previous[symbols["_current_theme"]] = 4
        set_live_palette(previous, symbols, records[3])
        result = execute(previous, f"    call {entry}", directory, cpu)
        assert result[0x4000:0x5800] == alto[0x4000:0x5800], ("stale separator after theme transition", theme)
    font_address = symbols.get("_font64_packed", symbols["font64_packed"])
    font_offset = font_address - symbols["font_lut"]
    alternate = (Path(__file__).resolve().parents[1] / "src/font_alt.bin").read_bytes()
    assert len(alternate) == 309
    for font_id, font in enumerate((dat[font_offset:font_offset + 309], alternate)):
        cold = {}
        for theme, record in enumerate(records, 1):
            sample = fixture(memory, symbols, record, theme)
            sample[font_address:font_address + 309] = font
            sample[symbols["_font_alt"]] = font_id
            if "_ovl_bank_ok" in symbols:
                sample[symbols["_ovl_bank_ok"]] = 0
            sample[symbols["_overlay_rx_release"]] = 0xC9
            entry = overlay_entry(sample, folder, symbols, 0, 1)
            cold[theme] = execute(sample, f"    call {entry}", directory, cpu)
        for other in (2, 3, 4):
            for before, after in ((1, other), (other, 1)):
                sample = bytearray(cold[before])
                sample[symbols["_current_theme"]] = after
                set_live_palette(sample, symbols, records[after - 1])
                result = execute(sample, f"    call {entry}", directory, cpu)
                assert result[0x4000:0x5B00] == cold[after][0x4000:0x5B00], (
                    "stale default header pixels/colours after transition", font_id, before, after)
        if target_kind(symbols) != "next":
            expected, attrs = default_banner_reference(symbols, memory, records[0])
            assert cold[1][0x4000:0x5800] == expected, ("default header depends on main font", font_id)
            assert cold[1][0x5800:0x5840] == attrs
    print("Theme transitions: 1/2/3 to Alto and default to/from every theme, both main fonts, exact cold pixels/colours without stale header OK")


def commands(symbols, memory, directory, cpu):
    for value in (None, "", "0", "5", "40", "04", "4x", "4 2", "4\t", "-1", "256", "1", "2", "3", "4", "4   "):
        for partial in (0, 7):
            sample = bytearray(memory)
            for name, target in (("_apply_theme", 0x1400), ("_overlay_exec", 0x1410), ("_ui_err", 0x1420)):
                jump(sample, symbols[name], target)
            sample[symbols["_connection_state"]] = 3
            sample[symbols["_current_theme"]] = 1
            sample[symbols["_config_dirty"]] = 0
            sample[symbols["_rx_overflow"]] = 0
            sample[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] = partial.to_bytes(2, "little")
            string(sample, 0x1900, value or "")
            valid = value is not None and re.fullmatch(r"[1-4] *", value) is not None
            result = execute(sample, f"    ld hl,{0x1900 if value is not None else 0}\n    call {symbols['_cmd_theme']}", directory, cpu, f"""    ld a,1
    ld ($1809),a
    ret
    defs $1410-$,0
    pop hl
    pop bc
    push hl
    ld a,1
    ld ($180A),a
    ret
    defs $1420-$,0
    ld a,1
    ld ($180B),a
    ret
""")
            if valid and partial and "_pending_theme" in symbols:
                assert result[symbols["_pending_theme"]] == int(value[0])
                assert result[symbols["_current_theme"]] == 1 and not result[symbols["_config_dirty"]]
                assert result[symbols["_rx_overflow"]] == 0 and not any(result[0x1809:0x180C])
                continue
            changed = valid and value[0] != "1"
            assert result[symbols["_current_theme"]] == (int(value[0]) if valid else 1), value
            assert result[symbols["_config_dirty"]] == changed, ("theme dirty", value)
            assert result[symbols["_rx_overflow"]] == bool(valid and partial), ("partial RX", value, partial)
            assert result[0x1809:0x180C] == bytes((changed, valid, not valid)), ("command dispatch", value)
    print("!theme: exact single digit 1..4, trailing spaces, invalid/null input, dirty/RX and same-theme paths OK")


SELECTOR_SHORT = ((0, "Server", 3), (1, "#retro", 1), (2, "ana", 7), (3, "#help", 13))
SELECTOR_FULL_ROW = ((0, "Server", 3), (1, "#libera", 1), (2, "#linux", 1),
                     (3, "#retrogaming", 1), (4, "#gentoo", 1), (5, "#spectranext", 1))


def selector_reference(font, channels, selected, first=0):
    labels = []
    for slot, name, flags in channels:
        marker = "!" if flags & 8 else "+" if flags & 4 else ""
        labels.append(marker + str(slot) + ":" + ("@" if slot and flags & 2 else "") + name.lstrip("#&"))
    first = min(first, selected)
    right_edge = 252 if selected == len(labels) - 1 else 244
    while first < selected and (12 if first else 4) + sum(4 * (len(label) + 1) for label in labels[first:selected + 1]) - 4 > right_edge:
        first += 1
    bitmap = bytearray(6144)

    def glyphs(value, x):
        for ch in value.upper():
            glyph = font[(ord(ch) - 32) * 2:(ord(ch) - 32) * 2 + 2]
            for y in range(4):
                bits = glyph[y // 2] >> (4 if y % 2 == 0 else 0)
                for dx in range(4):
                    put_pixel(bitmap, x + dx, 18 + y, (bits >> (3 - dx)) & 1)
            x += 4

    x = 12 if first else 4
    shown = []
    for index in range(first, len(labels)):
        end = x + 4 * len(labels[index])
        if end > (252 if index == len(labels) - 1 else 244):
            break
        glyphs(labels[index], x)
        if index == selected:
            span = x, end
        shown.append(index)
        x = end + 4
    assert selected in shown
    if first:
        glyphs("<", 4)
    if shown[-1] < len(labels) - 1:
        glyphs(">", 248)
    for y in range(17, 23):
        for x in range(span[0] - 1, span[1] + 1):
            bitmap[pixel_address(x, y)] ^= 1 << (7 - x % 8)
    return bitmap, first, shown, (span[0] // 4 % 2, span[1] // 4 % 2)


def selector(symbols, memory, dat, records, folder, directory, cpu):
    fixtures = (
        SELECTOR_SHORT,
        tuple((slot, "Server" if not slot else f"#c{slot}", 3 if not slot else 1) for slot in range(10)),
        tuple((slot, "Server" if not slot else f"ana{slot}", 3) for slot in range(10)),
        tuple((slot, "Server" if not slot else "#" + chr(96 + slot) * 20, 3 if not slot else 1) for slot in range(10)),
        tuple((slot, name, flags) for slot, (name, flags) in enumerate((
            ("Server", 3), ("#gentoo", 1), ("#spectalkzx", 1), ("#zx-spectrum", 1),
            ("#programacion-z80", 5), ("ana", 3), ("#retro", 1), ("#hardware", 9),
            ("#ay-music", 1), ("#libera-help", 1)))),
        ((0, "Server", 3), (3, "#odd", 1), (6, "p", 3), (9, "&even", 13)),
        # Rows around the old cutoff exercise the final label's reclaimed margin.
        ((0, "s" * 21, 1), (1, "#" + "c" * 20, 5), (2, "#abcdefgh", 5)),
        ((0, "s" * 21, 1), (1, "#" + "c" * 20, 5), (2, "#abcdefghi", 5)),
        SELECTOR_FULL_ROW,
        (*SELECTOR_FULL_ROW[:-1], (5, "spectranext", 3)),
    )
    font = memory[symbols["_ikkle_packed"]:symbols["_ikkle_packed"] + 128]
    assert font[64:66] == bytes.fromhex("4e4a"), "linked font lacks the approved person marker"
    parities, checks = set(), 0
    for theme, record in enumerate(records, 1):
        for case, channels in enumerate(fixtures if theme == 4 else fixtures[:1]):
            for selected in range(len(channels)):
                sample = fixture(memory, symbols, record, theme)
                for y in range(16, 24):
                    address = 0x4000 + pixel_address(0, y)
                    sample[address:address + 32] = bytes([0xA5]) * 32
                start = symbols["_channels"]
                sample[start:start + 10 * 32] = bytes(10 * 32)
                for slot, name, flags in channels:
                    string(sample, start + slot * 32, name)
                    sample[start + slot * 32 + 30] = flags
                sample[symbols["_sw_count"]] = 0
                sample[symbols["_sw_first"]] = 0
                sample[symbols["_sw_dirty"]] = 1
                sample[symbols["_current_channel_idx"]] = channels[selected][0]
                entry = overlay_entry(sample, folder, symbols, 5, 1)
                result = execute(sample, f"    call {entry}", directory, cpu)
                expected, first, shown, parity = selector_reference(font, channels, selected)
                parities.add(parity)
                assert result[0x4000:0x5800] == expected, ("Ikkle selector pixels/cursor/arrows/bounds", theme, case, selected)
                attrs = bytearray([0xA5]) * 768
                attrs[64:96] = bytes([0x39 if theme == 3 else record[1]]) * 32
                assert result[0x5800:0x5B00] == attrs, ("selector palette/bounds", theme, case, selected)
                assert result[symbols["_sw_count"]] == len(channels)
                assert result[symbols["_sw_sel"]] == selected
                assert result[symbols["_sw_first"]] == first
                assert result[symbols["_sw_dirty"]] == 0
                start = symbols["_search_pattern"]
                assert result[start:start + len(channels)] == bytes(slot for slot, _, _ in channels)
                assert result[start + 10:start + 10 + len(channels)] == bytes(flags for _, _, flags in channels)
                if theme == 4 and selected == 0 and case in (1, 2):
                    assert len(shown) == (10 if case == 1 else 7), "compact selector capacity regressed"
                if channels == SELECTOR_FULL_ROW:
                    assert first == 0 and len(shown) == 6, "six screenshot tabs must fit without arrows or scrolling"
                checks += 1
                if theme == 4 and case == 4 and selected == 9:
                    live = list(channels)
                    for action in ("left-wrap", "right-wrap", "mention", "part"):
                        changed = bytearray(result)
                        if action in ("left-wrap", "right-wrap"):
                            selected_live = 0 if action == "left-wrap" else 9
                            changed[symbols["_sw_sel"]] = selected_live
                            changed[symbols["_sw_dirty"]] = 2
                        elif action == "mention":
                            live[8] = (8, live[8][1], 13)
                            changed[symbols["_channels"] + 8 * 32 + 30] = 13
                            changed[symbols["_sw_dirty"]] = 2
                            selected_live = 9
                        else:
                            live.pop(2)
                            changed[symbols["_channels"] + 2 * 32 + 30] = 0
                            changed[symbols["_sw_dirty"]] = 3
                            selected_live = 8
                        previous_first = changed[symbols["_sw_first"]]
                        result = execute(changed, f"    call {entry}", directory, cpu)
                        expected_live, first_live, _, _ = selector_reference(font, live, selected_live, previous_first)
                        assert result[0x4000:0x5800] == expected_live, ("live selector redraw", action)
                        assert result[symbols["_sw_sel"]] == selected_live, ("selection lost", action)
                        assert result[symbols["_sw_first"]] == first_live
    assert len(parities) == 4, ("cursor did not cover all nibble parities", parities)
    print(f"{checks} real Ikkle selector cases: four palettes, all cursor parities, 10 windows, 21-character names, query marker, +/!, holes, overflow and exact bounds OK")


def selector_movement(symbols, memory, records, folder, directory, cpu, channels):
    font = memory[symbols["_ikkle_packed"]:symbols["_ikkle_packed"] + 128]
    for theme in (4, 1, 2, 3):
        record = records[theme - 1]
        sample = fixture(memory, symbols, record, theme)
        base = symbols["_channels"]
        sample[base:base + 320] = bytes(320)
        for slot, name, flags in channels:
            string(sample, base + slot * 32, name)
            sample[base + slot * 32 + 30] = flags
        sample[symbols["_current_channel_idx"]] = 0
        entry = overlay_entry(sample, folder, symbols, 5, 1)
        result = execute(sample, f"    call {symbols['_switcher_open']}\n    call {entry}", directory, cpu)
        for selected in (*range(1, len(channels)), 0, *range(len(channels) - 1, -1, -1)):
            changed = bytearray(result)
            changed[symbols["_sw_sel"]] = selected
            changed[symbols["_sw_dirty"]] = 2
            # Reaching either routine ends the probe early: cursor movement must not repaint text.
            for name in ("_clear_line", "_ikkle_draw"):
                jump(changed, symbols[name], 0)
            result = execute(changed, f"    call {entry}", directory, cpu)
            expected, first, _, _ = selector_reference(font, channels, selected)
            assert result[0x4000:0x5800] == expected, ("cursor-only bitmap", theme, selected)
            assert result[0x5800:0x5B00] == changed[0x5800:0x5B00], "cursor movement wrote attributes"
            assert result[0x5840:0x5860] == bytes([0x39 if theme == 3 else record[1]]) * 32, ("theme selector palette", theme)
            assert result[symbols["_sw_first"]] == first == 0
            assert result[symbols["_sw_dirty"]] == 0
            for name in ("_clear_line", "_ikkle_draw"):
                address = symbols[name]
                result = bytearray(result)
                result[address:address + 3] = memory[address:address + 3]
        closed = execute(bytearray(result), f"    call {symbols['_switcher_close']}", directory, cpu)
        assert closed[0x4040:0x4060] == separator_row(symbols, theme), ("switcher close y=16 rule", theme)
        result = execute(bytearray(result), f"    call {symbols['_switcher_close']}\n    call {symbols['_switcher_open']}\n    call {entry}", directory, cpu)
        expected, _, _, _ = selector_reference(font, channels, 0)
        if theme == 4:
            expected[pixel_address(0, 15):pixel_address(0, 15) + 32] = bytes([255]) * 32
        assert result[0x4000:0x5800] == expected, ("reopen reused an invalid cursor", theme)
    print(f"{8 * len(channels)} cursor-only moves: no clear/text calls, unchanged attributes, four theme palettes, wrap and close/reopen OK")


def selector_renames(symbols, memory, records, folder, directory, cpu):
    font = memory[symbols["_ikkle_packed"]:symbols["_ikkle_packed"] + 128]
    for theme, record in enumerate(records, 1):
        for kind in ("nick", "service"):
            channels = [(0, "Server", 3), (1, "ana", 7), (2, "#help", 1)]
            sample = fixture(memory, symbols, record, theme)
            base = symbols["_channels"]
            sample[base:base + 320] = bytes(320)
            for slot, name, flags in channels:
                string(sample, base + slot * 32, name)
                sample[base + slot * 32 + 30] = flags
            sample[symbols["_current_channel_idx"]] = 0
            sample[symbols["_draw_status_bar"]] = 0xC9
            sample[symbols["_channel_count"]] = len(channels)
            entry = overlay_entry(sample, folder, symbols, 5, 1)
            sample = bytearray(execute(sample, f"    call {symbols['_switcher_open']}\n    call {entry}", directory, cpu))
            sample[symbols["_sw_dirty"]] = 2
            if kind == "nick":
                string(sample, symbols["_irc_nick"], "me")
                for field, address, value in (("usr", 0x1900, "ana"), ("txt", 0x1920, "elena"), ("par", 0x1940, "")):
                    string(sample, address, value)
                    address_slot = symbols["_pkt_" + field]
                    sample[address_slot:address_slot + 2] = address.to_bytes(2, "little")
                call = f"    call {symbols['_h_nick']}"
                channels[1] = (1, "elena", 7)  # Already unread: flags alone cannot reveal the rename.
            else:
                string(sample, 0x1900, "NickServ")
                call = f"    ld hl,$1900\n    call {symbols['_add_query']}"
                channels[0] = (0, "NickServ", 3)
            changed = bytearray(execute(sample, call, directory, cpu))
            assert changed[symbols["_sw_dirty"]] == 1, ("name update lost layout dirtiness", theme, kind)
            changed[symbols["_sw_dirty"]] |= 2  # A same-frame arrow must preserve the invalidation.
            result = execute(changed, f"    call {entry}", directory, cpu)
            expected, _, _, _ = selector_reference(font, channels, 0)
            assert result[0x4000:0x5800] == expected, ("renamed selector label/cursor", theme, kind)
            assert result[0x5840:0x5860] == bytes([0x39 if theme == 3 else record[1]]) * 32
    print("8 live rename cases: real NICK/service paths invalidate labels even with unchanged flags; same-frame movement preserves the update")


def selector_cycle(symbols, memory, folder, directory, cpu):
    for count, selected in ((4, 2), (10, 0), (10, 9)):
        sample = bytearray(memory)
        start = symbols["_channels"]
        sample[start:start + 10 * 32] = bytes(10 * 32)
        for slot in range(count):
            name = "Server" if slot == 0 else (f"#channel{slot:02d}" if count == 10 else "ana" if slot == 2 else f"#chat{slot}")
            string(sample, start + slot * 32, name)
            sample[start + slot * 32 + 30] = 1 | (2 if count == 4 and slot == 2 else 0) | (8 if slot == 2 else 4 if slot == 3 else 0)
        sample[symbols["_current_channel_idx"]] = selected
        entry = overlay_entry(sample, folder, symbols, 5, 1)
        before = bytes(sample[0x4000:0x5B00])
        for _ in range(2):
            opened = execute(sample, f"    call {symbols['_switcher_open']}\n    call {entry}", directory, cpu)
            for y in (*range(16), *range(24, 192)):
                address = pixel_address(0, y)
                assert opened[0x4000 + address:0x4020 + address] == before[address:address + 32], "selector overwrote banner/chat/input"
            assert opened[0x5800:0x5840] == before[6144:6208]
            assert opened[0x5860:0x5B00] == before[6240:]
            for x in range(256):
                attr = opened[0x5820 + x // 8]
                bit = (opened[0x4720 + x // 8] >> (7 - x % 8)) & 1
                assert (attr & 7 if bit else (attr >> 3) & 7) == 0, "selector erased the black banner separator"
            assert opened[0x4040:0x4060] == bytes(32), "selector drew a duplicate separator at y=16"
            if count == 10 and selected == 9:
                assert opened[symbols['_sw_first']] > 0, "long selector did not scroll"
            redrawn = execute(bytearray(opened), f"    call {entry}", directory, cpu)
            assert redrawn[0x4000:0x5B00] == opened[0x4000:0x5B00], "selector repaint changed its pixels or attributes"
            sample = bytearray(execute(bytearray(opened), f"    call {symbols['_switcher_close']}", directory, cpu))
            assert sample[0x4000:0x5B00] == before, "closing selector did not restore the original screen"
        if count == 4:
            preview = opened
    print("Alto selector open/redraw/close: continuous black divider, scrolled tabs, unchanged banner/chat/input and exact restoration OK")
    return preview


def message_scroll(symbols, memory, records, directory, cpu):
    # ticks has no Next DMA device; model only its block transfer, as test_render_cpu does.
    for theme, record in enumerate(records, 1):
        for row, col, value, indent in ((3, 0, "spectalk hola", 0),
                                        (19, 0, "spectalk hola", 0),
                                        (19, 6, "spectalk hola", 6),
                                        (19, 7, "spectalk " + "x" * 56, 0),
                                        (19, 0, "x" * 64, 0),
                                        (19, 0, "spectalk " + "x" * 130, 6)):
            sample = fixture(memory, symbols, record, theme)
            sample[0x5800:0x5B00] = rows(record, theme)
            sample[symbols["_net_pump_rx"]] = 0xC9
            if cpu == "z80n":
                address = symbols["smz_copy16n"]
                sample[address:address + 3] = bytes.fromhex("edb0c9")
            highlighted = record[15] if theme == 4 else record[2] | 0x40
            for name, byte in (("_main_line", row), ("_main_col", col),
                               ("_current_attr", highlighted), ("_wrap_indent", indent),
                               ("_overlay_mode", 0), ("_pagination_active", 0)):
                sample[symbols[name]] = byte
            string(sample, 0x1900, value)
            body = f"    ld hl,$1900\n    call {symbols['_deferred_wrap_start']}\nscroll_message_step:\n    call {symbols['_deferred_wrap_step']}\n    ld a,({symbols['_deferred_wrap_active']})\n    or a\n    jr nz,scroll_message_step"
            result = execute(sample, body, directory, cpu, cycles=10000000)
            next_row = result[symbols["_main_line"]]
            for scan in range(8):
                address = 0x4000 + pixel_address(0, next_row * 8 + scan)
                assert result[address:address + 32] == bytes(32), ("message left pixels on its following empty row", theme, row, col, len(value))
            address = 0x5800 + next_row * 32
            assert result[address:address + 32] == bytes([record[5]]) * 32, ("highlight leaked to the following empty row", theme, row, col, len(value))
            assert result[symbols["_current_attr"]] == highlighted, "scroll changed the message's active colour"
            previous = 0x5800 + (next_row - 1) * 32
            assert highlighted in result[previous:previous + 32], "scroll removed the actual message highlight"
            assert result[0x5800:0x5860] == sample[0x5800:0x5860]
            assert result[0x5A80:0x5B00] == sample[0x5A80:0x5B00], "scroll changed notification/status/input attributes"
    print("Message completion/scroll: four themes, inverse mention preserved, short/full/wrapped rows, timestamp indent and odd-column path; following empty row uses chat background OK")


def context_markers(symbols, memory, records, directory, cpu):
    font = memory[symbols["_ikkle_packed"]:symbols["_ikkle_packed"] + 128]
    cases = ((0, "Server", 3, None), (1, "#gentoo", 1, 5),
             (2, "#libera", 1, 4), (3, "ana", 3, 5))
    for theme, record in enumerate(records, 1):
        for coloured in (0, 1):
            for slot, name, flags, hashed_ink in cases:
                sample = fixture(memory, symbols, record, theme)
                base = symbols["_channels"] + slot * 32
                string(sample, base, name)
                sample[base + 30] = flags
                sample[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = base.to_bytes(2, "little")
                for key, value in (("_current_channel_idx", slot), ("_nick_color_mode", coloured),
                                   ("_show_channel_separators", 1), ("_main_line", 8), ("_main_col", 0),
                                   ("_overlay_mode", 0), ("_pagination_active", 0), ("_deferred_wrap_active", 0),
                                   ("_channel_context_next_row", 0), ("_wrap_indent", 0),
                                   ("_time_hour", 12), ("_time_minute", 34)):
                    sample[symbols[key]] = value
                result = execute(sample, f"    call {symbols['_channel_context_banner']}", directory, cpu)
                label = (" " if not slot or flags & 2 else "") + name.replace("#", " ").replace("&", " ")
                col = 64 - len(label)
                ink = record[9] & 7 if not slot else hashed_ink if coloured else record[2] & 7
                divider = (record[5] & 0x38) | 0x40 | ink
                label_attr = 0x40 | ink << 3 | (0 if ink & 4 else 7)  # dark paper: white ink
                if theme == 4:
                    divider, label_attr = 0x38, 0x07
                attrs = bytearray([0xA5]) * 768
                attrs[8 * 32:9 * 32] = bytes([divider]) * (col // 2) + bytes([label_attr]) * (32 - col // 2)
                assert result[0x5800:0x5B00] == attrs, ("context marker palette/bounds", theme, coloured, name)
                expected = bytearray(6144)
                start, end = pixel_address(24, 68), pixel_address((col // 2) * 8, 68)
                expected[start:end] = bytes([255]) * (end - start)
                for x0, value in ((0, "12:34"), (col * 4, label)):
                    for index, char in enumerate(value.upper()):
                        glyph = font[(ord(char) - 32) * 2:(ord(char) - 32) * 2 + 2]
                        for dy in range(4):
                            bits = glyph[dy // 2] >> (4 if dy % 2 == 0 else 0)
                            for dx in range(4):
                                put_pixel(expected, x0 + index * 4 + dx, 66 + dy, bits >> (3 - dx) & 1)
                assert result[0x4000:0x5800] == expected, ("context marker bitmap/bounds", theme, coloured, name)
                assert result[symbols["_main_line"]] == result[symbols["_channel_context_next_row"]] == 9
    print("32 context markers: Alto white-on-black name with black-on-white timestamp/rule, legacy hash/fixed colours, server/query labels, exact pixels/attributes and ABI OK")


def bottom_fixture(symbols, memory, value, state=2, query=False):
    sample = bytearray(memory)
    assert len(value) <= 125
    start = symbols["_channels"]
    sample[start:start + 10 * 32] = bytes(10 * 32)
    for slot, name in enumerate(("Server", "ana" if query else "#retro", "#other")):
        string(sample, start + slot * 32, name)
        sample[start + slot * 32 + 30] = 1 | (2 if query and slot == 1 else 0)
    sample[start + 32 + 28:start + 32 + 30] = (18).to_bytes(2, "little")
    sample[symbols["_cur_chan_ptr"]:symbols["_cur_chan_ptr"] + 2] = (start + 32).to_bytes(2, "little")
    for name in ("_other_channel_activity", "_irc_is_away", "_buffer_pressure", "_ping_latency",
                 "_caps_lock_mode", "_cursor_shift_held", "_plf_pair_count", "_plf_start_byte", "_time_second"):
        sample[symbols[name]] = 0
    for name, value_byte in (("_current_channel_idx", 1), ("_channel_count", 3),
                             ("_time_hour", 20), ("_time_minute", 47), ("_connection_state", state),
                             ("_line_len", len(value)), ("_cursor_pos", len(value)),
                             ("_cursor_visible", 1), ("_force_status_redraw", 1)):
        sample[symbols[name]] = value_byte
    for name, value_string in (("_irc_nick", "ignacio"), ("_user_mode", ""), ("_network_name", "Libera"),
                               ("_irc_server", "irc.libera.chat"), ("_line_buffer", value)):
        string(sample, symbols[name], value_string)
    return sample


def bottom_reference(bitmap, attrs, dat, record, value, state=2, query=False, *, font_offset):
    for y in range(168, 192):
        for x in range(0, 256, 8):
            bitmap[pixel_address(x, y)] = 0
    status = "[ignacio] [1/2:" + ("@ana@Libera]" if query else "#retro@Libera] [18]")
    text(bitmap, dat, status.ljust(55) + "[20:47]", 0, 169, font_offset=font_offset)
    pattern = "003c7e7e7e7e3c00"
    # Byte 20 is Classic's record tag; identify palettes by their attributes.
    if record[:20] == ALTO[:20]:
        pattern = ("003c424242423c00", pattern, pattern)[min(state, 2)]
    elif record[:20] == LEGACY[1][:20] and state < 3:
        pattern = "003c425a5a423c00" if state else "0000001818000000"
    for y, byte in enumerate(bytes.fromhex(pattern), 168):
        bitmap[pixel_address(248, y)] = byte
    for row, line in ((22, ("@ " if query else "> ") + value[:62]), (23, value[62:])):
        text(bitmap, dat, line.ljust(64), 0, row * 8 + 1, font_offset=font_offset)
    cursor = len(value) + 2
    for x in range((cursor % 64) * 4, (cursor % 64) * 4 + 4):
        put_pixel(bitmap, x, (22 + cursor // 64) * 8 + 7)
    attrs[21 * 32:22 * 32] = bytes([record[1]]) * 31 + bytes([record[16 + min(state, 2)]])
    attrs[22 * 32:24 * 32] = bytes([record[6]]) * 64
    attrs[22 * 32] = record[8]


def bottoms(symbols, memory, dat, records, directory, cpu):
    font_offset = symbols.get("_font64_packed", symbols["font64_packed"]) - symbols["font_lut"]
    value = "Me apunto. Llevo el Spectrum y unas cintas. Quedamos a las 18:00 en el local."
    assert 62 < len(value) < 125
    for theme, record in enumerate(records, 1):
        for state in (0, 1, 2, 3):
            for query in (False, True):
                sample = bottom_fixture(symbols, fixture(memory, symbols, record, theme), value, state, query)
                result = execute(sample, f"    call {symbols['_draw_status_bar_real']}\n    call {symbols['_redraw_input_full']}", directory, cpu)
                expected, attrs = bytearray(6144), bytearray([0xA5]) * 768
                bottom_reference(expected, attrs, dat, record, value, state, query, font_offset=font_offset)
                assert result[0x4000:0x5800] == expected, ("real status/input text, wrapped cursor and bounds", theme, state, query)
                assert result[0x5800:0x5B00] == attrs, ("real status/input/LED palette", theme, state, query)
                assert result[symbols["_force_status_redraw"]] == 0
    print("Real status/input: legacy colour and Alto monochrome LEDs, channel/query prompts and second-row cursor; exact pixels/attributes OK")


def terminal_indicator(symbols, memory, dat, directory, cpu):
    offset = symbols["_theme_raw"] - symbols["font_lut"] + 25
    record = dat[offset:offset + 25]
    for state in range(4):
        sample = bottom_fixture(symbols, fixture(memory, symbols, record, 2), "hello", state)
        result = execute(sample, f"    call {symbols['_draw_status_bar_real']}", directory, cpu)
        assert result[0x5ABF] == 0x20, ("Terminal indicator must be black on green", state, result[0x5ABF])
        pattern = ("0000001818000000", "003c425a5a423c00", "003c425a5a423c00", "003c7e7e7e7e3c00")[state]
        assert bytes(result[0x50BF + i * 256] for i in range(8)) == bytes.fromhex(pattern), ("Terminal connection pattern", state)
    print("Terminal indicator: real status redraw uses black ink in all four connection states")


def indicators(symbols, memory, records, directory, cpu):
    solid, empty, away_icon, medium, small, pressure_icon = (bytes.fromhex(value) for value in (
        "003c7e7e7e7e3c00", "003c424242423c00", "003c4e4e4e4e3c00",
        "0000183c3c180000", "0000001818000000", "003c425a5a423c00",
    ))
    for theme, record in enumerate(records, 1):
        for state in (0, 1, 2, 3):
            for away, pressure, latency in ((0, 0, 0), (0, 0, 1), (0, 0, 2),
                                             (0, 1, 0), (1, 0, 0), (1, 1, 2)):
                sample = fixture(memory, symbols, record, theme)
                for name, value in (("_connection_state", state), ("_irc_is_away", away),
                                    ("_buffer_pressure", pressure), ("_ping_latency", latency)):
                    sample[symbols[name]] = value
                attr = record[16 + min(state, 2)]
                result = execute(sample, f"    ld l,{attr}\n    call {symbols['_draw_indicator']}", directory, cpu)
                if away:
                    expected = away_icon
                elif pressure:
                    expected = empty
                else:
                    expected = (solid, medium, small)[latency]
                if theme == 2 and state < 3:
                    expected = pressure_icon if state else small
                if theme == 4:
                    if state < 2:
                        expected = (empty, solid)[state]
                    elif pressure and not away:
                        expected = pressure_icon
                bitmap = bytearray(6144)
                for y, byte in enumerate(expected, 168):
                    bitmap[pixel_address(248, y)] = byte
                attrs = bytearray([0xA5]) * 768
                attrs[21 * 32 + 31] = attr
                assert result[0x4000:0x5800] == bitmap, ("indicator state/priority or pixel bounds", theme, state, away, pressure, latency)
                assert result[0x5800:0x5B00] == attrs, ("indicator colour or attribute bounds", theme, state)
    print("96 indicator cases: connection, away/pressure/latency priorities, exact 8x8 pixels, attributes and ABI OK")


def scene(symbols, memory, dat, lines, value, directory, cpu, record=ALTO, theme=4):
    assert len(lines) == 17 and all(len(line) <= 64 for line in lines)
    font_offset = symbols.get("_font64_packed", symbols["font64_packed"]) - symbols["font_lut"]
    sample = bottom_fixture(symbols, memory, value)
    sample[0x5800:0x5B00] = rows(record, theme)
    sample[0x5800:0x5840] = memory[0x5800:0x5840]
    body = ""
    expected, attrs = bytearray(memory[0x4000:0x5800]), bytearray(sample[0x5800:0x5B00])
    for row, line in enumerate(lines, 3):
        address = 0x1900 + (row - 3) * 65
        string(sample, address, line)
        body += print_call(symbols, "_print_str64", row, 0, address, record[5])
        text(expected, dat, line, 0, row * 8 + 1, font_offset=font_offset)
    assert address + len(line) < 0x2000, "scene strings overlap the paged overlay"
    body += f"    call {symbols['_draw_status_bar_real']}\n    call {symbols['_redraw_input_full']}"
    result = execute(sample, body, directory, cpu, cycles=10000000)
    bottom_reference(expected, attrs, dat, record, value, font_offset=font_offset)
    assert result[0x4000:0x5800] == expected, "CPU scene changed pixels outside expected chat/status/input glyphs"
    assert result[0x5800:0x5B00] == attrs, "CPU scene changed attributes"
    return result


def resource_render(symbols, sample, payload, atlas_id, folder, directory, cpu):
    atlas = (folder / "SPECTALK.OVL").read_bytes()
    size = int.from_bytes(atlas[10 + atlas_id * 4:12 + atlas_id * 4], "little")
    assert target_kind(symbols) == "classic" or 0x2000 + size <= 0x3000, "resource fixture would overlap overlay"
    assert 0 < len(payload) <= 0x1000
    sample[0x3000:0x3000 + len(payload)] = payload
    entry = overlay_entry(sample, folder, symbols, atlas_id, 0)
    native_next = target_kind(symbols) == "next"
    for name, address in ((("_dat_fread" if native_next else "_esx_fread"), 0x1400),
                          ("_dat_open", 0x1450),
                          (("_dat_fseek_set" if native_next else "_esx_fseek_set"), 0x1460),
                          ("_esx_fclose", 0x1480)):
        if name in symbols:
            jump(sample, symbols[name], address)
    sample[symbols["_overlay_rx_release"]] = 0xC9
    sample[symbols["_esx_handle"]] = 0
    # ABOUT seeks between its logo and globe; model the DAT position, not read order.
    earth = dat_layout(symbols, (folder / "SPECTALK.DAT").read_bytes())[0]
    seek = f"""    ld de,$3000-{earth}
    add hl,de
    ld ($1810),hl
""" if atlas_id == 1 else ""
    result = execute(sample, f"    ld hl,$3000\n    ld ($1810),hl\n    call {entry}", directory, cpu, f"""    ld hl,($1810)
    ld de,({symbols['_esx_buf']})
    ld bc,({symbols['_esx_count']})
    push bc
    ldir
    ld ($1810),hl
    pop bc
    ld ({symbols['_esx_result']}),bc
    ld hl,($1816)
    add hl,bc
    ld ($1816),hl
    ld a,($1812)
    inc a
    ld ($1812),a
    ret
    defs $1450-$,0
    ld a,1
    ld ({symbols['_esx_handle']}),a
    ret
    defs $1460-$,0
    ld ($1814),hl
{seek}
    ld hl,1
    ret
    defs $1480-$,0
    ld hl,1
    ret
""", cycles=10000000)
    assert int.from_bytes(result[0x1816:0x1818], "little") == len(payload), "initial resource read length changed"
    return result


def resources(symbols, memory, dat, records, folder, directory, cpu):
    root = Path(__file__).resolve().parents[1]
    header = (root / "overlay/whatsnew_data.h").read_text()
    defines = {m[1]: int(m[2]) for m in re.finditer(r"#define (WN_LOGO_(?:WB|H|PACKED_SIZE))\s+(\d+)", header)}
    width, height, size = (defines[name] for name in ("WN_LOGO_WB", "WN_LOGO_H", "WN_LOGO_PACKED_SIZE"))
    version = re.search(r'#define WN_VERSION "([^"]+)"', header)[1]
    changes = [line.strip() for line in (root / "release/changes.txt").read_text().splitlines() if line.strip()]
    earth, delta, wn_offset = dat_layout(symbols, dat)
    packed = dat[wn_offset:wn_offset + size]
    portrait, offset = [], 0
    for _ in range(height):
        mask = int.from_bytes(packed[offset:offset + 2], "little")
        offset += 2
        row = bytearray(width)
        for col in range(width):
            if mask & (1 << col):
                row[col] = packed[offset]
                offset += 1
        portrait.append(row)
    assert offset == size, "DAT portrait does not match its generated size/masks"
    for theme, record in enumerate(records, 1):
        result = resource_render(symbols, fixture(memory, symbols, record, theme), packed, 2, folder, directory, cpu)
        assert result[0x1812] == (size + 511) // 512
        assert int.from_bytes(result[0x1814:0x1816], "little") == wn_offset
        for y, expected in enumerate(portrait, 56):
            address = 0x4000 + pixel_address(8, y)
            assert result[address:address + width] == expected, ("What's New portrait pixels", theme, y)
        for row in range(7, 7 + (height + 7) // 8):
            assert result[0x5800 + row * 32 + 1:0x5800 + row * 32 + 1 + width] == bytes([record[2]]) * width
        final_start = 0x5800 + (6 + len(changes)) * 32 + width + 3
        final_cells = (len(changes[-1]) + 1) // 2
        assert result[final_start:final_start + final_cells] == bytes([record[2]]) * final_cells, ("What's New closing line", theme)
        col = 1  # left-aligned like the other overlay headers
        version_attr = record[2]
        for row, attr in ((3, version_attr if theme == 4 else version_attr | 64),
                          (4, version_attr if theme == 4 else version_attr & 191)):
            start, end = col // 2, (col + len(version) + 1) // 2
            assert result[0x5800 + row * 32 + start:0x5800 + row * 32 + end] == bytes([attr]) * (end - start)
        if theme == 4:
            attrs = bytearray([0xA5]) * 768
            attrs[3 * 32:21 * 32] = bytes([0x38]) * (18 * 32)
            assert result[0x5800:0x5B00] == attrs, "What's New header/text/tagline palette or portrait polarity changed"
    print("Real What's New initial render: DAT portrait pixels, all theme version attrs; theme palette on title/text/portrait, Alto inverse portrait38 OK")
    if target_kind(symbols) == "next":
        print("Native Next ABOUT art: not exercised (separate colour hardware renderer)")
        return
    # Themes 2 and 4 draw the wire globe (test_wire_about_cpu); only 1 and 3 reach the photo.
    reads = 3 if "_bpe_dict_end" in symbols else 4
    logo_offset = earth + 587 + 44
    for theme in (1, 3):
        result = resource_render(symbols, fixture(memory, symbols, records[theme - 1], theme),
                                 dat[earth:earth + 1159], 1, folder, directory, cpu)
        assert result[0x1812] == reads and int.from_bytes(result[0x1814:0x1816], "little") == delta
        assert result[0x426F:0x4271] == dat[earth:earth + 2], "ABOUT first globe span was not drawn from the actual DAT"
        for y in range(24):
            address = 0x4000 + pixel_address(40, 104 + y)
            assert result[address:address + 22] == dat[logo_offset + y * 22:logo_offset + (y + 1) * 22], ("ABOUT logo pixels changed", theme)
    print("Real Classic/Spectranext photo ABOUT initial render, themes 1 and 3: actual DAT frame/logo OK; animation and I/O not exercised")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    dat = (args.folder / "SPECTALK.DAT").read_bytes()
    theme_offset = symbols["_theme_raw"] - symbols["font_lut"]
    records = tuple(dat[theme_offset + i * 25:theme_offset + (i + 1) * 25] for i in range(4))
    expected = [*LEGACY, ALTO]
    if symbols["_theme_attrs"] == symbols["_theme_raw"]:
        expected = [record[:20] + bytes((0x40 | slot,)) + record[21:]
                    for slot, record in enumerate(expected)]
    if target_kind(symbols) == "next":
        # Next theme input rows: white on transparent blue glass (bpe_build.py).
        expected[0] = expected[0][:6] + NEXT_THEME1_INPUT + expected[0][9:]
    assert records == tuple(expected), "DAT theme palettes or monochrome LED records differ"
    start, end = symbols["font_lut"], symbols.get("_bpe_dict_end", symbols["bpe_dict"] + 222)
    assert end - start == (557 if "_bpe_dict_end" in symbols else 620), "font/theme/dictionary allocation changed"
    memory[start:end] = dat[:end - start]
    cpu = "z80n" if target_kind(symbols) == "next" else "z80"
    with tempfile.TemporaryDirectory(prefix="theme-cpu-") as temporary:
        directory = Path(temporary)
        attributes(symbols, memory, records, directory, cpu)
        headers(symbols, memory, dat, records, directory, cpu)
        alto, default = banner(symbols, memory, dat, records, args.folder, directory, cpu)
        banner_transitions(symbols, memory, dat, records, args.folder, directory, cpu, alto)
        commands(symbols, memory, directory, cpu)
        selector(symbols, memory, dat, records, args.folder, directory, cpu)
        for channels in (SELECTOR_SHORT, SELECTOR_FULL_ROW):
            selector_movement(symbols, memory, records, args.folder, directory, cpu, channels)
        selector_renames(symbols, memory, records, args.folder, directory, cpu)
        message_scroll(symbols, memory, records, directory, cpu)
        context_markers(symbols, memory, records, directory, cpu)
        bottoms(symbols, memory, dat, records, directory, cpu)
        indicators(symbols, memory, records, directory, cpu)
        terminal_indicator(symbols, memory, dat, directory, cpu)
        resources(symbols, memory, dat, records, args.folder, directory, cpu)
        readable = scene(symbols, alto, dat, CHAT, "Me apunto. Llevo el Spectrum y unas cintas.", directory, cpu)
        tabs = selector_cycle(symbols, readable, args.folder, directory, cpu)
        ruler = "1234567890" * 6 + "1234"
        proof = scene(symbols, alto, dat, (ruler,) * 17, "0123456789" * 12 + "ABCDE", directory, cpu)
        print("CPU scenes: readable 17-row chat and 64×17 proof, both with real status/input, last-column cursor and preserved banner")
        screens = [(4, "chat", readable), (4, "tabs", tabs), (4, "64x17", proof)]
        if args.screenshots and target_kind(symbols) != "next":
            default_readable = scene(symbols, default, dat, CHAT, "Me apunto. Llevo el Spectrum y unas cintas.",
                                     directory, cpu, records[0], 1)
            screens.append((1, "chat", default_readable))
    if args.screenshots:
        from screenshots.scr2png import pixels, png
        args.screenshots.mkdir(parents=True, exist_ok=True)
        for theme, label, screen in screens:
            name = args.screenshots / (target_kind(symbols) + f"-theme{theme}-cpu-" + label)
            scr = screen[0x4000:0x5B00]
            name.with_suffix(".scr").write_bytes(scr)
            image = pixels(scr)
            png(image, name.with_suffix(".png"), 256, 192, 0, 0)
            enlarged = [[row[x // 4] for x in range(1024)] for row in image for _ in range(4)]
            png(enlarged, name.with_name(name.name + "-4x.png"), 1024, 768, 0, 0)
    print("Theme CPU regressions PASS on " + target_kind(symbols) + " (HW PENDING)")


if __name__ == "__main__":
    main()
