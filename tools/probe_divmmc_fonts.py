#!/usr/bin/env python3
"""Compare current Classic rendering with recoverable divMMC font reads.

HOSTPYTHON tools/probe_divmmc_fonts.py [--softrom-root ../SoftROM-ZX]

Uses sjasmplus and z88dk-ticks. ticks sees a pre-mapped data image: its timings
include OUT instructions but do NOT prove mapping, contention or interrupts.
The optional SoftROM-ZX lab adapter runs the same candidate in ZEsarUX with
real esxDOS 0.8.9, stock NMI and a disposable FAT image. No application build,
DAT format, production startup or production renderer is changed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

from bpe_build import SOURCE_FONT_OFFSET
from test_render_cpu import section

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "build/divmmc-fonts"
SITES = ("bank_after_map", "bank_mid_copy", "bank_before_signature",
         "bank_signature_second", "bank_validated", "bank_before_unmap", "bank_return")
SIGNATURE = bytes.fromhex("c7 39 5d a6")
INPUTS = ("asm/spectalk_asm/10_core_helpers.asm", "asm/spectalk_asm/30_rendering.asm",
          "asm/spectalk_asm/40_text_numeric_screen.asm", "overlay/earth_about_render.asm",
          "src/SPECTALK.DAT", "tools/probes/divmmc_fonts.asm", "tools/probe_divmmc_fonts.py")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source(path):
    return (ROOT / path).read_text()


def replace_once(text, old, new):
    assert text.count(old) == 1, ("source contract changed", old)
    return text.replace(old, new, 1)


def kernels(banked):
    render = source(INPUTS[1])
    screen = source(INPUTS[2])
    core = source(INPUTS[0])
    glyph = section(render, "blank_glyph:", "; =============================================================================\n; GRAPHICS SYSTEM - FUNCTIONS")
    ikkle_data = section(render, "_ikkle_packed:", "_notif_clear:")
    # Keep the asset itself; trailing comments are harmless to the assembler.
    ikkle = section(render, "_notif_clear:", "; void put_char64_input_cached")
    pair = section(render, "plf_regs:", "; -----------------------------------------------------------------------------\n; void print_status")
    about = section(source(INPUTS[3]), "_earth_ikkle_draw:", "; C = attribute. Draws S_APPNAME")
    if banked:
        # unpack_glyph and _print_str64_char call packed_glyph_addr; the alias
        # sends both to the bank copy, which preserves DE like the original.
        glyph = glyph[:glyph.index("packed_glyph_addr:")] + "packed_glyph_addr equ bank_packed_left\n"
        pair = replace_once(pair, "    call packed_glyph_addr ; A still has char", "    call bank_packed_right ; A still has char")
        # All three Ikkle consumers calculate HL first, then fetch D/E.
        pattern = r"    ld d,\s*\(hl\)[^\n]*\n\s*inc hl\s*\n\s*ld e,\s*\(hl\)[^\n]*"
        ikkle, count = re.subn(pattern, "    call bank_ikkle", ikkle)
        assert count == 2
        about, count = re.subn(pattern, "    call bank_ikkle", about)
        assert count == 1
        ikkle_data = "ikkle_packed equ $2120\n_ikkle_packed equ ikkle_packed\n" + ikkle_data[ikkle_data.index("DEFC NOTIF_ROW_BASE"):]
    return (section(render, "_compute_screen_base:", "; ===")
            + section(core, "_l_mul32:", "    ret") + "    ret\n" + glyph
            + section(render, "p64_get_scr_base:", "_draw_alto_stripes:").replace("PUBLIC _draw_alto_stripes", "")
            + section(render, "dbc_add_col:", "_ikkle_packed:")
            + ikkle_data + ikkle + pair + about
            + section(screen, "fast_fill_32:", "; ===")
            + section(screen, "_scroll_main_zone:", "; =============================================================================\n; void main_newline"))


DEFINITIONS = """
font64_packed equ $7000
glyph_buffer equ $5BC0
plf_attr_val equ $5BD0
plf_y_val equ $5BD1
_plf_start_byte equ $7400
_plf_pair_count equ $7401
_g_ps64_y equ $7402
_g_ps64_col equ $7403
_g_ps64_attr equ $7404
_current_attr equ $7405
_current_theme equ $7406
_theme_attrs equ $7420
TA_MAIN_BG equ 5
cache_scr_base equ $5BBA
cache_atr_base equ $5BBC
cache_row_y equ $5BBE
bank_left equ $7480
bank_right equ $7483
bank_retries equ $7486
___sdcc_enter_ix:
    pop hl
    push ix
    ld ix,0
    add ix,sp
    jp (hl)
