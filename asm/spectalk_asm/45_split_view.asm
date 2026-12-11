; Split controls run while IRC owns the ring and its partial line. Keep the
; complete UI operation resident so choosing a window cannot borrow either.
; Spectranext keeps only the helpers resident (SPLIT_HELPERS) and assembles
; the controls (SPLIT_CONTROLS) into SPCTLK10 through overlay/split_ovl.asm:
; they run from the copy in the private Inbox page, entered by the stubs in
; asm/inbox_ram.asm, which borrows neither the ring nor rx_line either.
IFDEF SPECTALK_SPECTRANEXT
IFDEF SPLIT_PAGE
    defc SPLIT_CONTROLS = 1
    defc SPLIT_HELPERS = 0
ELSE
    defc SPLIT_CONTROLS = 0
    defc SPLIT_HELPERS = 1
ENDIF
ELSE
    defc SPLIT_CONTROLS = 1
    defc SPLIT_HELPERS = 1
ENDIF
SECTION code_user
IF SPLIT_HELPERS
PUBLIC _split_replacement, _pane_select_current
ENDIF
IF SPLIT_CONTROLS
IF SPLIT_HELPERS
PUBLIC _split_action, _split_toggle, _split_refresh
PUBLIC _split_end
EXTERN _channel_context_drain_wrap
ELSE
PUBLIC split_page_refresh, split_page_focus, split_page_toggle, split_page_off
ENDIF
EXTERN _nav_hist_ptr, _nav_history

defc SPLIT_SLOTS = 10
; L = 6 (focus) or 7 (toggle). A deferred wrap owns the live renderer.
IF SPLIT_HELPERS
_split_action:
    bit 0,l
    jr nz,_split_toggle
    call _channel_context_drain_wrap
ENDIF
split_page_focus:
    ld a,(_pane_split)
    or a
    ret z
    call split_refill
    ret z                       ; only one window left; split_off already drew it
    ld hl,_pane_focus
    ld a,1
    xor (hl)
    ld (hl),a
    call split_select
    jp split_headers

IF SPLIT_HELPERS
_split_toggle:
    call _channel_context_drain_wrap
ENDIF
split_page_toggle:
    ld a,(_pane_split)
    or a
    jr nz,split_off
    ld a,(_channel_count)
    cp 2
    ld hl,split_needs_two
    jp c,_ui_err
    ld a,(_current_channel_idx)
    ld (_pane_win),a
    ld c,a
    ld a,(_nav_hist_ptr)
    or a
    jr z,split_find_right
    ld l,a
    ld h,0
    ld de,_nav_history-1
    add hl,de
    ld a,(hl)
    cp c
    jr z,split_find_right
    ld hl,_channel_count       ; active slots are packed by remove_channel
    cp (hl)
    jr c,split_open
split_find_right:
    ld l,c
    call split_next
    ld a,l
split_open:
    ld (_pane_win+1),a
    ld l,a
    call split_seen
    ld a,1                    ; normal mode already has cur, focus and x0 = 0
    ld (_pane_split),a
    ld (_status_bar_dirty),a
    ld a,31
    ld (_pane_w),a
    call _split_layout
    call _refresh_other_channel_activity
    jr split_names              ; split_layout already cleared row 3

; void split_end(void): the session is over. Leave split view now, so the
; text printed next stays on screen. Under a full-screen UI mode nothing is
; drawn: reset_all_channels() leaves the panes to the idle refresh. A wrap
; still printing finishes in its pane first, as in the other two entries.
IF SPLIT_HELPERS
_split_end:
    ld a,(_pane_split)
    or a
    ret z
    ld a,(_overlay_mode)
    or a
    ret nz
    call _channel_context_drain_wrap
ENDIF
split_page_off:
split_off:
    xor a
    ld (_pane_focus),a
    call _pane_restore
    xor a
    ld (_pane_split),a
    ld (_pane_x0),a
    ld (_pane_cur),a            ; a pending wrap keeps pane_restore from swapping
    ld a,64
    ld (_pane_w),a
    call _clear_main
    jr split_input

