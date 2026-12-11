"""Exercise real linked SPCTLK1 help against independently sourced help pages.

HOSTPYTHON tools/test_help_reload_cpu.py BUILD_FOLDER
Help stubs only DAT firmware I/O; header, text, footer and RX release are real.
Expected pages come from tracked text, without the index. Banner/theme and moved
SP7 commands use exact pixels, captured text or existing login transaction checks.
Requires matching resident, DAT and packed overlay atlas. No hardware I/O.
"""

import argparse
import json
import subprocess
from unittest.mock import patch
from pathlib import Path
import tempfile

from test_audit_fixes_cpu import jump, load, string
from test_autologin_cpu import (overlay_entry, target_kind, login_overlay,
                                login_pending_guard, login_validation)
from test_config_parse_perf_cpu import counter
from test_theme_cpu import ALTO, LEGACY, banner, execute, fixture, print_call


SCRIPT = 0x1C00
PAYLOAD = 0x3000
SEGMENT_SIZE = 512
assert PAYLOAD + 4 * SEGMENT_SIZE <= 0x4000
OPEN_FAIL = 2
SEEK_FAIL = 1


def install_io(memory, symbols, target, attempts, help_offset):
    """Script (segment, returned-prefix, failure) per help_load_segment attempt."""
    cursor = SCRIPT
    for segment, payload, failure in attempts:
        assert len(payload) <= SEGMENT_SIZE
        address = PAYLOAD + segment * SEGMENT_SIZE
        record = bytes((segment, failure)) + len(payload).to_bytes(2, "little")
        record += address.to_bytes(2, "little")
        memory[cursor:cursor + 6] = record
        cursor += 6
    names = (
        ("_dat_open", 0x1400),
        ("_dat_fseek_set" if target == "next" else "_esx_fseek_set", 0x1460),
        ("_dat_fread" if target == "next" else "_esx_fread", 0x1500),
        ("_esx_fclose", 0x1560),
    )
    for name, address in names:
        if name in symbols:
            jump(memory, symbols[name], address)
    slot = symbols["_overlay_slot"]
    extra = f"""    ld hl,($1810)
    ld de,{cursor}
    or a
    sbc hl,de
    jp nc,io_bad
    add hl,de
    ld ($1812),hl
    ld de,6
    add hl,de
    ld ($1810),hl
    ld hl,($1812)
    inc hl
    ld a,(hl)
    and {OPEN_FAIL}
    ld a,1
    jr z,io_open_ready
    xor a
io_open_ready:
    ld ({symbols['_esx_handle']}),a
    ret
    defs $1460-$,0
    ld de,{help_offset}
    or a
    sbc hl,de
    ld a,l
    or a
    jp nz,io_bad
    ld b,h
    ld hl,($1812)
    ld a,(hl)
    add a,a
    cp b
    jp nz,io_bad
    inc hl
    ld a,(hl)
    and {SEEK_FAIL}
    ld hl,0
    ret nz
    inc hl
    ret
    defs $1500-$,0
    ld hl,({symbols['_esx_buf']})
    ld de,{slot}
    or a
    sbc hl,de
    jp nz,io_bad
    ld hl,({symbols['_esx_count']})
    ld de,512
    or a
    sbc hl,de
    jp nz,io_bad
    ld hl,($1812)
    inc hl
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld ({symbols['_esx_result']}),bc
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld de,({symbols['_esx_buf']})
    ld a,b
    or c
    ret z
    ldir
    ret
    defs $1560-$,0
    xor a
    ld ({symbols['_esx_handle']}),a
    ld hl,$BEEF
    ld bc,$CAFE
    ld de,$DEAD
    ret
io_bad:
    ld a,1
    ld ($1815),a
    jp 0
"""
    return cursor, extra