"""


def assemble(text, name):
    asm, binary, sym = (OUT / (name + suffix) for suffix in (".asm", ".bin", ".sym"))
    text = re.sub(r"(?m)^DEFC (\w+)\s*=", r"\1 equ", text).replace(" \\ ", "\n    ")
    asm.write_text(text)
    proc = subprocess.run(["sjasmplus", "--nologo", "--dirbol", "--raw=" + str(binary),
                           "--sym=" + str(sym), str(asm)], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    symbols = {m[1]: int(m[2], 16) for m in re.finditer(r"^(\S+): EQU 0x([0-9A-Fa-f]+)", sym.read_text(), re.M)}
    return binary.read_bytes(), symbols


def image(banked):
    code, symbols = assemble("    org $8000\n" + DEFINITIONS + kernels(banked)
                            + (source(INPUTS[5]) if banked else "")
                            + "\nprobe_failed:\n    jp $60F0\nprobe_code_end:\n", "bank" if banked else "ram")
    assert 0x8000 + len(code) < 0xC000
    mem = bytearray(65536)
    mem[0x8000:0x8000 + len(code)] = code
    mem[0x7000:0x7120] = (ROOT / INPUTS[4]).read_bytes()[SOURCE_FONT_OFFSET:SOURCE_FONT_OFFSET + 288]
    if banked:
        mem[0x2000:0x2120] = mem[0x7000:0x7120]
        mem[0x2200:0x2204] = SIGNATURE
    return mem, symbols, len(code)


def prepare(mem, body, theme=1, data=bytes(range(32, 128)), name="harness"):
    mem = bytearray(mem)
    mem[0x4000:0x5B00] = bytes((i * 37 ^ i >> 8 ^ 165) & 255 for i in range(6912))
    mem[0x7200:0x7200 + len(data) + 1] = data + b"\0"
    mem[0x7400:0x7490] = bytes(0x90)
    mem[0x7406] = theme
    mem[0x7425] = (7, 4, 15, 56)[theme - 1]
    mem[0x5BBE] = 0xFF
    harness, _ = assemble("""    org $6000
    di
    ld sp,$FF00
    ld ix,$1234
    ld iy,$5678
""" + body + """
    ld ($74A0),sp
    ld ($74A2),ix
    ld ($74A4),iy
    ld a,$A5
    ld ($74A6),a
    jp $60E0
    assert $ < $60E0
    defs $60E0-$
    jp $60E0
    defs $60F0-$
    jp $60E0
""", name)
    mem[0x6000:0x6000 + len(harness)] = harness
    return mem


def execute(mem, name):
    path, output = OUT / "input.bin", OUT / "output.bin"
    path.write_bytes(mem)
    proc = subprocess.run(["z88dk-ticks", "-pc", "6000", "-start", "6000", "-end", "60E0",
                           "-counter", "3000000", "-output", str(output), str(path)],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, (name, proc.stdout, proc.stderr)
    result = output.read_bytes()[:65536]
    assert len(result) == 65536
    return result, int(re.findall(r"\d+", proc.stdout)[-1])


def body_for(kind, sym, col=0, attr=0x47, ch=65, row=7):
    if kind in ("char", "big"):
        call = sym["_draw_big_char" if kind == "big" else "_print_str64_char"]
        return f"""    ld a,{row}
    ld ($7402),a
    ld a,{col}
    ld ($7403),a
    ld a,{attr}
    ld ($7404),a
    ld l,{ch}
    call {call}
