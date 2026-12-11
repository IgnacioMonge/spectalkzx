; =============================================================================
; GRAPHICS SYSTEM - TABLES
; =============================================================================

; Compute screen row base: HL = screen address for char row A (0-23), scanline 0
; Formula: H = 0x40 | (y & 0x18), L = (y & 7) * 32
; Input: A = row (0-23). Output: HL. Clobbers: AF.
_compute_screen_base:
    ld h, a             ; save y
    and 0x07            ; y & 7
    rrca                ; *32
    rrca
    rrca
    ld l, a             ; L = (y&7) * 32
    ld a, h             ; restore y
    and 0x18            ; y & 0x18 (third select)
    or 0x40             ; | 0x40 (screen base high byte)
    ld h, a
    ret

; Compute attribute row base: HL = 0x5800 + A*32
; Input: A = row (0-23). Output: HL. Clobbers: DE.
_compute_attr_base:
    ld l, a
    call _l_mul32           ; HL = A * 32
    ld de, 0x5800
    add hl, de
    ret

; =============================================================================
; FUENTE 64-COL
; =============================================================================
; Solo 10 valores ?nicos en toda la fuente original:
; 0x00, 0x22, 0x44, 0x55, 0x66, 0x88, 0xAA, 0xCC, 0xEE, 0xFF
; Each packed nibble is the 4px row pattern itself (no lookup table).
; Renderers draw one explicit blank top scanline, 6 glyph scanlines, then one
; explicit blank bottom scanline.
; Data loaded from SPECTALK.DAT at startup:
; [309 packed glyph bytes][100 theme_raw][148 dictionary bytes] = 557 bytes.
SECTION bss_user
; Not CRT-zeroed: this block is populated from SPECTALK.DAT before first use.
PUBLIC _font_lut
PUBLIC _font64_packed
PUBLIC _font_data_end
_font_lut:
font_lut:
_font64_packed:
font64_packed:
    defs 309              ; 103 chars (32..134) * 3 bytes, high nibble = upper row
_font_data_end:
PUBLIC _theme_raw
_theme_raw:
IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
PUBLIC _theme_attrs
defc _theme_attrs = _theme_raw
ENDIF
ENDIF
    defs 100
PUBLIC _bpe_dict
_bpe_dict:
bpe_dict:
    defs 148
PUBLIC _bpe_dict_end
_bpe_dict_end:

SECTION code_user

IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
; The unused byte at offset 20 tags each Classic DAT record with its ID.
; Swap the requested record into slot zero. A mismatched tag cannot walk
; past the four records or publish an ID different from the live palette.
PUBLIC _select_theme_record
_select_theme_record:
    ld hl,_current_theme
    ld a,(hl)
    dec a
    cp 4
    jr c,theme_id_valid
    xor a
    ld (hl),1
theme_id_valid:
    or $40
    ld hl,_theme_raw + 20
    cp (hl)
    ret z
    ld de,25
    ld b,3
theme_find_tag:
    add hl,de
    cp (hl)
    jr z,theme_found
    djnz theme_find_tag
    ld a,(_theme_raw + 20)
    and 3
    inc a
    ld (_current_theme),a
    ret
theme_found:
    ld de,-20
    add hl,de
    ld de,_theme_raw
    ld b,25
theme_slot_byte:
    ld a,(de)
    ld c,(hl)
    ld (hl),a
    ld a,c
    ld (de),a
    inc hl
    inc de
    djnz theme_slot_byte
    ret
ENDIF
ENDIF

; Validate the loaded 74-entry BPE dictionary before any display expansion.
; Each pair is [left,right]; operands are nonzero literals or earlier tokens.
; Returns L=1 if valid, L=0 otherwise. Preserves IX/IY.
PUBLIC _bpe_validate
_bpe_validate:
    ld hl, bpe_dict
    ld b, 74
    ld c, 0x87              ; first token: 0x80..0x86 are glyph codes
bv_entry:
    ld a, (hl)
    or a
    jr z, bv_bad
    cp c
    jr nc, bv_bad
    inc hl
    ld a, (hl)
    or a
    jr z, bv_bad
    cp c
    jr nc, bv_bad
    inc hl
    inc c
    djnz bv_entry
    ld l, 1
    ret
bv_bad:
    ld l, 0
    ret

; =============================================================================
; GLYPH DECOMPRESSOR
; Input: A = char (32-134; 127..134 are Spanish glyphs).
; Output: HL = glyph_buffer, containing 6 rows
;         with each 4px pattern copied into both nibbles.
; Preserves: BC, IX, IY.
; Destroys: AF, DE, HL.
; =============================================================================
blank_glyph:
    defb 0, 0, 0

unpack_glyph:
    ld de, glyph_buffer
    push bc
    push de
    call packed_glyph_addr
    ld b, 3

ug_unpack_loop:
    ; byte = U:L. With t = byte ^ swapped(byte), both nibbles of t are U^L.
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    xor (hl)
    ld c, a
    and 0x0F
    xor (hl)            ; U:U
    ld (de), a
    inc de
    ld a, c
    and 0xF0
    xor (hl)            ; L:L
    ld (de), a
    inc de
    inc hl
    djnz ug_unpack_loop

    pop hl
    pop bc
    ret

; A=32..134, HL=three packed row pairs. Clobbers BC, preserves DE/IX/IY.
packed_glyph_addr:
    ld l, a
    ld h, 0
    ld c, l
    ld b, h
    add hl, hl
    add hl, bc
    ld bc, font64_packed - 96
    add hl, bc
    ret

; =============================================================================
; GRAPHICS SYSTEM - FUNCTIONS
; =============================================================================

; -----------------------------------------------------------------------------
; Rutina interna para clear_line/clear_zone
; input: A = line Y, C = atributo
; Preserva: IX, IY (ya preservados por caller)
; -----------------------------------------------------------------------------
cli_internal:
    push bc
    push de
    push hl
    push af
    
    ; Calcular direcci?n de screen
    call _compute_screen_base
    ld d, h
    ld e, l
    
    ; Borrar 8 scanlines
    ld b, 8