def measured_execute(memory, body, directory, cpu, extra):
    timing = []

    def measured_run(sample, start, end, path, core, cycles):
        incoming, outgoing = path / "input.bin", path / "output.bin"
        incoming.write_bytes(sample)
        result = subprocess.run([
            "z88dk-ticks", "-m" + core, "-pc", f"{start:04x}", "-start", f"{start:04x}",
            "-end", f"{end:04x}", "-counter", str(cycles), "-output", str(outgoing), str(incoming),
        ], check=True, capture_output=True, text=True, timeout=30)
        timing.append(counter(result.stdout))
        return outgoing.read_bytes()

    with patch("test_theme_cpu.run", measured_run):
        result = execute(memory, body, directory, cpu, extra)
    return result, timing[0]


def expected_screen(memory, symbols, lines, page, mode, directory, cpu, pages):
    sample = bytearray(memory)
    sample[symbols["_overlay_mode"]] = mode
    title = f"Help {page + 1}/{pages}"
    string(sample, 0x1900, title)
    body = f"    ld hl,$1900\n    call {symbols['_overlay_header']}\n"
    address = 0x1920
    for row, line in enumerate(lines, 6):
        columns = line.split("\t", 1)
        for part, col, attr in ((columns[0], 2, 11 if len(columns) == 2 else 2),
                                *([(columns[1], 18, 2)] if len(columns) == 2 else [])):
            string(sample, address, part)
            body += print_call(symbols, "_print_str64", row, col, address,
                               sample[symbols["_theme_attrs"] + attr])
            address += len(part) + 1
    assert address < SCRIPT, "expected text overlaps I/O records"
    if page == 0:
        string(sample, address, "ANY KEY: NEXT / BREAK: EXIT")
        body += f"""    ld a,{sample[symbols['_theme_attrs'] + 9]}
    push af
    inc sp
    ld hl,{address}
    push hl
    call {symbols['_notif_center']}
    pop bc
    inc sp
"""
    return execute(sample, body, directory, cpu)


def help_fixture(memory, symbols, record, theme):
    sample = fixture(memory, symbols, record, theme)
    slot = symbols["_overlay_slot"]
    sample[slot:slot + 512] = bytes([0xA5]) * 512
    sample[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] = (77).to_bytes(2, "little")
    sample[symbols["_rx_overflow"]] = 1
    sample[symbols["_rb_head"]:symbols["_rb_head"] + 2] = (85).to_bytes(2, "little")
    sample[symbols["_rb_tail"]:symbols["_rb_tail"] + 2] = (17).to_bytes(2, "little")
    return sample


def check_release(result, symbols, target):
    assert result[symbols["_rx_pos"]:symbols["_rx_pos"] + 2] == b"\0\0", "RX scratch still owned"
    assert result[symbols["_rx_overflow"]] == 1, "RX resynchronization lost"
    expected = 17 if target == "next" else 85
    assert int.from_bytes(result[symbols["_rb_tail"]:symbols["_rb_tail"] + 2], "little") == expected, "RX queue ownership"