"""
    if kind == "about":
        return f"    ld hl,$7200\n    ld de,{row * 256 + col}\n    ld c,{attr}\n    call {sym['_earth_ikkle_draw']}\n"
    if kind == "scroll":
        # The caller of the real internal scroll preserves IX/IY.
        return f"    push ix\n    push iy\n    call {sym['_scroll_main_zone']}\n    pop iy\n    pop ix\n"
    if kind == "line":
        return f"    ld a,{row}\n    ld de,$7200\n    ld c,{attr}\n    call {sym['plf_regs']}\n"
    if kind == "ikkle":
        args = bytes([row, col, 0, 0x72, attr])
        call = sym["_ikkle_draw"]
    else:
        args = bytes([col, 0, 0x72, attr])
        call = sym["_notif_draw"]
    return "".join(f"    ld a,{byte}\n    push af\n    inc sp\n" for byte in reversed(args)) + \
        f"    call {call}\n" + "    inc sp\n" * len(args)


def cpu_checks():
    ram, rs, rsize = image(False)
    bank, bs, bsize = image(True)
    ikkle = bytes(ram[rs["ikkle_packed"]:rs["ikkle_packed"] + 128])
    bank[0x2120:0x21A0] = ikkle
    # Poison original font RAM: the candidate must use the bank data.
    bank[0x7000:0x7120] = bytes([0xED]) * 288
    results = []
    cases = [(kind, theme, col, bytes(range(first, min(first + 32, 128))), 65)
             for kind in ("line", "ikkle", "notif", "about")
             for theme in range(1, 5) for col in (0, 1)
             for first in (32, 64, 96)]
    cases += [(kind, theme, col, b"", ch) for kind in ("char", "big")
              for theme in range(1, 5) for col in (0, 1) for ch in range(256)]
    cases += [(kind, 4, col, b"aZ \x01\x80\x7f~", 65)
              for kind in ("line", "ikkle", "notif", "about") for col in (0, 1, 62, 63, 64)]
    cases += [("scroll", theme, 0, b"", 65) for theme in range(1, 5)]
    for kind, theme, col, data, ch in cases:
        attr = (0x47, 0x04, 0x4F, 0x38)[theme - 1]
        before = prepare(ram, body_for(kind, rs, col, attr, ch), theme, data)
        candidate = prepare(bank, body_for(kind, bs, col, attr, ch), theme, data)
        baseline, rt = execute(before, "RAM")
        after, bt = execute(candidate, "bank")
        assert baseline[0x4000:0x5B00] == after[0x4000:0x5B00], (kind, theme, col, ch)
        assert baseline[0x74A0:0x74A7] == after[0x74A0:0x74A7] == bytes.fromhex("00ff34127856a5")
        results.append(dict(kind=kind, theme=theme, col=col, ch=ch, ram_t=rt, bank_t=bt))
    # Full nonblank row shows the hot-path cost without dilution by blank fill.
    costs = {}
    for kind in ("line", "ikkle", "notif", "about", "char", "big", "scroll"):
        cost = []
        for mem, sym in ((ram, rs), (bank, bs)):
            _, ticks = execute(prepare(mem, body_for(kind, sym), data=b"AZ" * 32), kind)
            cost.append(ticks)
        costs[kind] = dict(ram_t=cost[0], bank_t=cost[1], delta_t=cost[1] - cost[0])
    broken = bytearray(bank)
    broken[0x2200] ^= 1
    before = prepare(broken, body_for("char", bs))
    after, _ = execute(before, "bad signature")
    assert after[0x4000:0x5B00] == before[0x4000:0x5B00]
    assert after[0x7486] == 8 and after[0x74A6] != 0xA5
    report = dict(cases=len(results), costs=costs, baseline_kernel_bytes=rsize,
                  candidate_kernel_bytes=bsize, font_bytes=416, extra_scratch_bytes=6,
                  isolated_resident_saving=rsize + 288 - bsize - 7,
                  retry_instrumentation_code_bytes=6, retry_counter_bytes=1,
                  bad_signature="8 retries, no pixels published",
                  timing_scope="ticks, pre-mapped data, no contention/interrupts; harness included")
    (OUT / "cpu-cases.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(report, indent=2), flush=True)
    return report, ram, bank, rs, bs, ikkle


def firmware_checks(softrom, ram, bank, rs, bs, ikkle):
    # Reuse the lab already used to establish the NMI profile. Redirect ALL its
    # artifacts here; do not mutate the other repository or its build outputs.
    sys.path.insert(0, str(softrom / "tools"))
    import fat_fixture
    import verify
    from build import header, tap_block
    from verify_bank_recovery import nmi_roundtrip
    from verify_banks import bank_contents
    lab = OUT / "firmware"
    lab.mkdir(exist_ok=True)
    fat_fixture.BUILD = verify.BUILD = lab
    shutil.copyfile(softrom / "build/esxdos089.zip", lab / "esxdos089.zip")
    (lab / "SOFTROM.PAK").write_bytes(b"unused by this probe")
    font = bytes(ram[0x7000:0x7120]) + ikkle
    card, _ = fat_fixture.fixture(extra_files={"FONTS.BIN": font, "BANK.BIN": font, "OUT.BIN": b""})
    card_hash = sha(card.read_bytes())
    screen_init = """    xor a
    ld hl,$4000
    ld de,$4001
    ld bc,6143
    ld (hl),a
    ldir
    ld hl,$5800
    ld de,$5801
    ld bc,767
    ld (hl),$47
    ldir
