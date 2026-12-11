IFDEF SPECTALK_NEXT
    defc SPECTALK_PRELOAD = 0
ELSE
IFDEF SPECTALK_SPECTRANEXT
    defc SPECTALK_PRELOAD = 0
ELSE
    defc SPECTALK_PRELOAD = 1
ENDIF
ENDIF
INCLUDE "../include/memory_map.inc"
SECTION code_user
EXTERN _config_load
EXTERN _overlay_slot
IFDEF SPECTALK_NEXT
EXTERN _next_startup_msg_ovl
    dw 2
    dw cold_config_entry
    dw _next_startup_msg_ovl
ELSE
    dw 1
    dw cold_config_entry
ENDIF
cold_config_entry:
IF SPECTALK_PRELOAD
    call preload_classic
ENDIF
    call _config_load
    ld a,l
    ld (_overlay_slot),a
    ret

IF SPECTALK_PRELOAD
IFDEF SPECTALK_CLASSIC128
EXTERN _ovl_bank_ok
EXTERN ovl_bank_fetch
ELSE
EXTERN _dmc_bank_ok, _dmc_extended
EXTERN dmc_extended_init, _dmc_wire_init, dmc_copy, dmc_partial_map
INCLUDE "dmc_dat_size.inc"
INCLUDE "dmc_partial_defs.inc"
IF DMC_DAT_EXPECTED_SIZE < 1
    defb 1/0
ENDIF
ENDIF
EXTERN ovl_bank_slot
EXTERN ovl_bank_store
EXTERN _dat_open
EXTERN _dat_ram, _wire_bank_ready
EXTERN _dat_len
EXTERN _ovl_keep
EXTERN _esx_handle
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
EXTERN _esx_fread
EXTERN _esx_fseek_set
EXTERN _ring_buffer
EXTERN _input_cache_invalidate

PRE_BLOCK       EQU 2048
EXTERN pre_dots, pre_spin

; Classic with proved 128K or divMMC banks: copy every cacheable overlay
; to its slot and SPECTALK.DAT to RAM banks before use, turning the spinner
; per block. overlay_exec left this overlay's atlas header in the ring.
preload_classic:
IFDEF SPECTALK_CLASSIC128
    ld a,(_ovl_bank_ok)
ELSE
    ld a,(_dmc_bank_ok)
ENDIF
    or a
    ret z                       ; no proved cache: no screen changes or OUTs
pre_start:
    push ix
    push iy
    call pre_run
    pop iy
    pop ix
    jp _input_cache_invalidate ; esxDOS may have used the Printer buffer

pre_run:
IFDEF SPECTALK_CLASSIC48
    ; Run range probes BEFORE pre_atlas is copied into _overlay_slot + 7,
    ; because dmc_claim_range uses _overlay_slot + 0..33 as scratch.
    call dmc_extended_init
    ld a,(_dmc_extended)
    or a
    call z,_dmc_wire_init
ENDIF
    ld hl,_ring_buffer
    ld de,pre_atlas
    ld bc,64                    ; the header overlay_exec validated
    ldir
IFDEF SPECTALK_CLASSIC128
    ; Banks 4, 6, 1, 3 and 7 must each keep their own marker (its port value)
    ; at _dat_ram's address while bank 0 keeps its cleared byte: an alias or
    ; an unwritable bank fails here and the SD keeps serving everything.
    ld hl,pre_ports
pre_mark:
    ld a,(hl)
    or a
    jr z,pre_marked
    push hl
    ld de,_dat_ram
    ld bc,1
    call ovl_bank_store
    pop hl
    inc hl
    jr pre_mark
pre_marked:
    ld hl,pre_ports
pre_verify:
    ld a,(hl)
    or a
    jr z,pre_verified
    push hl
    ld hl,_dat_ram
    ld de,pre_byte
    ld bc,1
    call ovl_bank_fetch
    pop hl
    ld a,(pre_byte)
    cp (hl)
    inc hl
    jr z,pre_verify
pre_fail:
    xor a
    ld (_dat_ram),a             ; a bank aliased to bank 0 marked this byte
    ret
pre_verified:
    ld a,(_dat_ram)
    or a
    jr nz,pre_fail
ENDIF

    ; Black screen below SPCTLK9's third, which crt_init blacked: the middle
    ; and bottom bitmap thirds too, so nothing the loader left shows through.
    ld hl,0x4800
    ld de,0x4801
    ld bc,0x12FF
    ld (hl),l
    ldir
    ; Ring: 8 dots of rows narrow, wide, wide, narrow, narrow being the wide
    ; mask without its edge pixels, each cell in its start colour.
    ld hl,pre_dots
    ld b,8
