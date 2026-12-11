#!/usr/bin/env python3
"""Check font selection at startup and through !font in a linked image.

HOSTPYTHON tools/test_font_alt_cpu.py build/classic

The real cold config loader, the linked settings command and the resident
cmd_font() run. Only filesystem, UI and redraw calls are stubbed; the font read
returns a fixture, complete or one byte short.
"""

import argparse
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_autologin_cpu import UI_STUBS, overlay_entry, stub, target_kind
from test_search_optimization_cpu import command_table

FONT_SIZE = 309
CONFIG = 0x5000  # fixture config text
FONT = 0x5400  # fixture font bytes served by the read stub
LOG = 0x5600
SEEK, SEEKS, CLEARS, USAGES, ERRORS, MESSAGE = (
    LOG,
    LOG + 2,
    LOG + 3,
    LOG + 4,
    LOG + 5,
    LOG + 6,
)
NEW_ALT, CALLS = LOG + 8, LOG + 9  # cmd_font: value set by dispatch, then call order
STUBS = 0x300  # offset of the stub block from the probe origin


def prepare(symbols, memory, origin, font, config=""):
    """Return the image and stub block for one run; the read stub serves FONT."""
    sample = bytearray(memory)
    sample[symbols["_has_esxdos"]] = 1
    string(sample, CONFIG, config)
    sample[FONT : FONT + len(font)] = font
    sample[LOG : LOG + 32] = bytes(32)
    base = origin + STUBS
    stub(sample, symbols, UI_STUBS, base)  # first stub byte is RET
    for offset, names in (
        (0x08, ("_esx_fopen", "_dat_open")),
        (0x10, ("_esx_fseek_set", "_dat_fseek_set")),
        (0x20, ("_esx_fread", "_dat_fread")),
        (0x60, ("_esx_fclose",)),
        (0x68, ("_clear_main",)),
        (0x70, ("_ui_usage",)),
        (0x78, ("_ui_err",)),
        (0x80, ("_sys_puts_print",)),
    ):
        for name in names:
            if name in symbols:
                jump(sample, symbols[name], base + offset)
    return sample


def stub_block(symbols, origin, config, served):
    base = origin + STUBS
    handle, buf = symbols["_esx_handle"], symbols["_esx_buf"]
    count, result = symbols["_esx_count"], symbols["_esx_result"]
    return f"""\
    ret
    defs ${base + 0x08:04x}-$,0
    ld a,1
    ld ({handle}),a
    ret
    defs ${base + 0x10:04x}-$,0
    ld ({SEEK}),hl
    ld hl,{SEEKS}
    inc (hl)
    ld l,1
    ret
    defs ${base + 0x20:04x}-$,0
    ld hl,({count})
    ld de,{FONT_SIZE}
    or a
    sbc hl,de
    ld hl,{CONFIG}
    ld bc,{len(config)}
    jr nz,read_copy
    ld hl,{FONT}
    ld bc,{served}
read_copy:
    ld ({result}),bc
    ld de,({buf})
    ldir
    ret
    defs ${base + 0x60:04x}-$,0
    ld l,0
    ret
    defs ${base + 0x68:04x}-$,0
    ld hl,{CLEARS}
    inc (hl)
    ret
    defs ${base + 0x70:04x}-$,0
    ld hl,{USAGES}
    inc (hl)
    ret
    defs ${base + 0x78:04x}-$,0
    ld hl,{ERRORS}
    inc (hl)
    ret
    defs ${base + 0x80:04x}-$,0
    pop hl
    pop de
    pop bc
    push hl
    ld ({MESSAGE}),bc
    ret
"""


def startup(symbols, memory, folder, directory, cpu, config, font, served):
    origin = 0x4800 if target_kind(symbols) == "classic" else 0x4000
    sample = prepare(symbols, memory, origin, font, config)
    entry = overlay_entry(sample, folder, symbols, 8, 0)
    extra = stub_block(symbols, origin, config, served)
    out = execute(sample, f"call {entry}", extra, directory, cpu, origin=origin)
    assert out[symbols["_overlay_slot"]] == 1, "config was not loaded"
    abi(out)
    return out


def command(symbols, memory, folder, directory, cpu, args, initial, font, served):
    origin = 0x4000
    sample = prepare(symbols, memory, origin, font)
    sample[symbols["_font_alt"]] = initial
    sample[symbols["_config_dirty"]] = 7
    slot = symbols["_overlay_slot"]
    sample[slot] = 10
    string(sample, slot + 1, args)
    route = (2, 1) if target_kind(symbols) == "spectranext" else (9, 3)
    entry = overlay_entry(sample, folder, symbols, *route)
    extra = stub_block(symbols, origin, "", served)
    out = execute(sample, f"call {entry}", extra, directory, cpu, origin=origin)
    abi(out)
    return out


def resident(symbols, memory, directory, cpu, initial, new):
    """Run cmd_font() from the command table with its callees recorded."""
    rows, actions = command_table(symbols, memory)
    action = actions[rows.index((b"!", b"font", b""))]
    sample = bytearray(memory)
    sample[LOG : LOG + 32] = bytes(32)
    sample[NEW_ALT] = new
    sample[symbols["_font_alt"]] = initial
    sample[symbols["_force_status_redraw"]] = 0
    sample[symbols["_overlay_mode"]] = 0
    sample[symbols["_deferred_wrap_active"]] = 1
    for offset, name in (
        (0x00, "_deferred_wrap_step"),
        (0x10, "_user_cmd_dispatch"),
        (0x20, "_draw_banner"),
        (0x28, "_draw_status_bar_real"),
        (0x30, "_redraw_input_full"),
    ):
        jump(sample, symbols[name], 0x4000 + STUBS + offset)
    base = 0x4000 + STUBS
    extra = f"""\
    xor a
    ld ({symbols["_deferred_wrap_active"]}),a
    ld a,4
    jp record
    defs ${base + 0x10:04x}-$,0
    pop bc
    pop hl
    pop de
    pop de
    push bc
    ld a,({NEW_ALT})
    ld ({symbols["_font_alt"]}),a
    ld a,5
    jp record
    defs ${base + 0x20:04x}-$,0
    ld a,1
    jp record
    defs ${base + 0x28:04x}-$,0
    ld a,2
    jp record
    defs ${base + 0x30:04x}-$,0
    ld a,3
record:
    ld hl,({CALLS + 16})
    ld (hl),a
    inc hl
    ld ({CALLS + 16}),hl
    ret
"""
    out = execute(
        sample,
        f"ld hl,{CALLS}\nld ({CALLS + 16}),hl\nld hl,{CONFIG}\ncall {action}",
        extra,
        directory,
        cpu,
    )
    abi(out)
    end = int.from_bytes(out[CALLS + 16 : CALLS + 18], "little")
    return list(out[CALLS:end]), out[symbols["_force_status_redraw"]]


def check_startup(symbols, memory, folder, directory, cpu, default, alt, offset):
    font = symbols["_font64_packed"]
    fields = (symbols["_font_alt"], font, symbols["_theme_raw"])
    out = startup(symbols, memory, folder, directory, cpu, "font=BOW\n", alt, FONT_SIZE)
    assert out[fields[0]] == 1
    assert int.from_bytes(out[SEEK : SEEK + 2], "little") == offset
    assert bytes(out[font : font + FONT_SIZE]) == alt, "alternate font not installed"
    theme = fields[2]
    assert out[theme : theme + 100] == memory[theme : theme + 100], "font copy overran"
    out = startup(
        symbols, memory, folder, directory, cpu, "font=bow\n", alt, FONT_SIZE - 1
    )
    assert bytes(out[font : font + FONT_SIZE]) == default, "short read changed the font"
    assert out[fields[0]] == 0, "failed load must report the default in !config"
    for config in ("font=bow\nfont=spectalk\ntheme=2\n", "font=bows\n", "font=1\n"):
        out = startup(symbols, memory, folder, directory, cpu, config, alt, FONT_SIZE)
        assert out[fields[0]] == 0 and out[SEEKS] == 0, (config, "touched the DAT")
        assert bytes(out[font : font + FONT_SIZE]) == default


