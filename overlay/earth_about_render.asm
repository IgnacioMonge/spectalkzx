;; earth_about_render.asm -- SpecTalkZX !about Earth renderer.
;; Large bitmap/logo/delta payloads live in SPECTALK.DAT. This overlay keeps
;; only renderer code, compact buffers, and span metadata.
INCLUDE "../include/memory_map.inc"

SECTION code_user

IFNDEF SPECTALK_NEXT
PUBLIC _earth_draw_frame, _earth_read_logo, _earth_frame_buffer
IFNDEF SPECTALK_WIRE
PUBLIC _earth_apply_frame_delta, _earth_apply_attr_delta
PUBLIC _earth_validate_frame_delta, _earth_validate_attr_delta, _earth_attr_buffer
ENDIF
ENDIF
IFNDEF SPECTALK_WIRE
PUBLIC earth_apply_delta
ENDIF
PUBLIC _earth_ikkle_draw
PUBLIC _earth_draw_separator
PUBLIC _about_render_ovl
PUBLIC _about_close_ovl
PUBLIC _about_packet_slot

IFDEF SPECTALK_NEXT
EXTERN _dat_open
EXTERN _dat_fread
EXTERN _dat_fseek_set
DEFC DATA_FREAD = _dat_fread
DEFC DATA_FSEEK = _dat_fseek_set
ELSE
EXTERN _dat_open
EXTERN _esx_fread
EXTERN _esx_fclose
EXTERN _esx_fseek_set
DEFC DATA_FREAD = _esx_fread
DEFC DATA_FSEEK = _esx_fseek_set
ENDIF
EXTERN _esx_handle
EXTERN _overlay_rx_release
EXTERN _esx_buf
EXTERN _esx_count
EXTERN _esx_result
EXTERN _ring_buffer
EXTERN _ikkle_packed
EXTERN _theme_attrs
EXTERN _current_theme
EXTERN _clear_zone
EXTERN _compute_screen_base
EXTERN _compute_attr_base
EXTERN _rx_last_len
EXTERN _earth_ready
EXTERN _frame_idx
EXTERN _input_cache_invalidate
IFDEF SPECTALK_NEXT
EXTERN next_earth_open
EXTERN next_earth_close
ENDIF

DEFC EARTH_FRAME0_SIZE = 587
DEFC EARTH_ATTR0_SIZE  = 44
DEFC EARTH_PACKET_SIZE = 512
DEFC EARTH_FRAME_COUNT = 24
IFNDEF SPECTALK_NEXT
; Native Next DAT omits Earth; its sources must not see these offsets.
DEFC EARTH_FRAME0_OFFSET = 595
DEFC EARTH_ATTR0_OFFSET = 1182
DEFC EARTH_DELTA_OFFSET = 2048
DEFC EARTH_LOGO_PRELOAD_ROWS = EARTH_LOGO_H - 1
DEFC EARTH_LOGO_PRELOAD_SIZE = EARTH_LOGO_PRELOAD_ROWS * EARTH_LOGO_W_BYTES
ENDIF
DEFC TA_MSG_CHAN  = 2
DEFC TA_MAIN_BG   = 5
DEFC TA_MSG_SYS   = 9
DEFC TA_MSG_NICK  = 11
DEFC TA_MSG_TOPIC = 13

_about_close_ovl:
        di                      ; esxDOS RST 8 must stay outside timed EI windows
IFDEF SPECTALK_NEXT
        call next_earth_close
ENDIF
IFNDEF SPECTALK_NEXT
        ld a,(_esx_handle)
        or a
        jr z,about_close_ready
        call _esx_fclose
        xor a
        ld (_esx_handle),a
about_close_ready:
ENDIF
        xor a
        ld (_earth_ready),a
        jp _input_cache_invalidate

IFDEF SPECTALK_WIRE
        INCLUDE "wire_about_core.asm"