pre_dot:
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)                   ; wide mask
    inc hl
    ld a,c
    rrca                        ; a rotate: no mask sets both bit 0 and bit 7
    and c
    ld (de),a                   ; parked in the first row
    ex de,hl
    add a,a
    and (hl)
    ld (hl),a
    inc h
    ld (hl),c
    inc h
    ld (hl),c
    inc h
    ld (hl),a
    ld h,0x59                   ; the cell's attribute: rows 10-12 share the low byte
    ex de,hl
    ldi                         ; start colour; BC drops in C only, the mask is never 0
    djnz pre_dot
    ; loading... in the bow font, 5 bytes per
    ; scanline from scanline 1 of row 14, col 13, in white ink.
    ld hl,pre_text
    ld de,0x49CD
pre_line:
    ld c,5                      ; B is 0 after DJNZ and LDIR
    ldir
    ld e,0xCD
    inc d
    ld a,d
    cp 0x4F
    jr nz,pre_line
    ld hl,0x59CD
    ld b,5
pre_ink:
    ld (hl),0x07
    inc hl
    djnz pre_ink

    ; Overlays: the same bounds and length check as overlay_exec's SD load.
    ld a,(_ovl_keep)
    ld (_esx_handle),a
    ld ix,pre_atlas + 8
    xor a
pre_ovl:
    ld (pre_id),a
    call ovl_bank_slot          ; CF: id 8 or past the cached ids
    jr c,pre_ovl_next
    ld (pre_len),hl
    ld (pre_port),a
    ld e,0
    ld (pre_dest),de
    ld l,(ix+2)
    ld h,(ix+3)
    ld (_esx_count),hl
    dec hl
    ld a,h
    cp PRE_BLOCK >> 8
    jr nc,pre_ovl_next          ; size 0 or over 2048
    ld l,(ix+0)
    ld h,(ix+1)
    ld a,h
    or a
    jr nz,pre_ovl_seek
    ld a,l
    cp 64
    jr c,pre_ovl_next           ; payload inside the header
pre_ovl_seek:
    call _esx_fseek_set
    dec l
    jr nz,pre_ovl_next
    call pre_fread_ring
    jr nz,pre_ovl_next          ; short read: this id stays on the SD
    ld a,(pre_port)
    ld de,(pre_dest)
    ld hl,_ring_buffer
    call ovl_bank_store
    jr c,pre_ovl_next           ; failed signature: never publish a cache hit
    ld hl,(pre_len)
IFDEF SPECTALK_CLASSIC128
    ld bc,(_esx_count)
ENDIF
    ld (hl),c
    inc hl
    ld (hl),b
    call pre_spin
pre_ovl_next:
    ld bc,4
    add ix,bc
    ld a,(pre_id)
    inc a
    ld hl,pre_atlas + 5         ; atlas count
    cp (hl)
    jr c,pre_ovl

IFDEF SPECTALK_CLASSIC128
    ; SPECTALK.DAT in order: offset o goes to bank 1, 3 or 7 (o >> 14) at
    ; $C000 + (o & $3FFF). _dat_ram turns 1 only after the file's last byte.
    call _dat_open              ; kept handle rewound, or _esx_handle 0
    ld a,(_esx_handle)
    or a
    ret z
pre_dat:
    ld a,(_esx_handle)
    ld ix,_ring_buffer
    ld bc,PRE_BLOCK
    rst 8
    defb 0x9D                   ; F_READ: carry is a fault, a short count the end
    ret c
    ld a,b
    or c
    jr z,pre_dat_done_128       ; the file ended on a block boundary
    push bc
    ld de,(_dat_len)
    ld hl,pre_ports + 2         ; banks 1, 3 and 7 in DAT order
    ld a,d
    rlca
    rlca
    and 3
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a
    ld a,d
    or 0xC0
    ld d,a
    ld a,(hl)
    ld hl,_ring_buffer
    call ovl_bank_store
    pop bc
    ld hl,(_dat_len)
    add hl,bc
    ld (_dat_len),hl
    call pre_spin
    ld a,b
    cp PRE_BLOCK >> 8
    jr c,pre_dat_done_128       ; a short block ends the file
    ld a,h
    cp 0xC0
    jr c,pre_dat
    ret                         ; 48 KiB or more: shortcut, a DAT of exactly 49152 B stays on the SD
pre_dat_done_128:
    xor a
    ld (_wire_bank_ready),a     ; the new DAT contains packed wire patches
    inc a
    ld (_dat_ram),a
    ret
ELSE
pre_dat_dmc:
    xor a
    ld (_dat_ram),a
    ld (_wire_bank_ready),a
    ld h,a
    ld l,a
    ld (_dat_len),hl
    call _dat_open
    ld a,(_esx_handle)
    or a
    ret z
    ld a,(_dmc_extended)
    or a
    jr z,pre_dmc_partial
