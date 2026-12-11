/*
 * Cold startup configuration loader.
 *
 * SPCTLK9 includes this parser on every target. Classic runs its cold image
 * in screen RAM before initialization; the RX ring holds configuration input.
 * Paged targets also retain their established SPCTLK5 compatibility entries.
 */

#include <stddef.h>

// esxDOS wrappers - parameter passing via globals (no ABI risk)
// These are defined in spectalk_asm.asm
// Try to open and read a config file into ring_buffer[]
// ring_buffer is 2048 bytes and unused at startup (before UART activity)
static uint16_t cfg_try_read(const char *path) __z88dk_fastcall {
    uint16_t n;

    esx_fopen(path);
    if (!esx_handle) return 0;

    esx_buf = (uint16_t)(char *)ring_buffer;
    esx_count = RING_BUFFER_SIZE - 2;
    esx_fread();
    n = esx_result;
    if (n > RING_BUFFER_SIZE - 2) n = RING_BUFFER_SIZE - 2;

    esx_fclose();

    ring_buffer[n] = '\0';
    return n;
}

// Parse the config buffer (ring_buffer[]) line by line
// SAFETY-M3: depends on ring_buffer[] being NUL-terminated by cfg_try_read.
// Max read = RING_BUFFER_SIZE-2 = 2046 bytes, NUL at ring_buffer[n].
static void cfg_parse_buf(void) ST_NAKED {
    __asm
    ld hl,_ring_buffer
    jr cfgp_line
cfgp_blank:
    inc hl
cfgp_line:
    ld a,(hl)
    cp 14
    jr nc,cfgp_printable
    cp 10
    jr z,cfgp_blank
    cp 13
    jr z,cfgp_blank
    cp 9
    jr z,cfgp_blank
    or a
    ret z
    jr cfgp_key_start
cfgp_printable:
    cp ' '
    jr z,cfgp_blank
cfgp_key_start:
    ld b,h
    ld c,l                      ; BC = key, HL scans the line once
    cp ';'
    jr z,cfgp_comment
    cp '#'
    jr z,cfgp_comment
cfgp_key_char:
    cp '='
    jr z,cfgp_separator
    cp ':'
    jr z,cfgp_separator
    or a
    jr z,cfgp_malformed
    cp 13
    jr z,cfgp_malformed
    cp 10
    jr z,cfgp_malformed
    inc hl
    ld a,(hl)
    jr cfgp_key_char
cfgp_comment:
    call cfgp_find_eol
cfgp_malformed:
    call cfgp_split_eol
    jr cfgp_line

cfgp_separator:
    ld (hl),0
    ld a,(bc)
    or a
    jr z,cfgp_value             ; an empty key has no preceding padding
    push hl
cfgp_trim_key:
    dec hl
    ld a,(hl)
    cp ' '
    jr z,cfgp_trim_byte
    cp 9
    jr nz,cfgp_key_done
cfgp_trim_byte:
    ld (hl),0
    jr cfgp_trim_key
cfgp_key_done:
    pop hl
cfgp_value:
    inc hl
    ld a,(hl)
    cp ' '
    jr z,cfgp_value
    cp 9
    jr z,cfgp_value
    ld (_cfg_vp),hl
    call cfgp_find_eol
    ld d,h
    ld e,l                      ; end of value for key-specific trimming
    call cfgp_split_eol
    push hl                     ; next line, across the callee-clean apply
    push de
    push bc
    call _cfg_apply
    pop hl
    jr cfgp_line

cfgp_find_eol:
    ld a,(hl)
    or a
    ret z
    cp 13
    ret z
    cp 10
    ret z
    inc hl
    jr cfgp_find_eol
cfgp_split_eol:
    ld (hl),0                   ; keep the LF byte of CRLF intact
    cp 13
    jr nz,cfgp_lf
    inc hl
    ld a,(hl)
cfgp_lf:
    cp 10
    ret nz
    inc hl
    ret
    __endasm;
}

#include "font_load.c"

uint8_t config_load(void) {
    uint16_t n;

    if (!has_esxdos) return 0;

    n = cfg_try_read(K_CFG_PRI);
    if (!n) n = cfg_try_read(K_CFG_ALT);
    if (!n) return 0;

    cfg_parse_buf();
    // ring_buffer is free once parsing ends; a failed read keeps the default.
    if (font_alt && !font_load(FONT_ALT_OFFSET, ring_buffer)) font_alt = 0;
    return 1;
}
