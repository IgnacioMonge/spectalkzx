#!/usr/bin/env python3
"""Focused regression suite for the v1.5.0 pre-release audit fixes."""

from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import tempfile

import test_release_audit_cpu as audit
from test_audit_fixes_cpu import abi, execute, jump, load, string
from test_spanish_glyphs import between, run as run_sjasm, run_notif, run_utf8


ROOT = Path(__file__).resolve().parents[1]


def test_zx01_ntp_conversion():
    src = (ROOT / "overlay/overlay_entry6.asm").read_text(encoding="utf-8")
    conv = between(src, "convert_ntp_time:", "commit_ntp_time:")
    math4 = between(src, "cmp4:", "cmd_cipdomain:")
    tables = between(src, "epoch_2018:", "ntp_secs:")

    # Fixed-address harness so setup patches ntp_secs and _sntp_tz directly.
    fixed_program = """
    org 0x8000
    di
    ld sp, 0xff00
    call convert_ntp_time
    ld a, 0
    jr nc, ok
    inc a
ok:
    ld (0x6000), a
    ld a, (_time_hour)
    ld (0x6001), a
    ld a, (_time_minute)
    ld (0x6002), a
    ld a, (_time_second)
    ld (0x6003), a
    jp 0
_sntp_tz equ 0x6010
_time_hour equ 0x6011
_time_minute equ 0x6012
_time_second equ 0x6013
ntp_secs equ 0x6014
""" + conv + "\n" + math4 + "\n" + tables

    with tempfile.TemporaryDirectory(prefix="zx01-cpu-") as tmpdir:
        tmp = Path(tmpdir)
        (tmp / "k.asm").write_text(fixed_program, encoding="latin-1")
        res = subprocess.run(
            ["sjasmplus", "--nologo", "--dirbol", "--raw=" + str(tmp / "k.bin"), str(tmp / "k.asm")],
            capture_output=True, text=True, check=True,
        )
        code = (tmp / "k.bin").read_bytes()

        def eval_ntp(stamp: int, tz: int = 0):
            mem = bytearray(65536)
            mem[0x8000 : 0x8000 + len(code)] = code
            mem[0x6010] = tz & 0xFF
            mem[0x6011:0x6014] = b"\x63\x63\x63"
            mem[0x6014:0x6018] = stamp.to_bytes(4, "big")
            (tmp / "mem.bin").write_bytes(mem)
            subprocess.run(
                ["z88dk-ticks", "-pc", "8000", "-start", "8000", "-end", "0000",
                 "-counter", "1000000", "-output", str(tmp / "out.bin"), str(tmp / "mem.bin")],
                capture_output=True, check=True,
            )
            out = (tmp / "out.bin").read_bytes()
            return out[0x6000], out[0x6001], out[0x6002], out[0x6003]

        # 1. Zero timestamp MUST be rejected (CF=1 -> status 1)
        st, h, m, s = eval_ntp(0x00000000)
        assert st == 1, f"expected 0x00000000 rejected, got status={st} {h}:{m}:{s}"

        # 2. Normal 2026 timestamp (2026-12-10 12:34:56 UTC, tz=+1 -> 13:34:56)
        ntp_epoch = datetime(1900, 1, 1, tzinfo=timezone.utc)
        t2026 = int((datetime(2026, 12, 10, 12, 34, 56, tzinfo=timezone.utc) - ntp_epoch).total_seconds())
        st, h, m, s = eval_ntp(t2026, tz=1)
        assert (st, h, m, s) == (0, 13, 34, 56), (st, h, m, s)

        # 3. Post-2036 era 1 boundary: 2036-02-07 06:28:17 UTC = stamp 0x00000001
        st, h, m, s = eval_ntp(0x00000001, tz=0)
        assert (st, h, m, s) == (0, 6, 28, 17), (st, h, m, s)

        # 4. Era 1 wraps > 2086 (diff >= 2^31 from 2018) should be rejected
        st, _, _, _ = eval_ntp(0x5DF3F880, tz=0)
        assert st == 1, f"expected era boundary rejection, got status={st}"
    print("ZX-01: zero NTP rejected, 2026 & post-2036 era-1 timestamps decoded OK")