ELSE
IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
PUBLIC earth_packet_load
; DI on entry. Read packed Earth frame packet from virtual DAT (or SD fallback).
; BC = EARTH_PACKET_SIZE on complete transfer, zero on failure.
earth_packet_load:
        ld a,(_frame_idx)
        call earth_packet_size
        call DATA_FSEEK
        dec l
        jr nz,earth_packet_bad
        call DATA_FREAD
        ld hl,(_esx_count)
        or a
        sbc hl,bc
        ld bc,EARTH_PACKET_SIZE
        ret z
earth_packet_bad:
        ld bc,0
        ret
earth_packet_size:
        add a,a
        ld e,a
        ld d,0
        ld hl,earth_packet_offsets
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
        ld (_esx_count),hl
        ex de,hl
        ret
        INCLUDE "earth_packets.inc"
ENDIF

_earth_draw_frame:
        push ix
        ld hl,_earth_frame_buffer
        ld ix,earth_screen_spans
        call earth_draw_spans_packed

        ld hl,_earth_attr_buffer
        ld ix,earth_attr_spans
        call earth_draw_attr_spans_packed
        pop ix
        ret

_earth_apply_frame_delta:
        ld de,_earth_frame_buffer
        jr earth_apply_delta

_earth_apply_attr_delta:
        ld de,_earth_attr_buffer
        jr earth_apply_delta
ENDIF

        INCLUDE "earth_delta_codec.inc"

IFNDEF SPECTALK_NEXT
;; Validate one exact-length SKIP/COPY stream before applying it.
;; Input: HL=stream, BC=encoded bytes including final zero.
;; Output: CF=0 valid with HL just after stream; CF=1 malformed.
_earth_validate_frame_delta:
        ld de,EARTH_FRAME0_SIZE
        jr earth_validate_delta

_earth_validate_attr_delta:
        ld de,EARTH_ATTR0_SIZE
        jr earth_validate_delta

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

earth_draw_spans_packed:
        ld e,(ix+0)
        ld d,(ix+1)
        ld a,(ix+2)
        inc ix
        inc ix
        inc ix

earth_draw_first_span:
        ld c,a
        ld b,0
        push de
        ldir
        pop de

earth_draw_span_loop:
        ld a,(ix+0)
        inc ix
        or a
        ret z
        ld c,a

        call earth_screen_down

        ld a,c
        and $F0
        jr z,earth_bitmap_dx_done
        cp $10
        jr z,earth_bitmap_dx_inc
        dec de
        jr earth_bitmap_dx_done

earth_bitmap_dx_inc:
        inc de

earth_bitmap_dx_done:
        ld a,c
        and $0F
        jr earth_draw_first_span

earth_draw_attr_spans_packed:
        ld e,(ix+0)
        ld d,(ix+1)
        ld a,(ix+2)
        inc ix
        inc ix
        inc ix
        ld b,a
        push de
        call earth_unpack_attr_span
        pop de

earth_attr_span_loop:
        ld a,(ix+0)
        inc ix
        or a
        ret z
        ld c,a

        ld a,e
        add a,32
        ld e,a
        jr nc,earth_attr_apply_dx
        inc d

earth_attr_apply_dx:
        ld a,c
        and $F0
        jr z,earth_attr_dx_done
        cp $10
        jr z,earth_attr_dx_inc
        dec de
        jr earth_attr_dx_done

earth_attr_dx_inc:
        inc de

earth_attr_dx_done:
        ld a,c
        and $0F
        ld b,a
        push de
        call earth_unpack_attr_span
        pop de
        jr earth_attr_span_loop

;; LUT-based unpack: 16-byte table built once per about_render_ovl entry.
;; Eliminates per-cell theme_attr call (~40-50T saved per attr cell).
;; SMC sites patched by _build_theme_attr_lut with low/high of LUT base.
;; AUDIT-L01 FIX: `adc a, 0` propagates carry from `add a, nibble` into H,
;; so a LUT base whose low byte > $F0 still resolves correctly.
earth_unpack_attr_span:
        ld a,(hl)
        inc hl
        push hl                          ; save source ptr (HL repurposed for LUT)
        ld c,a                           ; save raw byte for low nibble pass
        rrca
        rrca
        rrca
        rrca
        and $0F                          ; high nibble (0..15)