def other_entries(memory, symbols, dat, folder, directory, cpu, target):
    banner(symbols, memory, dat, (*LEGACY, ALTO), folder, directory, cpu)
    capture = """    push af
    push de
    ld de,($1810)
puts_loop:
    ld a,(hl)
    or a
    jr z,puts_done
    ld (de),a
    inc de
    inc hl
    jr puts_loop
puts_done:
    ld ($1810),de
    pop de
    pop af
    ret
    defs $1440-$,0
    push af
    push de
    ld de,($1810)
    ld a,l
    ld (de),a
    inc de
    ld ($1810),de
    pop de
    pop af
    ret
    defs $1460-$,0
    ld l,10
    jp $1440
    defs $1480-$,0
    call $1400
    jp $1460
"""
    cases = [(6, 2, empty, None) for empty in (False, True)]
    cases += [(0, 2, changed, name) for changed in (False, True) for name in range(1, 5)]
    names = ("Next" if target == "next" else "Default", "The Terminal", "The Commander", "Alto")
    for theme, record in enumerate((*LEGACY, ALTO), 1):
        for atlas_id, entry_id, flag, theme_id in cases:
            sample = help_fixture(memory, symbols, record, theme)
            entry = overlay_entry(sample, folder, symbols, atlas_id, entry_id)
            for name, address in (("_main_puts", 0x1400), ("_main_putc", 0x1440),
                                  ("_main_newline", 0x1460), ("_main_print", 0x1480)):
                jump(sample, symbols[name], address)
            if atlas_id == 6:
                start = symbols["_channels"]
                sample[start:start + 320] = bytes(320)
                sample[symbols["_current_channel_idx"]] = 1
                if not flag:
                    sample[start + 30] = 1
                    string(sample, start + 32, "#retro")
                    sample[start + 32 + 30] = 5
                    string(sample, start + 64, "alice")
                    sample[start + 64 + 30] = 15
                expected = b"Open windows: (none)\n" if flag else b"Open windows: 0:Server *1:+#retro 2:!@+alice\n"
            else:
                start = symbols["_search_pattern"]
                sample[start:start + 2] = bytes((flag, theme_id))
                sample[0x4060] = 0xFF
                sample[symbols["_main_line"]] = 12
                expected = (("Theme set to " if flag else "Already using ") + names[theme_id - 1] + "\n").encode()
            result = execute(sample, f"    ld hl,$1900\n    ld ($1810),hl\n    call {entry}", directory, cpu, capture)
            end = int.from_bytes(result[0x1810:0x1812], "little")
            assert result[0x1900:end] == expected, (target, theme, atlas_id, entry_id, flag, theme_id, result[0x1900:end], expected)
            if atlas_id == 0:
                assert result[0x4060] == (0 if flag else 0xFF)
                assert result[symbols["_main_line"]] == (3 if flag else 12)
            check_release(result, symbols, target)
    print(f"{target}: SP1 banner/theme and SP7 /channels markers/empty list PASS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--metrics", type=Path)
    parser.add_argument("--baseline", action="store_true", help="exercise old count/reload access")
    args = parser.parse_args()
    folder = args.folder
    symbols, memory = load(folder)
    target = target_kind(symbols)
    cpu = "z80n" if target == "next" else "z80"
    atlas = (folder / "SPECTALK.OVL").read_bytes()
    sp1_offset = int.from_bytes(atlas[8:10], "little")
    sp1_size = int.from_bytes(atlas[10:12], "little")
    assert target == "classic" or 0x2000 + sp1_size <= PAYLOAD, "fixture overlaps SP1"
    dat = (folder / "SPECTALK.DAT").read_bytes()
    source = (Path(__file__).resolve().parents[1] / "src/SPECTALK_HELP.txt").read_bytes()
    source_lines = source.decode("ascii").splitlines()
    pages = (source.count(b"\n") + 11) // 12
    help_offset = dat.index(source.splitlines()[0] + b"\n")
    segments = [dat[start:start + 512] for start in range(help_offset, len(dat), 512)]
    assert len(segments) <= 4
    # Locate logical lines in the shipped DAT independently of generated metadata.
    positions = []
    for segment, payload in enumerate(segments):
        offset = 0
        for line in payload.split(b"\0", 1)[0].splitlines(keepends=True):
            positions.append((segment, offset))
            offset += len(line)
    starts = positions[:source.count(b"\n"):12]
    assert len(starts) == pages
    index_bytes = b"".join((segment * 512 + offset).to_bytes(2, "little")
                           for segment, offset in starts)
    sp1 = atlas[sp1_offset:sp1_offset + sp1_size]
    table = sp1.find(index_bytes)
    if not args.baseline:
        assert table >= 0 and sp1.find(index_bytes, table + 1) < 0, "index fixture ambiguous"
    start = symbols["font_lut"]
    end = symbols.get("_bpe_dict_end", symbols["bpe_dict"] + 222)
    memory[start:end] = dat[:end - start]
    normal_reads = 0
    measurements = []
    error_cases = 0
    with tempfile.TemporaryDirectory(prefix="help-reload-") as temporary:
        directory = Path(temporary)
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            for requested in (*range(pages), 255):
                page = requested if requested < pages else 0
                segment, offset = starts[page]
                final_segment = positions[min(page * 12 + 11, len(positions) - 1)][0]
                attempts = [(n, segments[n], 0) for n in range(segment, final_segment + 1)]
                if not args.baseline and segment != len(segments) - 1:
                    attempts = [(len(segments) - 1, segments[-1], 0)] + attempts
                if args.baseline:
                    count = [(n, payload, 0) for n, payload in enumerate(segments)]
                    if len(segments) < 4:
                        count.append((len(segments), b"", 0))
                    attempts = count + attempts
                sample = help_fixture(memory, symbols, record, theme)
                for n, payload in enumerate(segments):
                    sample[PAYLOAD + n * 512:PAYLOAD + n * 512 + len(payload)] = payload
                entry = overlay_entry(sample, folder, symbols, 0, 0)
                sample[symbols["_help_page"]] = requested
                sample[symbols["_overlay_mode"]] = 1
                script_end, extra = install_io(sample, symbols, target, attempts, help_offset)
                result, ticks = measured_execute(sample, f"    ld hl,{SCRIPT}\n    ld ($1810),hl\n    call {entry}", directory, cpu, extra)
                measurements.append(dict(theme=theme, requested=requested, reads=len(attempts),
                                         requested_bytes=512 * len(attempts),
                                         returned_bytes=sum(len(payload) for _, payload, _ in attempts),
                                         cpu_tstates=ticks))
                context = (target, theme, requested)
                assert result[0x1815] == 0, (context, "unexpected DAT operation")
                assert int.from_bytes(result[0x1810:0x1812], "little") == script_end, (context, "read sequence")
                assert result[symbols["_help_page"]] == page, (context, "page recovery")
                expected = expected_screen(sample, symbols, source_lines[page * 12:(page + 1) * 12],
                                           page, 1, directory, cpu, pages)
                assert result[0x4000:0x5B00] == expected[0x4000:0x5B00], (context, "help pixels/attributes/footer")
                check_release(result, symbols, target)
                normal_reads += len(attempts)
        # The former count/reload oracle: preserve fresh-prefix line skipping.
        # Explicit expected sequences follow logical source lines, not table data.
        seg1_lines = segments[1].split(b"\0", 1)[0].decode("ascii").splitlines()
        rest_lines = b"".join(payload.split(b"\0", 1)[0] for payload in segments[1:]).decode("ascii").splitlines()
        offset = starts[1][1]
        cases = [
            ("one-byte", 1, 0, rest_lines[11:23], 1, [(1, segments[1], 0), (2, segments[2], 0)]),
            ("before-offset", offset - 1, 0, seg1_lines[:12], 1, [(1, segments[1], 0)]),
            ("at-offset", offset, 0, seg1_lines[:12], 1, [(1, segments[1], 0)]),
            ("after-offset", offset + 1, 0, [source_lines[12][:1]] + seg1_lines[:11], 1, [(1, segments[1], 0)]),
            ("empty", 0, 0, source_lines[:12], 0, [(0, segments[0], 0)]),
            ("fallback-empty", 0, 0, [], 0, [(0, b"", 0)]),
            ("fallback-seek-failure", 0, SEEK_FAIL, [], 0, [(0, b"", SEEK_FAIL)]),
            ("seek-failure", 0, SEEK_FAIL, source_lines[:12], 0, [(0, segments[0], 0)]),
            ("truncated-following", 1, 0, source_lines[:12], 0, [(1, b"", 0), (0, segments[0], 0)]),
        ]
        if target != "next":
            cases.append(("open-failure", 0, OPEN_FAIL, source_lines[:12], 0, [(0, segments[0], 0)]))
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            for label, extent, failure, lines, page, recovery in cases:
                sample = help_fixture(memory, symbols, record, theme)
                for n, payload in enumerate(segments):
                    sample[PAYLOAD + n * 512:PAYLOAD + n * 512 + len(payload)] = payload
                entry = overlay_entry(sample, folder, symbols, 0, 0)
                sample[symbols["_help_page"]] = 1
                sample[symbols["_overlay_mode"]] = 1
                attempts = [(0, segments[0][:extent], failure)] + recovery
                count = [(n, payload, 0) for n, payload in enumerate(segments)]
                attempts = count + attempts if args.baseline else [(len(segments) - 1, segments[-1], 0)] + attempts[:1] + count + attempts
                script_end, extra = install_io(sample, symbols, target, attempts, help_offset)
                result = execute(sample, f"    ld hl,{SCRIPT}\n    ld ($1810),hl\n    call {entry}", directory, cpu, extra)
                context = (target, theme, label)
                assert result[0x1815] == 0, (context, "unexpected DAT operation")
                assert int.from_bytes(result[0x1810:0x1812], "little") == script_end, (context, "error recovery reads")
                assert result[symbols["_help_page"]] == page, (context, "recovery page")
                mode = 0 if failure else 1
                assert result[symbols["_overlay_mode"]] == mode, (context, "error mode")
                expected = expected_screen(sample, symbols, lines, page, mode, directory, cpu, pages)
                assert result[0x4000:0x5B00] == expected[0x4000:0x5B00], (context, "fresh-prefix recovery pixels")
                check_release(result, symbols, target)
                error_cases += 1
            for bad in (() if args.baseline else (1, 0xFFFF)):
                sample = help_fixture(memory, symbols, record, theme)
                for n, payload in enumerate(segments):
                    sample[PAYLOAD + n * 512:PAYLOAD + n * 512 + len(payload)] = payload
                entry = overlay_entry(sample, folder, symbols, 0, 0)
                base = symbols["_ring_buffer"] if target == "classic" else 0x2000
                sample[base + table + 2:base + table + 4] = bad.to_bytes(2, "little")
                sample[symbols["_help_page"]] = 1
                sample[symbols["_overlay_mode"]] = 1
                attempts = [(0, segments[0], 0)] * (2 if bad == 1 else 1)
                if bad == 1:
                    attempts = [(len(segments) - 1, segments[-1], 0)] + attempts
                script_end, extra = install_io(sample, symbols, target, attempts, help_offset)
                result = execute(sample, f"    ld hl,{SCRIPT}\n    ld ($1810),hl\n    call {entry}", directory, cpu, extra)
                assert result[0x1815] == 0, (target, theme, bad, "corrupt index reads")
                assert result[symbols["_help_page"]] == 0
                expected = expected_screen(sample, symbols, source_lines[:12], 0, 1, directory, cpu, pages)
                assert result[0x4000:0x5B00] == expected[0x4000:0x5B00], (target, theme, bad, "corrupt index pixels")
                check_release(result, symbols, target)
                error_cases += 1
        # Persistent truncation changes the original denominator; keep that UI.
        before = segments[0][:offset - 2]
        after = segments[0][:offset + 1]
        persistent = [
            ("empty-DAT", 1, [b""], 0, [], 1),
            ("truncated-before-page", 1, [before, b""], 1, before.decode("ascii").splitlines()[:12], 0),
            ("truncated-after-page", 1, [after, b""], 1, source_lines[:12], 0),
            ("truncated-last-page", pages - 1, segments[:3] + [segments[3][:1]], pages - 1, source_lines[:12], 0),
            ("missing-last-page", pages - 1, segments[:3] + [b""], pages - 1, source_lines[:12], 0),
            ("unvisited-short-tail", 0, segments[:3] + [segments[3][:1]], pages - 1, source_lines[:12], 0),
            ("unvisited-missing-tail", 0, segments[:3] + [b""], pages - 1, source_lines[:12], 0),
        ]
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            for label, requested, payloads, denominator, lines, page in persistent:
                sample = help_fixture(memory, symbols, record, theme)
                for n, payload in enumerate(segments):
                    sample[PAYLOAD + n * 512:PAYLOAD + n * 512 + len(payload)] = payload
                entry = overlay_entry(sample, folder, symbols, 0, 0)
                sample[symbols["_help_page"]] = requested
                sample[symbols["_overlay_mode"]] = 1
                count = [(n, payload, 0) for n, payload in enumerate(payloads)]
                attempts = count + ([(0, payloads[0], 0)] if denominator else [])
                if not args.baseline:
                    segment = len(segments) - 1
                    attempts = [(segment, payloads[segment] if segment < len(payloads) else b"", 0)] + attempts
                script_end, extra = install_io(sample, symbols, target, attempts, help_offset)
                result = execute(sample, f"    ld hl,{SCRIPT}\n    ld ($1810),hl\n    call {entry}", directory, cpu, extra)
                context = (target, theme, label)
                assert result[0x1815] == 0, (context, "persistent truncation reads")
                assert int.from_bytes(result[0x1810:0x1812], "little") == script_end, (context, "persistent recovery sequence")
                assert result[symbols["_help_page"]] == page, (context, "persistent recovery page")
                mode = 1 if denominator else 0
                assert result[symbols["_overlay_mode"]] == mode, (context, "persistent error mode")
                if denominator:
                    expected = expected_screen(sample, symbols, lines, page, mode, directory, cpu, denominator)
                else:
                    expected = sample
                assert result[0x4000:0x5B00] == expected[0x4000:0x5B00], (context, "persistent recovery pixels/denominator")
                if denominator:
                    check_release(result, symbols, target)
                else:
                    for name, size in (("_rx_pos", 2), ("_rx_overflow", 1), ("_rb_tail", 2)):
                        assert result[symbols[name]:symbols[name] + size] == sample[symbols[name]:symbols[name] + size], (context, "empty-path RX state", name)
                error_cases += 1
        # A later successful read must not erase an initially observed short tail.
        tail_cases = [("transient-tail-short", segments[-1][:1], 0),
                      ("transient-tail-EOF", b"", 0),
                      ("transient-tail-seek", b"", SEEK_FAIL)]
        if target != "next":
            tail_cases.append(("transient-tail-open", b"", OPEN_FAIL))
        for theme, record in enumerate((*LEGACY, ALTO), 1):
            for label, prefix, failure in tail_cases:
                for requested in (0, pages - 1):
                    sample = help_fixture(memory, symbols, record, theme)
                    for n, payload in enumerate(segments):
                        sample[PAYLOAD + n * 512:PAYLOAD + n * 512 + len(payload)] = payload
                    entry = overlay_entry(sample, folder, symbols, 0, 0)
                    sample[symbols["_help_page"]] = requested
                    sample[symbols["_overlay_mode"]] = 1
                    tail = (len(segments) - 1, prefix, failure)
                    count = [(n, payload, 0) for n, payload in enumerate(segments)]
                    attempts = count[:-1] + [tail] if args.baseline else [tail] + count
                    attempts += [(0, segments[0], 0)]
                    script_end, extra = install_io(sample, symbols, target, attempts, help_offset)
                    result = execute(sample, f"    ld hl,{SCRIPT}\n    ld ($1810),hl\n    call {entry}", directory, cpu, extra)
                    context = (target, theme, label, requested)
                    assert result[0x1815] == 0, (context, "transient tail reads")
                    assert int.from_bytes(result[0x1810:0x1812], "little") == script_end
                    assert result[symbols["_help_page"]] == 0, (context, "tail recovery page")
                    mode = 0 if failure else 1
                    assert result[symbols["_overlay_mode"]] == mode
                    expected = expected_screen(sample, symbols, source_lines[:12], 0, mode,
                                               directory, cpu, pages - 1)
                    assert result[0x4000:0x5B00] == expected[0x4000:0x5B00], (context, "transient tail pixels/denominator")
                    check_release(result, symbols, target)
                    error_cases += 1
        other_entries(memory, symbols, dat, folder, directory, cpu, target)
        for check in (login_overlay, login_pending_guard, login_validation):
            check(symbols, memory, folder, directory, cpu)
    if args.metrics:
        args.metrics.parent.mkdir(parents=True, exist_ok=True)
        args.metrics.write_text(json.dumps(dict(target=target, baseline=args.baseline,
                                               measurements=measurements), indent=2) + "\n")
    print(f"{target}: all {pages} pages, four themes, invalid-page reset, exact pixels and SP/IX/IY PASS; "
          f"{normal_reads} reads across four complete navigations + wrap; {error_cases} short/error/index cases PASS; HW PENDING")


if __name__ == "__main__":
    main()
