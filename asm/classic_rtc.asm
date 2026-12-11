; DivTIESUS runtime clock: direct PCF8563 reads, never firmware or overlays.
; The clock owns fmt_buf here; UART polling does not use this transient buffer.
DEFC classic_rtc_raw = $5BE7

SECTION code_user
PUBLIC _classic_clock_tick
PUBLIC _classic_rtc_mask
DEFC _classic_rtc_mask = classic_rtc_mask_instruction + 1
EXTERN _tick_accum, _time_second, _time_hour, _time_minute
EXTERN _net_pump_rx, _draw_clock

_classic_clock_tick:
    ld a, (_classic_rtc_mask)
    or a
    jp z, classic_clock_software
    ; Only the last catch-up tick samples the bus.
    ; FRAMES delta <=255: after subtracting 50 the remainder fits one byte.
    ld a, (_tick_accum)
    cp 50
    jp nc, classic_clock_software
    call _net_pump_rx
    ld bc,$FC3B
    ld a,$F8
    out (c),a
    inc b
    call classic_i2c_start
    ld a,$A2
    call classic_i2c_send
    ld a,2
    call classic_i2c_send
    call classic_i2c_start
    ld a,$A3
    call classic_i2c_send
    ld hl,classic_rtc_raw
classic_rtc_read:
    ld e,8
    ld d,0
classic_rtc_bit:
    ld a,1
    out (c),a
    ld a,3
    out (c),a
    in a,(c)
classic_rtc_mask_instruction:
    and 0                       ; installed only by successful cold detection
    add a,$FF
    rl d
    ld a,1
    out (c),a
    dec e
    jr nz,classic_rtc_bit
    ld (hl),d
    inc hl
    ld a,l
    cp (classic_rtc_raw+3) & 255
    jr z,classic_rtc_stop
    ld d,0
    call classic_i2c_pulse
    jr classic_rtc_read
classic_rtc_stop:
    ld d,1
    call classic_i2c_pulse
    xor a
    out (c),a
    ld a,2
    out (c),a
    inc a
    out (c),a
    call _net_pump_rx
    ld hl,classic_rtc_raw
    ld d,$60
    call classic_rtc_bcd
    jr c,classic_clock_software
    inc hl
    call classic_rtc_bcd
    jr c,classic_clock_software
    inc hl
    ld d,$24
    call classic_rtc_bcd
    jr c,classic_clock_software
    ld hl,(classic_rtc_raw+1)
    ld a,h
    ld h,l
    ld l,a
    ld de,(_time_hour)
    sbc hl,de
    ret z
    add hl,de
    ld (_time_hour),hl
    jr classic_clock_draw

classic_clock_software:
    ld a,(_time_second)
    or a
    ret nz
    ld hl,_time_minute
    inc (hl)
    ld a,(hl)
    cp 60
    jr c,classic_clock_draw
    ld (hl),0
    dec hl
    inc (hl)
    ld a,(hl)
    cp 24
    jr c,classic_clock_draw
    ld (hl),0
classic_clock_draw:
    jp _draw_clock

; Raw bounds also reject VL, reserved high bits and a disconnected bus ($FF).
classic_rtc_bcd:
    ld a,(hl)
    cp d
    ccf
    ret c
    and 15
    cp 10
    ccf
    ret c
    ld c,a
    ld a,(hl)
    and $F0
    rrca
    ld b,a                      ; tens * 8
    rrca
    rrca                        ; tens * 2
    add a,b
    add a,c
    ld (hl),a
    ret                         ; validated result <=59 leaves carry clear
classic_i2c_start:
    ld a,3
    out (c),a
    dec a
    out (c),a
    ret
classic_i2c_send:
    scf
classic_i2c_tx:
    adc a,a
    jr z,classic_i2c_release
    ld d,0
    rl d
    call classic_i2c_pulse
    jr classic_i2c_tx
classic_i2c_release:
    ld d,1
classic_i2c_pulse:
    out (c),d
    set 1,d
    out (c),d
    res 1,d
    out (c),d
    ret