smc_lut_lo_hi:
        add a,0                          ; SMC: + low(_theme_attr_lut)
        ld l,a
smc_lut_hi_hi:
        ld a,0                           ; SMC: high(_theme_attr_lut)
        adc a,0                          ; +carry from add a, nibble
        ld h,a
        ld a,(hl)
        ld (de),a
        inc de
        dec b
        jr z,earth_unpack_done
        ld a,c
        and $0F                          ; low nibble
smc_lut_lo_lo:
        add a,0                          ; SMC: + low(_theme_attr_lut)
        ld l,a
smc_lut_hi_lo:
        ld a,0                           ; SMC: high(_theme_attr_lut)
        adc a,0                          ; +carry
        ld h,a
        ld a,(hl)
        ld (de),a
        inc de
        pop hl                           ; restore source ptr
        djnz earth_unpack_attr_span
        ret
earth_unpack_done:
        pop hl
        ret

;; _build_theme_attr_lut — populate _theme_attr_lut[16] for current theme.
;; Mapping per nibble: pre-decode (0..7 → 0..7, 8..15 → $40..$47), then apply
;; theme transform once. Patches SMC sites in earth_unpack_attr_span with the
;; LUT base address. Called from _about_render_ovl before first _earth_draw_frame.
_build_theme_attr_lut:
        ld a,(_theme_attrs + TA_MAIN_BG)
        and $38
        ld c,a                           ; C = bg_paper bits (PAPER from theme)

        ld a,(_current_theme)
        ld d,a                           ; D = theme number (1..4)

        ld hl,_theme_attr_lut
        ld b,16                          ; loop counter
        xor a                            ; A = nibble (0..15)

blut_loop:
        push af                          ; save nibble counter
        cp 8
        jr c,blut_no_bright
        add a,$38                        ; nibbles 8..15 → $40..$47 (BRIGHT+INK)
blut_no_bright:
        ld e,a                           ; E = raw_decoded

        ; Themes 2/4 open SPCTLK11 before this LUT is built: only 1 and 3 reach it.
        ld a,d
        cp 3
        jr z,blut_commander_check

blut_default:
        ld a,e
        and $47
        or c
        jr blut_store

blut_commander_check:
        ld a,e
        and 7
        cp 1
        jr nz,blut_default               ; not INK 1 → default formula
        ld a,e
        and $40
        or c
        or 5

blut_store:
        ld (hl),a
        inc hl
        pop af
        inc a
        djnz blut_loop

        ; Patch SMC sites with LUT base address (4 sites: 2 low + 2 high)
        ld a,_theme_attr_lut & $FF
        ld (smc_lut_lo_hi + 1),a
        ld (smc_lut_lo_lo + 1),a
        ld a,_theme_attr_lut >> 8
        ld (smc_lut_hi_hi + 1),a
        ld (smc_lut_hi_lo + 1),a
        ret
ENDIF

ENDIF

IFNDEF SPECTALK_NEXT
about_read_exact:
IFDEF SPECTALK_SPECTRANEXT
        push hl                         ; Page B destination
        ld hl,_ring_buffer              ; ROM READ requires ordinary RAM
ENDIF
        ld (_esx_buf),hl
        ld (_esx_count),de
        call DATA_FREAD
        ld hl,(_esx_result)
        ld de,(_esx_count)
        or a
        sbc hl,de
IFDEF SPECTALK_SPECTRANEXT
        jr nz,about_read_exact_fail
        pop de
        ld hl,_ring_buffer
        ld bc,(_esx_count)
        ldir
        xor a
        ret
about_read_exact_fail:
        pop de
ENDIF
        ret
ENDIF

