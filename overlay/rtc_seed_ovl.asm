;; rtc_seed_ovl.asm -- cold startup RTC detection.
;; Entry 1 in SPCTLK5.OVL. Tries the documented esxDOS/Next driver RTC API,
;; then M_GETDATE, then a last-resort direct DivTIESUS PCF8563 read.

SECTION code_user

PUBLIC _rtc_seed_ovl
IFDEF SPECTALK_NEXT
PUBLIC _next_esp_reset_ovl
EXTERN _frame_wait
ENDIF

EXTERN _overlay_slot
EXTERN _sntp_tz
EXTERN _sntp_tz_last
EXTERN _time_hour
EXTERN _time_minute
EXTERN _time_second
EXTERN _last_frames_lo
EXTERN _tick_accum
EXTERN _input_cache_invalidate
IFDEF SPECTALK_NEXT
EXTERN _next_rtc_drvapi
EXTERN _next_rtc_getdate
EXTERN _rtc_seconds
ELSE
IFNDEF SPECTALK_SPECTRANEXT
EXTERN _classic_rtc_mask
ENDIF
ENDIF

DEFC ZXUNOADDR  = $FC3B
DEFC M_GETDATE  = $8E
DEFC M_DRVAPI   = $92
DEFC I2CREG     = $F8
DEFC I2CADDR_W  = $A2
DEFC I2CADDR_R  = $A3
DEFC SCL0SDA0   = 0
DEFC SCL0SDA1   = 1
DEFC SCL1SDA0   = 2
DEFC SCL1SDA1   = 3
DEFC TZ_RTC     = 127
IFDEF SPECTALK_NEXT
DEFC NEXTREG_SELECT = $243B
DEFC NEXTREG_RESET  = $02
ENDIF

IFDEF SPECTALK_SPECTRANEXT
_rtc_seed_ovl:
    ld a, (_sntp_tz_last)
    ld (_sntp_tz), a
    jp _input_cache_invalidate
ELSE

_rtc_seed_ovl:
IFNDEF SPECTALK_NEXT
    xor a
    ld (_classic_rtc_mask),a
ENDIF
    call rtc_try_drvapi
    jr nc, rtc_seed_ok
rtc_try_getdate_seed:
    call rtc_try_getdate
    jr nc, rtc_seed_ok
rtc_try_pcf_seed:
IFDEF SPECTALK_NEXT
    jr rtc_seed_fail
ELSE
    call rtc_try_pcf8563
    jr c, rtc_seed_fail
ENDIF

rtc_seed_ok:
    ld a, (_sntp_tz)
    cp TZ_RTC
    jr nz, rtc_seed_done
    ld hl, _overlay_slot + 2
    ld a, (hl)
    ld (_time_hour), a
    dec hl
    ld a, (hl)
    ld (_time_minute), a
    dec hl
    ld a, (hl)
    ld (_time_second), a
IFDEF SPECTALK_NEXT
    ld (_rtc_seconds), a
ENDIF
    ld a, (23672)
    ld (_last_frames_lo), a
    ld hl, 0
    ld (_tick_accum), hl
    jr rtc_seed_done

rtc_seed_fail:
    ld a, (_sntp_tz_last)
    ld (_sntp_tz), a

rtc_seed_done:
    jp _input_cache_invalidate

; --- esxDOS / NextZXOS RTC paths --------------------------------------------

rtc_try_drvapi:
    push iy
    push ix
    ld iy, $5C3A
    xor a
    ld b, a                   ; B=0: query RTC
    ld c, a                   ; C=0: driver API
    ld d, a
    ld e, a
    ld h, a
    ld l, a
IFDEF SPECTALK_NEXT
    call _next_rtc_drvapi
ELSE
    rst 8
    defb M_DRVAPI
ENDIF
    jr rtc_esx_epilogue

rtc_try_getdate:
    push iy
    push ix
    ld iy, $5C3A
IFDEF SPECTALK_NEXT
    call _next_rtc_getdate
ELSE
    rst 8
    defb M_GETDATE
ENDIF

rtc_esx_epilogue:
    pop ix
    pop iy
    ret c

; Single-pass MS-DOS date/time decode: validates and stores hour/min/sec.
; Returns CF=0 on success, CF=1 on failure (date/time out of range).
; B,C = MS-DOS date encoding. D,E = MS-DOS time encoding.
; Stores hour at _overlay_slot+2, minute at +1, seconds at +0.
rtc_try_msdos_regs:
rtc_decode_msdos:
    ld a, b
    sub 88                    ; accepted year span: 2024..2035
    cp 24
    jr nc, rtc_fail
    ld a, c
    and 31                    ; day
    jr z, rtc_fail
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
    or b                      ; month
    jr z, rtc_fail
    cp 13
    jr nc, rtc_fail

    ld a, d                   ; hour = D >> 3
    and $F8
    rrca
    rrca
    rrca
    cp 24
    jr nc, rtc_fail
    ld (_overlay_slot + 2), a

    ld a, d                   ; minute = ((D & 7) << 3) | (E >> 5)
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
    jr nc, rtc_fail
    ld (_overlay_slot + 1), a

    ld a, e                   ; seconds/2 must be 0..29
    and 31
    cp 30
    jr nc, rtc_fail
    add a, a                  ; seconds = (seconds/2) * 2; CF stays clear
    ld (_overlay_slot), a
    ret

rtc_fail:
    scf
    ret

