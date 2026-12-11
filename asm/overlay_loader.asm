;; overlay_loader.asm — Load and execute overlays from esxDOS
;; All overlays packed in SPECTALK.OVL as a variable-length atlas.
;; Classic executes from ring_buffer; Spectranext stages into cartridge Page B.
;; overlay_slot (512B, aliased to rx_line) available as scratch data buffer for overlays.

SECTION code_user
INCLUDE "../include/memory_map.inc"

EXTERN _ring_buffer
EXTERN _rb_head
EXTERN _rb_tail
EXTERN _rx_pos
EXTERN _ovl_open
EXTERN _esx_fread
EXTERN _esx_fclose
EXTERN _esx_fseek_set
EXTERN _esx_handle
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
EXTERN _overlay_slot
EXTERN _overlay_mode
EXTERN _ui_err
EXTERN _net_pump_rx
EXTERN _rx_overflow
EXTERN _overlay_exit_full
EXTERN _input_cache_invalidate
EXTERN ___sdcc_enter_ix

IFDEF SPECTALK_SPECTRANEXT
EXTERN _spxn_rom_held
EXTERN _spxn_inbox_page
PUBLIC _spxn_overlay_page
PUBLIC _spxn_page_ready
PUBLIC _spxn_work_page

OVL_CODE_BASE       EQU MM_SPXN_PAGE_B

SECTION bss_user
_spxn_overlay_page: defs 1
_spxn_page_ready:   defs 1
spxn_call_scratch:  defs 2
_spxn_work_page:    defs 1
; Fixed cache slots: SPCTLK1 and SPCTLK5. Page 0 = untried, $FF = unavailable;
; length 0 = not published. Reservations survive reconnects for the process.
spxn_cache_help:    defs 3
spxn_cache_config:  defs 3

SECTION code_user
ELSE
OVL_CODE_BASE       EQU _ring_buffer
OVL_BANK_IDS        EQU 10
IFDEF SPECTALK_CLASSIC128
; 128K cache: after its first SD load each atlas payload except startup-only
; SPCTLK9 stays in bank 4 (ids 0-7) or bank 6 (id 9) at 0xC000 + (id & 7) * 2048.
; Both banks are uncontended on 128K/+2, so a paged copy cannot meet the
; I-register snow fault there; the +2A/+3 gate array has no such fault.
OVL_BANK_NORMAL     EQU MM_128_PORT_NORMAL ; ROM 1 (ROM 3 on +2A/+3), bank 0
OVL_BANK_CHUNK      EQU 64
OVL_BOUNCE          EQU MM_OVL_BOUNCE ; Classic-free Printer Buffer $5B80..$5BBF
ENDIF
SECTION bss_user
PUBLIC _overlay_exec_active
_overlay_exec_active: defs 1
IFDEF SPECTALK_CLASSIC128
PUBLIC _ovl_bank_ok
_ovl_bank_ok:       defs 1          ; nonzero once crt_init proves banks 4 and 6
obc_src_port:       defs 1          ; 0x7FFD value while reading the source
obc_dst_port:       defs 1          ; 0x7FFD value while writing the destination
ENDIF
ovl_ext_len:        defs 2          ; SPCTLK11: 128K bank 6 (_dat_ram=1), extended divMMC (16), or 128 KiB divMMC (10)
ovl_bank_len:       defs 2 * OVL_BANK_IDS   ; 0 = unfilled, $8000 = failed store until restart
PUBLIC _wire_bank_ready
DEFC _wire_bank_ready = ovl_bank_len + 17 ; unused startup id 8 length, high byte
PUBLIC _dat_ram, _dat_len
_dat_ram:           defs 1          ; DAT backing: 0 SD, 1 Spectrum 128K, 2 extended divMMC, 3 partial divMMC
_dat_len:           defs 2          ; bytes of SPECTALK.DAT in those banks
SECTION code_user
ENDIF

OVL_ATLAS_HEADER_LEN EQU 64

; void overlay_exec(uint8_t ovl_id, uint8_t entry_id) __z88dk_callee
; SDCC stack: [IX+4]=ovl_id, [IX+5]=entry_id
PUBLIC _overlay_exec
IFDEF SPECTALK_SPECTRANEXT
SPXN_BOOTSTRAP_OFFSET EQU OVL_ATLAS_HEADER_LEN
SPXN_BOOTSTRAP_SIZE   EQU 256
SPXN_BOOTSTRAP_LOAD_SIZE EQU OVL_ATLAS_HEADER_LEN + SPXN_BOOTSTRAP_SIZE