;; Everything from _about_packet_slot up to _about_packet_slot_end is needed only
;; while the photo ABOUT opens. Its ticks reuse this dead code as packet scratch.
;; Wire patches borrow the same cold region after the title/footer are painted.
_about_packet_slot:
IFDEF SPECTALK_WIRE
IFNDEF SPECTALK_SPECTRANEXT
IFDEF SPECTALK_CLASSIC128
; Both callers start from a freshly loaded SP11. Startup calls before networking.
PUBLIC wire_prepare_128k
wire_prepare_128k:
IF WIRE_128_PLAN
        ld a,(_dat_ram)
        dec a
        jr nz,wire_prepare_skip
        ld hl,(_dat_len)
        ld de,WIRE_128_DAT_SIZE
        or a
        sbc hl,de
        jr nz,wire_prepare_skip
        ld a,(_wire_bank_ready)
        or a
        ld a,2
        ld (wire_cached),a
        jp nz,wire_prepare_done
        call _dat_open
        jp wire_fill_128
ENDIF
wire_prepare_skip:
        xor a
        ret
ELSE
; 128 KiB and extended divMMC both keep dedicated wire banks (5..9 vs 27..31).
PUBLIC wire_prepare_extended
wire_prepare_extended:
        ld a,(_dat_ram)
        cp 2
        jr z,wire_prepare_dmc_go
        ld a,(_dmc_bank_ok)
        bit 2,a
        ret z
wire_prepare_dmc_go:
        call _dat_open
        ld a,3
        ld (wire_cached),a
        jp wire_fill_extended
ENDIF
ENDIF
ENDIF
_about_render_ovl:
IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
IFNDEF SPECTALK_WIRE
        ; Keep theme routing out of resident RAM; never return to this image.
EXTERN _overlay_exec
        ld a,(_current_theme)
        cp 2
        jr z,about_open_wire
        cp 4
        jr nz,about_open_photo
about_open_wire:
        pop hl
        ld bc,10               ; Atlas id 10, entry 0; callee removes arguments.
        push bc
        push hl
        jp _overlay_exec
about_open_photo:
ENDIF
ENDIF
ENDIF
        call _about_close_ovl

        ld a,(_theme_attrs + TA_MAIN_BG)
        push af
        inc sp                          ; attr is a 1-byte callee arg
        ld bc,(19 << 8) | 2
        push bc
        call _clear_zone
        call _earth_draw_separator

IFNDEF SPECTALK_NEXT
        call _dat_open
        ld a,(_esx_handle)
        or a
        jp z,about_fail

        ; Load the logo before the globe, reusing scratch without touching RX.
        ld hl,EARTH_ATTR0_OFFSET + EARTH_ATTR0_SIZE
        call DATA_FSEEK
        dec l
        jp nz,about_fail
        call _earth_read_logo
        ld a,l
        or a
        jp z,about_fail

IFDEF SPECTALK_WIRE
IFDEF SPECTALK_SPECTRANEXT
        call wire_open
        ld a,(_earth_ready)
        or a
        jp z,about_fail
        call _earth_draw_frame
ENDIF
ELSE
        ld hl,EARTH_FRAME0_OFFSET
        call DATA_FSEEK
        ld a,l
        or a
        jp z,about_fail

        ld hl,_earth_frame_buffer
        ld de,EARTH_FRAME0_SIZE + EARTH_ATTR0_SIZE
        call about_read_exact
        jr nz,about_fail

        call _build_theme_attr_lut       ; theme is locked while !about open
        call _earth_draw_frame
ENDIF
ENDIF

IFDEF SPECTALK_NEXT
        call next_earth_open
        ld a,1
ELSE
IFDEF SPECTALK_WIRE
        ld a,1
ELSE
        ld hl,EARTH_DELTA_OFFSET
        call DATA_FSEEK
        ld a,l
        or a
        jr z,about_fail

        xor a
        ld (_frame_idx),a
        inc a
ENDIF
ENDIF
        ld (_earth_ready),a

        ld a,(_current_theme)
        cp 1
        jr nz,about_theme_attr
        ld c,$46
        call about_line1
        ld c,$47
        jr about_draw_line2

about_theme_attr:
        ld a,(_theme_attrs + TA_MSG_NICK)
        ld c,a
        call about_line1
        ld a,(_theme_attrs + TA_MSG_CHAN)
        ld c,a

