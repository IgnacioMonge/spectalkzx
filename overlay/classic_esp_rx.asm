; Direct bounded AT receive while the Classic ring contains executable code.
SECTION code_user
PUBLIC _classic_esp_frame, _classic_esp_flush, _classic_esp_rollback
EXTERN uartRead, _rx_line, _rx_pos, _rx_last_len, _rx_overflow

; L=0 discards; L=1 captures; L=2 holds the pending line for a frame.
; ROM IY is installed only while IM1 is enabled; the caller resumes DI.
_classic_esp_frame:
    ld c,l
    ld hl,(_rx_pos)
    ld (esp_before),hl
    ld de,_rx_line
    add hl,de
    ex de,hl
    push iy
    ld iy,$5C3A
    ld a,($5C78)
    ld b,a
    ei
esp_poll:
    ld a,($5C78)
    cp b
    jr nz,esp_frame_end
    bit 1,c
    jr nz,esp_poll             ; CTS holds later bytes until caller sees this line.
    push bc
    call uartRead
    pop bc
    jr nc,esp_poll
    bit 0,c
    jr z,esp_poll
    cp 13
    jr z,esp_poll
    cp 10
    jr z,esp_line
    or a
    jr z,esp_overflow          ; Same invalid-line contract as the ring parser.
    ld hl,_rx_line + 510
    or a
    sbc hl,de
    jr z,esp_overflow
    ld (de),a
    inc de
    jr esp_poll
esp_overflow:
    ld a,1
    ld (_rx_overflow),a
    jr esp_poll
esp_line:
    xor a
    ld (de),a
    ld hl,_rx_line
    or a
    sbc hl,de
    jr z,esp_reset
    ld a,(_rx_overflow)
    or a
    jr nz,esp_reset
    ex de,hl
    ld de,_rx_line
    or a
    sbc hl,de
    ld (_rx_last_len),hl
    set 1,c
esp_reset:
    xor a
    ld (_rx_overflow),a
    ld de,_rx_line
    jr esp_poll
esp_frame_end:
    di
    pop iy
    ld hl,0 - _rx_line
    add hl,de
    ld (_rx_pos),hl
    ld a,c
    and 2
    rrca
    ld l,a
    ret

; Bound absent-port/continuous input just like the resident 2x255-byte flush.
_classic_esp_flush:
    ld de,510
esp_flush_loop:
    call uartRead
    dec de
    ld a,d
    or e
    jr nz,esp_flush_loop
    xor a
    ld (_rx_line),a
    ld (_rx_overflow),a
    ld hl,0
    ld (_rx_pos),hl
    ret

; BREAK beats parsing: retain only bytes received during this frame, as the
; original ring consumer discards its earlier partial rx_line on return.
; L=complete flag, out L=adjusted flag; mainline DI, IX/IY preserved.
_classic_esp_rollback:
    ld a,l
    push af
    ld de,(esp_before)
    ld a,d
    or e
    jr nz,esp_rollback_live
    pop af
    ret
esp_rollback_live:
    ld hl,(_rx_pos)
    pop af
    or a
    jr z,esp_rollback_length
    ld hl,(_rx_last_len)
esp_rollback_length:
    push af
    or a
    sbc hl,de
    jr c,esp_rollback_skip
    push hl
    ld b,h
    ld c,l
    ld hl,_rx_line
    add hl,de
    ld de,_rx_line
    ld a,b
    or c
    jr z,esp_rollback_copied
    ldir
esp_rollback_copied:
    xor a
    ld (de),a
    pop hl
    pop af
    or a
    jr z,esp_rollback_partial
    ld (_rx_last_len),hl
    ld a,h
    or l
    ld l,0
    ret z
    inc l
    ret
esp_rollback_partial:
    ld (_rx_pos),hl
    ld l,0
    ret
esp_rollback_skip:
    pop af
    ld l,a
    ret
esp_before: defw 0