def test_nx01_next_rst8_di():
    folder = ROOT / "build/next"
    sym, mem = load(folder)
    jump(mem, sym["_next_overlay_suspend"], 0x4300)
    jump(mem, sym["_next_overlay_restore"], 0x4320)
    # Place RST 8 handler in low memory? Better: call _next_rtc_getdate with patched memory[0x0008]!
    sample = bytearray(mem)
    sample[0x0008:0x000B] = b"\xC3\x40\x43"  # jp $4340
    # Wait: RST 8 pushes return PC (+1 byte defb 0x8E follows), so stub must skip 1 byte of ret addr and execute EI!
    with tempfile.TemporaryDirectory(prefix="nx01-cpu-") as tmpdir:
        out = execute(sample, f"""
di
call {sym['_next_rtc_getdate']}
ld ($4200), a
ld a, i
push af
pop hl
ld ($4202), hl
""", """
    defs $4300-$, 0
    ret
    defs $4320-$, 0
    ret
    defs $4340-$, 0
    pop hl
    inc hl
    push hl
    ld a, $5A
    ei
    ret
""", Path(tmpdir), "z80n")
        abi(out)
        assert out[0x4200] == 0x5A, hex(out[0x4200])
        assert (out[0x4202] & 0x04) == 0, "next_rtc_restore left interrupts enabled after EI RST8"
    print("NX-01: next_rtc_restore preserves A and returns DI after EI-returning RST8")


def test_common_cpu_fixes():
    for target in ("classic48", "next", "spectranext"):
        folder = ROOT / "build" / target
        sym, mem = load(folder)
        cpu = "z80n" if target == "next" else "z80"
        with tempfile.TemporaryDirectory(prefix=f"audit-{target}-") as tmpdir:
            d = Path(tmpdir)

            # C-12: CAPS row 4 byte 1 (key 9) is 15 (GRAPHICS), not 8 (KEY_LEFT)
            caps_row4_key9 = mem[sym["ik_keytable"] + 40 + 4 * 5 + 1]
            assert caps_row4_key9 == 15, (target, caps_row4_key9)

            # C-06: _overlay_exit_full clears _notif_pm_nick
            s_c06 = bytearray(mem)
            s_c06[sym["_overlay_mode"]] = 1
            s_c06[sym["_pane_split"]] = 0
            string(s_c06, sym["_notif_pm_nick"], "Alice")
            for fn in ("_overlay_rx_release", "_clear_main", "_notif_clear", "_redraw_input_full"):
                s_c06[sym[fn]] = 0xC9
            out = execute(s_c06, f"call {sym['_overlay_exit_full']}", "", d, cpu)
            abi(out)
            assert out[sym["_notif_pm_nick"]] == 0, (target, out[sym["_notif_pm_nick"]])

            # C-07: redraw_input_full updates _input_prev_len
            s_c07 = bytearray(mem)
            s_c07[sym["_line_len"]] = 27
            s_c07[sym["_input_prev_len"]] = 2
            for fn in ("_input_cache_invalidate", "_redraw_input_asm", "_cursor_show"):
                s_c07[sym[fn]] = 0xC9
            out = execute(s_c07, f"call {sym['_redraw_input_full']}", "", d, cpu)
            abi(out)
            assert out[sym["_input_prev_len"]] == 27, (target, out[sym["_input_prev_len"]])

            # C-04: cmd_names trims trailing space / extra arg before storing _names_target_channel
            s_c04 = audit.session(sym, mem)
            arg_addr = sym["_temp_input"]
            string(s_c04, arg_addr, "#retro extra")
            wire = audit.Wire(sym)
            m_c04, res_c04 = audit.call(s_c04, sym["_cmd_names"], ticks=40_000_000, hl=arg_addr, wire=wire)
            target_chan = bytes(res_c04[sym["_names_target_channel"]:]).split(b"\0")[0]
            assert target_chan == b"#retro", (target, target_chan)
            assert b"NAMES #retro\r\n" in bytes(wire.sent), (target, bytes(wire.sent))

            # C-05: cmd_connect answers uncoloned "PING 1A2B3C4D" and "PING 464F00" with PONG
            s_c05 = audit.session(sym, mem)
            s_c05[sym["_connection_state"]] = 1  # STATE_WIFI_OK
            string(s_c05, sym["_irc_server"], "irc.test")
            string(s_c05, sym["_irc_port"], "6667")
            string(s_c05, sym["_irc_nick"], "me")
            if "_clock_setup_state" in sym:
                s_c05[sym["_clock_setup_state"]] = 0
            if "_uart_tx_failed" in sym:
                s_c05[sym["_uart_tx_failed"]] = 0
            wire5 = audit.Wire(sym, lines=(b"PING 1A2B3C4D", b"PING 464F00", b":irc.test 001 me :hi"))
            if "_net_disconnect" in sym:
                wire5.hooks[sym["_net_disconnect"]] = audit.ret
            m_c05, res_c05 = audit.call(s_c05, sym["_cmd_connect"], ticks=40_000_000, hl=0, wire=wire5)
            sent5 = bytes(wire5.sent)
            assert b"PONG 1A2B3C4D\r\n" in sent5 and b"PONG 464F00\r\n" in sent5, (target, sent5)
            assert res_c05[sym["_connection_state"]] == 3, (target, res_c05[sym["_connection_state"]])
    print("C-04, C-05, C-06, C-07, C-12: linked CPU checks PASS on classic48, next, spectranext")