IFDEF SPECTALK_NEXT
; NextReg #02 bit 7 resets the shared expansion bus and internal ESP.
; The caller owns the bounded boot/ready wait and may request a second pulse.
_next_esp_reset_ovl:
    ld e, $80
    call next_esp_reset_write
    ld b, 25                  ; hold reset for at least 0.4 s at 60 Hz
next_esp_reset_hold:
    call _frame_wait
    djnz next_esp_reset_hold

    ld e, 0
    call next_esp_reset_write
    ret

next_esp_reset_write:
    di
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_RESET
    out (c), a
    inc b
    out (c), e
    ret
ENDIF

IFNDEF SPECTALK_NEXT
; --- DivTIESUS PCF8563 direct path ------------------------------------------

rtc_try_pcf8563:
    ld a, 1
rtc_pcf_mask_loop:
    ld (i2c_rx_mask + 1), a
    push af
    call rtc_try_pcf8563_mask
    jr nc, rtc_pcf_mask_ok
    pop af
    add a, a
    jr nc, rtc_pcf_mask_loop
    scf
    ret
rtc_pcf_mask_ok:
    pop af
    ld (_classic_rtc_mask),a
    or a
    ret

rtc_try_pcf8563_mask:
    ld bc, ZXUNOADDR
    ld a, I2CREG
    out (c), a
    inc b                     ; BC = $FD3B, I2C data register
    di

    call i2c_start
    ld a, I2CADDR_W
    call i2c_send_byte
    ld a, 2                   ; PCF8563 VL_seconds register
    call i2c_send_byte

    call i2c_start            ; repeated START for read
    ld a, I2CADDR_R
    call i2c_send_byte

    ld hl, _overlay_slot
    ld e, 6
rtc_pcf_read_ack:
    call i2c_read_byte
    ld (hl), a
    inc hl
    call i2c_ack
    dec e
    jr nz, rtc_pcf_read_ack

    call i2c_read_byte
    ld (hl), a
    call i2c_nack
    call i2c_stop
    ; Leave IM1 disabled: mainline only enables it through guarded wait paths
    ; that set IY=0x5C3A for the ROM ISR.
    jp pcf_validate_commit

i2c_start:
    ld a, SCL1SDA1
    out (c), a
    ld a, SCL1SDA0
    out (c), a
    ret

i2c_stop:
    ld a, SCL0SDA0
    out (c), a
    ld a, SCL1SDA0
    out (c), a
    ld a, SCL1SDA1
    out (c), a
    ret

i2c_send_byte:
    scf
i2c_tx_bit:
    adc a, a
    jr z, i2c_nack            ; release SDA and clock ACK, like DivTIESUS .ntpdate
    call c, i2c_nack
    call nc, i2c_ack
    and a
    jr i2c_tx_bit

i2c_nack:
    ld d, SCL0SDA1            ; D = 1 (SCL low, SDA high)
    jr i2c_clock_pulse
i2c_ack:
    ld d, SCL0SDA0            ; D = 0 (SCL low, SDA low)
i2c_clock_pulse:
    out (c), d                ; SCL0 + SDA
    set 1, d                  ; bit 1 = SCL high
    out (c), d                ; SCL1 + SDA
    res 1, d                  ; bit 1 = SCL low
    out (c), d                ; SCL0 + SDA
    ret

i2c_read_byte:
    push hl
    push de
    ld e, 8
    ld h, 0
i2c_rx_bit:
    ld d, SCL0SDA1
    out (c), d
    ld d, SCL1SDA1
    out (c), d
    in d, (c)
    ld a, d
i2c_rx_mask:
    and 1
    add a, $ff
    rl h
    ld d, SCL0SDA1
    out (c), d
    dec e
    jr nz, i2c_rx_bit
    ld a, h
    pop de
    pop hl
    ret

pcf_validate_commit:
    ld hl, _overlay_slot
    ld a, (hl)                ; seconds: VL bit + BCD seconds
    bit 7, a
    jr nz, pcf_fail
    and $7F
    ld d, 60
    call pcf_bcd_below
    ret c
    ld (hl), a

    inc hl
    ld a, (hl)                ; minutes
    and $7F
    ld d, 60
    call pcf_bcd_below
    ret c
    ld (hl), a

    inc hl
    ld a, (hl)                ; hours
    and $3F
    ld d, 24
    call pcf_bcd_below
    ret c
    ld (hl), a

    inc hl
    ld a, (hl)                ; day
    and $3F
    ld d, 32
    call pcf_bcd_below
    ret c
    or a
    jr z, pcf_fail

    inc hl                    ; skip weekday
    inc hl
    ld a, (hl)                ; month, century bit ignored
    and $1F
    ld d, 13
    call pcf_bcd_below
    ret c
    or a
    jr z, pcf_fail
    inc hl
    ld a, (hl)                ; year 24..35 -> 2024..2035
    ld d, 36
    call pcf_bcd_below
    ret c
    cp 24
    jr c, pcf_fail

    or a
    ret

pcf_bcd_below:
    call bcd_to_bin
    ret c
    cp d
    ccf
    ret
pcf_fail:
bcd_fail:
    scf
    ret

bcd_to_bin:
    ld b, a
    and $0F
    cp 10
    jr nc, bcd_fail
    ld c, a
    ld a, b
    and $F0
    rrca
    rrca
    rrca
    rrca
    ld b, a
    add a, a                  ; tens * 2
    add a, a                  ; tens * 4
    add a, b                  ; tens * 5
    add a, a                  ; tens * 10
    add a, c
    or a
    ret

ENDIF
ENDIF
