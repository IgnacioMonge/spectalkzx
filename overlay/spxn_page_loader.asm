;; Spectranext init-only overlay loader. Runs after the atlas header in the
;; first 320 bytes of ring_buffer and stages reads through the 512-byte slice.

INCLUDE "../include/memory_map.inc"
SECTION code_user

PUBLIC _spxn_page_bootstrap

EXTERN _ring_buffer
EXTERN _esx_fread
EXTERN _esx_fclose
EXTERN _esx_fseek_set
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
EXTERN _input_cache_invalidate
EXTERN _spxn_overlay_page
EXTERN _spxn_overlay_len

OVL_ATLAS_HEADER_LEN EQU 64
OVL_CODE_BASE        EQU MM_SPXN_PAGE_B
SPXN_STAGE_SIZE      EQU 512
SPXN_STAGE_BASE      EQU _ring_buffer + SPXN_STAGE_SIZE

; A=atlas id. Return carry clear on success, set on validation/I/O failure.
_spxn_page_bootstrap:
    ld c, a
    call boot_select
    jr c, boot_fail_close
    call _esx_fseek_set
    ld a, l
    or a
    jr z, boot_fail_close

boot_copy_setup:
    ld hl, (_spxn_overlay_len)
    ld (boot_remaining), hl
    ld hl, OVL_CODE_BASE
    ld (boot_copy_dst), hl

boot_read_loop:
    ld hl, (boot_remaining)
    ld a, h
    or l
    jr z, boot_success
    ld de, SPXN_STAGE_SIZE
    or a
    sbc hl, de
    jr nc, boot_full_chunk
    add hl, de
    ld b, h
    ld c, l
    ld hl, 0
    jr boot_chunk_ready
boot_full_chunk:
    ld bc, SPXN_STAGE_SIZE
boot_chunk_ready:
    ld (boot_remaining), hl
    ld (_esx_count), bc
    ld hl, SPXN_STAGE_BASE
    ld (_esx_buf), hl
    call _esx_fread
    ld hl, (_esx_result)
    ld de, (_esx_count)
    or a
    sbc hl, de
    jr nz, boot_fail_close

    di
    call SPXN_PAGEIN
    ld a, (_spxn_overlay_page)
    call SPXN_SET_PAGE_B
    ld hl, SPXN_STAGE_BASE
    ld de, (boot_copy_dst)
    ld bc, (_esx_count)
    ldir
    ld (boot_copy_dst), de
    call SPXN_PAGEOUT
    jr boot_read_loop

boot_fail_close:
    scf
    jr boot_close
boot_success:
    or a
boot_close:
    push af
    call _esx_fclose
    call _input_cache_invalidate
    pop af
    ret

; Header format: STOA/version/count/header_len, then <offset,size> words.
; Input: C = atlas id. Output: CF=0, HL = offset, (_spxn_overlay_len) = size; or CF=1.
boot_select:
    ld hl, _ring_buffer
    ld de, boot_magic
    ld b, 5
boot_magic_loop:
    ld a, (de)
    cp (hl)
    jr nz, boot_bad
    inc hl
    inc de
    djnz boot_magic_loop
    ld a, c                     ; A = atlas id; HL = _ring_buffer + 5 (count)
    cp (hl)
    jr nc, boot_bad
    add a, a
    add a, a
    add a, 3                    ; offset from _ring_buffer+5 to table entry
    ld e, a
    ld d, 0
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld b, (hl)
    ld a, b
    or c
    jr z, boot_bad
    dec bc                      ; valid size 1..4096 -> 0..4095 ($0000..$0FFF)
    ld a, b
    cp MM_SPXN_PAGE_SIZE >> 8
    jr nc, boot_bad
    inc bc
    ld (_spxn_overlay_len), bc
    ex de, hl
    ld de, OVL_ATLAS_HEADER_LEN + 256
    or a
    sbc hl, de
    jr c, boot_bad
    add hl, de
    add hl, bc
    jr c, boot_bad        ; selected payload must not wrap the atlas offset
    or a
    sbc hl, bc
    ret
boot_bad:
    scf
    ret

boot_magic:
    DEFM "STOA"
    DEFB 1
boot_copy_dst:
    DEFW 0
boot_remaining:
    DEFW 0