def test_c11_c13_render_and_utf8():
    rendering = (ROOT / "asm/spectalk_asm/30_rendering.asm").read_text(encoding="utf-8")
    # C-11: _notif_draw on 'ñ' (0x7F) + 128..134
    blits = run_notif(rendering, b"\x7f" + bytes(range(128, 135)))
    assert blits == bytes(ord(c) - 32 for c in "NNAEIOU?"), blits

    # _ikkle_draw uses shared ikkle_glyph_de with 0x7F and 128..134
    ikkle_src = between(rendering, "nd_spanish_fold:", "; Draw one packed Ikkle-4 glyph.")
    program = """
    ld sp, 0x7f02
    call _ikkle_draw
    jp 0
___sdcc_enter_ix:
    pop hl
    push ix
    ld ix, 0
    add ix, sp
    jp (hl)
_compute_screen_base:
    ld hl, 0x4000
    ret
_compute_attr_base:
    ld hl, 0x5800
    ret
ikkle_packed equ 0x7100
ikkle_blit_de_hl:
    push hl
    ld hl, (0x7000)
    ld (hl), d
    inc hl
    ld (0x7000), hl
    pop hl
    ret
""" + ikkle_src
    # ikkle_draw stack: [IX+4]=y, [IX+5]=start_col, [IX+6,7]=str, [IX+8]=attr
    setup = {
        0x7F02: b"\x00\x00\x00\x60\x47",
        0x7000: b"\x02\x70",
        0x6000: b"\x7f" + bytes(range(128, 135)) + b"\0",
        0x7100: bytes(n for k in range(128) for n in (k, 0xEE)),
    }
    out = run_sjasm(program, setup)
    ik_blits = out[0x7002 : int.from_bytes(out[0x7000:0x7002], "little")]
    assert ik_blits == bytes(ord(c) - 32 for c in "NNAEIOU?"), ik_blits

    # Split view hn_letters maps 127..134 -> NNAEIOU?
    split_src = (ROOT / "asm/spectalk_asm/45_split_view.asm").read_text(encoding="utf-8")
    hn_body = between(split_src, "hn_letters:", "    bit 7, c")
    hn_tab = split_src[split_src.index("hn_spanish:") :]
    if "ENDIF" in hn_tab:
        hn_tab = hn_tab[: hn_tab.index("ENDIF")]
    hn_prog = """
    ld sp, 0x7f00
    ld de, 0x6000
    ld bc, 0x0800
    call hn_letters
    jp 0
_ikkle_packed equ 0x7100
ikkle_blit_de_hl:
    push hl
    ld hl, (0x7000)
    ld (hl), d
    inc hl
    ld (0x7000), hl
    pop hl
    ret
""" + hn_body + "\n    ret\n" + hn_tab
    hn_out = run_sjasm(hn_prog, {
        0x7000: b"\x02\x70",
        0x6000: b"\x7f" + bytes(range(128, 135)),
        0x7100: bytes(n for k in range(128) for n in (k, 0xEE)),
    })
    hn_blits = hn_out[0x7002 : int.from_bytes(hn_out[0x7000:0x7002], "little")]
    assert hn_blits == bytes(ord(c) - 32 for c in "NNAEIOU?"), hn_blits

    # C-13: truncated 3/4-byte UTF-8 keeps trailing ASCII; invalid 0xC3 falls back to 'A'
    lookup = (ROOT / "asm/spectalk_asm/70_input_lookup.asm").read_text(encoding="utf-8")
    assert run_utf8(lookup, b"\xe3\x80A", 1) == b"?A"
    assert run_utf8(lookup, b"\xf0\x9fAB", 1) == b"?AB"
    assert run_utf8(lookup, b"\xc3X", 1) == b"AX"
    print("C-11 & C-13: Spanish Ikkle-4 fold and truncated UTF-8 preservation PASS")


