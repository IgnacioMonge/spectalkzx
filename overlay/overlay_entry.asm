;; SPCTLK1 entry table: help, banner and theme confirmation.
SECTION code_user
EXTERN _help_render_ovl
EXTERN _banner_render_ovl
    dw 3
    dw _help_render_ovl       ; entry 0 → help
    dw _banner_render_ovl     ; entry 1 → banner
    EXTERN _theme_msg_ovl
    dw _theme_msg_ovl

IFNDEF SPECTALK_NEXT
PUBLIC _ula_banner_draw
PUBLIC _ula_banner_shift_caption
PUBLIC _draw_badge

; void ula_banner_draw(const uint8_t *bits) __z88dk_fastcall
; Copies 15x14 wordmark rows (y=1..15) and sets theme-1 wordmark attributes.
_ula_banner_draw:
    ld de, $4100              ; y=1..7 (7 rows)
    ld b, 7
    call ubd_rows
    ld de, $4020              ; y=8..15 (8 rows)
    ld b, 8
    call ubd_rows
    ld hl, $5800
    ld a, $07
    ld b, 8
    call ubd_fill
    ld a, $05
    ld b, 6
    call ubd_fill
    ld hl, $5820
    ld a, $47
    ld b, 8
    call ubd_fill
    ld a, $45
    ld b, 6
ubd_fill:
    ld (hl), a
    inc l
    djnz ubd_fill
    ret

ubd_rows:
    push bc
    push de
    ld bc, 14
    ldir
    pop de
    inc d
    pop bc
    djnz ubd_rows
    ret

; Shift 13 caption bytes on scanlines 5..2 down 2 scanlines and zero source.
_ula_banner_shift_caption:
    ld hl, $450E
    ld b, 4
ubsc_loop:
    push bc
    push hl
    ld d, h
    inc d
    inc d
    ld e, l
    ld bc, 13
    ldir
    pop hl
    push hl
    ld b, 13
    xor a
ubsc_zero:
    ld (hl), a
    inc l
    djnz ubsc_zero
    pop hl
    dec h
    pop bc
    djnz ubsc_loop
    ret

; BridgeZX four-bar badge on rows 4..13 of banner cells 28..31.
_draw_badge:
    ld hl, $441C
    ld a, $0F
    call db_2rows
    call db_2rows
    ld hl, $403C
    call db_2rows
    call db_2rows
db_2rows:
    call db_1row
    call db_1row
    add a, a
    ret
db_1row:
    ld b, 4
    ld e, l
db_fill:
    ld (hl), a
    inc l
    djnz db_fill
    ld l, e
    inc h
    ret
ENDIF
