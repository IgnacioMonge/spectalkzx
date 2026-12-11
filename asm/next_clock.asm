; Native Next frame rate in units of 1/64 frame per second.
; Core 3.x zxula_timing.vhd: VGA 448/456 ULA clocks per line,
; 312/311 PAL lines, 264 NTSC lines; Pentagon 448*320; HDMI overrides.
; Frequencies follow NextReg $11, including its accelerated VGA modes.
; No video setting, interrupt state, IX or IY is changed.

SECTION code_user
PUBLIC _next_clock_second
EXTERN nextreg_read

_next_clock_second:
    ld a, $11
    call nextreg_read
    and 7
    ld e, a
    ld d, 0
    push de
    ld a, $05
    call nextreg_read
    and 4
    ld e, a                 ; 0=50Hz selection, 4=60Hz selection
    ld a, $03
    call nextreg_read
    and $70
    ld hl, next_clock_48
    cp $20
    jr c, next_clock_mode
    ld hl, next_clock_128
    cp $40
    jr c, next_clock_mode
    ld hl, next_clock_pentagon
    ld e, 0                 ; VGA Pentagon has no 60Hz mode
next_clock_mode:
    pop bc                  ; video timing index, 0..7
    ld a, c
    cp 7
    jr z, next_clock_hdmi
    ld a, e
    or a
    ld de, 14
    jr z, next_clock_index
    add hl, de
next_clock_index:
    ld b, 0
    add hl, bc
    add hl, bc
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    ret
next_clock_hdmi:
    ld a, $05               ; HDMI can run at 60Hz even in Pentagon mode
    call nextreg_read
    and 4
    rrca
    ld c, a
    ld b, 0
    ld hl, next_clock_hdmi_rates
    add hl, bc
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    ret

; round(64 * clock28 / (4 * horizontal_clocks * vertical_lines)).
; VGA0..6: 28MHz, 200/7MHz, 206.25/7MHz, 30,31,32,33MHz.
next_clock_48:
    defw 3205,3271,3373,3434,3549,3663,3777
    defw 3788,3865,3986,4058,4194,4329,4464
next_clock_128:
    defw 3159,3223,3324,3385,3497,3610,3723
    defw 3721,3797,3916,3987,4120,4253,4386
next_clock_pentagon:
    defw 3125,3189,3288,3348,3460,3571,3683
next_clock_hdmi_rates:
    defw 3205,3843           ; 27MHz / (4*432*312), 27MHz / (4*429*262)

; Mainline only, outside modal/input ownership. Never aliases rx_line or changes
; the selected overlay. pkt_txt remains live across deferred mention wrapping.
PUBLIC _next_rtc_poll
EXTERN _next_rtc_getdate
EXTERN _input_cache_invalidate
EXTERN _pkt_txt
EXTERN _time_hour
EXTERN _time_minute
EXTERN _rtc_seconds

_next_rtc_poll:
    push ix
    push iy
    ld hl, (_pkt_txt)
    push hl
    ld iy, $5C3A
    ld h, 255               ; older drivers preserve H instead of returning seconds
    call _next_rtc_getdate
    di
    pop ix
    ld (_pkt_txt), ix
    pop iy
    pop ix
    jr c, next_rtc_unchanged

    ld a, h
    cp 255
    jr nz, next_rtc_seconds
    ld a, e
    and 31
    add a, a                ; DOS precision: two seconds
next_rtc_seconds:
    cp 60
    jr nc, next_rtc_unchanged
    ld l, a

    ld a, b                 ; same accepted date span as cold seed: 2024..2035
    sub 88
    cp 24
    jr nc, next_rtc_unchanged
    ld a, c
    and 31
    jr z, next_rtc_unchanged
    ld a, b
    and 1
    add a, a
    add a, a
    add a, a
    ld b, a
    ld a, c
    and $E0
    rlca
    rlca
    rlca
    or b
    jr z, next_rtc_unchanged
    cp 13
    jr nc, next_rtc_unchanged

    ld a, d
    and $F8
    rrca
    rrca
    rrca
    cp 24
    jr nc, next_rtc_unchanged
    ld h, a
    ld a, d
    and 7
    add a, a
    add a, a
    add a, a
    ld b, a
    ld a, e
    and $E0
    rlca
    rlca
    rlca
    or b
    cp 60
    jr nc, next_rtc_unchanged
    ld c, a

    ld a, l
    ld (_rtc_seconds), a
    ld a, (_time_hour)
    cp h
    jr nz, next_rtc_changed
    ld a, (_time_minute)
    cp c
    jr z, next_rtc_valid
next_rtc_changed:
    ld a, h
    ld (_time_hour), a
    ld a, c
    ld (_time_minute), a
    ld a, 3
    jr next_rtc_return
next_rtc_valid:
    ld a, 1
    jr next_rtc_return
next_rtc_unchanged:
    xor a
next_rtc_return:
    ; Cache invalidation preserves A; keep the existing zero-extended result.
    call _input_cache_invalidate
    ld l, a
    ld h, 0
    ret