about_draw_line2:
        ld hl,about_s_line2
        ld d,17
        ld e,11
        call _earth_ikkle_draw
        jr about_draw_foot

about_fail:
        call _about_close_ovl

about_draw_foot:
        ld hl,about_s_foot
        ld d,20
        ld e,18
        ld a,(_theme_attrs + TA_MSG_SYS)
        ld c,a
        call _earth_ikkle_draw

about_reset_rx:
        ld hl,0
        ld (_rx_last_len),hl
IFDEF SPECTALK_WIRE
IFNDEF SPECTALK_SPECTRANEXT
        ; Finish every cold code/string use before wire patches borrow it.
        call _overlay_rx_release
        ld a,(_earth_ready)
        or a
        ret z
        jp wire_open
ENDIF
ENDIF
        jp _overlay_rx_release

IFNDEF SPECTALK_NEXT

_earth_read_logo:
IFDEF SPECTALK_SPECTRANEXT
        ld hl,_ring_buffer
ELSE
        ld hl,_earth_frame_buffer
ENDIF
        ld (_esx_buf),hl
        ld hl,EARTH_LOGO_PRELOAD_SIZE
        ld (_esx_count),hl
        call DATA_FREAD
        ld hl,(_esx_result)
        ld de,EARTH_LOGO_PRELOAD_SIZE
        or a
        sbc hl,de
        jr nz,earth_logo_fail

IFDEF SPECTALK_SPECTRANEXT
        ld hl,_ring_buffer
ELSE
        ld hl,_earth_frame_buffer
ENDIF
        ld de,EARTH_LOGO_SCREEN_ADDR
        ld b,EARTH_LOGO_PRELOAD_ROWS

earth_logo_copy_row_loop:
        push bc
        push de
        ld bc,EARTH_LOGO_W_BYTES
        ldir
        pop de
        call earth_screen_down
        pop bc
        djnz earth_logo_copy_row_loop

        ld (_esx_buf),de
        ld hl,EARTH_LOGO_W_BYTES
        ld (_esx_count),hl
        call DATA_FREAD
        ld hl,(_esx_result)
        ld a,h
        or a
        jr nz,earth_logo_fail
        ld a,l
        cp EARTH_LOGO_W_BYTES
        jr nz,earth_logo_fail

        ld de,EARTH_LOGO_ATTR_ADDR
        ld a,EARTH_LOGO_ATTR_H

earth_logo_attr_row_loop:
        push af
        ld b,EARTH_LOGO_W_BYTES
        call earth_logo_attr_value

earth_logo_attr_byte_loop:
        ld (de),a
        inc de
        djnz earth_logo_attr_byte_loop
        ld a,32-EARTH_LOGO_W_BYTES
        add a,e
        ld e,a
        jr nc,earth_logo_attr_next
        inc d

earth_logo_attr_next:
        pop af
        dec a
        jr nz,earth_logo_attr_row_loop
        ld hl,1
        ret

earth_logo_fail:
        ld hl,0
        ret

earth_logo_attr_value:
        ld a,(_current_theme)
        cp 1
        jr z,earth_logo_theme1
        cp 3
        jr z,earth_logo_theme3
        ld a,(_theme_attrs + TA_MSG_NICK)
        ret

earth_logo_theme1:
        ld a,$47
        ret

earth_logo_theme3:
        ld a,(_theme_attrs + TA_MAIN_BG)
        ret
ENDIF

_earth_draw_separator:
        ld a,(_current_theme)
        cp 4
        ret z                           ; Alto already has its banner rule at y=15.
        ld hl,$4040
        ld b,32
earth_sep_px_loop:
        ld (hl),$FF
        inc l
        djnz earth_sep_px_loop
IFNDEF SPECTALK_NEXT
        dec a                           ; theme 1: the p descender cuts the rule
        ret nz
        ld hl,$CFF9                     ; BANNER_RULE_NOTCH (spectalk_contract.h)
        ld ($4041),hl
