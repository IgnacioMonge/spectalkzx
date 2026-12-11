; Wireframe ABOUT uses the same render/close/tick ABI as SPCTLK2.
SECTION code_user
EXTERN _about_render_ovl, _about_close_ovl, _wire_tick
PUBLIC _earth_ready, _frame_idx
EXTERN _startup_status_ovl
IFDEF SPECTALK_SPECTRANEXT
    defw 4
    defw _about_render_ovl, _about_close_ovl, _wire_tick, _startup_status_ovl
ELSE
    EXTERN _startup_header_ovl
IFDEF SPECTALK_CLASSIC128
    defw 5
    defw _about_render_ovl, _about_close_ovl, _wire_tick, _startup_status_ovl, startup_header_and_wire
ELSE
    defw 6
    defw _about_render_ovl, _about_close_ovl, _wire_tick, _startup_status_ovl, cat_cache_fill, _startup_header_ovl
ENDIF
ENDIF
_earth_ready: defb 0
_frame_idx: defb 0

IFNDEF SPECTALK_SPECTRANEXT
IFDEF SPECTALK_CLASSIC128
EXTERN wire_prepare_128k
startup_header_and_wire:
    call _startup_header_ovl
    jp wire_prepare_128k
ENDIF
INCLUDE "../include/memory_map.inc"
EXTERN _main_col, _main_line, _main_newline, _current_attr
EXTERN _compute_screen_base, _compute_attr_base, fast_fill_32
INCLUDE "../asm/spectalk_asm/main_hline.asm"
IFDEF SPECTALK_CLASSIC48
EXTERN wire_prepare_extended
EXTERN _dmc_bank_ok, _dat_ram, _dat_open, _esx_fseek_set, _esx_fread
EXTERN _esx_buf, _esx_count, _rx_line, ovl_bank_store
EXTERN _cmd_dat_base, _cmd_dat_chunks
defc CAT_CHUNK = MM_DMC_CAT_SIZE / 3

; Entry 4, Classic 48K once SPCTLK10 claimed the divMMC banks: copy
; SPECTALK.DAT bytes MM_DMC_CAT_DAT.. (the message catalog,
; tools/msg_catalog.py) to bank 14 at MM_DMC_CAT_HI, and the DAT pages holding
; the command tables (tools/cmd_table.py) to bank 13 at MM_DMC_CMD_HI, through
; rx_line, which is idle before the first connection. Then set bit 1 of
; _dmc_bank_ok so that cat_fetch and cmd_page_fetch read both from RAM. Any
; failure leaves catalog strings empty and command pages on the SD.
SECTION code_compiler
cat_cache_fill:
    call cat_and_cmd_fill
    jp wire_prepare_extended    ; frame expansion can overwrite this cold section
cat_and_cmd_fill:
    ld a, (_dat_ram)
    cp 3
    jr z, cmd_cache_fill    ; pre_dmc_partial already filled bank 14 $3800..$3DB7
    ld hl, MM_DMC_CAT_DAT
    ld de, MM_DMC_CAT_HI * 256
    ld bc, 3 * 256 + MM_DMC_PORT_CAT
    call dmc_fill
    ret c
cmd_cache_fill:
    ld hl, _cmd_dat_base
    ld l, 0                 ; from the start of its DAT page
    ld de, MM_DMC_CMD_HI * 256
    ld a, _cmd_dat_chunks
    ld b, a
    ld c, MM_DMC_PORT_CMD
    call dmc_fill
    ret c
    ld hl, _dmc_bank_ok
    set 1, (hl)
    ret

; HL = DAT offset, DE = bank address, B = CAT_CHUNK-byte chunks, C = divMMC
; port. CF: a short read, or the bank lost its signature.
dmc_fill:
    push bc
    push de
    push hl
    call _dat_open
    pop hl
    call _esx_fseek_set
    pop de
    pop bc
    dec l
    scf
    ret nz
dmc_fill_chunk:
    push bc
    push de
    ld hl, _rx_line
    ld (_esx_buf), hl
    ld hl, CAT_CHUNK
    ld (_esx_count), hl
    call _esx_fread         ; BC = bytes read
    pop de
    ld hl, -CAT_CHUNK
    add hl, bc
    ld a, h
    or l
    pop bc
    scf
    ret nz                  ; short read
    push bc
    ld a, c
    ld hl, _rx_line
    ld bc, CAT_CHUNK
    call ovl_bank_store     ; keeps HL, DE and BC; CF: the bank was lost
    pop bc
    ret c
    ld hl, CAT_CHUNK
    add hl, de
    ex de, hl
    djnz dmc_fill_chunk
    and a
    ret
ENDIF
ENDIF