_overlay_exec:
    call ___sdcc_enter_ix
    ; ABOUT already drained the ring; leave new bytes in the transport.
    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_rx_drained
    cp 7                    ; Inbox caller waits for empty ring and no partial line.
    call nz, _net_pump_rx
ovl_rx_drained:
    ld a, (ix+4)
    call ovl_spxn_cache_slot
    jr c, ovl_spxn_miss
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld a, d
    or e
    jr z, ovl_spxn_miss
    ld (ovl_loaded_len), de
    dec hl
    dec hl
    ld a, (hl)
    ld (_spxn_overlay_page), a
    jp ovl_spxn_rx_preserved

ovl_spxn_miss:
    call ovl_spxn_load_page
    jp c, ovl_spxn_exec_fail
    call _ovl_open
    ld a, (_esx_handle)
    or a
    jp z, ovl_spxn_exec_fail

    ld hl, _ring_buffer
    ld (_esx_buf), hl
    ld hl, SPXN_BOOTSTRAP_LOAD_SIZE
    ld (_esx_count), hl
    call _esx_fread
    ld hl, (_esx_result)
    ld de, SPXN_BOOTSTRAP_LOAD_SIZE
    or a
    sbc hl, de
    jp nz, ovl_spxn_exec_fail_close

    ld a, (_ring_buffer + 5)
    or a
    jp z, ovl_spxn_exec_fail_close
    cp 15               ; the complete table must fit the 64-byte header
    jp nc, ovl_spxn_exec_fail_close
    ld hl, (_ring_buffer + 6)
    ld de, OVL_ATLAS_HEADER_LEN
    or a
    sbc hl, de
    jp nz, ovl_spxn_exec_fail_close
    ; An atlas without the bootstrap (Classic, native Next) has its first
    ; payload right after the header: never run that payload as one. A later
    ; offset passes: the bootstrap's boot_select bounds the image it loads.
    ld hl, (_ring_buffer + 8)
    ld de, SPXN_BOOTSTRAP_LOAD_SIZE
    sbc hl, de              ; carry clear: the header length matched
    jp c, ovl_spxn_exec_fail_close
    ld a, (ix+4)
    call _ring_buffer + SPXN_BOOTSTRAP_OFFSET
    jp c, ovl_spxn_exec_fail
    call ovl_spxn_validate
    jp c, ovl_spxn_exec_fail
    ld a, (ix+4)
    call ovl_spxn_cache_slot
    jr c, ovl_spxn_loaded
    ld a, (hl)
    or a
    jr z, ovl_spxn_loaded
    cp $FF
    jr z, ovl_spxn_loaded
    inc hl
    ld de, (ovl_loaded_len)
    ld (hl), e
    inc hl
    ld (hl), d           ; publish only the completely read, validated image
ovl_spxn_loaded:
    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_spxn_rx_preserved
    ; The bootstrap overwrote ring_buffer. Preserve the existing fragmented
    ; line contract before handing control to Page B.
    ld hl, (_rb_head)
    ld de, (_rb_tail)
    ld (_rb_tail), hl
    or a
    sbc hl, de
    ld a, h
    or l
    ld hl, (_rx_pos)
    or h
    or l
    ld hl, _rx_overflow
    or (hl)
    jr z, ovl_spxn_rx_ready
    ld a, 1
ovl_spxn_rx_ready:
    ld (hl), a

ovl_spxn_rx_preserved:
    ; A hit leaves queued ring bytes intact, but overlay_slot still aliases
    ; rx_line. Keep fragmented input discarded until its next LF.
    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_spxn_args
    ld hl, (_rx_pos)
    ld a, h
    or l
    jr z, ovl_spxn_args
    ld a, 1
    ld (_rx_overflow), a
ovl_spxn_args:
    ld a, (ix+5)
    ld (spxn_call_scratch), a
    pop ix
    pop de
    pop bc
    push de
    ld a, (spxn_call_scratch)
    jp ovl_spxn_call

ovl_spxn_exec_fail_close:
    call _esx_fclose
    call _input_cache_invalidate
ovl_spxn_exec_fail:
    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_spxn_fail_rx_preserved
    xor a
    ld (_overlay_slot), a
