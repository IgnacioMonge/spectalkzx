/*
 * spectalk_ovl3.c — "What's New" overlay for SpecTalkZX
 * Loaded from SPCTLK3.OVL on demand (ring_buffer on Classic, Page B on Spectranext).
 * Changelog/version come from tools/gen_whatsnew.py; the packed logo is
 * streamed from SPECTALK.DAT (WN_LOGO_OFFSET) because a dithered bust
 * does not fit the 2048B overlay budget.
 *
 * Entry 0: whatsnew_render — What's New screen
 *
 * For each new version: update release/logo.png, changes.txt, version.txt
 * and run make. This file doesn't need editing.
 */

#include "overlay_api.h"
#include "whatsnew_data.h"

#define MAIN_START 3
#define LOGO_ROW 7
#define LOGO_COL 1

#if WN_LOGO_H < (20-LOGO_ROW)*8
#define LOGO_LINES WN_LOGO_H
#else
#define LOGO_LINES ((20-LOGO_ROW)*8)
#endif

/* Keep zero writes, partial reads and cleanup identical to the C decoder. */
static void blit_logo(void) __naked
{
    __asm
    ld hl,0
    ld (_logo_have),hl
    ld hl,WN_LOGO_PACKED_SIZE
    ld (_logo_left),hl
    call _dat_open
#ifndef SPECTALK_NEXT
    ld a,(_esx_handle)
    or a
    jp z,_input_cache_invalidate
#endif
    ld hl,WN_LOGO_OFFSET
#ifdef SPECTALK_NEXT
    call _dat_fseek_set
#else
    call _esx_fseek_set
#endif
    ld a,l
    or a
    jr z,ovl3_logo_error
    ld hl,(0x4000 | ((LOGO_ROW & 0x18)<<8) | ((LOGO_ROW & 7)<<5))+LOGO_COL
    ld b,LOGO_LINES
ovl3_logo_line:
    call _logo_get
    ld e,a
    call _logo_get
    ld d,a
    ld c,WN_LOGO_WB
ovl3_logo_byte:
    srl d
    rr e
    // not xor a: keeps the carry from rr e
    ld a,0
    call c,_logo_get
    ld (hl),a
    inc hl
    dec c
    jr nz,ovl3_logo_byte
    ld a,l
    sub WN_LOGO_WB
    ld l,a
    inc h
    ld a,h
    and 7
    jr nz,ovl3_logo_next
    ld a,l
    add a,32
    ld l,a
    jr c,ovl3_logo_next
    ld a,h
    sub 8
    ld h,a
ovl3_logo_next:
    djnz ovl3_logo_line
#ifndef SPECTALK_NEXT
    call _esx_fclose
#endif
    call _input_cache_invalidate
    ld hl,0x5800+LOGO_ROW*32+LOGO_COL
    ld de,32-WN_LOGO_WB
    ld b,(LOGO_LINES+7)/8
    ld a,(_theme_attrs+TATTR_MSG_CHAN)
ovl3_logo_attr_row:
    ld c,WN_LOGO_WB
ovl3_logo_attr:
    ld (hl),a
    inc hl
    dec c
    jr nz,ovl3_logo_attr
    add hl,de
    djnz ovl3_logo_attr_row
    ret
ovl3_logo_error:
#ifndef SPECTALK_NEXT
    call _esx_fclose
#endif
    jp _input_cache_invalidate

; A=next byte (zero on EOF). Preserve BC/DE/HL across resident file calls.
_logo_get:
    push hl
    ld hl,(_logo_have)
    ld a,h
    or l
    jr nz,ovl3_logo_available
    ld hl,(_logo_left)
    ld a,h
    or l
    jr z,ovl3_logo_zero
    push bc
    push de
    ld a,h
    cp 2                     ; HL < 512 exactly when H < 2
    jr c,ovl3_logo_read
    ld hl,512
ovl3_logo_read:
    ld (_esx_count),hl
    ld hl,_overlay_slot
    ld (_esx_buf),hl
#ifdef SPECTALK_NEXT
    call _dat_fread
#else
    call _esx_fread
#endif
    ld hl,(_esx_result)
    ld (_logo_have),hl
    ld a,h
    or l
    jr nz,ovl3_logo_loaded
    ld (_logo_left),hl
    pop de
    pop bc
    jr ovl3_logo_zero
ovl3_logo_loaded:
    ex de,hl
    ld hl,(_logo_left)
    or a
    sbc hl,de
    ld (_logo_left),hl
    ld hl,_overlay_slot
    ld (_logo_src),hl
    ex de,hl                 ; HL = esx_result = logo_have
    pop de
    pop bc
ovl3_logo_available:
    dec hl
    ld (_logo_have),hl
    ld hl,(_logo_src)
    ld a,(hl)
    inc hl
    ld (_logo_src),hl
    pop hl
    ret
ovl3_logo_zero:
    pop hl
    xor a
    ret
_logo_src:  defw 0
_logo_have: defw 0
_logo_left: defw 0
    __endasm;
}

void whatsnew_render(void)
{
    uint8_t a_chan = theme_attrs[TATTR_MSG_CHAN];
    uint8_t a_nick = theme_attrs[TATTR_MSG_NICK];
    uint8_t r = MAIN_START + 3;

    /* Clear + separator, then the version title at column 1 like the
       other overlay headers */
    overlay_header("");
    print_big_str(MAIN_START, 1, WN_VERSION, a_chan);

    /* Logo on the left */
    blit_logo();

    /* Changelog on the right of the logo */
    {
        const char *p = wn_changes;
        uint8_t text_col = (WN_LOGO_WB + 3) * 2;
        uint8_t i, tr = r;

        print_str64(tr++, text_col, "Changes:", a_nick);
        for (i = 1; i < WN_CHANGES && *p; i++) {
            print_char64(tr, text_col, '.', theme_attrs[TATTR_MSG_TIME]);
            print_str64(tr, text_col + 2, p, a_chan);
            tr++;
            while (*p) p++;
            p++;
        }
        if (*p)
            print_str64(tr, text_col, p, a_chan);
    }

    notif_center(S_ANYKEY, theme_attrs[TATTR_MSG_SYS]);
    overlay_rx_release();
}