"""

    def drawing(sym):
        return (screen_init
                + body_for("line", sym, row=4)
                + body_for("char", sym, col=1, row=6, attr=0x42)
                + body_for("big", sym, col=3, row=6, attr=0x44)
                + body_for("ikkle", sym, row=10, attr=0x46)
                + body_for("about", sym, row=12, attr=0x43)
                + body_for("notif", sym, attr=0x45)
                + body_for("scroll", sym))

    # The composite exceeds the small per-case harness; assemble it separately.
    refcode, _ = assemble("    org $6100\n    di\n    ld sp,$FF00\n" + drawing(rs)
                          + "    jp $60E0\n", "composite-ram")
    reference = prepare(ram, "", data=b"SpecTalkZX DIVMMC: fonts, colours, scroll")
    reference[0x6000:0x6003] = bytes.fromhex("c30061")
    reference[0x6100:0x6100 + len(refcode)] = refcode
    ref, _ = execute(reference, "composite reference")
    expected = bytes(ref[0x4000:0x5B00])
    boot, sym = assemble("""    org $6000
    di
    ld sp,$FF00
    im 1
    ld iy,$5C3A
    call read_fonts
    ld a,$8F
    out ($E3),a
    ld a,15
    ld ($3DF9),a
    ld hl,$7600
    ld de,$2000
    ld bc,416
    ldir
    ld hl,$39C7
    ld ($2200),hl
    ld hl,$A65D
    ld ($2202),hl
    xor a
    out ($E3),a
    ld hl,$7600
    ld de,$7601
    ld bc,415
    ld (hl),$ED
    ldir
cycle:
    di
    ld ix,$1234
    ld iy,$5678
    xor a
    ld ($7486),a
""" + drawing(bs) + """
    call read_fonts
done:
    jp cycle
read_fonts:
    ld ix,font_path
    ld a,'*'
    ld b,1
    rst 8
    db $9A
    jp c,failed
    ld (handle),a
    ld ix,$7600
    ld bc,416
    rst 8
    db $9D
    jp c,failed
    ld hl,416
    or a
    sbc hl,bc
    jp nz,failed
    ld a,(handle)
    rst 8
    db $9B
    jp c,failed
    ret
font_path: db '/FONTS.BIN',0
handle: db 0
failed: jp failed
    assert $ < $7000