split_page_refresh:
IF SPLIT_HELPERS
_split_refresh:
ENDIF
    call split_refill
    ret z
split_headers:
    call _split_row3
split_names:
    ld l,0
    call split_header_name
    ld l,1
    call split_header_name
split_input:
    xor a
    ld (_pane_req),a
    jp _redraw_input_full

; Return NZ iff still split. A closed slot is $ff until its replacement has
; been cleared. Resolve the focused slot first if both need replacing.
split_refill:
    ld a,(_channel_count)
    cp 2
    jr nc,split_check_slots
    call split_off
    xor a
    ret
split_check_slots:
    ld a,(_pane_focus)
    call split_slot_ptr          ; HL = focused slot, DE = other slot
    ld a,(hl)
    cp SPLIT_SLOTS
    jr nc,split_fix_focus
    ld a,(de)
    cp SPLIT_SLOTS
    jr nc,split_fix_other
    cp (hl)
    ret nz                      ; both are valid, distinct slots
split_fix_other:
    ld a,(hl)
    push de
    ld l,a
    call split_next
    ld a,l
    pop hl
    call split_assign
split_reselected:
    call split_select
    call _refresh_other_channel_activity
    ld a,1
    or a
    ret

split_fix_focus:
    ; remove_channel has already chosen a current slot distinct from the
    ; surviving pane. Both slots may be empty following consecutive closes.
    push hl
    push de
    ld a,(_current_channel_idx)
    call split_assign
    pop de
    pop hl
    ld a,(de)
    cp SPLIT_SLOTS
    jr nc,split_fix_other
    jr split_reselected
split_assign:
    ld (hl),a
    ld l,a
    push hl
    call _pane_show
    call _pane_reset
    pop hl
split_seen:
    call _l_channel_flags_ptr
    res 2,(hl)
    res 3,(hl)
    ret
ENDIF

IF SPLIT_HELPERS
; Keep the history choice unless the other pane already shows it.
_split_replacement:
    ld c,l
    ld a,(_pane_focus)
    call split_slot_ptr
    ld a,(de)
    ld l,c
    cp l
    ret nz
; Active slots are contiguous. The next slot after the last is Server (0).
split_next:
    inc l
    ld a,(_channel_count)
    dec a
    cp l
    ret nc
    ld l,0
    ret
ENDIF

IF SPLIT_CONTROLS
split_select:
    call _pane_restore
    ld a,(_pane_focus)
    call split_slot_ptr
    ld l,(hl)
IF !SPLIT_HELPERS
    jp _pane_select_current
ENDIF
ENDIF
IF SPLIT_HELPERS
_pane_select_current:
    ld a,l
    ld (_current_channel_idx),a
    ld h,0
    call _channel_name_ptr
    ld (_cur_chan_ptr),hl
    ld de,30
    add hl,de
    res 2,(hl)
    res 3,(hl)
    ld a,1
    ld (_force_status_redraw),a
    ld (_status_bar_dirty),a
    ret

split_slot_ptr:
    ld hl,_pane_win
    ld de,_pane_win+1
    or a
    ret z
    ex de,hl
    ret
ENDIF

IF SPLIT_CONTROLS
split_needs_two:
    defm "Split needs 2 windows",0

; Four Ikkle scanlines with one pixel of padding at each end of the focus tag.
; Left and right use mirrored pixel coordinates.
split_header_name:
    ld a, (_pane_focus)
    xor l
    ld h, a                 ; H = 0: this pane has the focus
    push hl
    ld a,l
    call split_slot_ptr     ; split_open or split_refill validated both slots
    ld l,(hl)
    ld h,0
    call _channel_name_ptr
    ld a, (hl)
    cp '#'
    jr z, hn_prefix
    cp '&'
    jr nz, hn_name
hn_prefix:
    inc hl
hn_name:
    push hl
    call _st_strlen
    ld a, l
    cp 22
    jr c, hn_len
    ld a, 21
