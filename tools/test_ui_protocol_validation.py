"""Focused host regressions for UI/protocol assembly safety contracts."""

from pathlib import Path
from bpe_compress import TOKEN_START as T, generate_dict_binary


ROOT = Path(__file__).resolve().parents[1]
PREFIX = b"+CIPSNTPTIME:"


def text(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def between(source: str, start: str, end: str) -> str:
    begin = source.index(start)
    return source[begin : source.index(end, begin)]


def main_print_uses_slow_path(data: bytes) -> bool:
    return len(data) > 64 or 10 in data or any(byte >= 0x80 for byte in data)


def names_tokens(data: bytes) -> list[bytes]:
    tokens = []
    pos = 0
    while pos < len(data):
        while pos < len(data) and data[pos] < 33:
            pos += 1
        start = pos
        while pos < len(data) and data[pos] >= 33:
            pos += 1
        if start != pos:
            tokens.append(data[start:pos])
    return tokens


def wrap_cut(data: bytes, column: int) -> int:
    available = 64 - column
    if len(data) <= available:
        return len(data)
    last_space = data.rfind(b" ", 0, available)
    return last_space if last_space > 0 else available


def parse_sntp(line: bytes) -> tuple[int, int, int] | None:
    if not line.startswith(PREFIX):
        return None
    payload = line[len(PREFIX) :]
    fields = payload.split()
    for pos, value in enumerate(fields):
        if len(value) != 8 or value[2:3] != b":" or value[5:6] != b":":
            continue
        digits = value[0:2] + value[3:5] + value[6:8]
        if any(byte < ord("0") or byte > ord("9") for byte in digits):
            continue
        hour, minute, second = (int(value[0:2]), int(value[3:5]), int(value[6:8]))
        if hour >= 24 or minute >= 60 or second >= 60:
            continue
        if pos + 1 < len(fields) and fields[pos + 1] == b"1970":
            continue
        return hour, minute, second
    return None


def irc_command(cmd: str, p1: str | None, p2: str | None) -> str:
    wire = cmd
    if p1:
        wire += " " + p1
    if p2 is not None:
        wire += " :" + p2
    return wire + "\r\n"


def valid_bpe_dictionary(dictionary: bytes) -> bool:
    if len(dictionary) != 74 * 2:
        return False
    token = T
    for pos in range(0, len(dictionary), 2):
        left, right = dictionary[pos : pos + 2]
        if not left or not right or left >= token or right >= token:
            return False
        token += 1
    return True


def expand_bpe(data: bytes, dictionary: bytes) -> bytes:
    assert len(dictionary) in (148, 222), "unexpected BPE dictionary layout"
    stride = len(dictionary) // 74
    if stride == 3:
        assert not any(dictionary[2::3]), "legacy BPE entry terminators must be NUL"
    output = bytearray()
    stack = [(byte, 0) for byte in reversed(data)]
    while stack:
        byte, depth = stack.pop()
        if byte < T:
            output.append(byte)
        elif byte < T + 74 and depth < 8:
            pos = (byte - T) * stride
            stack.extend(((dictionary[pos + 1], depth + 1), (dictionary[pos], depth + 1)))
        # Invalid high tokens are dropped, matching the display decoder.
    return bytes(output)


def behavior_regressions() -> None:
    for column in (0, 6):
        width = 64 - column
        exact = b"A " + b"B" * (width - 2)
        assert wrap_cut(exact, column) == width
        assert wrap_cut(exact[:-1], column) == width - 1
        assert wrap_cut(exact + b"C", column) == 1
        assert wrap_cut(b"A" * (width + 1), column) == width

    # The former fast scan accepted LF, so print_line64_fast blanked it and the
    # following text instead of letting main_puts perform an embedded newline.
    assert main_print_uses_slow_path(b"left\nright")
    assert not main_print_uses_slow_path(b"plain")

    # The former NAMES skip loop consumed only spaces; TAB repeatedly created
    # empty cells without advancing its input pointer.
    assert names_tokens(b"\t alice\x1fbob\r\n") == [b"alice", b"bob"]

    valid = PREFIX + b"Mon Sep 07 23:59:58 2026"
    assert parse_sntp(valid) == (23, 59, 58)
    clock_end = valid.index(b"23:59:58") + 8
    for end in range(clock_end):
        assert parse_sntp(valid[:end]) is None
    assert parse_sntp(valid[:clock_end]) == (23, 59, 58)
    for digit_pos in (0, 1, 3, 4, 6, 7):
        clock = bytearray(b"23:59:58")
        clock[digit_pos] = ord("X")
        assert parse_sntp(PREFIX + bytes(clock)) is None
    assert parse_sntp(PREFIX + b"24:00:00") is None
    assert parse_sntp(PREFIX + b"23:60:00") is None
    assert parse_sntp(PREFIX + b"23:59:60") is None
    assert parse_sntp(PREFIX + b"112:00:00") is None
    assert parse_sntp(PREFIX + b"12:00:00X") is None
    assert parse_sntp(PREFIX + b"Thu Jan 01 00:00:00 1970") is None
    assert parse_sntp(b"+CIPSNTXTIME:Mon Sep 07 23:59:58 2026") is None

    original = (7, 8, 9)
    parsed = parse_sntp(PREFIX + b"12:99:00")
    state = original
    if parsed is not None:
        state = parsed
    assert state == original

    assert irc_command("AWAY", None, None) == "AWAY\r\n"
    assert irc_command("TOPIC", "#zx", "") == "TOPIC #zx :\r\n"

    dictionary = b"AB" * 74
    assert valid_bpe_dictionary(dictionary)
    generated = generate_dict_binary([(65, 66), (T, 67)])
    assert len(generated) == 148 and valid_bpe_dictionary(generated)
    assert expand_bpe(bytes((T + 1,)), generated) == b"ABC"
    legacy = b"".join(generated[pos:pos + 2] + b"\0" for pos in range(0, 148, 2))
    assert len(legacy) == 222 and expand_bpe(bytes((T + 1,)), legacy) == b"ABC"
    assert not valid_bpe_dictionary(legacy), "production accepts only packed pairs"
    malformed_legacy = bytearray(legacy)
    malformed_legacy[2] = 1
    try:
        expand_bpe(bytes((T,)), malformed_legacy)
    except AssertionError:
        pass
    else:
        raise AssertionError("legacy BPE expansion accepted a non-NUL terminator")
    zero_operand = bytearray(dictionary)
    zero_operand[1] = 0
    assert not valid_bpe_dictionary(zero_operand)
    assert not valid_bpe_dictionary(dictionary[:-1])
    assert not valid_bpe_dictionary(dictionary + b"AB")
    cycle = bytearray(dictionary)
    cycle[0] = T
    assert not valid_bpe_dictionary(cycle)
    future_reference = bytearray(dictionary)
    future_reference[2] = T + 1
    assert not valid_bpe_dictionary(future_reference)
    assert expand_bpe(b"X" + bytes((T, T + 74)) + b"Z", dictionary) == b"XABZ"
    both_children = [(65, 66)] + [(T - 1 + i, T - 1 + i) for i in range(1, 8)]
    nested = generate_dict_binary(both_children)
    assert expand_bpe(bytes((T + 7,)), nested) == b"AB" * 128
    # Runtime depth stays eight even when entering a right child after a pop.
    too_deep = bytearray(nested)
    too_deep[16:18] = bytes((T + 7,)) * 2
    assert expand_bpe(b"X" + bytes((T + 8,)) + b"Z", too_deep) == b"XZ"
    try:
        generate_dict_binary(both_children + [(T + 7, T + 7)])
    except ValueError:
        pass
    else:
        raise AssertionError("generator accepted an expansion deeper than eight")
    for invalid in ([(0, 65)], [(T, 65)], [(T + 1, 65)]):
        try:
            generate_dict_binary(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError("generator accepted malformed operands")


def source_contracts() -> None:
    # The startup DAT read uses the contract size; bpe_build.py no longer patches literals.
    startup = text("src/spectalk.c")
    assert "esx_count = DAT_BOOTSTRAP_SIZE;" in startup and "esx_result < DAT_BOOTSTRAP_SIZE" in startup
    output = text("asm/spectalk_asm/50_main_output.asm")
    slow = between(output, "mp_slow:", "mp_fast:")
    assert "call _main_puts" in slow and "ld a, 0" in slow
    assert slow.index("ld (_wrap_indent), a") < slow.index("ret nz") < slow.index("jp _main_newline")
    assert "xor a" not in slow
    # main_col=64 alone also describes a successfully completed full row.
    # Preserve the existing Z completion contract instead of treating it as cancel.
    done = between(output, "puts_opt_done:", "; uint8_t is_ignored")
    instructions = [line.split(";", 1)[0].strip() for line in done.splitlines()[1:]]
    assert [line for line in instructions if line] == ["ld a, b", "ld (_main_col), a", "ret"]
    pop = between(output, "puts_bpe_pop:", "puts_opt_done:")
    assert "cp bpe_rstack & 0xFF" in pop and "jp z, puts_bpe_drained" in pop
    # BPE bounds derive from bpe_rstack; the preamble rejects a page-crossing stack.
    assert "0xD3" not in output and "0xE3" not in output
    preamble = text("asm/spectalk_asm/00_preamble.asm")
    assert "IF (bpe_rstack & 0xFF) > 0xEF\n    defb 1 / 0" in preamble
    # Literal continuation SMC: only an empty-stack observation selects the loop.
    entry = between(output, "puts_slow_entry:", "puts_opt_loop:")
    assert entry.index("ld (bpe_rsp), hl") < entry.index("puts_bpe_drained:")
    drained = between(output, "puts_bpe_drained:", "puts_opt_loop:")
    assert "ld hl, puts_opt_loop\n    ld (puts_opt_cont + 1), hl" in drained
    cont = between(output, "puts_opt_cont:", "puts_opt_wrap:")
    assert [line.strip() for line in cont.splitlines()[1:] if line.strip() and not line.strip().startswith(";")] == ["jp puts_opt_loop"]
    assert output.count("jp puts_opt_loop") == 1 and output.count("(puts_opt_cont + 1)") == 2
    assert "jp puts_opt_cont" in between(output, "puts_opt_nl:", "puts_reload_nl:")
    exact = between(output, "ws_scan_next:", "ws_cut_hard:")
    assert exact.index("ld a, (hl)") < exact.index("jr z, ws_cut_here") < exact.index("ld hl, (mpwr_last_space)")
    reload = between(output, "puts_reload_nl:", "; --- BPE expansion")
    assert "ld c, a\n    ld (_g_ps64_attr), a" in reload
    hline = text("asm/spectalk_asm/main_hline.asm")
    assert hline.index("call nz, _main_newline") < hline.index("cp 64") < hline.index("ret z") < hline.index("call _compute_screen_base")
    scan = between(output, "mp_scan:", "mp_bpe_slow:")
    assert scan.index("cp 10") < scan.index("jr z, mp_bpe_slow") < scan.index("add a, a")
    names = between(output, "nrg_skip_spaces:", "nrg_token:")
    assert "cp 33" in names and "jr nc, nrg_token" in names and "inc hl" in names
    bpe = between(output, "puts_bpe_expand:", "puts_bpe_overflow:")
    assert bpe.index(f"cp 0x{T + 74:02X}") < bpe.index("jp nc, puts_bpe_pop")
    assert "cp 8" in bpe and "cp (bpe_rstack + 16) & 0xFF" in bpe
    assert "add hl, hl" in bpe and "add hl, bc" in bpe
    assert "ld (hl), b" in bpe and "ld (hl), a" in bpe
    assert bpe.index("ld hl, puts_bpe_pop") < bpe.index("ld (puts_opt_cont + 1), hl") < bpe.index("ld (hl), b")

    rendering = text("asm/spectalk_asm/30_rendering.asm")
    fast = between(rendering, "plf_regs:", "plf_pair_loop:")
    assert "ld a, (_plf_start_byte)\n    cp 32\n    jp nc, plf_no_ldir" in fast
    validator = between(rendering, "_bpe_validate:", "; GLYPH DECOMPRESSOR")
    for contract in ("ld b, 74", f"ld c, 0x{T:02X}", "cp c", "or a", "djnz bv_entry"):
        assert contract in validator
    assert rendering.count("PUBLIC _bpe_validate") == 1

    protocol = text("asm/spectalk_asm/60_protocol_storage.asm")
    assert "call _main_puts\n    pop hl\n    ret nz" in protocol
    p2 = between(protocol, "isci_check_p2:", "isci_crlf:")
    assert "or l" in p2 and "jr z, isci_crlf" in p2
    assert "ld a, (hl)" not in p2
    about = between(protocol, "DEFC ABOUT_PUMP_LINE_MAX", "ap_overflow:")
    assert "DEFC ABOUT_PUMP_LINE_MAX    = 510" in about
    assert "jr c, ap_overflow" in about and "jr z, ap_overflow" in about

    lookup = text("asm/spectalk_asm/70_input_lookup.asm")
    sntp = between(lookup, "_sntp_process_response:", "; void sntp_udp_fallback")
    assert "IFNDEF SPECTALK_SPECTRANEXT\nPUBLIC _sntp_process_response" in lookup
    assert "IFNDEF SPECTALK_SPECTRANEXT\nPUBLIC _sntp_udp_fallback" in lookup
    assert 'defm "+CIPSNTPTIME:"' in sntp
    assert "ld b, 13" in sntp and sntp.count("call spr_parse2_checked") == 3
    assert "cp 24" in sntp and sntp.count("cp 60") == 2
    assert "spr_skip_token:" in sntp and "cp 33" in sntp
    first_store = sntp.index("ld (_time_hour), a")
    assert sntp.index("spr_found:") < first_store
    assert "ld (_time_minute), a" in sntp[first_store:]
    assert "ld (_time_second), a" in sntp[first_store:]
    parser = sntp[sntp.index("spr_parse2_checked:") :]
    assert parser.count("cp 10") == 2 and "scf" in parser

    # puts_u8_nolz is intentionally two-digit: all reachable callers validate
    # autoaway <=60 or timezone absolute value <=12.
    local = text("overlay/local_cmds_ovl.c")
    timezone = text("overlay/overlay_entry5.asm")
    assert "raw > 60" in local and local.count("puts_u8_nolz(") == 1
    assert "cp 13" in timezone and timezone.count("_puts_u8_nolz") == 2

    app = text("src/spectalk.c")
    redraw = between(app, "void redraw_input_full(void)", "static void input_clear")
    assert redraw.index("input_cache_invalidate();") < redraw.index("redraw_input_asm();")
    cursor = between(app, "void refresh_cursor_char(", "// Wrappers to avoid")
    hide = cursor[cursor.index("rcc_hide:"):]
    # the cache byte is written after the glyph, at 0x5B00 + abs_pos (E)
    assert hide.index("call _print_char64") < hide.index("ld (hl),c")
    assert "ld h,0x5b" in hide and "ld l,e" in hide


def main() -> None:
    behavior_regressions()
    source_contracts()
    print("UI/protocol validation contracts: OK")


if __name__ == "__main__":
    main()