IF DMC_DAT_EXPECTED_SIZE <= 45056
pre_ext_block:
    ld hl,DMC_DAT_EXPECTED_SIZE
    ld de,(_dat_len)
    or a
    sbc hl,de
    jr z,pre_ext_eof
    call pre_min_block
    call pre_read_ring
    jp nz,pre_dmc_fail
    ld de,(_dat_len)
    ld a,d
    rrca
    rrca
    rrca
    rrca
    and $0f
    or MM_DMC_PORT_DAT
    ld h,a
    ld a,d
    and $0f
    or $20
    ld d,a
    ld a,h
    ld hl,_ring_buffer
    call dmc_copy
    jp c,pre_dmc_fail
    ld hl,(_dat_len)
    add hl,bc
    ld (_dat_len),hl
    call pre_spin
    jr pre_ext_block
pre_ext_eof:
    ld a,2
    jp pre_eof_commit
ENDIF
pre_dmc_partial:
IF DMC_PARTIAL_PLAN
    ld iy,dmc_partial_map
    ld b,DMC_PARTIAL_COUNT
pre_part_row:
    push bc
    ld l,(iy+0)
    ld h,(iy+1)
    call _esx_fseek_set
    dec l
    jr nz,pre_part_seek_fail
    ld l,(iy+2)
    ld h,(iy+3)
    ld e,(iy+0)
    ld d,(iy+1)
    or a
    sbc hl,de
    ld e,(iy+4)
    ld d,(iy+5)
pre_part_piece:
    push hl
    push de
    call pre_min_block
    call pre_read_ring
    pop de
    jr nz,pre_part_fail
    ld hl,_ring_buffer
    ld a,(iy+6)
    call dmc_copy
    jr c,pre_part_fail
    ex de,hl
    add hl,bc
    call pre_spin               ; preserves HL, BC, IX
    ex de,hl
    pop hl
    or a
    sbc hl,bc
    ld a,h
    or l
    jr nz,pre_part_piece
    ld de,7
    add iy,de
    pop bc
    djnz pre_part_row
    ld hl,DMC_PARTIAL_SIZE
    ld (_dat_len),hl
    ld a,3
    jr pre_eof_commit
pre_part_fail:
    pop hl
pre_part_seek_fail:
    pop bc
ENDIF
pre_dmc_fail:
    ld hl,0
    ld (_dat_len),hl
    jp _dat_open

pre_min_block:
    ld bc,PRE_BLOCK
    or a
    sbc hl,bc
    ret nc
    add hl,bc
    ld b,h
    ld c,l
    ret

pre_eof_check:
    ld ix,_ring_buffer
    ld bc,1
    ld a,(_esx_handle)
    rst 8
    defb $9d
    jr nc,pre_eof_nc
    xor a
    inc a
    ret
pre_eof_nc:
    ld a,b
    or c
    ret

pre_eof_commit:
    push af
    call pre_eof_check
    pop bc
    jr nz,pre_dmc_fail
    ld a,b
ENDIF
pre_dat_done:
    ld (_dat_ram),a
    ret

; Input: BC = byte count (> 0), or call pre_fread_ring with (_esx_count) already set.
; Output: Z if exact bytes read into _ring_buffer; BC = (_esx_count), IX/IY preserved.
pre_read_ring:
    ld (_esx_count),bc
pre_fread_ring:
    ld hl,_ring_buffer
    ld (_esx_buf),hl
    call _esx_fread
    ld hl,(_esx_result)
    ld bc,(_esx_count)
    or a
    sbc hl,bc
    ret

; loading... from src/font_alt.bin's glyph nibbles, 6 scanlines of 5 bytes.
pre_text:
    defb 0x80, 0x02, 0x40, 0x00, 0x00
    defb 0x8E, 0xE2, 0x0E, 0xE0, 0x00
    defb 0x8A, 0x2E, 0xCA, 0xA0, 0x00
    defb 0x8A, 0xEA, 0x4A, 0xE0, 0x00
    defb 0x8A, 0xAA, 0x4A, 0x2C, 0xCC
    defb 0x6E, 0xEE, 0xEA, 0xEC, 0xCC

IFDEF SPECTALK_CLASSIC128
pre_ports:
    defb MM_128_PORT_OVL, MM_128_PORT_DATA
    defb MM_128_PORT_DAT0, MM_128_PORT_DAT1, MM_128_PORT_DAT2, 0
ENDIF
defc pre_id     = _overlay_slot
defc pre_byte   = _overlay_slot + 1
defc pre_port   = _overlay_slot + 2
defc pre_len    = _overlay_slot + 3
defc pre_dest   = _overlay_slot + 5
defc pre_atlas  = _overlay_slot + 7
ENDIF