ENDIF
        ret

;; Input: HL = string, D = row, E = 64-col column, C = attr.
EXTERN _ikkle_draw
_earth_ikkle_draw:
        ld a,d
        ld (earth_ikkle_row + 1),a
        ld a,c
        ld (earth_ikkle_attr + 1),a
        ld c,e

earth_ikkle_char_loop:
earth_ikkle_attr:
        ld a,0
        push af
        inc sp
        push hl
earth_ikkle_row:
        ld e,0
        ld d,c
        push de
        call _ikkle_draw
        pop de
        pop hl
        inc sp
        ret

; C = attribute. Draws S_APPNAME ": " S_APPDESC centred on row 16; a Classic
; 128K machine gets S_128K appended. The ikkle font folds the lower case.
; Later segments re-enter earth_ikkle_char_loop, which keeps row, attr and C.
EXTERN _S_APPNAME
EXTERN _S_APPDESC
EXTERN S_APPNAME_LEN
EXTERN S_APPDESC_LEN
about_line1:
        ld de,16 * 256 + (64 - S_APPNAME_LEN - 2 - S_APPDESC_LEN) / 2
IFDEF SPECTALK_CLASSIC128
EXTERN _S_128K
EXTERN S_128K_LEN
EXTERN _ovl_bank_ok
        ld hl,_ovl_bank_ok
        ld a,(hl)
        or a
        jr z,about_line1_tail            ; HL -> the zero flag byte: empty tail
        ld e,(64 - S_APPNAME_LEN - 2 - S_APPDESC_LEN - S_128K_LEN) / 2
        ld hl,_S_128K
about_line1_tail:
        push hl
ENDIF
        ld hl,_S_APPNAME
        call _earth_ikkle_draw
        ld hl,about_s_sep
        call earth_ikkle_char_loop
        ld hl,_S_APPDESC
IFDEF SPECTALK_CLASSIC128
        call earth_ikkle_char_loop
        pop hl
ENDIF
        jp earth_ikkle_char_loop

about_s_sep:
        db ": ",0
about_s_line2:
        db "GITHUB.COM/IGNACIOMONGE/SPECTALKZX GPL-2.0",0
about_s_foot:
        db "N: What's New  Any key: Exit",0
_about_packet_slot_end:
IFNDEF SPECTALK_NEXT
IFDEF SPECTALK_WIRE
IFNDEF SPECTALK_SPECTRANEXT
IF _about_packet_slot_end - _about_packet_slot < WIRE_PATCH_MAX
        defs WIRE_PATCH_MAX - (_about_packet_slot_end - _about_packet_slot),0
ENDIF
ENDIF
        INCLUDE "wire_spans.inc"
ELSE
IFNDEF SPECTALK_SPECTRANEXT
IF _about_packet_slot_end - _about_packet_slot < EARTH_PACKET_SIZE
        defs EARTH_PACKET_SIZE - (_about_packet_slot_end - _about_packet_slot),0
ENDIF
ENDIF
        INCLUDE "earth_overlay_spans.asm"
ENDIF
        INCLUDE "earth_logo.asm"

IFDEF SPECTALK_WIRE
IFNDEF SPECTALK_SPECTRANEXT
; Startup code/strings are dead once ABOUT starts. Fresh overlay_exec reloads
; them before any later startup entry; keep the live frame inside this 2K slot.
PUBLIC wire_frame_over_startup
DEFC wire_frame_over_startup = 1
DEFC _earth_frame_buffer = MM_RING_BASE + MM_RING_SIZE - WIRE_FRAME_SIZE
ELSE
SECTION bss_user
_earth_frame_buffer:
        DS WIRE_FRAME_SIZE
ENDIF
ELSE
SECTION bss_user
;; Every workspace is initialized at open, never assumed CRT-zeroed.
_earth_frame_buffer:
        DS EARTH_FRAME0_SIZE
_earth_attr_buffer:
        DS EARTH_ATTR0_SIZE
_theme_attr_lut:
        DS 16
ENDIF
ENDIF