hn_len:
    pop de                  ; DE = name
    pop hl                  ; L = pane, H = focus test
    ld b, a                 ; B = length
    or a
    ret z
    ld c, 0                 ; C = name column
    dec l                   ; L = $FF left, 0 right
    jr nz, hn_name_cols
    ld a, 64
    sub b
    ld c, a                 ; right: the name ends at column 63
hn_name_cols:
    inc l                   ; L = pane again
    push hl                 ; pane and focus survive the letters
hn_letters:
    ld a, (de)
    inc de
    push de
    cp 127
    jr c, hn_ascii
    cp 135
    jr nc, hn_space
    ld e, a
    ld d, 0
    ld hl, hn_spanish - 127
    add hl, de
    ld a, (hl)
hn_ascii:
    cp 96
    jr c, hn_upper
    sub 32
hn_upper:
    sub 32
    cp 64
    jr c, hn_glyph
hn_space:
    xor a                   ; outside the table: a space
hn_glyph:
    add a, a
    ld e, a
    ld d, 0
    ld hl, _ikkle_packed
    add hl, de
    ld d, (hl)
    inc hl
    ld e, (hl)
    ld a, d
    or e
    jr z, hn_draw
    set 7, c                ; remember that the name contains visible ink
hn_draw:
    ld a, c
    srl a
    or 0x60                 ; row 3 address also absorbs the ink flag
    ld l, a
    ld h, 0x41              ; first text scanline
    call ikkle_blit_de_hl    ; blank row, left-to-right; preserves B and C
    pop de
    inc c
    djnz hn_letters

    bit 7, c
    pop de                  ; E = pane, D = focus test
    ret z                   ; empty bitmap, including unsupported glyphs
    ld a, e
    neg
    ld e, a                 ; mirror mask: 0 left, $FF right
    push de
    call hn_outer
    ld c, e
    call hn_shift           ; first put one blank pixel at the outer edge
hn_trim:
    call hn_outer
    call hn_ink
    and b
    jr nz, hn_trim_done
    ld a, e
    xor 1
    ld c, a
    ld a, l
    xor 0x0F
    ld l, a
    call hn_shift           ; pull excess outer sidebearing toward the edge
    jr hn_trim
hn_trim_done:
    pop de
    ld a, d
    or a
    ret nz

    ld c, 85                ; at most 21 glyphs of 4 pixels, plus the inset
hn_find:
    dec c
    call hn_pixel
    call hn_ink
    and b
    jr z, hn_find
    inc c                   ; include one pixel beyond the innermost ink
hn_tag_pixel:
    call hn_pixel
    dec h
    ld d, 6
hn_tag_line:
    ld a, (hl)
    xor b
    ld (hl), a
    inc h
    dec d
    jr nz, hn_tag_line
    dec c
    ret m
    jr hn_tag_pixel

hn_outer:
    ld c, 1
; C = pixel distance from outer edge, E = reflection mask. Return HL and B.
hn_pixel:
    ld a, c
    xor e
    ld l, a
    rrca
    rrca
    rrca
    and 31
    or 0x60
    ld b, a
    ld a, l
    ld l, b
    ld h, 0x41
    and 7
    ld b, 0x80
    ret z
hn_mask:
    rrc b
    dec a
    jr nz, hn_mask
    ret

; HL = first byte, bit 0 of C selects right (0) or left (1). Four text rows.
hn_shift:
    ld a, l
    ld d, 4
hn_shift_row:
    ld b, 16
    or a
hn_shift_byte:
    bit 0, c
    jr nz, hn_shift_left
    rr (hl)
    inc l
    jr hn_shift_next
hn_shift_left:
    rl (hl)
    dec l
hn_shift_next:
    djnz hn_shift_byte
    ld l, a
    inc h
    dec d
    jr nz, hn_shift_row
    ret

; Current four-row ink union. HL stays at scanline 1; B/C/D/E survive.
hn_ink:
    ld a, (hl)
    inc h
    or (hl)
    inc h
    or (hl)
    inc h
    or (hl)
    ld h, 0x41
    ret

hn_spanish:
    defb 'N','N','A','E','I','O','U','?'   ; codes 127..134
ENDIF