cli_px_loop:
    push de
    push bc
    ld h, d
    ld l, e
    ld (hl), 0
    inc e
    ld bc, 31
    ldir
    pop bc
    pop de
    inc d
    djnz cli_px_loop
    
    ; Atributos via lookup table (preserva A para clear_zone caller)
    pop af
    call _compute_attr_base

    ld (hl), c
    ld d, h
    ld e, l
    inc de
    ld bc, 31
    ldir

    pop hl
    pop de
    pop bc
    ret

; -----------------------------------------------------------------------------
; void clear_line(uint8_t y, uint8_t attr) __z88dk_callee
; Stack: [ret][y][attr]
; -----------------------------------------------------------------------------
_clear_line:
    pop de              ; return
    pop hl              ; L = y, H = attr
    push de             ; restore return address
    ld a, l
    ld c, h
    jp cli_internal

; -----------------------------------------------------------------------------
; void clear_zone(uint8_t start, uint8_t lines, uint8_t attr) __z88dk_callee
; Stack: [ret][start][lines][attr] (sdcc_iy byte-packed)
; -----------------------------------------------------------------------------
_clear_zone:
    pop de              ; return
    pop bc              ; C = start, B = lines
    pop hl              ; L = attr (1B param, reads one byte past args)
    dec sp              ; compensate the byte over-read
    push de             ; restore return address
    ld a, c             ; start
    ld c, l             ; attr

    ; Si lines == 0, salir. inc/dec preserva B y refleja Z sin tocar A.
    inc b
    dec b
    ret z

cz_loop:
    call cli_internal
    inc a
    djnz cz_loop

    ret

; =============================================================================
; IMPRESI?N 64 COLUMNAS
; =============================================================================

; -----------------------------------------------------------------------------
; Cache helper: screen cell of the cursor, through the row cache (a miss
; refreshes the cached screen and attribute row bases).
; Input: _g_ps64_y, _g_ps64_col
; Output: HL = screen address of the cell (scanline 0), B = col (parity)
; Destroys: AF. Preserves DE (the glyph pointer of _print_str64_char).
; _main_clear_indent6 jumps here only to warm the cache and ignores HL and B.
; -----------------------------------------------------------------------------
p64_get_scr_base:
    ld a, (_g_ps64_y)
    ld hl, cache_row_y
    cp (hl)
    jr nz, p64_scr_miss
    ld hl, (cache_scr_base)
    ; fall through: one CALL/RET pair less per character than two helpers

; Shared: HL += col/2, and B = col (for parity test by caller).
; Caller draw_big_char ignores B post-call (dbc_render_top/bot reload `ld b, 3`).
; Caller _print_str64_char needs B = col for `bit 0, b`.
dbc_add_col:
    ld a, (_g_ps64_col)
    ld b, a
    srl a
    ; screen row base L is a multiple of 32; col/2 0..31 never carries into H
    add a, l
    ld l, a
    ret

p64_scr_miss:
    ld (hl), a             ; A = g_ps64_y, HL = &cache_row_y
    ld b, a
    call _compute_screen_base
    ld (cache_scr_base), hl
    ld a, b
    push hl                ; Guardar screen base
    push de                ; _compute_attr_base clobbers DE
    call _compute_attr_base
    ld (cache_atr_base), hl
    pop de
    pop hl                 ; Devolver screen base
    jr dbc_add_col

; -----------------------------------------------------------------------------
; void print_str64_char(uint8_t ch) __z88dk_fastcall
; Draw a 4-pixel character usando fuente 64 columnas
; Input: L = ASCII character
; No preserva: AF, BC, DE, HL
; Preserva: IY (no lo usa)
; -----------------------------------------------------------------------------
_print_str64_char:
    ; Validate character. Space/control/high bytes use direct clear path.
    ld a, l
    cp 33
    jr c, p64_space_path
    cp 135
    jr nc, p64_space_path

p64_not_space:
    ; DE = glifo empaquetado (3 bytes = 6 scanlines): font64_packed + (ch-32)*3,
    ; inline: packed_glyph_addr plus a stack round trip cost 52 T more.
    ld e, a
    ld d, 0
    ld hl, font64_packed - 96
    add hl, de
    add hl, de
    add hl, de
    ex de, hl

    ; Celda de pantalla (cache o lookup); DE survives, also on a cache miss
    call p64_get_scr_base   ; HL = screen cell, B = col (para paridad)

    ; Decidir lado izquierdo o derecho
    bit 0, b
    jr nz, p64_right

    ; === LADO IZQUIERDO (columna par) ===
    ld a, (hl)
    and 0x0F                ; Conservar nibble derecho
    ld (hl), a
    inc h

    ld b, 3
p64_left_loop:
    ld a, (de)
    xor (hl)
    and 0xF0                ; Tomar nibble superior de fuente (U_g:0)
    xor (hl)                ; Combinar con nibble derecho de pantalla
    ld (hl), a
    inc h
    ld a, (de)
    rlca
    rlca
    rlca
    rlca
    xor (hl)
    and 0xF0                ; Tomar nibble inferior de fuente (L_g:0)
    xor (hl)
    ld (hl), a
    inc de
    inc h
    djnz p64_left_loop
    ld a, (hl)
    and 0x0F                ; Bottom padding: clear left nibble only
    ld (hl), a
    jr p64_set_attr

p64_right:
    ; === LADO DERECHO (columna impar) ===
    ld a, (hl)
    and 0xF0                ; Conservar nibble izquierdo
    ld (hl), a
    inc h

    ld b, 3
p64_right_loop:
    ld a, (de)
    rrca
    rrca
    rrca
    rrca
    xor (hl)
    and 0x0F                ; Tomar nibble superior de fuente (0:U_g)
    xor (hl)                ; Combinar con nibble izquierdo de pantalla
    ld (hl), a
    inc h
    ld a, (de)
    xor (hl)
    and 0x0F                ; Tomar nibble inferior de fuente (0:L_g)
    xor (hl)
    ld (hl), a
    inc de
    inc h
    djnz p64_right_loop
    ld a, (hl)
    and 0xF0                ; Bottom padding: clear right nibble only
    ld (hl), a

p64_set_attr:
    ; cache_atr_base is valid after p64_get_scr_base. Both paths arrive with L
    ; still the cell's low byte (they only did INC H), which the screen and
    ; attribute cells share: (row & 7) * 32 + col / 2.
    ld a, (cache_atr_base + 1)
    ld h, a

    ; Escribir atributo solo si cambia (evita store redundante)
    ld a, (_g_ps64_attr)
    cp (hl)
    ret z
    ld (hl), a
    ret

p64_space_path:
    ; Celda de pantalla (cache o lookup)
    call p64_get_scr_base   ; HL = screen cell, B = col (para paridad)

    ; Space clear (8 scanlines): C = nibble preserve mask
    ; Even col (bit0=0) -> AND 0x0F ; odd col (bit0=1) -> AND 0xF0
    bit 0, b
    ld c, 0xF0
    jr nz, p64_space_clear
    ld c, 0x0F
p64_space_clear:
    ld b, 8
p64_space_loop:
    ld a, (hl)
    and c
    ld (hl), a
    inc h
    djnz p64_space_loop
    jr p64_set_attr

; -----------------------------------------------------------------------------
; -----------------------------------------------------------------------------
; void draw_big_char(uint8_t ch) __z88dk_fastcall
; Double-height 4px character renderer for banner.
; Input: L = char. Uses: _g_ps64_y (top row), _g_ps64_col, _g_ps64_attr
; Destroys: AF, BC, DE, HL. Preserves: IY
_draw_big_char:
    ld a, l
    cp 32
    jr c, dbc_force_space
    cp 128
    jr c, dbc_valid
dbc_force_space:
    ld a, 32
dbc_valid:
    call unpack_glyph
    ex de, hl
    ld a, (_g_ps64_y)
    push af
    call _compute_screen_base
    call dbc_add_col
    call dbc_render_top
    pop af
    inc a
    call _compute_screen_base
    call dbc_add_col
    call dbc_render_bot
    ; Attribute cells cover both 4px halves, so set the touched physical cell
    ; for both rows after the bitmap write.
    ld a, (_g_ps64_y)
    call _compute_attr_base
    call dbc_add_col
    ld a, (_g_ps64_attr)
    call banner_top_attr
    ld (hl), a
    and 0xBF
    ld de, 32
    add hl, de
    ld (hl), a
    ret

; Alto keeps both halves at normal brightness; other themes retain the gradient.
banner_top_attr:
    push bc
    ld b, a
    ld a, (_current_theme)
    cp 4
    ld a, b
    pop bc
    jr z, bta_alto
    or 0x40
    ret
bta_alto:
    and 0xBF
    ret

; Six open stripes and an inset square, confined to the existing 16px banner.
PUBLIC _draw_alto_stripes
_draw_alto_stripes:
    ld hl, 0x4200          ; y=2
    ld b, 11              ; y=2..12
alto_scanline:
    push bc
    push hl
    bit 0, h
    jr nz, alto_vertical
    ex de, hl
    ld hl, alto_stripe
    ld bc, 32
    ldir
    jr alto_next
alto_vertical:
    ld (hl), 0x04         ; x=5
    inc l
    ld (hl), 0x01         ; x=15
alto_next:
    pop hl
    pop bc
    inc h
    ld a, h
    cp 0x48
    jr nz, alto_row_ready
    ld h, 0x40
    ld l, 32              ; y=8
alto_row_ready:
    djnz alto_scanline
    ld hl, 0xFFE7         ; square top/bottom, x=5..15
    ld (0x4200), hl
    ld (0x4420), hl
    ld hl, 0x4040         ; erase the previous theme's separator at y=16
    xor a
    jp fast_fill_32
; shortcut: this gap fits a 16-character title; resize it if VERSION grows.
alto_stripe:
    defb 0xE4,0x01,0x3F,0xFF,0xFF,0xFF,0xFF,0xFF
    defb 0xFF,0xFF,0xFF,0xE0,0,0,0,0
    defb 0,0,0,0,0x07,0xFF,0xFF,0xFF
    defb 0xFF,0xFF,0xFF,0xFF,0xFF,0xFF,0xFF,0xFF

dbc_left_core:
    ld a, (de)
    xor (hl)
    and 0xF0
    xor (hl)
    ld (hl), a
    inc h
    ld a, (de)
    xor (hl)
    and 0xF0
    xor (hl)
    ld (hl), a
    inc h
    inc de
    djnz dbc_left_core
    ret

dbc_right_core:
    ld a, (de)
    xor (hl)
    and 0x0F
    xor (hl)
    ld (hl), a
    inc h
    ld a, (de)
    xor (hl)
    and 0x0F
    xor (hl)
    ld (hl), a
    inc h
    inc de
    djnz dbc_right_core
    ret

; Shared: mask 2 scanlines with C (preserve nibble), advance HL
; Trailing inc h is harmless for bot callers (HL not used after ret).
dbc_mask_2sc:
    ld a, (hl)
    and c
    ld (hl), a
    inc h
    ld a, (hl)
    and c
    ld (hl), a
    inc h
    ret

dbc_render_top:
    ld a, (_g_ps64_col)
    rra
    jr c, dbc_rt_right
    ld c, 0x0F
    call dbc_mask_2sc
    ld b, 3
    jr dbc_left_core
dbc_rt_right:
    ld c, 0xF0
    call dbc_mask_2sc
    ld b, 3
    jr dbc_right_core

dbc_render_bot:
    ld a, (_g_ps64_col)
    rra
    jr c, dbc_rb_right
    ld b, 3
    call dbc_left_core
    ld c, 0x0F
    jp dbc_mask_2sc
dbc_rb_right:
    ld b, 3
    call dbc_right_core
    ld c, 0xF0
    jp dbc_mask_2sc

; =============================================================================
; IKKLE-4 FONT DATA (nibble-packed, 128 bytes ? uppercase only)
; =============================================================================
; Jack Oatley's "Ikkle-4" font (public domain), 4px wide x 4px tall.
; Only chars 32-95 stored (64 entries). Chars >= 96 folded by renderer.
; Each byte packs 2 scanlines: high nibble = scanline N, low = scanline N+1.
; -----------------------------------------------------------------------------
_ikkle_packed:
ikkle_packed:
    DEFB 0x00,0x00,0x88,0x08,0x08,0x00,0xF9,0xF0,0xF9,0xF0,0xF9,0xF0,0xF9,0xF0,0x08,0x00
    DEFB 0x48,0x84,0x84,0x48,0x08,0x00,0x04,0xE4,0x00,0x0C,0x00,0xC0,0x00,0x08,0x24,0x48
    DEFB 0xEA,0xAE,0xC4,0x4E,0xE2,0x4E,0xE6,0x2E,0x8A,0xE2,0xEC,0x2C,0xEC,0xAE,0xE2,0x48
    DEFB 0xEE,0xAE,0xEA,0x6E,0x08,0x08,0x04,0x0C,0x06,0x86,0x0C,0x0C,0x0C,0x2C,0xE6,0x04
    DEFB 0x4E,0x4A,0xEA,0xEA,0xEE,0xAE,0xC8,0x8C,0xCA,0xAE,0xEC,0x8E,0xE8,0xC8,0xE8,0xAE
    DEFB 0xAE,0xAA,0x44,0x44,0x44,0x4C,0xAC,0xAA,0x88,0x8C,0xAE,0xEA,0xCA,0xAA,0xEA,0xAE
    DEFB 0xEA,0xE8,0xEA,0xE2,0xEA,0xCA,0xEC,0x2E,0xE4,0x44,0xAA,0xAE,0xAA,0xA4,0xAA,0xEE
    DEFB 0xA4,0x4A,0xAE,0x44,0xE6,0x8E,0xC8,0x8C,0x84,0x42,0xC4,0x4C,0x4A,0x00,0x00,0x0C

; =============================================================================
; NOTIFICATION BAR RENDERER ? Ikkle-4 font at row 20 (scanlines 2-5)
; =============================================================================
DEFC NOTIF_ROW_BASE = 0x5080
DEFC NOTIF_ATTR     = 0x5A80

; void notif_clear(void)
_notif_clear:
    di
    ld (nc_save_sp + 1), sp
    ld hl, NOTIF_ROW_BASE + 32
    ld de, 0
    ld b, 8
nc_clear_loop:
    ld sp, hl
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    push de
    inc h
    djnz nc_clear_loop
nc_save_sp:
    ld sp, 0x0000
    ld hl, NOTIF_ATTR
    ld a, (_theme_attrs + TA_MAIN_BG)
    jp fast_fill_32

; void notif_center(const char *str, uint8_t attr), caller cleans the arguments.
PUBLIC _notif_center
_notif_center:
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)                   ; DE = original text
    inc hl
    ld a,(hl)
    push af
    inc sp                      ; attr
    push de                     ; text
    ex de,hl
    call _st_strlen
    ld a,64
    sub l
    jr nc,nd_center_width
    xor a                       ; left-align text wider than the bar
nd_center_width:
    srl a
    push af
    inc sp                      ; first column
    call _notif_draw
    pop af
    pop af                      ; packed column, text and attr (4 bytes)
    ret

; void notif_draw(uint8_t start_col, const char *str, uint8_t attr)
; Stack: [IX+4]=start_col, [IX+5,6]=str, [IX+7]=attr
_notif_draw:
    call ___sdcc_enter_ix

    call _notif_clear

    ld l, (ix+5)
    ld h, (ix+6)                ; HL = str
    ld c, (ix+4)                ; C = current column
    ; notify() only feeds strings already clamped to the 64-col bar.
    ; Stop on NUL and avoid a second in-loop end check.

nd_char_loop:
    ld a, c
    cp 64
    jr nc, nd_done

    ld a, (hl)
    or a
    jr z, nd_done

    push hl

    ld a, c
    srl a
    ld b, a                     ; B = phys_x

    ld a, (hl)
    call ikkle_glyph_de
    jr c, nd_set_attr_space     ; space / non-printable

    ld l, b
    set 7, l
    ld h, 0x52

    call ikkle_blit_de_hl

nd_set_attr_space:
    ld l, b
    set 7, l
    ld h, 0x5A
    ld a, (ix+7)
    ld (hl), a

nd_skip:
    pop hl
    inc hl
    inc c
    jr nd_char_loop

nd_done:
    pop ix
    ret

nd_spanish_fold:
    defb 'N','N','A','E','I','O','U','?'   ; codes 127..134: n~ N~ a' e' i' o' u' inverted ?

; Input: A = char.
; Output: CF = 1 if blank/non-printable (< 33 or >= 135),
;         CF = 0 and DE = packed Ikkle glyph (D = top pair, E = bottom pair).
; Preserves: BC, IX, IY.
ikkle_glyph_de:
    cp 33
    ret c
    cp 135
    ccf
    ret c
    cp 127
    jr c, ig_ascii
    ld e, a
    ld d, 0
    ld hl, nd_spanish_fold - 127
    add hl, de
    ld a, (hl)                  ; Ikkle has no accents: plain capital
ig_ascii:
    cp 96
    jr c, ig_lookup
    sub 32                      ; lowercase -> uppercase
ig_lookup:
    sub 32
    add a, a
    ld e, a
    ld d, 0
    ld hl, ikkle_packed
    add hl, de
    ld d, (hl)                  ; D = packed byte 0
    inc hl
    ld e, (hl)                  ; E = packed byte 1
    or a
    ret

; void ikkle_draw(uint8_t y, uint8_t start_col, const char *str, uint8_t attr)
; Stack: [IX+4]=y, [IX+5]=start_col, [IX+6,7]=str, [IX+8]=attr.
; Draws Ikkle-4 glyphs at scanlines 2..5 of the chosen 8px text row.
_ikkle_draw:
    call ___sdcc_enter_ix

    ld l, (ix+6)
    ld h, (ix+7)                ; HL = str
    ld c, (ix+5)                ; C = current 64-col column

id_char_loop:
    ld a, c
    cp 64
    jr nc, id_done

    ld a, (hl)
    or a
    jr z, id_done

    push hl

    ld a, c
    srl a
    ld b, a                     ; B = physical x byte

    ld a, (hl)
    call ikkle_glyph_de
    jr c, id_set_attr_space

    ld a, (ix+4)
    call _compute_screen_base
    inc h
    inc h                       ; scanline 2
    ld a, b
    add a, l
    ld l, a

    call ikkle_blit_de_hl

id_set_attr_space:
    ld a, (ix+4)
    call _compute_attr_base
    ld a, b
    add a, l
    ld l, a
    ld a, (ix+8)
    ld (hl), a

    pop hl
    inc hl
    inc c
    jp id_char_loop

id_done:
    pop ix
    ret

; Draw one packed Ikkle-4 glyph.
; Input: HL = screen byte for scanline 2, DE = packed glyph, C = 64-col x.
ikkle_blit_de_hl:
    bit 0, c
    jr nz, ib_odd_col
    call ib_even_pair
    ld d, e
ib_even_pair:
    ld a, d
    and 0xF0
    ld (hl), a
    inc h
    ld a, d
    and 0x0F
    rlca \ rlca \ rlca \ rlca
    ld (hl), a
    inc h
    ret

ib_odd_col:
    call ib_odd_pair
    ld d, e
ib_odd_pair:
    ld a, d
    rrca \ rrca \ rrca \ rrca
    and 0x0F
    or (hl)
    ld (hl), a
    inc h
    ld a, d
    and 0x0F
    or (hl)
    ld (hl), a
    inc h
    ret

; -----------------------------------------------------------------------------
; void put_char64_input_cached(uint8_t y, uint8_t col, char ch, uint8_t attr)
; __z88dk_callee. Preserves the C helper contract, but specializes the hot
; input rows and fixed Printer Buffer cache addresses.
; Stack: [ret] [y] [col] [ch] [attr]
; -----------------------------------------------------------------------------
PUBLIC _put_char64_input_cached
_put_char64_input_cached:
    pop de                  ; return address
    pop bc                  ; C = y, B = col
    pop hl                  ; L = ch, H = attr
    push de
    ld d, l                 ; D = ch
    ld e, h                 ; E = attr

    ld a, c
    sub 22
    cp 2
    jr nc, pci_draw
    ld a, b
    cp 64
    jr nc, pci_draw

    call pci_char_addr
    ld a, (hl)
    cp d
    jr nz, pci_update

    ; VRAM attr for input rows: row 22=$5AC0, row 23=$5AE0.
    ld a, b
    srl a
    add a, 0xC0
    ld l, a
    ld h, 0x5A
    ld a, c
    cp 23
    jr nz, pci_vattr_ready
    set 5, l
pci_vattr_ready:
    ld a, (hl)
    cp e
    jr nz, pci_update
    ret

pci_update:
    call pci_char_addr
    ld (hl), d

pci_draw:
    ld a, c
    ld (_g_ps64_y), a
    ld a, b
    ld (_g_ps64_col), a
    ld a, e
    ld (_g_ps64_attr), a
    ld l, d
    jp _print_str64_char

pci_char_addr:
    ld l, b
    ld h, 0x5B
    ld a, c
    cp 23
    ret nz
    set 6, l
    ret

; -----------------------------------------------------------------------------
; void print_line64_fast(uint8_t y, const char *s, uint8_t attr)
; Stack layout (con push ix):
;   [IX+4]=y, [IX+5,6]=s (pointer), [IX+7]=attr
;
; Optimized: procesa pares de columnas, calcula screen addr 1 vez,
; escribe bytes completos (sin AND/OR de preservaci?n), attr fill al final.
; -----------------------------------------------------------------------------
; Uses IYL as pair counter after saving IY; safe only under the mainline DI
; contract, not inside overlay_call_timed()'s EI window.
; Register entry: A = y, DE = string pointer, C = attr.
plf_regs:
    push ix
    push iy

    ld (plf_y_val), a
    ld l, a
    ld a, c
    ld (plf_attr_val), a   ; attr for fill
    ld a, l
    call _compute_screen_base

    ; Check start offset (set by caller for wrap_indent support).
    ; Unificado: si start=0, add a,l es no-op y sub c deja B=32.
    ; screen row base L is a multiple of 32; start_byte 0..31 never carries into H.
    ld a, (_plf_start_byte)
    cp 32
    jp nc, plf_no_ldir       ; invalid offset: reset caller state, draw nothing
    ld c, a
    add a, l
    ld l, a
    ld a, 32
    sub c
    ld b, a
    ld a, (_plf_pair_count)
    or a
    jr z, plf_use_max_count
    cp b
    jr c, plf_count_ready
plf_use_max_count:
    ld a, b
plf_count_ready:
    ld (_plf_pair_count), a
    ld iyl, a

plf_pair_loop:
    push hl                ; Guardar screen addr del byte actual

    ; Fast path: if both chars in this byte are blank after normalization
    ; (space, NUL padding, or invalid control/high byte), skip glyph unpacking.
    ld h, d
    ld l, e                ; HL = candidate string pointer
    ld a, (hl)
    or a
    jr z, plf_blank_pair   ; left NUL: right is also padding, DE unchanged
    cp 33
    jr c, plf_left_blank
    cp 135
    jr c, plf_left_normal
plf_left_blank:
    inc hl                 ; left consumed
    ld a, (hl)
    or a
    jr z, plf_blank_pair_set_de
    cp 33
    jr c, plf_right_blank
    cp 135
    jr c, plf_left_blank_right_normal
plf_right_blank:
    inc hl                 ; right consumed
plf_blank_pair_set_de:
    ld d, h
    ld e, l
plf_blank_pair:
    pop hl                 ; screen addr
    xor a
    ld b, 8
plf_blank_loop:
    ld (hl), a
    inc h
    djnz plf_blank_loop
    jr plf_pair_advance

plf_left_blank_right_normal:
    inc hl                 ; right consumed; A still holds right char
    push hl                ; string pointer above saved screen addr
    call packed_glyph_addr ; HL = packed right glyph
    ld de, blank_glyph     ; DE = packed left glyph
    jr plf_right_in_hl

plf_left_normal:
    ; A = left char (33..127), HL = string pointer from the lookahead pass.
    inc hl                 ; consume left char
    push hl                ; string pointer
    call packed_glyph_addr
    ex de, hl              ; DE = packed left glyph (the stacked pointer replaces DE)
    pop hl                 ; HL = string pointer; screen addr remains stacked

    ld a, (hl)
    or a
    jr z, plf_right_blank_left_direct ; NUL: no avanzar puntero, usar espacio
    inc hl                 ; Avanzar puntero
    cp 33
    jr c, plf_right_blank_left_direct ; control/space: blank, pointer consumed
    cp 135
    jr c, plf_right_ok     ; char 33-134: OK
plf_right_blank_left_direct:
    push hl                ; string pointer above saved screen addr
    ld bc, blank_glyph
    jr plf_write_pair
plf_right_ok:
    push hl                ; string pointer above saved screen addr
    call packed_glyph_addr ; A still has char; HL = pointer to packed right glyph
plf_right_in_hl:
    ld b, h
    ld c, l                ; BC = packed right glyph (packed_glyph_addr keeps DE)

plf_write_pair:
    ; --- Combinar y escribir 8 scanlines ---
    ; Keep vertical alignment identical to _print_str64_char():
    ; blank top scanline, 6 glyph rows, then blank bottom scanline.
    ; DE = packed left glyph [U_L : L_L], BC = packed right glyph [U_R : L_R].
    pop hl
    ex (sp), hl            ; HL = screen addr; the string pointer stays stacked

    ld (hl), 0             ; scanline 0 stays blank like per-char rendering
    inc h

    ; RRD splits both row pairs at once: with (HL) = [U_R : L_R] and
    ; A = [L_L : U_L], it leaves (HL) = [U_L : U_R] and A = [L_L : L_R].
    ; The upper scanline holds the right glyph's pair for 41 T before RRD.
    REPT 2
        ld a, (bc)
        ld (hl), a
        ld a, (de)
        rrca
        rrca
        rrca
        rrca
        rrd                ; Upper scanline [U_L : U_R]
        inc h
        ld (hl), a         ; Lower scanline [L_L : L_R]
        inc h
        inc bc
        inc de
    ENDR
    ld a, (bc)
    ld (hl), a
    ld a, (de)
    rrca
    rrca
    rrca
    rrca
    rrd
    inc h
    ld (hl), a
    inc h
    ld (hl), 0             ; scanline 7 bottom padding
    inc h                  ; Keep pair-advance contract: HL is base + 8 scanlines

    pop de                 ; DE = string pointer para siguiente iteraci?n
plf_pair_advance:
    ; HL is one screen character cell below the byte just written (H += 8).
    ; Restore the row base without another stack round-trip.
    ld a, h
    sub 8
    ld h, a
    inc hl                 ; Siguiente byte (siguiente par de columnas)

    dec iyl
    jp nz, plf_pair_loop

    ; --- Attr fill: write attributes from plf_start_byte onwards ---
    ld a, (plf_y_val)
    call _compute_attr_base   ; HL = attr base
    ld a, (_plf_start_byte)
    ld c, a
    ld b, 0                ; a glyph pair leaves the right glyph pointer in BC
    add hl, bc             ; Skip indent attrs
    ld a, (plf_attr_val)
    ld (hl), a             ; Write first byte
    ld d, h
    ld e, l
    inc de
    ld a, (_plf_pair_count)
    dec a                  ; remaining after first byte
    jr z, plf_no_ldir      ; start_byte=31 → BC would be 0 → LDIR = 65536 bytes
    ld c, a
    ldir                   ; Fill remaining attrs
plf_no_ldir:
    ; Reset optional caller state
    xor a
    ld (_plf_start_byte), a
    ld (_plf_pair_count), a

    ; (S01) Trailing update de _g_ps64_col/y/attr eliminado. Verificado:
    ; todos los readers (main_puts, main_newline, print_char64, print_big_str,
    ; print_str64) setean los globals antes
    ; de usarlos. Ningún consumidor depende del valor post-retorno.

    pop iy
    pop ix
    ret

; -----------------------------------------------------------------------------
; void print_status_left54_fast(const char *s) __z88dk_fastcall
; Render only logical columns 0..53 of the status bar (27 physical cells).
; Columns 54..63 are owned by draw_clock() and draw_indicator(); keeping this
; left render bounded avoids right-side flicker when user counts update.
; -----------------------------------------------------------------------------
; Same IYL/DI contract as _print_line64_fast.
_print_status_left54_fast:
    ld a, 27
    ld (_plf_pair_count), a
    ex de, hl                   ; DE = str
    ld a, (_theme_attrs + TA_STATUS)
    ld c, a                     ; C = ATTR_STATUS
    ld a, 21                    ; INFO_LINE
    jp plf_regs

; -----------------------------------------------------------------------------
; void redraw_input_asm(void)
; Redibuja las 2 l?neas de INPUT usando line_buffer y line_len
; Incluye prompt "> " y rellena con espacios
; Usa variables globales: _line_buffer, _line_len, theme_attrs[6]=INPUT, [8]=PROMPT
; Mucho m?s r?pido que el loop C equivalente
; -----------------------------------------------------------------------------
PUBLIC _redraw_input_asm
EXTERN _line_len
; _ATTR_INPUT = _theme_attrs + 6, _ATTR_PROMPT = _theme_attrs + 8

DEFC INPUT_ROW_1 = 22
DEFC INPUT_ROW_2 = 23

_redraw_input_asm:
    ; === L?nea 1: "> " + primeros 62 chars ===
    ; Prompt char: '@' if query AND idx>0, '>' otherwise
    ld c, '>'
    ld a, (_current_channel_idx)
    or a
    jr z, ria_prompt_ready     ; idx==0 is Server, always '>'
    ld hl, (_cur_chan_ptr)     ; HL = pointer to current ChannelInfo
    ld de, 30                  ; offset of flags in ChannelInfo (22+6+2)
    add hl, de
    bit 1, (hl)                ; CH_FLAG_QUERY
    jr z, ria_prompt_ready
    ld c, '@'
ria_prompt_ready:
    ld a, c
    ; Draw byte 0 directly: prompt glyph on the left, blank on the right.
    ; Vertical layout matches print_str64_char(): blank top scanline, glyph rows.
    call unpack_glyph
    ex de, hl                  ; DE = glyph source
    ld hl, 0x50C0              ; INPUT_ROW_1 bitmap base
    xor a
    ld (hl), a
    inc h
    ld b, 6
ria_prompt_loop:
    ld a, (de)
    and 0xF0
    ld (hl), a
    inc de
    inc h
    djnz ria_prompt_loop
    xor a
    ld (hl), a

    ld hl, 0x5AC0              ; INPUT_ROW_1 attr base
    ld a, (_theme_attrs + 8)   ; ATTR_PROMPT
    ld (hl), a
    
    ; L?nea 1: byte 0 reservado para prompt, texto desde byte 1 (62 cols)
    ld a, 1
    ld (_plf_start_byte), a
    ld hl, _line_buffer
    ld a, INPUT_ROW_1
    call ria_call_plf

    ; L?nea 2: desde min(line_len, 62), o desde el NUL si no hay segunda l?nea
    ld a, (_line_len)
    cp 62
    jr c, ria_l2_ofs_ok
    ld a, 62
ria_l2_ofs_ok:
    ld hl, _line_buffer
    add a, l                    ; _line_buffer=$5CB6, +62 max: no carry
    ld l, a
    ld a, INPUT_ROW_2
    ; fall through

; Helper: call print_line64_fast(y, hl, ATTR_INPUT)
; Input: A = y, HL = string ptr
ria_call_plf:
    ex de, hl                   ; DE = str
    ld b, a                     ; B = y
    ld a, (_theme_attrs + 6)    ; ATTR_INPUT
    ld c, a                     ; C = attr
    ld a, b                     ; A = y
    jp plf_regs


; -----------------------------------------------------------------------------
; void draw_indicator(uint8_t attr) __z88dk_fastcall
; Fixed 8x8 status cell: row 21, physical column 31. Attribute in L.
; Connected states retain away, buffer-pressure and latency shapes.
; -----------------------------------------------------------------------------

; Indicator patterns: 8 bytes each (shared first/last with 0x00)
; Patterns share empty boundary rows; each selector reads exactly eight bytes.
ind_pattern_solid:
    defb 0x00, 0x3C, 0x7E, 0x7E, 0x7E, 0x7E, 0x3C, 0x00
    defb 0x3C, 0x42, 0x42, 0x42, 0x42, 0x3C, 0x00
    defb 0x3C, 0x4E, 0x4E, 0x4E, 0x4E, 0x3C, 0x00
    defb 0x00, 0x18, 0x3C, 0x3C, 0x18, 0x00, 0x00
    defb 0x00, 0x18, 0x18, 0x00, 0x00, 0x00
ind_pattern_empty   equ ind_pattern_solid + 7
ind_pattern_away    equ ind_pattern_solid + 14
ind_pattern_medium  equ ind_pattern_solid + 21
ind_pattern_small   equ ind_pattern_solid + 27
ind_pattern_alto_pressure equ ind_pattern_small + 7
    defb 0x3C, 0x42, 0x5A, 0x5A, 0x42, 0x3C, 0x00

; Shared: select indicator pattern into DE based on connection state.
; Preload + early-return: DE se sobreescribe cuanto antes y cada check
; decide ret con el mismo A que usó `or a` (ld no afecta flags).
; Preserves: BC, HL, IX, IY
ind_select_pattern:
    ld a, (_current_theme)
    cp 2                         ; THEME_TERMINAL
    jr nz, ind_select_other_theme
    ld a, (_connection_state)
    cp 3                         ; STATE_IRC_READY
    jr nc, ind_select_activity
    ld de, ind_pattern_small
    or a
    ret z
    ld de, ind_pattern_alto_pressure
    ret
ind_select_other_theme:
    cp 4                         ; THEME_ALTO
    jr nz, ind_select_activity
    ld a, (_connection_state)
    cp 2                         ; STATE_TCP_CONNECTED
    jr nc, ind_select_activity
    ld de, ind_pattern_empty
    or a
    ret z
    ld de, ind_pattern_solid
    ret
ind_select_activity:
    ld de, ind_pattern_away
    ld a, (_irc_is_away)
    or a
    ret nz
    ld de, ind_pattern_empty
    ld a, (_buffer_pressure)
    or a
    jr z, ind_select_latency
    ld a, (_current_theme)
    cp 4                         ; THEME_ALTO
    ret nz
    ld de, ind_pattern_alto_pressure ; centre dot distinguishes pressure from offline
    ret
ind_select_latency:
    ld de, ind_pattern_solid
    ld a, (_ping_latency)
    or a
    ret z                        ; 0 = good, use solid
    ld de, ind_pattern_medium
    cp 2
    ret c                        ; latency==1 → medium
    ld de, ind_pattern_small
    ret

_draw_indicator:
    ld c, l
    ld hl, 0x50BF          ; pixel cell x=248, y=168
    
    call ind_select_pattern     ; DE = pattern
IFDEF SPECTALK_NEXT
    ld a, (_next_ind_on)
    or a
    jr nz, next_ind_draw        ; Next theme sprite owns the cell
ENDIF

di_draw_pattern:
    ; DE = pattern, HL = screen address
    ld b, 8
di_pattern_loop:
    ld a, (de)
    ld (hl), a
    inc de
    inc h                   ; Next scanline
    djnz di_pattern_loop

    ld a, c
    ld (0x5ABF), a
    ret

IFDEF SPECTALK_NEXT
; -----------------------------------------------------------------------------
; Next theme (1) indicator: a shaded sprite over the blank status cell.
; SPCTLK1 uploads 4-bit patterns 122..126 (tools/next_indicator.py SHAPES)
; and sprite palette offsets 2/4/6, then sets _next_ind_on. ABOUT and
; fatal_msg hide it; the classic cell is drawn while it is off.
; -----------------------------------------------------------------------------
PUBLIC _next_ind_on
PUBLIC _next_ind_hide
DEFC NEXT_IND_SPRITE = 127

; In: DE = classic pattern, C = attribute, HL = 0x50BF.
; Shape follows the pattern, hue the ink (palette offset = ink).
next_ind_draw:
    xor a
    ld b, 8
next_ind_clear:
    ld (hl), a
    inc h
    djnz next_ind_clear
    ld a, c
    ld (0x5ABF), a
    and 7
    rlca
    rlca
    rlca
    rlca
    inc a                       ; palette offset = ink, X8 (x >= 256)
    ld d, a
    ld a, e
    sub ind_pattern_solid & 0xFF ; pattern offset 0..40
    ld hl, next_ind_shapes
    ld b, 4
next_ind_find:
    cp (hl)
    inc hl
    jr z, next_ind_found
    inc hl
    djnz next_ind_find
next_ind_found:                  ; HL = 4-bit pattern (solid after the table)
    ld e, (hl)
    call next_ind_select
    ld a, 24                    ; x = 280: ULA 248 + 32
    out (c), a
    ld a, 200                   ; y = 200: ULA 168 + 32
    out (c), a
    out (c), d
    ld a, e
    srl a
    or 0xC0                     ; visible, fifth byte, N5..N0
    out (c), a
    ld a, e
    rrca
    rrca
    and 0x40                    ; N6
    or 0x80                     ; 4-bit pattern
    out (c), a
    ret

; Disable and hide the sprite; preserves HL, DE.
_next_ind_hide:
    xor a
    ld (_next_ind_on), a
    call next_ind_select
    xor a
    out (c), a
    out (c), a
    out (c), a
    out (c), a                  ; attribute 3 bit 7 clear: hidden
    ret

next_ind_select:
    ld bc, 0x303B
    ld a, NEXT_IND_SPRITE
    out (c), a
    ld c, 0x57
    ret

; Classic pattern offset, 4-bit sprite pattern; solid (offset 0) last.
next_ind_shapes:
    defb 7, 126                 ; empty: buffer pressure ring
    defb 14, 125                ; away: side-lit sphere
    defb 21, 123                ; medium latency
    defb 27, 124                ; high latency
    defb 122                    ; solid
_next_ind_on:
    defb 0
ENDIF

; -----------------------------------------------------------------------------
; void draw_cursor_underline(uint8_t y, uint8_t col) __z88dk_callee
; Input cursor overlay for the 64-col input rows. Same behavior as the former C
; helper: force ATTR_INPUT, clear both scanline 0/7 cursor bits, then draw the
; active caps indicator on scanline 0 or scanline 7.
; Stack: [ret] [y] [col]
; -----------------------------------------------------------------------------
_draw_cursor_underline:
    pop de                  ; DE = return address
    pop bc                  ; C = y, B = col
    push de                 ; restore return address

    ld a, b
    srl a                   ; A = phys_x = col / 2
    ld e, a                 ; E = phys_x
    ld b, 0x0F              ; B = inverse mask for even col
    jr nc, dcu_masks        ; Carry from srl is original col bit 0
    ld b, 0xF0              ; B = inverse mask for odd col
dcu_masks:
    ld a, b
    cpl
    ld d, a                 ; D = cursor mask

    ; Attribute: attr_addr(y, phys_x) = ATTR_INPUT.
    push de                 ; save mask/phys_x
    push bc                 ; save inv_mask/y
    ld a, c
    call _compute_attr_base
    pop bc
    pop de
    ld a, e
    add a, l                ; attr rows are 32-byte aligned; no carry
    ld l, a
    ld a, (_theme_attrs + 6) ; ATTR_INPUT
    ld (hl), a

    ; Bitmap: compute scanline 0 cell address once.
    push de
    push bc
    ld a, c
    call _compute_screen_base
    pop bc
    pop de
    ld a, e
    add a, l                ; screen rows are 32-byte aligned; no carry
    ld l, a                 ; HL = scanline 0 cell

    ; Clear cursor nibble on scanline 0 and scanline 7.
    ld a, (hl)
    and b
    ld (hl), a
    ld a, h
    add a, 7
    ld h, a                 ; HL = scanline 7 cell
    ld a, (hl)
    and b
    ld (hl), a

    ; Effective caps = caps_lock_mode XOR cursor_shift_held.
    ; The main loop clears cursor_shift_held for CAPS SHIFT+arrow navigation.
    ld a, (_caps_lock_mode)
    ld e, a
    ld a, (_cursor_shift_held)
    xor e
    jr z, dcu_draw
    ld a, h
    sub 7
    ld h, a                 ; effective caps: draw on scanline 0
dcu_draw:
    ld a, (hl)
    or d
    ld (hl), a
    ret


