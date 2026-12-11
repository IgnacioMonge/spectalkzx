SECTION code_user
; Restore the theme's time colour after the sweep. Tall stamps also
; own the preceding gutter cell (or the header's reserved last scanline).
PUBLIC _recolour_split_timestamps
EXTERN _theme_attrs
_recolour_split_timestamps:
    ld hl,_theme_attrs+5         ; MAIN_BG
    ld a,(_theme_attrs+12)       ; MSG_TIME
    cp (hl)
    ret z
    ld hl,$4760                 ; preceding row, scanline 7, left then right
    ld b,32                     ; two gutters per chat row, rows 4..19
rst_loop:
    push hl
    push bc
    call rst_cell
    pop bc
    pop hl
    ld a,16
    call rst_advance
    djnz rst_loop
    ret

rst_advance:
    add a,l
    ld l,a
    ret nc
    ld a,h
    add a,8                     ; next screen third
    ld h,a
    ret

rst_cell:
    ld d,h
    ld e,l                      ; preceding row's reserved pixels if borrowed
    ld a,32
    call rst_advance
    ld a,h
    and $F8
    ld h,a                      ; own row, scanline 0
    ld a,(hl)
    ld c,a
    and $11
    ret nz                      ; both Ikkle digit columns have a blank edge
    inc h
    inc h
    inc h
    ld a,(hl)
    or a
    ret nz                      ; timestamps always leave scanline 3 clear
    ld a,c
    and $F0                     ; tens: ordinary/inverted chat has $0x/$Fx
    cp $C0
    jr z,rst_paint              ; compact hour, one cell
    cp $E0
    jr z,rst_paint
    cp $20
    jr z,rst_borrowed
    cp $40
    jr z,rst_borrowed
    cp $A0
    ret nz
rst_borrowed:
    ld a,(de)
    and $F0
    cp $C0
    jr z,rst_both
    cp $E0
    ret nz                      ; require the tall hour's borrowed top pixels
rst_both:
    ex de,hl
    call rst_paint
    ex de,hl
rst_paint:
    ld a,h
    and $18
    rrca
    rrca
    rrca
    or $58
    ld h,a                      ; bitmap address -> matching attribute cell
    ld a,(_theme_attrs+12)
    ld (hl),a
    ret