def check_command(symbols, memory, folder, directory, cpu, default, alt, offset):
    font = symbols["_font64_packed"]
    alt_flag, dirty = symbols["_font_alt"], symbols["_config_dirty"]

    def run(args, initial, served_font, served=FONT_SIZE):
        sample = bytearray(memory)
        current = alt if initial else default
        sample[font : font + FONT_SIZE] = current
        out = command(
            symbols, sample, folder, directory, cpu, args, initial, served_font, served
        )
        pointer = int.from_bytes(out[MESSAGE : MESSAGE + 2], "little")
        message = bytes(out[pointer:]).split(b"\0", 1)[0] if pointer else None
        return {
            "font": bytes(out[font : font + FONT_SIZE]),
            "alt": out[alt_flag],
            "dirty": out[dirty],
            "seek": int.from_bytes(out[SEEK : SEEK + 2], "little"),
            "seeks": out[SEEKS],
            "clears": out[CLEARS],
            "usages": out[USAGES],
            "errors": out[ERRORS],
            "message": message,
        }

    result = run("BOW", 0, alt)
    assert result == dict(
        font=alt,
        alt=1,
        dirty=1,
        seek=offset,
        seeks=1,
        clears=1,
        usages=0,
        errors=0,
        message=b"bow",
    ), result
    result = run("spectalk", 1, default)
    assert result == dict(
        font=default,
        alt=0,
        dirty=1,
        seek=0,
        seeks=1,
        clears=1,
        usages=0,
        errors=0,
        message=b"spectalk",
    ), result
    # A short read keeps the screen, the font and the saved choice.
    result = run("bow", 0, alt, FONT_SIZE - 1)
    assert result == dict(
        font=default,
        alt=0,
        dirty=7,
        seek=offset,
        seeks=1,
        clears=0,
        usages=0,
        errors=1,
        message=None,
    ), result
    # The current name reports it and keeps the chat.
    result = run("bow", 1, alt)
    assert result == dict(
        font=alt,
        alt=1,
        dirty=7,
        seek=0,
        seeks=0,
        clears=0,
        usages=0,
        errors=0,
        message=b"bow",
    ), result
    for args in ("", "abc", "bows", "1", "on"):
        result = run(args, 0, alt)
        assert result == dict(
            font=default,
            alt=0,
            dirty=7,
            seek=0,
            seeks=0,
            clears=0,
            usages=1,
            errors=0,
            message=None,
        ), (args, result)


def check_resident(symbols, memory, directory, cpu):
    assert resident(symbols, memory, directory, cpu, 0, 1) == ([4, 5, 1, 2, 3], 1)
    assert resident(symbols, memory, directory, cpu, 1, 0) == ([4, 5, 1, 2, 3], 1)
    assert resident(symbols, memory, directory, cpu, 1, 1) == ([4, 5], 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    symbols, memory = load(args.folder)
    cpu = "z80n" if "_next_uart_status" in symbols else "z80"
    alt = (Path(__file__).resolve().parents[1] / "src" / "font_alt.bin").read_bytes()
    dat = (args.folder / "SPECTALK.DAT").read_bytes()
    offset = dat.find(alt)
    assert len(alt) == FONT_SIZE and offset > 0 and dat.find(alt, offset + 1) < 0, (
        "DAT lacks one alternate font"
    )
    default = dat[:FONT_SIZE]
    assert default != alt
    font = symbols["_font64_packed"]
    memory[font : font + FONT_SIZE] = default
    with tempfile.TemporaryDirectory(prefix="font-alt-cpu-") as temporary:
        directory = Path(temporary)
        check_startup(
            symbols, memory, args.folder, directory, cpu, default, alt, offset
        )
        check_command(
            symbols, memory, args.folder, directory, cpu, default, alt, offset
        )
        check_resident(symbols, memory, directory, cpu)
    print(
        f"Font: DAT offset {offset}; startup and !font install a complete read and keep the "
        f"current font otherwise; bad names print usage; repaint only on change on "
        f"{target_kind(symbols)}; SP/IX/IY preserved"
    )


if __name__ == "__main__":
    main()