ovl_spxn_fail_rx_preserved:
    ld hl, 0
    ld (ovl_loaded_len), hl
    pop ix
    ; A failed fill may have overwritten the ring before reaching Page B.
    ; Keep the existing failure cleanup's ring-discard contract.
    ld a, (_spxn_work_page)
    ld (_spxn_overlay_page), a
    pop de
    pop bc
    push de
    call _overlay_exit_full
    ld hl, ovl_err_msg
    jp _ui_err

; A = atlas id. Carry clear / HL = fixed three-byte slot for reusable images.
; ABOUT, startup and Inbox always use the separate work page.
ovl_spxn_cache_slot:
    ld hl, spxn_cache_help
    or a
    ret z
    ld hl, spxn_cache_config
    cp 4
    ret z
    scf
    ret

; Ensure the original work page first, then try one extra page per cache slot.
; A failed optional reservation is remembered, so reconnects never retry it.
ovl_spxn_load_page:
    ld a, (_spxn_work_page)
    or a
    jr nz, ovl_spxn_work_ready
    call ovl_spxn_reserve
    ret c
    ld (_spxn_work_page), a
    ld hl, _spxn_page_ready
    ld (hl), 1
ovl_spxn_work_ready:
    ld (_spxn_overlay_page), a
    ld a, (ix+4)
    call ovl_spxn_cache_slot
    jr c, ovl_spxn_work_only
    ; Inbox is essential: never consume its page for this optional cache.
    ; A deferred slot stays untried until startup has reserved the Inbox.
    ld a, (_spxn_inbox_page)
    or a
    jr z, ovl_spxn_work_only
    ld a, (hl)
    or a
    jr nz, ovl_spxn_cache_page
    push hl
    call ovl_spxn_reserve
    pop hl
    jr nc, ovl_spxn_cache_reserved
    ld a, $FF
ovl_spxn_cache_reserved:
    ld (hl), a
ovl_spxn_cache_page:
    cp $FF
    jr z, ovl_spxn_work_only
    ld (_spxn_overlay_page), a
ovl_spxn_work_only:
    or a
    ret

ovl_spxn_reserve:
    push ix
    push iy
    di
    call SPXN_PAGEIN
    ld a, $53           ; nonzero owner, shared with the original work page
    call SPXN_RESERVE_PAGE
    push af
    call SPXN_PAGEOUT
    pop af
    pop iy
    pop ix
    ret

; Validate every entry before a freshly loaded image can become a cache hit.
; No read or copy runs while Page B is mapped here.
ovl_spxn_validate:
    call ovl_spxn_pagein
    ld hl, OVL_CODE_BASE
    ld b, (hl)
    ld a, b
    or a
    jr z, ovl_spxn_image_bad
    inc hl
    ld a, (hl)
    or a
    jr nz, ovl_spxn_image_bad
    inc hl
ovl_spxn_validate_entry:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    push hl
    push bc
    call ovl_entry_in_loaded
    pop bc
    pop hl
    jr c, ovl_spxn_image_bad
    djnz ovl_spxn_validate_entry
    or a
    jr ovl_spxn_image_done
ovl_spxn_image_bad:
    scf
ovl_spxn_image_done:
    push af
    call ovl_spxn_pageout
    pop af
    ret
ELSE
_overlay_exec:
    call ___sdcc_enter_ix

    ; Drain UART before overlay (ring_buffer will be overwritten)
    ; ABOUT already drained the ring; CTS holds new bytes outside this buffer.
    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_rx_drained
    cp 7                    ; Inbox caller waits for empty ring and no partial line.
    call nz, _net_pump_rx
ovl_rx_drained:

    ; 128K banks or divMMC RAM: copy the image cached by this id's first SD load.
    ld a, (ix+4)
    call ovl_bank_slot
    jr c, ovl_open
    ld c, (hl)
    inc hl
    ld b, (hl)
    ld e, a
    ld a, b
    or c
    jr z, ovl_open
    ld (ovl_loaded_len), bc
    ld a, e
    push hl            ; cache-length high byte, before HL becomes the bank source
    ld h, d
    ld l, 0
    ld de, _ring_buffer
    call ovl_bank_fetch
    pop hl
    jp nc, ovl_read_ok
    ; Revoke the stale image even if the following SD load fails. A successful
    ; SD read may still recache it if the bank has recovered meanwhile.
    xor a
    ld (hl), a
    dec hl
    ld (hl), a