def test_spectranext_static_and_map():
    spxn_atlas = (ROOT / "build/spectranext/SPECTALK.OVL").read_bytes()
    # SPCTLK6 is atlas id 5: table entry at 8 + 5*4 = 28
    off6 = int.from_bytes(spxn_atlas[28:30], "little")
    sz6 = int.from_bytes(spxn_atlas[30:32], "little")
    spxn_map = (ROOT / "build/spectranext/SpecTalkZX.map").read_text(encoding="utf-8")
    m = re.search(r"^_spxn_resolve\s*=\s*\$([0-9A-Fa-f]+)", spxn_map, re.M)
    assert m, "_spxn_resolve missing from build/spectranext/SpecTalkZX.map"
    resolve_addr = int(m.group(1), 16)
    assert b"\xCD" + resolve_addr.to_bytes(2, "little") not in spxn_atlas[off6 : off6 + sz6], \
        "SP-01 regression: SPCTLK6 still calls _spxn_resolve"

    clock_ovl = (ROOT / "overlay/spectranext_clock_ovl.c").read_text(encoding="utf-8")
    assert "spxn_rom_ixcall(ROM_GETHOSTBYNAME)" in clock_ovl
    assert "spxn_regs.de = 0u;" in clock_ovl
    assert "in_inkey() == 3u" in clock_ovl

    sw = (ROOT / "overlay/switcher_ovl.c").read_text(encoding="utf-8")
    lc = (ROOT / "overlay/local_cmds_ovl.c").read_text(encoding="utf-8")
    assert 'st_copy_n(cmd, "NOTICE"' in sw and "SPECTALK_SPECTRANEXT" in sw
    assert 'st_copy_n(cmd, "PRIVMSG"' in lc and "SPECTALK_SPECTRANEXT" in lc

    spxn_atlas = (ROOT / "build/spectranext/SPECTALK.OVL").read_bytes()
    # SPCTLK5 is atlas id 4: table entry at 8 + 4*4 = 24
    off5 = int.from_bytes(spxn_atlas[24:26], "little")
    assert int.from_bytes(spxn_atlas[off5 : off5 + 2], "little") == 4, "Spectranext SPCTLK5 should have 4 entries"
    print("SP-01..03, SP-07, SP-10: Spectranext map/atlas/source contracts PASS")


def test_c02_keepalive_resend():
    src = (ROOT / "src/spectalk.c").read_text(encoding="utf-8")
    block = between(src, "// 1.5. KEEP-ALIVE & LAGMETER", "// 1.6. SEARCH FLUSH & TIMEOUT")
    harness = f"""
#include <assert.h>
#include <stdint.h>
#include <string.h>
#define STATE_IRC_READY 3
#define OVERLAY_ABOUT 2
#define KEEPALIVE_TIMEOUT_FRAMES 1500u
#define KEEPALIVE_SILENCE_FRAMES 1500u
#define LAGMETER_INTERVAL_FRAMES 3000u
static uint8_t connection_state = STATE_IRC_READY, overlay_mode = 0;
static uint8_t keepalive_ping_sent = 0, pagination_active = 0, buffer_pressure = 0;
static uint16_t server_silence_frames = 0, keepalive_timeout = 0, lagmeter_counter = 0;
static unsigned sent_pings = 0, disconnects = 0;
static const char S_PING_KEEPALIVE[] = "PING :keepalive\\r\\n";
static const char S_TIMEOUT[] = "Timeout!";
static void irc_recover_rx_loss(void) {{}}
static void split_end(void) {{}}
static void set_attr_err(void) {{}}
static void main_puts(const char *s) {{ (void)s; }}
static void main_print(const char *s) {{ (void)s; }}
static void draw_status_bar(void) {{}}
static void net_disconnect(void) {{ ++disconnects; connection_state = 0; }}
static void net_send_string(const char *s) {{
    if (!strcmp(s, S_PING_KEEPALIVE)) ++sent_pings;
}}
static void tick(void) {{
    {block}
}}
int main(void) {{
    /* Dropped PONG while channel remained active: must re-probe, not disconnect. */
    keepalive_ping_sent = 1;
    keepalive_timeout = KEEPALIVE_TIMEOUT_FRAMES - 1;
    server_silence_frames = 10;
    tick();
    assert(disconnects == 0 && connection_state == STATE_IRC_READY);
    assert(sent_pings == 1 && keepalive_ping_sent == 2 && keepalive_timeout == 0);
    /* Subsequent 30s silence without PONG finally disconnects. */
    server_silence_frames = KEEPALIVE_TIMEOUT_FRAMES - 1;
    keepalive_timeout = KEEPALIVE_TIMEOUT_FRAMES - 1;
    tick();
    assert(disconnects == 1 && connection_state == 0);
    return 0;
}}
"""
    with tempfile.TemporaryDirectory(prefix="c02-host-") as tmpdir:
        exe = str(Path(tmpdir) / "c02")
        subprocess.run(["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-x", "c", "-", "-o", exe],
                       input=harness, text=True, check=True)
        subprocess.run([exe], check=True)
    print("C-02: dropped PONG re-probes on active stream and disconnects only after silence timeout PASS")


def main():
    test_zx01_ntp_conversion()
    test_nx01_next_rst8_di()
    test_c02_keepalive_resend()
    test_common_cpu_fixes()
    test_c11_c13_render_and_utf8()
    test_spectranext_static_and_map()
    print("ALL PRERELEASE AUDIT REGRESSION TESTS PASS")


if __name__ == "__main__":
    main()
