; Experimental data reader, not linked into the application.
; Profile: 128 KiB divMMC, bank 15 exclusively owned, stock esxDOS 0.8.9 NMI.
; Caller is under DI; code and stack remain above $4000. No ROM calls here.
; Bank layout: main font $2000 (288B), Ikkle $2120 (128B), signature $2200.
; Reserve $3DF0..$3DFF and seed $3DF9=15 before allowing NMI during reads.

bank_packed_left:
    push de
    ld de,bank_left
    jr bank_packed_common
bank_packed_right:
    push de
    ld de,bank_right
bank_packed_common:
    ld l,a
    ld h,0
    ld c,l
    ld b,h
    add hl,hl
    add hl,bc
    ld bc,$2000-96
    add hl,bc
    call bank_copy3
    pop de
    ret

bank_ikkle:
    ld de,bank_left
    call bank_copy3
    ld d,(hl)
    inc hl
    ld e,(hl)
    ret

; HL=bank source, DE=RAM destination; returns HL=validated copy.
; Preserves BC/DE/IX/IY. Two destinations keep both paired glyphs alive.
; Ikkle consumes only two bytes; the third stays within our bank allocation.
bank_copy3:
    push bc
    push de
    ld b,8
bank_retry:
    push bc
    push hl
    push de
    ld a,$8F
    out ($E3),a
bank_after_map:
    ldi
bank_mid_copy:
    ldi
    ldi
bank_before_signature:
    ld hl,($2200)
    ld de,$39C7
    or a
    sbc hl,de
    jr nz,bank_failed
bank_signature_second:
    ld hl,($2202)
    ld de,$A65D
    or a
    sbc hl,de
    jr nz,bank_failed
bank_validated:
    xor a
bank_before_unmap:
    out ($E3),a
    pop de
    pop hl
    pop bc
    ex de,hl
    pop de
    pop bc
bank_return:
    ret
bank_failed:
    xor a
    out ($E3),a
    pop de
    pop hl
    pop bc
    ; Probe instrumentation: six code bytes plus a one-byte counter.
    push hl
    ld hl,bank_retries
    inc (hl)
    pop hl
    djnz bank_retry
    pop de
    pop bc
    jp probe_failed           ; never publish an unvalidated glyph
bank_reader_end:
