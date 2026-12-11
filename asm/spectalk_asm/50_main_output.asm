; =============================================================================

EXTERN _ignore_count
EXTERN _ignore_list

EXTERN _show_timestamps
EXTERN _current_attr
EXTERN _irc_nick
EXTERN _deferred_wrap_active
EXTERN _deferred_wrap_attr
EXTERN _deferred_wrap_p
PUBLIC _highlight_mention
EXTERN _main_clear_indent6
EXTERN _time_hour
EXTERN _time_minute
; _ATTR_MSG_TIME = _theme_attrs + 12

; 2B transient scratch in the free printer-buffer tail ($5BE5-$5BFF).
; Only live inside main_print_wrapped_ram()'s scan, before render/BPE calls.
defc mpwr_last_space = 0x5BE5

; -----------------------------------------------------------------------------
; void main_print(const char *s) __z88dk_fastcall
; HL = string. Mirrors the former C wrapper.
; -----------------------------------------------------------------------------
_main_print:
    ld a, (_overlay_mode)
    or a
    ret nz

    ld a, h
    cp CAT_LIMIT_HI
    jr c, mp_slow               ; catalog reference: main_puts fetches it
    ld a, (_main_col)
    ld c, a
    ld a, (_wrap_indent)
    or c
    ld c, a
    ld a, (_pane_split)         ; a pane: no full-row fast path
    or c
    jr nz, mp_slow

    push hl                     ; save original string
    ld d, h
    ld e, l
    ld b, 64
mp_scan:
    ld a, (de)
    or a
    jr z, mp_fast
    cp 10
    jr z, mp_bpe_slow           ; embedded LF needs main_puts newline handling
    add a, a
    jr c, mp_bpe_slow
    inc de
    djnz mp_scan
    ld a, (de)                  ; exactly 64 chars also uses fast path
    or a
    jr z, mp_fast

mp_bpe_slow:
    pop hl

mp_slow:
    call _main_puts
mp_wrap_reset:
    ld a, 0                     ; preserve puts/cut-end Z while clearing indent
    ld (_wrap_indent), a
    ret nz                      ; cancelled; Z also covers a normal full row
    jp _main_newline

mp_fast:
    pop de                      ; DE = original string
    call plf_main_cur
    jp _main_newline

plf_main_cur:
    ld a, (_current_attr)
    ld c, a
    ld a, (_main_line)
    jp plf_regs

; Compare HH:MM against last printed timestamp. Returns Z=same, NZ=updated.
ts_check_update:
    ld a, (_time_hour)
    ld hl, _last_ts_hour
    cp (hl)
    jr nz, tcu_update
    ld a, (_time_minute)
    ld hl, _last_ts_minute
    cp (hl)
    ret z
tcu_update:
    ld a, (_time_hour)
    ld (_last_ts_hour), a
    ld a, (_time_minute)
    ld (_last_ts_minute), a
    ret

; -----------------------------------------------------------------------------
; void main_print_time_prefix(void)
; Prints "HH:MM| " using ATTR_MSG_TIME, then restores current_attr.
; show_timestamps: 0=off, 1=always, 2=on-change (only when HH:MM differs)
; Sets wrap_indent=6 when printed, 0 when skipped.
; -----------------------------------------------------------------------------
PUBLIC _main_print_time_prefix
_main_print_time_prefix:
    ld a, (_overlay_mode)
    or a
    ret nz

    ld a, (_show_timestamps)
    or a
    jr nz, mptp_check
    ld (_wrap_indent), a    ; mode 0: off, A is already 0
    ret

mptp_check:
    cp 2
    jr nz, mptp_do          ; mode 1: always print

    ; mode 2: on-change - check if HH:MM matches last printed
    call ts_check_update
    jr nz, mptp_do

    ; Same time - clear the indent directly: 6 columns, or the 3-column
    ; gutter in a pane (pane_split is 0 or 1).
    ld a, 6
    ld hl, _pane_split
    sub (hl)
    sub (hl)
    sub (hl)
    ld (_wrap_indent), a
    jp _main_clear_indent6

mptp_do:
    ld a, (_pane_split)
    or a
    jr nz, split_stamp
    ; saved_attr = current_attr
    ld a, (_current_attr)
    push af

    ; current_attr = ATTR_MSG_TIME
    ld a, (_theme_attrs + 12) ; ATTR_MSG_TIME
    ld (_current_attr), a

    ; print HH
    ld a, (_time_hour)
    call mptp_put2

    ; ':'
    ld l, ':'
    call _main_putc

    ; print MM
    ld a, (_time_minute)
    call mptp_put2

    ; " " (solo espacio, sin barra vertical)
    ld l, ' '
    call _main_putc

    ; restore current_attr AND g_ps64_attr (prevent color leak to next char)
    pop af
    ld (_current_attr), a
    ld (_g_ps64_attr), a

    ; wrap_indent = 6
    ld a, 6
    ld (_wrap_indent), a
    ret

; Split view: HH above MM in the first attribute cell, ATTR_MSG_TIME.
; Column 2 is blank; text starts at column 3 and owns the second cell's attr.
; The 9-px form borrows scanline 7 of a blank cell above, colouring it too.
; On the first chat row (4), only header scanline 7 must be blank. Otherwise
; compact 3-high HH leave scanline 3 blank before full-height MM on 4-7.
; Stateless: the borrow check reads the screen and never overwrites text.
split_stamp:
    ld a, (_main_line)
    call pane_row_addr          ; HL = gutter byte, scanline 0
    push hl
    ld a, (_time_hour)
    call stamp_pair             ; scanlines 0-3
    ld a, (_time_minute)
    call stamp_pair             ; scanlines 4-7
    pop hl
    push hl
    inc l                       ; blank column 2, preserve text column 3
    ld b, 8
ss_blank:
    ld a, (hl)
    and 0x0F
    ld (hl), a
    inc h
    djnz ss_blank
    ld a, (_main_line)
    call pane_attr_addr
    ld a, (_theme_attrs + 12)   ; only the first cell belongs to the stamp
    ld (hl), a

    ld a, (_main_line)
    dec a
    ld c, a                     ; C = main_line - 1 (preserved below)
    call pane_row_addr
    ld a, h
    add a, 7
    ld h, a                     ; cell above, scanline 7
    ld a, c
    cp 4
    ld b, 1
    jr c, ss_check
    ld b, 8
ss_check:
    push hl
ss_check_line:
    ld a, (hl)
    or a
    jr nz, ss_compact
    dec h
    djnz ss_check_line
    pop hl                      ; cell above, scanline 7
    pop de                      ; own cell, scanline 0
    ld b, 4                     ; above:7 <- 0, 0 <- 1, 1 <- 2, 2 <- 3
ss_shift:
    ld a, (de)
    ld (hl), a
    ld h, d
    ld l, e
    inc d
    djnz ss_shift
    ld (hl), b                  ; scanline 3: the gap
    ld a, c
    call pane_attr_addr
    ld a, (_theme_attrs + 12)
    ld (hl), a
    jr ss_done
ss_compact:
    pop hl
    pop hl                      ; own cell, scanline 0
    ld a, (_time_hour)
    ld c, 128                   ; compact glyph table, even column
    call stamp_pair_mode
ss_done:
    ld a, 3
    ld (_wrap_indent), a
    ld (_main_col), a
    ret

; A = 0..99, HL = gutter byte: draw both Ikkle digits on 4 scanlines, tens in
; the left column. Returns HL 4 scanlines lower.
stamp_pair:
    ld c, 0                     ; full-height table, even column
stamp_pair_mode:
    ld b, -1
spr_div:
    inc b
    sub 10
    jr nc, spr_div
    add a, 10                   ; A = units, B = tens
    push af
    push hl
    ld a, b
    call stamp_digit
    pop hl
    pop af
    inc c                       ; odd column: ORed into the low nibble
stamp_digit:
    push hl
    add a, a
    ld e, a
    ld d, 0
    ld hl, ikkle_packed + 32    ; '0'
    bit 7, c
    jr z, sd_table
    ld hl, stamp_compact_digits
sd_table:
    add hl, de
    ld d, (hl)
    inc hl
    ld e, (hl)
    pop hl
    jp ikkle_blit_de_hl

; Three scanlines plus one blank; distinct 3x3 hour digits, same nibble format.
stamp_compact_digits:
    defb 0xEA,0xE0, 0xC4,0xE0, 0xE6,0xC0, 0xE6,0xE0, 0xAE,0x20
    defb 0xEC,0x60, 0x8E,0xE0, 0xE2,0x40, 0xEE,0xE0, 0xEE,0x20

; --- local: print 2-digit decimal from A (00..99), leading zero ---
; clobbers AF, BC
mptp_put2:
    ld b, '0'
mptp_div10:
    sub 10
    jr c, mptp_div_done
    inc b
    jr mptp_div10
mptp_div_done:
    add a, 10 + '0'
    ld c, a            ; ones as ASCII

    ; tens
    ld l, b
    push bc
    call _main_putc
    pop bc

    ; ones
    ld l, c
    jr _main_putc           ; tail call (in range)

; -----------------------------------------------------------------------------
; void main_putc(char c) __z88dk_fastcall
; Imprime un caracter gestionando saltos de l?nea y coordenadas.
; L = c
; -----------------------------------------------------------------------------
PUBLIC _main_putc
PUBLIC _main_putc_space
_main_putc_space:
    ld l, 0x20
    jp _main_putc

_main_putc:
    ; Suppress output during help overlay
    ld a, (_overlay_mode)
    or a
    ret nz
    ld a, l
    cp 10               ; ?Es '\n'?
    jp z, _main_newline
    
    ld b, a             ; Guardar caracter en B
    
    ; Wrap at the pane width (64 outside split view)
    ld a, (_main_col)
    ld hl, _pane_w
    cp (hl)
    jr c, mputc_no_wrap
    
    ; Necesitamos wrap - guardar B antes de llamar a main_newline
    push bc
    call _main_newline
    pop bc
    ld a, (_main_col)
    cp 64
    ret z
    
mputc_no_wrap:
    ; Configurar variables globales para el driver de video (bypasea print_char64 de C)
    ld c, a                 ; C = column in the pane
    ld hl, _pane_x0
    add a, (hl)
    ld (_g_ps64_col), a

    ld a, (_main_line)
    ld (_g_ps64_y), a
    
    ; Inline space fast path when row cache is already warm.
    ld a, b
    cp 32
    jr nz, mputc_char
    ld a, (_g_ps64_y)
    ld hl, cache_row_y
    cp (hl)
    jr nz, mputc_char

    ld a, (_current_attr)
    ld b, c
    ld c, a
    call main_space_inline
    jr mputc_inc_col

mputc_char:
    ; Llamar al driver (L = caracter)
    ld a, (_current_attr)
    ld (_g_ps64_attr), a
    ld l, b
    call _print_str64_char
    
mputc_inc_col:
    ; Incrementar columna: main_col++
    ld hl, _main_col
    inc (hl)
    ret

; Shared cached-space renderer.
; Input: B = col in the pane, C = attr, cache row must already match _g_ps64_y.
; Destroys: AF, DE, HL. Preserves: BC.
main_space_inline:
    ld hl, (cache_scr_base)
    ld a, (_pane_x0)        ; even, so B keeps the nibble parity
    add a, b
    srl a
    add a, l
    ld l, a

    ld e, 0x0F
    bit 0, b
    jr z, msi_mask_set
    ld e, 0xF0
msi_mask_set:
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a
    inc h
    ld a, (hl)
    and e
    ld (hl), a

    ld hl, (cache_atr_base)
    ld a, (_pane_x0)
    add a, b
    srl a
    add a, l
    ld l, a
    ld (hl), c
    ret


; -----------------------------------------------------------------------------
; Find where one wrapped row ends. HL = text, A = main_col (below 64).
; Returns DE = text, HL = cut, BC = next row: the same as HL (and a NUL when the
; text ends here, or a hard cut) or the byte after the last usable space.
; -----------------------------------------------------------------------------
wrap_scan:
    ; avail = pane_w - main_col  -> B
    ld b, a
    ld a, (_pane_w)
    sub b
    ld b, a

    ; DE = start
    ld d, h
    ld e, l

    ld (mpwr_last_space), hl     ; start sentinel: none/first-space => hard cut

ws_scan:
    ld a, (hl)
    or a
    jr z, ws_cut_here

    cp 32                        ; ' '
    jr nz, ws_scan_next
    ld (mpwr_last_space), hl

ws_scan_next:
    inc hl
    djnz ws_scan

    ; A complete exact-width string needs no word-boundary cut.
    ld a, (hl)
    or a
    jr z, ws_cut_here

    ; Alcanzados "avail" chars
    ld b, h
    ld c, l                      ; hard cutpoint / next_start
    ld hl, (mpwr_last_space)     ; last usable space, or start sentinel

    ; Si no hubo espacio usable (o el unico espacio es el primero), hard cut
    or a
    sbc hl, de
    jr z, ws_cut_hard
    add hl, de

    ; cutpoint = HL (espacio), next_start = HL+1
    ld b, h
    ld c, l
    inc bc
    ret

ws_cut_hard:
    ld h, b
    ld l, c
ws_cut_here:
    ; cutpoint = HL (NUL o start+avail), next_start = HL
    ld b, h
    ld c, l
    ret

; -----------------------------------------------------------------------------
; Print the wrapped row wrap_scan found. Z = print_line64_fast from an even
; main_col, NZ = main_puts. Returns HL = next row, DE = end of this one.
; -----------------------------------------------------------------------------
wrap_render:
    ; Guardar char original y cortar temporalmente
    ld a, (hl)
    push af                      ; saved cut byte
    ld (hl), 0
    push hl                      ; cutpoint
    push bc                      ; next_start
    jr nz, wr_print_puts
    ld a, (_pane_split)          ; a pane: no full-row fast path
    or a
    jr nz, wr_print_puts

    ld a, (_main_col)
    rrca
    ld (_plf_start_byte), a

    ; segment length = cut - start (low byte is enough, max 64)
    ld a, l
    sub e
    push af

    ; call print_line64_fast(main_line, start, current_attr)
    call plf_main_cur

    pop af                       ; A = segment length
    ld hl, _main_col
    add a, (hl)
    ld (hl), a
    jr wr_done

wr_print_puts:
    ex de, hl
    call _main_puts

wr_done:
    pop hl                       ; HL = next_start
    pop de                       ; DE = cutpoint
    pop af
    ld (de), a
    ret

; -----------------------------------------------------------------------------
; void main_print_wrapped_ram(char *s) __z88dk_fastcall
; Wrap por palabras dentro del ancho disponible (64 - main_col).
; HL = string (RAM)  [MODIFICA temporalmente RAM insertando 0]
; Input is one decoded IRC/input line, without embedded LF or BPE tokens.
; -----------------------------------------------------------------------------
PUBLIC _main_print_wrapped_ram
_main_print_wrapped_ram:
    ; Convertir UTF-8 a ASCII in-place antes de procesar
    call _utf8_to_ascii     ; HL se preserva (fastcall, mismo puntero)

PUBLIC _main_print_wrapped_clean
_main_print_wrapped_clean:
    ld a, (_overlay_mode)
    or a
    ret nz

mpwr_loop:
    ld a, (hl)
    or a
    jp z, mp_wrap_reset

    ; Si estamos al final de l?nea, pasar a la siguiente SIN perder HL
    ld a, (_pane_w)
    ld c, a
    ld a, (_main_col)
    cp c
    jr c, mpwr_have_col
    push hl
    call _main_newline
    pop hl

    ; Si la paginaci?n fue cancelada durante el pause, main_col queda en 64.
    ; Salir para no pisar "Cancelled".
    ld a, (_main_col)
    cp 64
    ret z

mpwr_have_col:
    call wrap_scan

    ; Fast path: si estamos al inicio de linea, usar print_line64_fast
    ld a, (_main_col)
    or a
    call wrap_render

    ld a, 64                     ; row done: the loop ends or starts a new one
    ld (_main_col), a
    jp mpwr_loop

; -----------------------------------------------------------------------------
; uint8_t names_render_grid(char *p) __z88dk_fastcall
; Render manual /names as 4 fixed 16-column cells per row using temp_input.
; Keeps prefixes (@/+) and truncates long nicks with '>'.
; Returns L=1 if pagination BREAK cancelled, else L=0.
; -----------------------------------------------------------------------------
PUBLIC _names_render_grid
_names_render_grid:
    ; cmd_names()/pagination_pause() always leave the manual list at column 0.
    ld de, _temp_input
    ld c, 0                         ; cells used in current row

nrg_skip_spaces:
    ld a, (hl)
    or a
    jr z, nrg_end
    cp 33
    jr nc, nrg_token
    inc hl
    jr nrg_skip_spaces

nrg_token:
    ld b, 15                        ; max visible chars per 16-col cell
nrg_copy:
    ld a, (hl)
    cp 33
    jr c, nrg_fill_tail
    ld (de), a
    inc de
    inc hl
    djnz nrg_copy

    ; Token continues past 15 chars: mark truncation and consume the rest.
    ld a, (hl)
    cp 33
    jr c, nrg_fill_tail
    dec de
    ld a, '>'
    ld (de), a
    inc de
nrg_consume_long:
    inc hl
    ld a, (hl)
    cp 33
    jr nc, nrg_consume_long

nrg_fill_tail:
    inc b                           ; remaining chars plus cell separator
    ld a, ' '
nrg_fill_loop:
    ld (de), a
    inc de
    djnz nrg_fill_loop

    inc c
    ld a, (_pane_w)                 ; cells per row: (pane_w + 1) / 16 = 4 or 2
    inc a
    rrca
    rrca
    rrca
    rrca
    and 0x0F
    cp c
    jr nz, nrg_skip_spaces

    call nrg_flush
    jr z, nrg_cancel
    ld de, _temp_input
    ld c, 0
    jr nrg_skip_spaces

nrg_end:
    ld a, c
    or a
    jr z, nrg_ok
    ld b, 15                        ; pad one empty cell via nrg_fill_tail

    jr nrg_fill_tail
nrg_ok:
    ld l, c                          ; C is zero on all successful exits
    ret
nrg_cancel:
    ld l, 1
    ret

nrg_flush:
    push hl

    ld de, _temp_input
    ld a, (_theme_attrs + 11)        ; ATTR_MSG_NICK
    ld c, a
    ld a, (_pane_split)
    or a
    jr nz, nrg_flush_pane
    ld a, (_main_line)
    call plf_regs

nrg_flush_nl:
    call _main_newline
    ld a, (_main_col)
    cp 64                           ; Z means pagination BREAK cancelled

    pop hl
    ret

; A pane: the row, cut at the pane width, through main_puts in ATTR_MSG_NICK.
nrg_flush_pane:
    ld a, (_pane_w)
    ld l, a
    ld h, 0
    add hl, de
    ld (hl), 0
    ld hl, _current_attr
    ld a, (hl)
    ld (hl), c
    push af
    ex de, hl
    call _main_puts
    pop af
    ld (_current_attr), a
    jr nrg_flush_nl

; -----------------------------------------------------------------------------
; uint8_t names_count_line(char *p) __z88dk_fastcall
; Match the old C NAMES count: empty => 0, otherwise 1 + number of spaces.
; -----------------------------------------------------------------------------
PUBLIC _names_count_line
_names_count_line:
    ld b, 0
    ld a, (hl)
    or a
    jr z, ncl_done
    inc b
ncl_loop:
    cp ' '
    jr nz, ncl_next
    inc b
ncl_next:
    inc hl
    ld a, (hl)
    or a
    jr nz, ncl_loop
ncl_done:
    ld l, b
    ret

; -----------------------------------------------------------------------------
; void deferred_wrap_step(void)
; ASM version of the C line-step wrapper. Same contract:
; - render one wrapped segment from deferred_wrap_p
; - preserve visible text and word-cut behavior
; - even main_col uses print_line64_fast, odd main_col falls back to main_puts
; - always finishes the step with main_newline()
; -----------------------------------------------------------------------------
PUBLIC _deferred_wrap_step
_deferred_wrap_step:
    ld a, (_deferred_wrap_active)
    or a
    ret z
    ld a, (_overlay_mode)
    or a
    ret nz
    ld a, (_main_col)
    cp 64
    jp z, wrap_finished
    ld hl, _pane_w
    cp (hl)
    jr c, dws_have_col
    ld hl, (_deferred_wrap_p)
    ld a, (hl)
    or a
    jr z, dws_finish_line        ; empty body: finish the full prefix only once
    call _main_newline
    ld a, (_main_col)
    cp 64
    jp z, wrap_finished

dws_have_col:
    ld hl, (_deferred_wrap_p)
    call wrap_scan

    ld a, (_deferred_wrap_attr)
    ld (_current_attr), a

    ld a, (_main_col)
    and 1
    call wrap_render

    push hl                      ; next segment; DE is this segment's end
    ld a, (_deferred_wrap_active)
    bit 7, a
    jr z, dws_no_highlight
    ex de, hl
    call _highlight_mention
dws_no_highlight:
    pop hl
    ld (_deferred_wrap_p), hl
    ld a, (hl)
    or a
dws_finish_line:
    call z, wrap_finished
    jp _main_newline

wrap_finished:
    xor a
    ld (_deferred_wrap_active), a
    ld (_wrap_indent), a
    ret

; HL=end of this segment. Full pkt_txt stays live until deferred output ends.
; Clip matches to this row and coalesce overlaps before XORing each pixel once.
_highlight_mention:
    push ix
    push iy
    push hl
    ld ix,0
    add ix,sp                    ; (IX)=end, (IX-2)=nickname length
    ld iy,(_deferred_wrap_p)      ; first character not yet inverted
    ld hl,_irc_nick
    call _st_strlen
    push hl
    ld hl,(_pkt_txt)
mention_find:
    ld de,_irc_nick
    push de
    push hl
    call _st_stristr
    ld a,h
    or l
    jr z,mention_find_done
    push hl
    ld e,(ix+0)
    ld d,(ix+1)
    or a
    sbc hl,de
    pop hl
    jr nc,mention_find_done
    push hl                      ; next search starts at match+1
    ld c,(ix-2)
    ld b,0
    add hl,bc
    push hl
    or a
    sbc hl,de
    pop hl
    jr c,mention_stop_ready
    ex de,hl
mention_stop_ready:
    push hl
    push iy
    pop de
    or a
    sbc hl,de
    pop hl
    jr c,mention_find_next
    jr z,mention_find_next
    pop bc
    push bc
    push hl
    ld h,d
    ld l,e
    or a
    sbc hl,bc
    jr nc,mention_start_ready
    ld d,b
    ld e,c
mention_start_ready:
    pop hl
    push hl                      ; clipped stop becomes the next painted limit
    ld a,(_main_col)
    sub (ix+0)
    ld c,a
    add a,l
    ld h,a
    ld a,c
    add a,e
    ld l,a
    call _invert_mention_span
    pop iy
mention_find_next:
    pop hl
    inc hl
    jr mention_find
mention_find_done:
    ld sp,ix
    pop hl
    pop iy
    pop ix
    ret

; L/H: first/end logical columns. XOR exact 4px cells, preserving attributes.
PUBLIC _invert_mention_span
_invert_mention_span:
    ld c,l
    ld b,h
    ld a,b
    sub c
    ret z
    ld b,a
    ld a,(_main_line)
    call _compute_screen_base
    ld a,(_pane_x0)
    add a,c
    srl a
    add a,l
    ld l,a
    ld e,0xF0
    bit 0,c
    jr z,mention_column
    ld e,0x0F
mention_column:
    push bc
    push hl
    ld b,8
mention_scanline:
    ld a,(hl)
    xor e
    ld (hl),a
    inc h
    djnz mention_scanline
    pop hl
    ld a,e
    cpl
    ld e,a
    cp 0xF0
    jr nz,mention_next_column
    inc l
mention_next_column:
    pop bc
    djnz mention_column
    ret
    
; -----------------------------------------------------------------------------
; Split view routing.
; uint8_t pane_show(uint8_t idx) __z88dk_fastcall: L = 1 when window idx is on
; screen (normal mode: the current window; split view: either pane's window,
; whose output context it then makes live), else L = 0 and nothing changes.
; void pane_restore(void): back to the focused pane's context, unless a
; deferred wrap is still printing in the other one.
; A context is main_line, main_col, wrap_indent and last_ts_hour/minute
; (exchanged with pane_saved) plus pane_x0/pane_w, which follow pane_cur.
; -----------------------------------------------------------------------------
PUBLIC _pane_show
PUBLIC _pane_restore
EXTERN _pane_win
EXTERN _pane_focus
EXTERN _pane_cur
EXTERN _pane_saved
EXTERN _current_channel_idx
_pane_show:
    ld a, (_pane_split)
    or a
    ld a, l
    jr nz, psh_split
    ld hl, _current_channel_idx
    cp (hl)
    ld l, 0
    ret nz
    inc l
    ret
psh_split:
    ld hl, _pane_win
    ld c, 0
    cp (hl)
    jr z, psh_found
    inc hl
    inc c
    cp (hl)
    ld l, 0
    ret nz
psh_found:
    ld a, (_pane_cur)
    cp c
    call nz, pane_swap
    ld l, 1
    ret

_pane_restore:
    ld a, (_deferred_wrap_active)
    or a
    ret nz
    ld a, (_pane_focus)
    ld hl, _pane_cur
    cp (hl)
    ret z
pane_swap:
    ld hl, pane_live
    ld de, _pane_saved
    ld b, 5
pswap_var:
    ld a, (de)
    ld c, (hl)
    ld (hl), a
    ld a, c
    ld (de), a
    inc hl
    inc de
    djnz pswap_var
    ld hl, _pane_cur
    ld a, (hl)
    xor 1
    ld (hl), a
    add a, 31
    ld (_pane_w), a         ; left 31, right 32
    and 0x20
    ld (_pane_x0), a        ; left 0, right 32
    ret

SECTION data_compiler
PUBLIC _main_line, _main_col, _wrap_indent, _last_ts_hour, _last_ts_minute
pane_live:
_main_line:      defb 3
_main_col:       defb 0
_wrap_indent:    defb 0
_last_ts_hour:   defb 0xFF
_last_ts_minute: defb 0xFF
SECTION code_user

; -----------------------------------------------------------------------------
; Message catalog (tools/msg_catalog.py). A string pointer below
; CAT_LIMIT_HI*256 is the SPECTALK.DAT offset of a cold BPE string; copy its
; CAT_MAX bytes into cat_buf from RAM only: Next's DAT pages, the 128K copy in
; banks 1/3/7 (_dat_ram), or a 48K's copy in divMMC bank 14 (bit 1 of
; _dmc_bank_ok, SPCTLK8 entry 5). Printing never calls esxDOS: without any of
; those copies, or once bank 14 loses its signature, the string is empty.
; const char *cat_get(const char *s) __z88dk_fastcall: s itself unless it is
; a catalog reference (main_puts, nb, notify). cat_fetch: HL = DAT offset.
; Out: HL = cat_buf. Clobbers AF, BC, DE.
; cmd_page_fetch: the same for one command-table page (src/user_cmds.c), with
; BC = divMMC port and page delta of its 48K window (tools/cmd_table.py).
; Spectranext reads the copy that SPCTLK8 entry 5 left in the free tail of the
; server log SRAM page (_cat_page, DAT offset o at MM_SPXN_CAT_HI * 256 + o).
; Binding the DAT at print time would close whichever XFS file is active
; (_spxn_xfs_use_keep): without that page the string is empty.
; -----------------------------------------------------------------------------
defc CAT_LIMIT_HI = 0x08
defc CAT_MAX = 40
PUBLIC _cat_get
_cat_get:
    ld a, h
    cp CAT_LIMIT_HI
    ret nc
IFDEF SPECTALK_NEXT
EXTERN next_dat_copy
cat_fetch:
    inc hl                      ; the stream starts after its 2-byte length
    inc hl
    ld de, cat_buf
    ld bc, CAT_MAX
    call next_dat_copy
ELSE
IFDEF SPECTALK_SPECTRANEXT
; Printing may run inside an overlay (ROM held, Page B = _spxn_overlay_page,
; restored as frame_wait does) or outside one. Foreground DI contract.
EXTERN _spxn_rom_held, _spxn_overlay_page
cat_fetch:
    xor a
    ld (cat_buf), a
    ld a, (_cat_page)
    or a
    jr z, cat_ret
    ld a, h
    add a, MM_SPXN_CAT_HI
    ld h, a
    ld (cat_src + 1), hl
    di
    ld a, (_spxn_rom_held)
    or a
    push af
    jr nz, cat_mapped
    call SPXN_PAGEIN
cat_mapped:
    ld a, (_cat_page)
    call SPXN_SET_PAGE_B
cat_src:
    ld hl, 0
    ld de, cat_buf
    ld bc, CAT_MAX
    ldir
    pop af
    jr z, cat_out
    ld a, (_spxn_overlay_page)
    call SPXN_SET_PAGE_B
    jr cat_ret
cat_out:
    call SPXN_PAGEOUT
cat_ret:
ELSE
IFDEF SPECTALK_CLASSIC128
cat_fetch:
    xor a
    ld (cat_buf), a
    ld a, (_dat_ram)
    dec a
    jr nz, cat_ret
    ld a, h
    add a, 0xC0                 ; 128K: DAT offset o < $4000 at $C000 + o
    ld h, a
    ld a, MM_128_PORT_DAT0
    ld de, cat_buf
    ld bc, CAT_MAX
    call ovl_bank_fetch
cat_ret:
ELSE
EXTERN _dmc_bank_ok, dmc_copy
defc CAT_DMC_PAGE = (MM_DMC_CAT_HI * 256 - MM_DMC_CAT_DAT) / 256
cat_fetch:
    ld bc, MM_DMC_PORT_CAT * 256 + CAT_DMC_PAGE
cat_fetch_bc:
    xor a
    ld (cat_buf), a
    ld a, h
    add a, c                    ; 48K: catalog o at $3600 + o in bank 14
    ld h, a
    ld a, (_dmc_bank_ok)
    bit 1, a
    jr z, cat_ret
    ld a, b
    ld de, cat_buf
    ld bc, CAT_MAX
    call dmc_copy               ; CF: bank lost its signature
    jr nc, cat_ret
    xor a
    ld (cat_buf), a
cat_ret:
ENDIF
ENDIF
ENDIF
    ld hl, cat_buf
    ret

PUBLIC cmd_page_fetch
IFDEF SPECTALK_NEXT
defc cmd_page_fetch = cat_fetch
ELSE
; Command pages must never come back empty: without a RAM copy (48K without
; divMMC RAM, 128K without the DAT in banks 1/3/7, Spectranext without its
; SRAM page), or after bank 13 lost its signature, the page comes from
; SPECTALK.DAT on the SD or XFS. A failed read leaves $FF, the end of the
; chain. A page counts only if the seek succeeded and all CAT_MAX bytes
; arrived: anything else is the end of the chain, never stale or foreign
; bytes parsed as records. Spectranext: the lookup never runs inside an
; overlay or with another XFS file in use, the DAT must have been bound, and
; its handle is left detached again. These XFS entries do not use the directory
; scratch, so the input cache that backs it up stays valid (only freplace,
; in SPCTLK4, runs xfs_scratch_preserve).
cmd_page_fetch:
    push hl
EXTERN _esx_buf, _esx_count, _esx_fread, _esx_result
IFDEF SPECTALK_CLASSIC48
    call cat_fetch_bc
ELSE
    call cat_fetch
ENDIF
    pop de
    ld a, (hl)
    or a
    ret nz
    dec a
    ld (hl), a
    push de
    call _dat_open
    pop hl
IFDEF SPECTALK_SPECTRANEXT
    ld a, (_esx_handle)
    or a
    jr z, cmd_page_ret          ; not bound: touch no file
ENDIF
    call _esx_fseek_set
    dec l
    jr nz, cmd_page_close
    ld hl, cat_buf
    ld (_esx_buf), hl
    ld hl, CAT_MAX
    ld (_esx_count), hl
    call _esx_fread
    ld a, (_esx_result)         ; never above the CAT_MAX asked for
    cp CAT_MAX
    jr z, cmd_page_close
    ld a, $FF
    ld (cat_buf), a
cmd_page_close:
IFDEF SPECTALK_SPECTRANEXT
    call _esx_fclose
cmd_page_ret:
ELSE
    call _input_cache_invalidate    ; esxDOS may reuse the Printer Buffer
ENDIF
    ld hl, cat_buf
    ret
ENDIF

IFDEF SPECTALK_NEXT
SECTION bss_user
cat_buf:    defs CAT_MAX
SECTION code_user
ELSE
IFDEF SPECTALK_SPECTRANEXT
SECTION bss_user
PUBLIC _cat_page
cat_buf:    defs CAT_MAX
_cat_page:  defs 1                  ; SRAM page holding the DAT copy, 0: none
SECTION code_user
ELSE
defc cat_buf = MM_SYSVAR_B          ; transient: free ROM system variables
IF CAT_MAX > MM_SYSVAR_B_SIZE
    defb 1 / 0
ENDIF
ENDIF
ENDIF

; -----------------------------------------------------------------------------
; void main_puts(const char *s) __z88dk_fastcall
; Imprime una cadena usando la versi?n optimizada de putc.
; HL = string
; ASM result: Z=complete (including column 64), NZ=cancelled/suppressed.
; -----------------------------------------------------------------------------

EXTERN _overlay_mode
PUBLIC _main_puts
_main_puts:
    ; Suppress output during help overlay
    ld a, (_overlay_mode)
    or a
    ret nz
    call _cat_get               ; catalog reference -> cat_buf
    ; Fast path for plain ASCII chunks. If starting on an odd column with a
    ; printable ASCII byte, emit that first character to align to an even
    ; column so the rest of the chunk can use _print_line64_fast.
    ld a, (_pane_w)
    ld c, a
    ld a, (_main_col)
    cp c
    jr nc, puts_slow_entry
    bit 0, a
    jr z, puts_even_start
    ld a, (hl)
    cp 32
    jr c, puts_slow_entry
    cp 135
    jr nc, puts_slow_entry
    ld b, a
    ld a, (_main_col)
    push hl
    call mputc_no_wrap
    pop hl
    inc hl
    ld a, (_main_col)
puts_even_start:
    ld c, a                     ; C = start column in pane (even)
    ld a, (_pane_w)
    and 0xFE                    ; 64, 32, or 30 (leaves byte 15 divider intact)
    sub c
    jr c, puts_slow_entry
    cp 4
    jr c, puts_slow_entry
    push bc                     ; save C = start column in pane
    ld c, a                     ; C = max even chars in this pane (>= 4)
    ld d, h
    ld e, l                     ; DE = original string
    ld b, 0                     ; B = visible byte count
puts_fast_scan:
    ld a, (hl)
    or a
    jr z, puts_fast_ready
    cp 32
    jr c, puts_fast_segment
    cp 135
    jr nc, puts_fast_segment
    inc b
    inc hl
    ld a, b
    cp c
    jr c, puts_fast_scan

puts_fast_ready:
puts_fast_segment:
    ld a, b
    cp 4
    jr c, puts_fast_fallback
    bit 0, b
    jr z, puts_fast_segment_even
    dec b
    dec hl

puts_fast_segment_even:
    ld a, b                     ; A = pair char count (even, >= 4)
    pop bc                      ; C = start column in pane
    push hl                     ; tail pointer for slow path, or NUL for done
    ld b, a                     ; B = visible char count

    ld a, (_pane_x0)
    add a, c
    rrca                        ; even absolute column -> byte offset
    ld (_plf_start_byte), a
    ld a, b
    srl a
    ld (_plf_pair_count), a

    ld a, c
    add a, b
    push af                     ; final main_col

    call plf_main_cur
    pop af
    ld (_main_col), a
    pop hl
    ld a, (hl)
    or a
    ret z
    jp puts_slow_entry

puts_fast_fallback:
    pop bc
    ld h, d
    ld l, e

puts_slow_entry:
    ; HL = string pointer
    ; Initialize BPE return stack (empty)
    ; Optimizaci?n: cargar globals una vez y mantener en registros
    ; B = main_col, C = current_attr, D/E = string pointer
    ld d, h
    ld e, l             ; DE = puntero string
    ld hl, bpe_rstack
    ld (bpe_rsp), hl

    ld a, (_main_line)
    ld (_g_ps64_y), a
    ld a, (_current_attr)
    ld c, a             ; C = attr
    ld (_g_ps64_attr), a
    ld a, (_main_col)
    ld b, a             ; B = col

puts_bpe_drained:
    ; Empty BPE stack: literals continue straight with the original stream.
    ld hl, puts_opt_loop
    ld (puts_opt_cont + 1), hl

puts_opt_loop:
    ld a, (de)
    inc de
    ld h, 0                ; original stream starts at expansion depth zero
    or a
    jp z, puts_opt_done

puts_opt_dispatch:
    cp 0x87
    jp nc, puts_high       ; >= 0x87: BPE token or runtime non-ASCII (0x80..0x86 are glyphs)

    cp 10
    jr z, puts_opt_nl   ; '\n' -> newline

    ; Wrap at the pane width (64 outside split view)
    ld h, a             ; H = caracter (temporal)
    ld a, (_pane_w)
    dec a
    cp b
    jr c, puts_opt_wrap
    
puts_opt_emit:
    ; --- Inline space fast path (skip unpack_glyph + full render) ---
    ; ~50 T-states for space vs ~650 for full print_str64_char path
    ld a, h
    cp 32
    jr nz, puts_opt_char

    ; Verify row cache is valid (cold on first char after newline/scroll)
    ; If miss, fall through to full path which warms the cache
    ld a, (_g_ps64_y)
    ld hl, cache_row_y
    cp (hl)
    jr z, puts_opt_space_cached
    ld h, 32             ; LD HL above clobbered the pending space in H
    jr puts_opt_char

    ; Cache hit ? render space inline
    ; B = col, C = attr, DE = string ptr
puts_opt_space_cached:
    push de              ; save string pointer
    call main_space_inline
    pop de               ; restore string pointer
    jr puts_opt_next

puts_opt_char:
    ; Emitir caracter normal sin re-cargar globals
    ld a, (_pane_x0)
    add a, b
    ld (_g_ps64_col), a
    ld l, h             ; L = caracter para print_str64_char
    push bc
    push de
    call _print_str64_char
    pop de
    pop bc

puts_opt_next:
    inc b                ; main_col++
puts_opt_cont:
    ; SMC target: puts_opt_loop only while bpe_rsp is empty; every expansion
    ; patches puts_bpe_pop, which re-checks bpe_rsp before restoring the loop.
    jp puts_opt_loop

puts_opt_wrap:
    ; Necesitamos wrap - sincronizar y llamar main_newline
    ld a, b
    ld (_main_col), a
    push de
    push hl             ; H tiene el caracter actual
    call _main_newline
    pop hl
    pop de
    call puts_reload_nl
    ret nz
    jr puts_opt_emit

puts_opt_nl:
    ; '\n' - sincronizar col y llamar newline
    ld a, b
    ld (_main_col), a
    push de
    call _main_newline
    pop de
    call puts_reload_nl
    ret nz
    jp puts_opt_cont

puts_reload_nl:
    ; Shared reload after newline (main_newline clobbers BC)
    ld a, (_main_line)
    ld (_g_ps64_y), a
    ld a, (_current_attr)
    ld c, a
    ld (_g_ps64_attr), a
    ld a, (_main_col)
    ld b, a
    bit 6, b
    ret

; --- Bytes >= 0x87 ---
; Inside an expansion (H = depth > 0) they are dictionary tokens. From the
; original stream they are tokens only when the string is a resident BPE
; constant (__CODE_head..__DATA_head) or catalog text in cat_buf. Any other
; string is runtime text (server data, nicks, channels), whose non-ASCII bytes
; must never index the dictionary: a lead byte prints '?' and continuation
; bytes are dropped, as utf8_to_ascii does. Stateless, so nested main_puts
; calls (pagination) keep working.
EXTERN __CODE_head, __DATA_head
puts_high:
    inc h
    dec h
    jp nz, puts_bpe_expand
    push af
    push de
    dec de                  ; DE = address of this byte
    ld hl, __DATA_head - 1
    or a
    sbc hl, de              ; CF: at or above __DATA_head
    jr c, puts_high_cat
    ld hl, __CODE_head - 1
    sbc hl, de              ; CF: at or above __CODE_head
    jr c, puts_high_token
puts_high_cat:
    ld hl, cat_buf + CAT_MAX - 1
    or a
    sbc hl, de              ; CF: past cat_buf
    jr c, puts_high_text
    ld hl, cat_buf - 1
    sbc hl, de              ; CF: inside cat_buf
    jr c, puts_high_token
puts_high_text:
    pop de
    pop af
    ld h, 0
    cp 0xC0
    jp c, puts_opt_loop     ; continuation or C1 byte: dropped
    ld a, '?'
    jp puts_opt_dispatch
puts_high_token:
    pop de
    pop af
    ld h, 0
    ; fall through

; --- BPE expansion for puts_opt ---
; DE stays at the next original-stream byte. Each fixed 2-byte BPE stack
; frame holds the pending right operand and its depth; A/H dispatch the left.
puts_bpe_expand:
    ; A = token, DE = current string position. Dictionary has 74 entries:
    ; tokens 0x87..0xD0; higher bytes are invalid display input and are skipped.
    ; B = main_col, C = current_attr ? MUST be preserved!
    cp 0xD1
    jp nc, puts_bpe_pop
    push bc                 ; save B=col, C=attr
    ld c, a
    ld a, h
    cp 8                    ; depth includes a pending right subtree
    jr nc, puts_bpe_overflow
    inc a
    push af                 ; new depth, no original stream pointer spill
    ld hl, puts_bpe_pop     ; operands may now be pending after each literal
    ld (puts_opt_cont + 1), hl
    ld hl, (bpe_rsp)
    ld a, l
    cp (bpe_rstack + 16) & 0xFF ; full-stack low byte
    jr nc, puts_bpe_overflow_depth
    ld a, c                 ; restore token
    ; Calculate packed pair address: bpe_dict + (token - 0x87) * 2.
    sub 0x87
    ld l, a
    ld h, 0
    add hl, hl
    ld bc, bpe_dict
    add hl, bc
    ld c, (hl)              ; left operand
    inc hl
    ld b, (hl)              ; right operand
    pop af                  ; new depth
    ld hl, (bpe_rsp)
    ld (hl), b
    inc hl
    ld (hl), a
    inc hl
    ld (bpe_rsp), hl
    ld h, a
    ld a, c
    pop bc
    jp puts_opt_dispatch

puts_bpe_overflow_depth:
    pop af
puts_bpe_overflow:
    pop bc                  ; skip invalid/deeper token, retaining other operands
    jp puts_bpe_pop

puts_bpe_pop:
    ld hl, (bpe_rsp)
    ld a, l
    cp bpe_rstack & 0xFF    ; empty-stack low byte
    jp z, puts_bpe_drained  ; no pending operands: resume the original stream
    dec hl
    ld a, (hl)              ; expansion depth of the right operand
    dec hl
    ld (bpe_rsp), hl
    ld l, (hl)              ; pending right operand; pointer no longer needed
    ld h, a
    ld a, l
    jp puts_opt_dispatch

puts_opt_done:
    ; Sincronizar main_col de vuelta
    ld a, b
    ld (_main_col), a
    ret


; -----------------------------------------------------------------------------
; uint8_t is_ignored(const char *nick) __z88dk_fastcall
; Verifica si un nick est? en la lista de ignorados (Array de 16 bytes stride).
; HL = nick
; Retorna L=1 (true) o L=0 (false)
; -----------------------------------------------------------------------------
PUBLIC _is_ignored
_is_ignored:
    ld a, (_ignore_count)
    or a
    jr z, ign_fail      ; Si count == 0, retornar 0
    
    ld b, a             ; B = contador de bucle
    ld de, _ignore_list ; DE = puntero al inicio de la lista
    ld a, (hl)
    or 0x20
    ld c, a             ; C = first char folded like RFC1459 ASCII subset
    
ign_loop:
    ld a, (de)
    or 0x20
    cp c
    jr nz, ign_skip

    ; Guardar contexto
    push bc
    push de
    push hl
    
    ; Preparar llamada a st_stricmp(list_item, nick)
    ; Convenci?n C (stack): push right-to-left
    push hl             ; Arg2: nick
    push de             ; Arg1: list_item
    call _st_stricmp
    
    ; Resultado en HL. Si es 0, hay coincidencia.
    ld a, h
    or l
    ; Restaurar contexto
    pop hl              ; nick
    pop de              ; list_ptr actual
    pop bc              ; contador
    jr nz, ign_skip
    ld l, 1
    ret
    
ign_skip:
    ; Avanzar DE + 16 (tama?o fijo de cada entrada en ignore_list).
    ; The list never crosses a page (checked below), so D stays fixed.
    ld a, e
    add a, 16
    ld e, a
    djnz ign_loop       ; Siguiente iteraci?n

ign_fail:
crf_fallback:           ; also _chat_row_fast's fallback: L = 0
    ld l, 0
    ret

IF (MM_IGNORE_BASE & 0xFF) + (MM_USER_MODE - MM_IGNORE_BASE) > 0x100
    defb 1 / 0          ; ignore list would cross a page: restore the carry
ENDIF



; One ASCII channel row (called after routing/CTCP/mention checks).
; Return L=1 when rendered, L=0 for the original deferred path. Preserve IX/IY.
; Mainline DI only. temp_input is notification scratch; line_buffer keeps the
; active editor. Bytes 65..69 hold prefix/end/attributes/length until newline.
; The parser-owned rx_last_len rejects long bodies before copying. Alto,
; pagination, nonzero column, BPE and control bytes use the original path.
; Guard every fallback before changing visible output or timestamp state.
PUBLIC _chat_row_fast
EXTERN _pkt_usr
EXTERN _pkt_txt
EXTERN _temp_input
EXTERN _current_theme
EXTERN _rx_line
EXTERN _rx_last_len
EXTERN _format_hhmm
EXTERN _set_nick_color
EXTERN _set_attr_chan
_chat_row_fast:
    ld l,0
    ld a,(_overlay_mode)
    or a
    ret nz
    ld a,(_pane_split)
    or a
    ret nz
    ld a,(_main_col)
    or a
    ret nz
    ld a,(_pagination_active)
    or a
    ret nz
    ld a,(_current_theme)
    cp 4
    ret z
    ; Parser length bounds the body without scanning long messages.
    ld hl,(_rx_last_len)
    ld de,_rx_line
    add hl,de
    ld de,(_pkt_txt)
    or a
    sbc hl,de
    ld a,h
    or a
    jr nz,crf_fallback
    ld a,l
    cp 63
    jr nc,crf_fallback
    ld c,a
    ld de,_temp_input
    ld b,64
    ld a,(_show_timestamps)
    or a
    jr z,crf_no_time
    ld de,_temp_input+6
    ld b,58
    ld a,6
crf_no_time:
    ld (_temp_input+65),a
    ld hl,(_pkt_usr)
    call crf_copy
    jr c,crf_fallback
    ld a,b
    cp 3
    jr c,crf_fallback
    ld a,'>'
    ld (de),a
    inc de
    ld a,' '
    ld (de),a
    inc de
    dec b
    dec b
    ld a,64
    sub b
    ld (_temp_input+66),a
    ld a,b
    cp c
    jr c,crf_fallback
    ld hl,(_pkt_txt)
    call crf_copy
    jr c,crf_fallback
    xor a
    ld (de),a
    ld a,64
    sub b
    ld (_temp_input+69),a
crf_render:
    ld a,(_theme_attrs+2)
    ld (_deferred_wrap_attr),a
    ld (_temp_input+67),a
    ld a,(_temp_input+65)
    or a
    jr z,crf_prefix_ready
    ld a,(_show_timestamps)
    cp 2
    jr nz,crf_time
    call ts_check_update
    jr nz,crf_time
    ld hl,_temp_input
    ld b,6
crf_blank_time:
    ld (hl),' '
    inc hl
    djnz crf_blank_time
    jr crf_prefix_ready
crf_time:
    ld hl,_temp_input
    call _format_hhmm
    ld (hl),' '
    ld a,(_theme_attrs+12)
    ld (_temp_input+67),a
crf_prefix_ready:
    ld hl,(_pkt_usr)
    call _set_nick_color
    ld a,(_current_attr)
    ld (_temp_input+68),a
    call _set_attr_chan
    ; An odd body start formerly used main_puts: keep its untouched tail.
    ld a,(_temp_input+66)
    and 1
    jr z,crf_full_row
    ld a,(_temp_input+69)
    srl a
    ld (_plf_pair_count),a
crf_full_row:
    ld de,_temp_input
    call plf_main_cur
    ld a,(_temp_input+66)
    ld b,a
    ld a,(_temp_input+69)
    and b
    and 1
    jr z,crf_attributes
    ; Last even-column glyph must preserve its neighbour's right nibble.
    ld a,(_temp_input+69)
    dec a
    ld (_main_col),a
    ld e,a
    ld d,0
    ld hl,_temp_input
    add hl,de
    ld l,(hl)
    call _main_putc
crf_attributes:
    ld a,(_main_line)
    call _compute_attr_base
    ld a,(_temp_input+65)
    or a
    jr z,crf_nick_attrs
    ld a,(_temp_input+67)
    ld (hl),a
    inc hl
    ld (hl),a
    inc hl
    ld (hl),a
    inc hl
crf_nick_attrs:
    ld a,(_temp_input+65)
    ld c,a
    ld a,(_temp_input+66)
    sub c
    rra                     ; no borrow: floor(nickname columns / 2)
    ld b,a
    ld a,(_temp_input+68)
crf_attr_loop:
    ld (hl),a
    inc hl
    djnz crf_attr_loop
    call wrap_finished
    call _main_newline
    ld l,1
    ret
crf_copy:
    ld a,(hl)
    or a
    ret z
    cp 32
    ret c
    cp 135
    jr nc,crf_bad
    inc b
    dec b
    jr z,crf_bad
    ld (de),a
    inc hl
    inc de
    dec b
    jr crf_copy
crf_bad:
    scf
    ret