ovl_open:
    ; Rewind the SPECTALK.OVL handle opened at startup.
    call _ovl_open
    ld a, (_esx_handle)
    or a
    jp z, ovl_fail

    ; Read atlas header into ring_buffer.
    ld hl, _ring_buffer
    ld (_esx_buf), hl
    ld hl, OVL_ATLAS_HEADER_LEN
    ld (_esx_count), hl
    call _esx_fread

    ; Header must be complete before we trust table offsets/sizes.
    ld hl, (_esx_result)
    ld a, h
    or a
    jp nz, ovl_fail_close
    ld a, l
    cp OVL_ATLAS_HEADER_LEN
    jp nz, ovl_fail_close

    ; Resolve ovl_id to payload offset/size, then seek to that payload.
    call ovl_atlas_select
    jp c, ovl_fail_close
    call _esx_fseek_set
    jp c, ovl_fail_close

ovl_read:
    ld a,(ix+4)
    cp 8
    jr nz,ovl_read_normal
    ld hl,MM_SPCTLK9_BASE
    ld (_esx_buf),hl
ovl_read_normal:
    ; Read the exact overlay payload into its execution area.
    call _esx_fread
    call _esx_fclose
    call _input_cache_invalidate

    ; Never execute a partial/stale ring load.
    ld hl, (_esx_result)
    ld de, (ovl_loaded_len)
    or a
    sbc hl, de
    jp nz, ovl_fail

    ; Keep this image before it runs; later loads skip the SD card.
    ld a, (ix+4)
    call ovl_bank_slot
    jr c, ovl_read_ok
    push hl
    ld e, 0
    ld hl, _ring_buffer
    ld bc, (ovl_loaded_len)
    call ovl_bank_store
    pop hl
    ld bc, $8000       ; use SD for this slot after eight failed store attempts
    jr c, ovl_cache_len
    ld bc, (ovl_loaded_len)
ovl_cache_len:
    ld (hl), c
    inc hl
    ld (hl), b
ovl_read_ok:
    ld a,(ix+4)
    cp 8
    jr nz,ovl_regular_entry
    ld a,(ix+5)
    or a
    jp nz,ovl_fail
    ld hl,(ovl_loaded_len)
    ld de,12                 ; complete fixed entry shim, never stale code
    or a
    sbc hl,de
    jp c,ovl_fail
    ld hl,(MM_SPCTLK9_BASE)
    dec hl
    ld a,h
    or l
    jp nz,ovl_fail
    ld hl,(MM_SPCTLK9_BASE + 2)
    ld de,MM_SPCTLK9_BASE + 4
    or a
    sbc hl,de
    jp nz,ovl_fail
    push de
    jr ovl_entry_ready
ovl_regular_entry:

    ; Validate entry_id and use a 16-bit table index (255 entries fit).
    ld a, (ix+5)        ; entry_id
    ld hl, _ring_buffer
    cp (hl)
    jr nc, ovl_fail
    call ovl_entry_lookup
    jr c, ovl_fail
    push de             ; preserve entry address while RX cleanup uses DE
ovl_entry_ready:

    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_rx_preserved
    ; The overlay has overwritten ring_buffer. Drop any pre-load UART bytes
    ; that were in the ring, and mark overflow if that discarded a fragment.
    ld hl, (_rb_head)
    ld de, (_rb_tail)
    ld (_rb_tail), hl
    or a
    sbc hl, de
    ld a, h
    or l
    ld hl, (_rx_pos)
    or h
    or l
    ld hl, _rx_overflow
    or (hl)
    jr z, ovl_write_rx_overflow
    ld a, 1
ovl_write_rx_overflow:
    ld (hl), a

