; Included only by the line-only Classic/Spectranext ABOUT variant.
; No opaque background or per-frame attributes: pixels use the theme's paper.
INCLUDE "wire_earth.inc"
PUBLIC _wire_tick

IFDEF SPECTALK_SPECTRANEXT
_wire_tick:
        ld a,(_earth_ready)
        or a
        ret z
        call _earth_draw_frame  ; Present prepared pixels before variable storage work.
wire_read_frame:
        di                     ; Firmware access never runs with an IRQ mapping active.
        ld a,(_frame_idx)
        cp WIRE_FRAME_COUNT
        jr nz,wire_read_next
        call wire_rewind
        jp nz,_about_close_ovl
wire_read_next:
        ld hl,_earth_frame_buffer
        ld de,WIRE_FRAME_SIZE
        call about_read_exact
        jp nz,_about_close_ovl   ; A short read is never presented.
        ld hl,_frame_idx
        inc (hl)
        ld a,1
        ld (_earth_ready),a
        ret

wire_rewind:
        ld hl,WIRE_DAT_OFFSET
        call DATA_FSEEK
        dec l
        ret nz
        xor a
        ld (_frame_idx),a
        ret

wire_open:
        call wire_rewind
        ret nz
        call wire_read_frame
        ld a,(_earth_ready)
        or a
        ret z
        jr wire_open_attributes
ELSE
EXTERN pre_spin, ovl_bank_fetch, ovl_bank_store
EXTERN _dat_ram, _dat_len, _wire_bank_ready
IFDEF SPECTALK_CLASSIC48
EXTERN _dmc_extended, _dmc_bank_ok
ENDIF

_wire_tick:
        ld a,(_earth_ready)
        or a
        ret z
        call _earth_draw_frame
        di
        call wire_read_frame
        ret z
        jp _about_close_ovl

; Stream on the minimum divMMC; 128K and extended boards keep dedicated frames.
wire_open:
IFDEF SPECTALK_CLASSIC128
        call wire_prepare_128k
        jp nz,_about_close_ovl
        ld a,(wire_cached)
        or a
        jr nz,wire_open_reset
ELSE
        ld a,(wire_cached)
        or a
        jr nz,wire_open_reset
        ld a,(_dmc_extended)
        or a
        jr nz,wire_open_dmc
        ld a,(_dmc_bank_ok)
        bit 2,a
        jr z,wire_open_first
wire_open_dmc:
        ld a,(_wire_bank_ready) ; if cold preparation failed, retry without touching the screen spinner
        or a
        jr z,wire_open_fill
        ld (wire_cached),a
        jr wire_open_reset
wire_open_fill:
        ld a,1             ; late retry uses dedicated banks without startup spinner
        ld (wire_cached),a
        call wire_fill_extended
        jr z,wire_open_reset
wire_open_fill_failed:
        jp c,_about_close_ovl
        call wire_drop_dmc_bank ; a lost divMMC bank keeps the SD fallback
ENDIF
wire_open_reset:
        xor a
        ld (_frame_idx),a
wire_open_first:
        call wire_read_frame
        jp nz,_about_close_ovl
        call _earth_draw_frame
        jp wire_open_attributes

IFDEF SPECTALK_CLASSIC48
wire_fill_extended:
        call wire_fill
        ret nz
        ld a,3
        ld (_wire_bank_ready),a
        ret
ELSE
IF WIRE_128_PLAN
wire_fill_128:
        call wire_fill
        jr nz,wire_prepare_fail
        ld a,1
        ld (_wire_bank_ready),a
wire_prepare_done:
        xor a
        jr wire_prepare_return
wire_prepare_fail:
        xor a                  ; consumed patches may already contain raw frames
        ld (wire_cached),a
        ld (_wire_bank_ready),a
        ld (_dat_ram),a         ; all later DAT access reopens the intact SD file
        inc a
wire_prepare_return:
        ld hl,_earth_ready
        ld (hl),0
        inc hl                 ; index follows ready in SP11's entry table
        ld (hl),0
        ret
ENDIF
ENDIF

; wire_cached: 0 streamed DAT, 1 dedicated divMMC, 2 Spectrum DAT, 3 startup fill.
; Z success, NZ/CF read or decode error, NZ/NC a lost bank (SD fallback).
wire_fill:
        call wire_load_frame
        jr nz,wire_fill_read_fail
        ld a,(_frame_idx)
        dec a
        call wire_bank_slot
        ex de,hl
        ld hl,_earth_frame_buffer
        ld bc,WIRE_FRAME_SIZE
        call ovl_bank_store
        jr c,wire_fill_bank_fail
        ld a,(wire_cached)
        cp 3
        call z,pre_spin         ; mode 3 fills only while the startup spinner is visible
        ld a,(_frame_idx)
        cp WIRE_FRAME_COUNT
        jr nz,wire_fill
        xor a
        ret
wire_fill_read_fail:
        scf
        ret
wire_fill_bank_fail:
        ld a,1
        or a
        ret

wire_read_frame:
        ld a,(_frame_idx)
        cp WIRE_FRAME_COUNT
        jr nz,wire_index_ready
        xor a
        ld (_frame_idx),a