""", "firmware-boot")
    # Use a separately linked failure target, not the ticks harness sentinel.
    candidate = prepare(bank, "", data=b"SpecTalkZX DIVMMC: fonts, colours, scroll")
    candidate[0x6000:0x6000 + len(boot)] = boot
    candidate[bs["probe_failed"]:bs["probe_failed"] + 3] = b"\xC3" + sym["failed"].to_bytes(2, "little")
    candidate[0x7000:0x71A0] = bytes([0xED]) * 416
    end = bs["probe_code_end"]
    code = bytes(candidate[0x6000:end])
    line = b'\xfd\xb0"24575":\xef""\xaf:\xf9\xc0\xb0"24576"\r'
    basic = struct.pack('>H', 10) + struct.pack('<H', len(line)) + line
    tape = lab / "FONTS.TAP"
    tape.write_bytes(tap_block(0, header(0, 'FONTSPROBE', len(basic), 10, len(basic)))
                     + tap_block(255, basic) + tap_block(0, header(3, 'PROBE', len(code), 0x6000, 32768))
                     + tap_block(255, code))
    emu = verify.Emulator(verify.DEFAULT_EMULATOR, card, "spectalk-fonts", True,
                          tape=tape, lifetime=240)
    events = []
    try:
        emu.cmd(f'set-breakpoint 2 PC={sym["failed"]}')
        original_rom = emu.peek(0, 16384)
        emu.stop_at(sym["done"])
        assert emu.peek(0x4000, 6912) == expected, "firmware baseline screen"
        assert emu.peek(0x7600, 416) == font, "SD reread after render"
        for route in ("bank_packed_left", "bank_ikkle", "_earth_ikkle_draw"):
            for site in SITES:
                emu.cmd("cpu-step")
                emu.stop_at(bs[route])
                emu.cmd("cpu-step")
                emu.stop_at(bs[site])
                before = bank_contents(emu)[15]
                event = nmi_roundtrip(emu, site)
                emu.stop_at(sym["done"])
                assert emu.peek(0x4000, 6912) == expected, (route, site, "pixels/colours")
                assert emu.peek(0x7600, 416) == font, (route, site, "esxDOS read")
                assert emu.peek(0, 16384) == original_rom, (route, site, "ROM mapping")
                assert emu.regs()["SP"] == 0xFF00
                after = bank_contents(emu)[15]
                assert after[:416] == font and after[0x200:0x204] == SIGNATURE
                assert all(a == b or 0x1DF0 <= i < 0x1E00 for i, (a, b) in enumerate(zip(before, after)))
                assert after[0x1DF9] == 15
                event.update(route=route, retries=emu.peek(0x7486, 1)[0])
                assert event["retries"] == int(site in SITES[:3])
                events.append(event)
                print(f"real firmware: {route}/{site} PASS retries={event['retries']}", flush=True)
        emu.capture("screen")
        assert any(event["retries"] for event in events)
        return dict(result="PASS", nmi_events=events, screen_sha256=sha(expected),
                    tap_sha256=sha(tape.read_bytes()), tap_bytes=tape.stat().st_size,
                    card_sha256=card_hash, fonts_loaded_from_sd=True,
                    post_nmi_sd_reads=len(events), production_application=False,
                    lab_inputs={name: sha((softrom / name).read_bytes()) for name in (
                        "tools/build.py", "tools/verify.py", "tools/fat_fixture.py",
                        "tools/verify_bank_recovery.py", "tools/verify_banks.py")},
                    firmware_sha256=sha((lab / "esxmmc089.rom").read_bytes()),
                    emulator_sha256=sha(verify.DEFAULT_EMULATOR.read_bytes()))
    finally:
        emu.close()
        assert sha(card.read_bytes()) == card_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--softrom-root", type=Path, help="reuse the existing SoftROM-ZX real-firmware lab")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    report, ram, bank, rs, bs, ikkle = cpu_checks()
    if args.softrom_root:
        report["firmware"] = firmware_checks(args.softrom_root.resolve(), ram, bank, rs, bs, ikkle)
    report["inputs"] = {path: sha((ROOT / path).read_bytes()) for path in INPUTS}
    report["base"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    (OUT / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