ovl_rx_preserved:
    ; Callee cleanup: restore IX, remove params, jump to overlay
    pop hl              ; HL = entry address
    pop ix              ; restore IX
    pop de              ; DE = ret addr (caller's return)
    pop bc              ; remove 2 bytes of params (callee cleanup)
    push de             ; push caller's return address back
    jp ovl_enter

ovl_fail_close:
    call _esx_fclose
    jr ovl_fail

ovl_fail:
    ld a, (_overlay_mode)
    cp 2
    jr z, ovl_fail_rx_preserved
    xor a
    ld (_overlay_slot), a
ovl_fail_rx_preserved:
    ld hl, 0
    ld (ovl_loaded_len), hl
    pop ix
    pop de              ; ret addr
    pop bc              ; remove 2 bytes of params (callee cleanup)
    push de
    call _overlay_exit_full
    ld hl, ovl_err_msg
    jp _ui_err          ; tail call

; Header format: "STOA", version, count, header_len, then <offset,size> words.
; Output: HL = payload offset, ovl_loaded_len/_esx_count = payload size.
; Carry set means invalid atlas/ovl_id.
ovl_atlas_select:
    ld hl, _ring_buffer
    ld a, (hl)
    cp 'S'
    jr nz, ovl_atlas_bad
    inc hl
    ld a, (hl)
    cp 'T'
    jr nz, ovl_atlas_bad
    inc hl
    ld a, (hl)
    cp 'O'
    jr nz, ovl_atlas_bad
    inc hl
    ld a, (hl)
    cp 'A'
    jr nz, ovl_atlas_bad
    inc hl
    ld a, (hl)
    cp 1
    jr nz, ovl_atlas_bad
    inc hl
    ld a, (hl)          ; overlay_count
    or a
    jr z, ovl_atlas_bad
    cp 15               ; 8 + count*4 must fit the 64-byte header
    jr nc, ovl_atlas_bad
    ld c, a
    inc hl
    ld a, (hl)
    cp OVL_ATLAS_HEADER_LEN
    jr nz, ovl_atlas_bad
    inc hl
    ld a, (hl)
    or a
    jr nz, ovl_atlas_bad
    ld a, (ix+4)        ; ovl_id
    cp c                ; ovl_id < overlay_count?
    jr nc, ovl_atlas_bad

    add a, a
    add a, a            ; table offset = 8 + ovl_id * 4
    add a, 8
    ld l, a             ; H still high(_ring_buffer)
    ld e, (hl)
    inc hl
    ld d, (hl)          ; DE = payload offset
    inc hl
    ld c, (hl)
    ld a, c
    ld (ovl_loaded_len), a
    ld (_esx_count), a
    inc hl
    ld b, (hl)
    ld a, b
    ld (ovl_loaded_len+1), a
    ld (_esx_count+1), a
    or c
    jr z, ovl_atlas_bad
    ld a, b
    cp MM_RING_SIZE >> 8 ; the payload runs from the ring
    jr c, ovl_atlas_size_ok
    jr nz, ovl_atlas_bad
    ld a, c
    or a
    jr nz, ovl_atlas_bad
ovl_atlas_size_ok:
    ex de, hl           ; HL = payload offset
    ld de, OVL_ATLAS_HEADER_LEN
    or a
    sbc hl, de
    jr c, ovl_atlas_bad ; payload must follow the complete header/table
    add hl, de
    or a
    ret

ovl_atlas_bad:
    scf
    ret

PUBLIC pre_dots, pre_spin
PRE_RING_LAST EQU $594E
; Turn the ring one cell clockwise: each cell takes the colour of the cell
; before it, cell 0 the last cell's. Keeps BC, HL and IX.
pre_spin:
    push bc
    push hl
    ld hl,PRE_RING_LAST
    ld c,(hl)
    ld de,pre_dots
    ld b,8
pre_spin_cell:
    ld a,(de)
    ld l,a                      ; H stays 0x59, as in pre_dot
    ld a,(hl)
    ld (hl),c
    ld c,a
    inc de
    inc de
    inc de
    inc de
    djnz pre_spin_cell
    pop hl
    pop bc
    ret

; Ring cells clockwise from the top: pixel address of the first dot row, wide
; mask, start colour (head 0x47, then 0x07 and 0x05 behind it, the rest 0x01).
pre_dots:
    defw 0x4A4F                 ; col 15 row 10, from scanline 2
    defb 0x3C, 0x47
    defw 0x4C50                 ; col 16 row 10, from scanline 4
    defb 0xF0, 0x01
    defw 0x4A70                 ; col 16 row 11, from scanline 2
    defb 0x3C, 0x01
    defw 0x4890                 ; col 16 row 12, from scanline 0
    defb 0xF0, 0x01
    defw 0x4A8F                 ; col 15 row 12, from scanline 2
    defb 0x3C, 0x01
    defw 0x488E                 ; col 14 row 12, from scanline 0
    defb 0x0F, 0x01
    defw 0x4A6E                 ; col 14 row 11, from scanline 2
    defb 0x3C, 0x05
    defw 0x4C4E                 ; col 14 row 10, from scanline 4
    defb 0x0F, 0x07
; A = atlas id. With a cache bank for it, return CF clear, HL = its
; ovl_bank_len entry, D = slot address high byte and A = the port value:
; 0x7FFD on 128K or $E3 CONMEM on 48K divMMC. SPCTLK9 (id 8) runs from
; $4000 at startup only and is never cached.
PUBLIC ovl_bank_slot
IFDEF SPECTALK_CLASSIC128
ovl_bank_slot:
    ld e, a
    ld a, (_ovl_bank_ok)
    or a
    scf
    ret z               ; locked 48 mode, unwritable or aliased banks: SD only
    ld a, e
    cp 10
    jr nz, ovl_standard_slot
    ld hl, ovl_ext_len
    ld a, (_dat_ram)
    dec a               ; bank 6 $D000 is free once 128K DAT lives in banks 1/3/7
    jr nz, ovl_slot_unavailable
    ld d, MM_128_EARTH_HI ; bank 6 $D000..$D7FF
    ld a, MM_128_PORT_DATA
    or a                ; CF clear
    jr ovl_slot_available
ovl_standard_slot:
    cp OVL_BANK_IDS
    ccf
    ret c
    cp 8
    scf
    ret z
    ld hl, ovl_bank_len
    add a, a
    add a, l
    ld l, a
    adc a, h
    sub l
    ld h, a
    ld a, e
    and 7
    rlca
    rlca
    rlca
    add a, MM_128_SLOT_HI
    ld d, a
    ld a, e
    and 8
    rrca
    rrca
    or MM_128_PORT_OVL  ; bank 4 for ids 0-7, bank 6 for id 9; CF clear
ovl_slot_available:
    inc hl
    bit 7, (hl)
    dec hl
    ret z
ovl_slot_unavailable:
    scf
    ret
ELSE
ovl_bank_slot:
    cp 10
    jr nz, ovl_standard_slot
    ld hl, ovl_ext_len
    ld d, $30           ; bank 16 (extended) or bank 10 (128 KiB) at $3000..$37FF
    ld a, (_dmc_extended)
    or a                ; CF clear
    ld a, MM_DMC_PORT_DAT
    jr nz, ovl_dmc_available
    ld a, (_dmc_bank_ok)
    and 4               ; CF clear
    jr z, ovl_dmc_unavailable
    ld a, MM_DMC_PORT_OVL11
    jr ovl_dmc_available
ovl_standard_slot:
    ld e, a
    cp OVL_BANK_IDS
    ccf
    ret c
    cp 8
    scf
    ret z
    ld hl, ovl_bank_len
    add a, a
    add a, l
    ld l, a
    adc a, h
    sub l
    ld h, a
    ld a, (_dmc_bank_ok)
    sub 1
    ret c               ; no claimed divMMC banks: SD only
    push hl
    ld hl, ovl_dmc_slots
    ld d, 0
    add hl, de
    add hl, de
    ld a, (hl)
    inc hl
    ld d, (hl)
    pop hl
    or a
    jr z, ovl_dmc_unavailable
ovl_dmc_available:
    inc hl
    bit 7, (hl)         ; the high bit marks a slot whose eight stores failed
    dec hl
    ret z               ; A = port, HL = length, CF clear
ovl_dmc_unavailable:
    scf
    ret

; divMMC slot per atlas id: port $E3 value and window high byte (0 = SD only).
; Three 2 KiB images per overlay bank, below bank 15's Inbox at $3800.
ovl_dmc_slots:
    defb MM_DMC_PORT_OVL_A, MM_DMC_WINDOW_HI, MM_DMC_PORT_OVL_A, MM_DMC_WINDOW_HI + 8, MM_DMC_PORT_OVL_A, MM_DMC_WINDOW_HI + 16 ; ids 0-2: bank 11
    defb MM_DMC_PORT_OVL_B, MM_DMC_WINDOW_HI, MM_DMC_PORT_OVL_B, MM_DMC_WINDOW_HI + 8, MM_DMC_PORT_OVL_B, MM_DMC_WINDOW_HI + 16 ; ids 3-5: bank 14
    defb MM_DMC_PORT_DATA, MM_DMC_WINDOW_HI, MM_DMC_PORT_DATA, MM_DMC_WINDOW_HI + 8 ; ids 6-7: bank 15
    defb 0, 0                                 ; id 8: startup only
    defb MM_DMC_PORT_DATA, MM_DMC_WINDOW_HI + 16 ; id 9: bank 15
ENDIF

; HL = source, DE = destination, BC = length (1..2048), A = the bank's port
; value from ovl_bank_slot. Fetch reads the source from that bank, store
; writes the destination there. 48K divMMC copies directly through dmc_copy;
; 128K banks copy through the 64-byte bounce, then invalidate the input cache.
PUBLIC ovl_bank_fetch, ovl_bank_store
IFDEF SPECTALK_CLASSIC48
EXTERN _dmc_bank_ok, _dmc_extended, dmc_copy
ovl_bank_fetch:
    jp dmc_copy
ovl_bank_store:
    jp dmc_copy
ELSE
ovl_bank_fetch:
    ld (obc_src_port), a
    ld a, OVL_BANK_NORMAL
    ld (obc_dst_port), a
    jr obc_chunk
ovl_bank_store:
    ld (obc_dst_port), a
    ld a, OVL_BANK_NORMAL
    ld (obc_src_port), a
obc_chunk:
    push bc             ; bytes left
    ld a, b
    or a
    jr nz, obc_full
    ld a, c
    cp OVL_BANK_CHUNK
    jr c, obc_size
obc_full:
    ld bc, OVL_BANK_CHUNK
obc_size:
    push bc
    push de
    ld de, OVL_BOUNCE
    ld a, (obc_src_port)
    call ovl_bank_ldir  ; HL = next source
    pop de
    pop bc
    push bc
    push hl
    ld hl, OVL_BOUNCE
    ld a, (obc_dst_port)
    call ovl_bank_ldir  ; DE = next destination
    pop hl
    pop bc
    ex (sp), hl         ; HL = bytes left, (SP) = next source
    sbc hl, bc          ; ovl_bank_ldir returns CF clear
    ld b, h
    ld c, l
    pop hl
    jr nz, obc_chunk
    call _input_cache_invalidate
    or a                ; CF clear: the 128K copy cannot fail
    ret

; Paging a bank at 0xC000 hides code_user, BSS, the ring and the stack, so
; this LDIR runs from code_home under the mainline DI contract: between its
; two OUTs it touches only registers and the LDIR source and destination.
; SP drops below the bounce meanwhile: an NMI then stacks into the input
; cache instead of a cached image in the paged bank.
; A = 0x7FFD value (0x10/0x14/0x16); destroys BC'. Returns CF clear with
; ROM 1 (ROM 3 on +2A/+3) and bank 0 paged. The bank-0 half needs only LDIR.
; HL' retains the main SP while paged; its original value stays on the bank-0
; stack and is restored before returning. LDIR preserves CP's Z flag.
SECTION code_home
ovl_bank_ldir:
    cp OVL_BANK_NORMAL
    jr z, obc_ldir
    exx
    push hl
    ld hl, 0
    add hl, sp
    ld sp, OVL_BOUNCE
    ld bc, 0x7ffd       ; OUT (n), A would emit 0x1xFD, which +2A/+3 decode as 0x1FFD
    out (c), a
    exx
obc_ldir:
    ldir
    ret z
    exx
    ld a, OVL_BANK_NORMAL
    out (c), a
    ld sp, hl
    pop hl
    exx
    ret
ovl_bank_ldir_end:
SECTION code_user
ENDIF
ENDIF

; void overlay_call(uint8_t entry_id) __z88dk_fastcall
; Call entry in the already-loaded Classic ring or Spectranext SRAM page.
; No disk I/O.
; Used for per-frame animation ticks while overlay is resident.
PUBLIC _overlay_call
IFDEF SPECTALK_SPECTRANEXT
_overlay_call_timed:
ENDIF
_overlay_call:
IFDEF SPECTALK_SPECTRANEXT
    ld      a, l
    jp      ovl_spxn_call
ELSE
    ld      a, l             ; entry_id (fastcall: param in L)
    ld      hl, _ring_buffer
    cp      (hl)
    ret     nc
    call    ovl_entry_lookup
    ret     c
    ex      de, hl
    jp      ovl_enter
ENDIF

IFNDEF SPECTALK_SPECTRANEXT
; Keep RX producers away from the code until its final RET.
ovl_enter:
    ld a, 1
    ld (_overlay_exec_active), a
    ld de, ovl_return
    push de
    jp (hl)
ovl_return:
    xor a
    ld (_overlay_exec_active), a
    ret

; A = in-range entry id, DE = validated address, carry set on a bad pointer.
ovl_entry_lookup:
    ld e, a
    ld d, 0
    sla e
    rl d
    ld hl, _ring_buffer + 2
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    jp ovl_entry_in_loaded
ENDIF

; DE = candidate entry address. Carry set means outside the loaded body.
; Zero until an atlas load validates and selects a payload.
ovl_entry_in_loaded:
    push    de
    ex      de, hl
    ld      de, OVL_CODE_BASE
    or      a
    sbc     hl, de           ; HL = entry - ring_buffer
    jr      c, ovl_entry_bad
    ld      a, (OVL_CODE_BASE + 1)
    or      a
    jr      nz, ovl_entry_bad ; entry count is a word, limited to 255
    ld      a, (OVL_CODE_BASE)
    ld      e, a
    ld      d, 0
    sla     e
    rl      d
    inc     de
    inc     de               ; DE = complete entry-table length
    or      a
    sbc     hl, de
    jr      c, ovl_entry_bad ; entry points into header/table
    add     hl, de
    ld      de, (ovl_loaded_len)
    or      a
    sbc     hl, de
    jr      nc, ovl_entry_bad ; offset >= loaded_len
    pop     de
    or      a
    ret

ovl_entry_bad:
    pop     de
    scf
    ret

ovl_loaded_len:
    DEFW    0
IFDEF SPECTALK_SPECTRANEXT
PUBLIC _spxn_overlay_len
DEFC _spxn_overlay_len = ovl_loaded_len
ENDIF

; void overlay_call_timed(uint8_t entry_id) __z88dk_fastcall
; Same ABI as overlay_call. Classic enables IM1 during the ABOUT tick;
; Spectranext remains DI and lets frame_wait() page out for the interrupt.
PUBLIC _overlay_call_timed
IFNDEF SPECTALK_SPECTRANEXT
_overlay_call_timed:
    push    iy
    ld      iy, 0x5C3A        ; ROM ISR expects IY = system variables
    ei
    call    _overlay_call
    di
    pop     iy
    ret
ENDIF

IFDEF SPECTALK_SPECTRANEXT
; A=entry id. Map the reusable page, validate its absolute entry pointer, and
; return through ovl_spxn_return so the cartridge never leaks mapped state.
ovl_spxn_call:
    ld (spxn_call_scratch), a
    ld a, (_spxn_page_ready)
    or a
    jr z, ovl_spxn_call_fail
    ld hl, (ovl_loaded_len)
    ld a, h
    or l
    jr z, ovl_spxn_call_fail
    ld de, MM_SPXN_PAGE_SIZE
    or a
    sbc hl, de
    jr c, ovl_spxn_call_length_ok
    jr nz, ovl_spxn_call_fail
ovl_spxn_call_length_ok:
    call ovl_spxn_pagein
    ld a, (spxn_call_scratch)
    ld hl, OVL_CODE_BASE
    cp (hl)
    jr nc, ovl_spxn_call_bad
    ld e, a
    ld d, 0
    sla e
    rl d
    ld hl, OVL_CODE_BASE + 2
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    call ovl_entry_in_loaded
    jr c, ovl_spxn_call_bad
    ld hl, ovl_spxn_return
    push hl
    push de
    ret

ovl_spxn_call_bad:
    call ovl_spxn_pageout
ovl_spxn_call_fail:
    ld a, (_overlay_mode)
    cp 2
    ret z
    xor a
    ld (_overlay_slot), a
    ret

ovl_spxn_return:
    ld (spxn_call_scratch), hl
    call ovl_spxn_pageout
    ld hl, (spxn_call_scratch)
    ret

ovl_spxn_pagein:
    di
    call SPXN_PAGEIN
    ld a, (_spxn_overlay_page)
    call SPXN_SET_PAGE_B
    ld a, 1
    ld (_spxn_rom_held), a
    ret

ovl_spxn_pageout:
    di
    xor a
    ld (_spxn_rom_held), a
    call SPXN_PAGEOUT
    ret
ENDIF

ovl_err_msg:
    DEFM "Overlay load failed"
    DEFB 0
