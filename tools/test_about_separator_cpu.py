"""Check linked ABOUT open/close and subsequent modal screens on all targets.

HOSTPYTHON tools/test_about_separator_cpu.py BUILD_FOLDER
Requires matching resident, DAT, atlas and SPCTLK2.map (assemble with -m).
Storage and native Next sprite/Layer 2 I/O are stubbed; ULA rendering is real.
"""
import argparse
from pathlib import Path
import re
import tempfile

from gen_overlay_defs import parse_map
from test_audit_fixes_cpu import load, string
from test_autologin_cpu import overlay_entry, target_kind
from test_theme_cpu import ALTO, LEGACY, dat_layout, execute, fixture, resource_render, separator_row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    folder = parser.parse_args().folder
    symbols, memory = load(folder)
    overlay_symbols = parse_map(folder / "SPCTLK2.map")
    target = target_kind(symbols)
    cpu = "z80n" if target == "next" else "z80"
    dat = (folder / "SPECTALK.DAT").read_bytes()
    start, end = symbols["font_lut"], symbols.get("_bpe_dict_end", symbols["bpe_dict"] + 222)
    earth, _, wn_offset = dat_layout(symbols, dat)
    memory[start:end] = dat[:end - start]
    for name in ("_net_pump_rx", "_redraw_input_full", "_overlay_rx_release"):
        memory[symbols[name]] = 0xC9
    header = (Path(__file__).resolve().parents[1] / "overlay/whatsnew_data.h").read_text()
    size = int(re.search(r"#define WN_LOGO_PACKED_SIZE\s+(\d+)", header)[1])

    with tempfile.TemporaryDirectory(prefix="about-separator-") as temporary:
        directory = Path(temporary)
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            sample = fixture(memory, symbols, record, theme)
            entry = overlay_entry(sample, folder, symbols, 0, 1)
            before = execute(sample, f"    call {symbols['_reapply_screen_attributes']}\n"
                             f"    call {entry}", directory, cpu)
            banner = before
            expected = separator_row(symbols, theme)

            def check(screen, stage):
                assert screen[0x4040:0x4060] == expected, (target, theme, stage, "y=16")
                assert screen[0x4720:0x4740] == banner[0x4720:0x4740], (target, theme, stage, "y=15")
                assert screen[0x5800:0x5860] == banner[0x5800:0x5860], (target, theme, stage, "banner attributes")

            check(before, "banner")
            closed = about_closed = before
            # Themes 2 and 4 open the wire globe outside Next (test_wire_about_cpu).
            for _ in range(2 if target == "next" or theme in (1, 3) else 0):
                sample = bytearray(before)
                if target == "next":
                    entry = overlay_entry(sample, folder, symbols, 1, 0)
                    for name in ("next_earth_open", "next_earth_close"):
                        sample[overlay_symbols[name]] = 0xC9
                    opened = execute(sample, f"    call {entry}", directory, cpu)
                else:
                    opened = resource_render(symbols, sample, dat[earth:earth + 1159],
                                             1, folder, directory, cpu)
                check(opened, "ABOUT open")
                about_closed = execute(bytearray(opened),
                                       f"    call {overlay_symbols['_about_close_ovl']}", directory, cpu)
                closed = execute(bytearray(about_closed),
                                 f"    call {symbols['_overlay_exit_full']}", directory, cpu)
                check(closed, "ABOUT close")
                before = closed

            # All other modal screens share this resident header.
            for title in ("Help", "Config", "Status", "Bookmarks", "INBOX", ""):
                sample = bytearray(closed)
                string(sample, 0x1900, title)
                result = execute(sample, f"    ld hl,$1900\n    call {symbols['_overlay_header']}", directory, cpu)
                check(result, title or "What's New header")
            # The N-key transition closes ABOUT before loading What's New.
            result = resource_render(symbols, bytearray(about_closed), dat[wn_offset:wn_offset + size],
                                     2, folder, directory, cpu)
            check(result, "ABOUT to What's New")
    print(f"{target}: four themes, ABOUT open/close/reopen, six modal headers and What's New PASS; HW PENDING")


if __name__ == "__main__":
    main()