wire_index_ready:
        ld a,(wire_cached)
        or a
        jr z,wire_load_frame
        ld a,(_frame_idx)
        call wire_bank_slot
        ld de,_earth_frame_buffer
        ld bc,WIRE_FRAME_SIZE
        call ovl_bank_fetch
        jr nc,wire_frame_ready
IFDEF SPECTALK_CLASSIC128
        jp wire_prepare_fail
ELSE
        call wire_drop_dmc_bank
ENDIF
wire_load_frame:
        ld a,(_frame_idx)
        and 3
        ld b,a
        ld hl,WIRE_DAT_OFFSET
        ld de,WIRE_FRAME_SIZE
        or a
        jr z,wire_mask_ready
wire_mask_offset:
        add hl,de
        djnz wire_mask_offset
wire_mask_ready:
        call DATA_FSEEK
        dec l
        jr nz,wire_frame_fail
        ld hl,_earth_frame_buffer
        ld de,WIRE_FRAME_SIZE
        call about_read_exact
        jr nz,wire_frame_fail
        ld a,(_frame_idx)
        add a,a
        ld e,a
        ld d,0
        ld hl,wire_patch_offsets
        add hl,de
        ld e,(hl)
        inc hl
        ld d,(hl)
        inc hl
        ld c,(hl)
        inc hl
        ld b,(hl)
        ld h,b
        ld l,c
        or a
        sbc hl,de
        ld (wire_patch_length),hl
        ex de,hl
        call DATA_FSEEK
        dec l
        jr nz,wire_frame_fail
        ld hl,_about_packet_slot
        ld de,(wire_patch_length)
        call about_read_exact
        jr nz,wire_frame_fail
        ld hl,_about_packet_slot
        ld bc,(wire_patch_length)
        push hl
        ld de,WIRE_FRAME_SIZE
        call earth_validate_delta
        pop hl
        jr c,wire_frame_fail
        ld de,_earth_frame_buffer
        call earth_apply_delta
wire_frame_ready:
        ld hl,_frame_idx
        inc (hl)
        ld a,1
        ld (_earth_ready),a
        xor a
        ret
wire_frame_fail:
        xor a
        ld (_earth_ready),a
        inc a
        ret

IFDEF SPECTALK_CLASSIC48
; Dedicated divMMC wire frames: 10 x 608 B per bank in 5..9 (128 KiB) or 27..31 (extended).
wire_drop_dmc_bank:
        xor a
        ld (wire_cached),a
        ld (_wire_bank_ready),a
        ld a,(_dmc_extended)
        or a
        ret nz
        ld hl,_dmc_bank_ok
        res 2,(hl)              ; retire NMI-wiped banks 5..9 until restart
        ret

wire_bank_slot:
        ld c,a
        ld a,(_dmc_extended)
        or a
        ld a,c
        ld c,MM_DMC_PORT_WIRE
        jr nz,wire_bank_number
        ld c,MM_DMC_PORT_WIRE_STD
wire_bank_number:
        cp 10
        jr c,wire_bank_offset
        sub 10
        inc c
        jr wire_bank_number
wire_bank_offset:
        ld hl,MM_DMC_WINDOW_HI * 256
ELSE
DEFC wire_bank_slot = wire_bank_slot128
ENDIF
wire_bank_scale:
        ld de,WIRE_FRAME_SIZE
        ld b,a
        or a
        jr z,wire_bank_ready
wire_bank_add:
        add hl,de
        djnz wire_bank_add
wire_bank_ready:
        ld a,c
        ret

IFDEF SPECTALK_CLASSIC128
        INCLUDE "wire_cache128.inc"
ENDIF

        INCLUDE "earth_delta_codec.inc"

wire_cached: defb 0
wire_patch_length: defw 0
ENDIF
wire_open_attributes:
        ld a,(_current_theme)
        cp 2
        ld a,$38               ; Alto: black lines on existing normal grey paper.
        jr nz,wire_attributes
        ld a,$44               ; Terminal: bright green lines, black paper.
wire_attributes:
        ld hl,$586B            ; Attribute cells x=11..20, y=3..12.
        ld de,22
        ld c,10
wire_attr_row:
        ld b,10
wire_attr_cell:
        ld (hl),a
        inc hl
        djnz wire_attr_cell
        add hl,de
        dec c
        jr nz,wire_attr_row
        ret

_earth_draw_frame:
        push ix
        ld hl,_earth_frame_buffer
        ld ix,earth_screen_spans
        ld e,(ix+0)
        ld d,(ix+1)
        ld a,(ix+2)
        inc ix
        inc ix
        inc ix
wire_draw_span:
        ld c,a
        ld b,0
        push de
        ldir
        pop de
        ld a,(ix+0)
        inc ix
        or a
        jr z,wire_draw_done
        ld c,a
        call earth_screen_down
        ld a,c
        and $F0
        jr z,wire_draw_x_ready
        cp $10
        jr z,wire_draw_right
        dec de
        jr wire_draw_x_ready
wire_draw_right:
        inc de
wire_draw_x_ready:
        ld a,c
        and $0F
        jr wire_draw_span
wire_draw_done:
        pop ix
        ret

earth_screen_down:
        inc d
        ld a,d
        and 7
        ret nz
        ld a,e
        add a,32
        ld e,a
        ret c
        ld a,d
        sub 8
        ld d,a
        ret
