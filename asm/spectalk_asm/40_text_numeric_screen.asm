; =============================================================================
; UTILIDADES DE STRING
; =============================================================================

; -----------------------------------------------------------------------------
; uint8_t st_strlen(const char *s) __z88dk_fastcall
; Retorna longitud del string en L (max 255)
; Entrada: HL = puntero al string
; Salida: L = longitud, H = 0
; -----------------------------------------------------------------------------
PUBLIC _st_strlen
_st_strlen:
    ; CPIR bounded scan: C becomes the inverse of the scanned count.
    ld bc, 0x0100         ; max 256 bytes scanned (finds strings 0-255)
    xor a                 ; A = 0 (search for NUL)
    cpir                  ; scan until match or BC=0
    ld a, c
    cpl                   ; length, capped at 255 if no NUL in first 256
    ld l, a
    ld h, b               ; B is always 0 after bounded CPIR
    ret

; -----------------------------------------------------------------------------
; int st_stricmp(const char *a, const char *b) __z88dk_callee
; Comparaci?n case-insensitive
; Retorna: 0 si iguales, <0 si a<b, >0 si a>b
; -----------------------------------------------------------------------------
_st_stricmp:
    pop bc                  ; return
    pop hl                  ; a
    pop de                  ; b
    push bc                 ; restore return address

stricmp_loop:
    ld a, (hl)
    call irc_tolower        ; Convertir A seg?n RFC 1459
    ld b, a                 ; B = a normalizado
    
    ld a, (de)
    call irc_tolower        ; Convertir seg?n RFC 1459
    
    ; Comparar (NOTE-M12: retorna b-a, signo invertido vs strcmp.
    ; OK porque TODOS los callers solo chequean ==0)
    sub b                   ; A = b_norm - a_norm
    jr nz, stricmp_diff
    
    ; Iguales - ?fin de string?
    or b
    jr z, stricmp_equal
    
    inc hl
    inc de
    jr stricmp_loop

stricmp_diff:
    ; Extender signo a 16 bits
    ld l, a
    add a, a
    sbc a, a
    ld h, a
    ret

stricmp_equal:
    ld hl, 0
    ret

; -----------------------------------------------------------------------------
; irc_tolower: Convierte car?cter a min?scula seg?n RFC 1459
; Input: A = car?cter
; Output: A = lowercase character (incluyendo []\^ -> {}|~)
; Preserva: BC, DE, HL
; -----------------------------------------------------------------------------
PUBLIC irc_tolower
irc_tolower:
    ; RFC 1459: A-Z (65-90) y [\]^ (91-94) son contiguos ? rango 65-94
    cp 'A'
    ret c
    cp '^' + 1
    ret nc
    add a, 32
    ret

; -----------------------------------------------------------------------------
; const char* st_stristr(const char *hay, const char *needle) __z88dk_callee
; B?squeda case-insensitive de substring
; Retorna: puntero a primera ocurrencia, o NULL
; -----------------------------------------------------------------------------
_st_stristr:
    pop bc                  ; return
    pop hl                  ; hay
    pop de                  ; needle
    push bc                 ; restore return address
    
    ; Validar needle
    ld a, d
    or e
    ret z                   ; needle NULL -> return hay
    ld a, (de)
    or a
    ret z                   ; needle vac?o -> return hay

    call irc_tolower
    ld c, a                 ; Fold the first needle byte once per search.

sstr_outer:
    ld a, (hl)
    or a
    jr z, sstr_fail
    call irc_tolower
    cp c
    jr z, sstr_candidate
    inc hl
    jr sstr_outer

sstr_candidate:
    push hl
    push de
    inc hl
    inc de
sstr_inner:
    ld a, (de)
    or a
    jr z, sstr_found
    call irc_tolower
    ld b, a
    ld a, (hl)
    call irc_tolower
    cp b
    jr nz, sstr_next_pos
    inc hl
    inc de
    jr sstr_inner

sstr_next_pos:
    pop de                  ; Restaurar needle
    pop hl                  ; Restaurar hay
    inc hl                  ; Siguiente posici?n
    jr sstr_outer
    
sstr_found:
    pop de                  ; Limpiar stack
    pop hl                  ; HL = posici?n del match
    ret

sstr_fail:
    ld hl, 0
    ret

; =============================================================================
; CONVERSIONES NUM?RICAS
; =============================================================================

_u16_to_dec:
    pop bc                  ; Retorno
    pop de                  ; dst
    pop hl                  ; v
    push bc
    
    ex af, af'
    xor a                   ; AF' = flag "ya imprimimos algo"
    ex af, af'
    
    ld bc, -10000
    call u16_digit

u16_common_1000:
    ld bc, -1000
    call u16_digit
    ld bc, -100
    call u16_digit
    ld bc, -10
    call u16_digit

    ; Unidades (siempre)
    ld a, l
    add a, '0'
    ld (de), a
    inc de

    xor a
    ld (de), a              ; NULL

    ex de, hl               ; devolver puntero al final (HL)
    ret

; Subrutina: extrae un d?gito restando BC repetidamente
; input: HL = valor, BC = -potencia, DE = buffer
; output: HL = residuo, DE avanzado si se imprimi?
u16_digit:
    ld a, '0' - 1
u16_sub_loop:
    inc a
    add hl, bc
    jr c, u16_sub_loop
    
    ; Deshacer ?ltima resta
    sbc hl, bc
    
    ; ?Imprimir?
    cp '0'
    jr nz, u16_do_print
    
    ; Es cero - ?ya imprimimos algo?
    ex af, af'
    or a
    jr z, u16_skip          ; Suprimir cero inicial
    ex af, af'
u16_do_print:
    ld (de), a
    inc de
    ex af, af'
    inc a                   ; Cualquier valor no cero sirve como flag
    ex af, af'
    ret
u16_skip:
    ex af, af'
    ret

; -----------------------------------------------------------------------------
; uint16_t str_to_u16(const char *s) __z88dk_fastcall
; Convierte string decimal a uint16
; input: HL = puntero al string
; Returns HL = decimal prefix, saturated at 65535 on overflow.
; -----------------------------------------------------------------------------
_str_to_u16:
    ex de, hl               ; DE = string pointer
    ld hl, 0                ; Acumulador
stu16_loop:
    ld a, (de)
    sub '0'
    cp 10
    ret nc                  ; non-digit (including < '0' after underflow)
    
    ; HL = HL * 10 + A, keeping DE as the string pointer
    add hl, hl              ; *2
    jr c, stu16_overflow
    ld c, l
    ld b, h                 ; BC = original HL * 2
    add hl, hl              ; *4
    jr c, stu16_overflow
    add hl, hl              ; *8
    jr c, stu16_overflow
    add hl, bc              ; *10
    jr c, stu16_overflow
    ld c, a
    ld b, 0
    add hl, bc              ; + digit
    jr c, stu16_overflow
    inc de
    jr stu16_loop
stu16_overflow:
    ld hl, 65535
    ret

; =============================================================================
; PARSING IRC
; =============================================================================

; =============================================================================
; UART
; =============================================================================

; -----------------------------------------------------------------------------
; void uart_send_string(const char *s) __z88dk_fastcall
; Env?a string por UART
; input: HL = puntero al string
; -----------------------------------------------------------------------------
IFDEF SPECTALK_SPECTRANEXT
EXTERN _net_send_string
DEFC _uart_send_string = _net_send_string
ELSE
SECTION bss_user
PUBLIC _uart_tx_failed
_uart_tx_failed: defs 1       ; 0=healthy, 1=pending report, 2=reported
SECTION code_user
PUBLIC _uart_tx_fail
_uart_tx_fail:
    xor a
    ld (_connection_state), a
    ld (_sntp_init_sent), a
    ld (_sntp_waiting), a
    ld a, 1
    ld (_uart_tx_failed), a
    ld (_status_bar_dirty), a
    scf
    ret

_uart_send_string:
usend_loop:
    ld a, (hl)
    or a
    ret z                   ; Fin de string

    push hl
    ld l, a
    call _ay_uart_send
    pop hl
    ret c                   ; stop at the first unsent byte
    inc hl
    jr usend_loop
ENDIF


; =============================================================================
; void reapply_screen_attributes(void)
; =============================================================================
_reapply_screen_attributes:
    ; 1. Borde
    ld a, (_theme_attrs + TA_BORDER)
    out (0xFE), a

    ; 2. Banner row 0 (0x5800 - 32 bytes) BRIGHT 1
    ; P2: HL reuse: helper returns next byte (0x5820)
    ld a, (_theme_attrs + TA_BANNER)
    call banner_top_attr
    ld hl, 0x5800
    call fast_fill_32
    ; 3. Banner row 1: HL already at 0x5820 after helper
    and 0xBF
    call fast_fill_32

    ; 4. Rows 2-20: sep_top + chat + sep_bot ? contiguous, same attr
    ; P1: 0x5840..0x5AA0 = 608 bytes, all MAIN_BG
    ld bc, 608
    ld a, (_theme_attrs + TA_MAIN_BG)
    call _fast_fill_attr

    ; 5. Barra Estado (0x5AA0)
    ld a, (_theme_attrs + TA_STATUS)
    call fast_fill_32

    ; 6. Input (0x5AC0)
    ld bc, 64
    ld a, (_theme_attrs + TA_INPUT_BG)
    call _fast_fill_attr

    ; 8. AVISAR A TODOS LOS SISTEMAS DE REPINTADO
    ld hl, _force_status_redraw   ; Avisa al renderizador interno
    ld (hl), 1
    ; Split view: the sweep took row 3's header colour; idle_poll redraws the
    ; headers and the input line (pane_req bit 0).
    ld a, (_pane_split)
    ld hl, _pane_req
    or (hl)
    ld (hl), a
    jp _set_sbd                  ; Avisa al bucle Main de C <--- CR?TICO

; -----------------------------------------------------------------------------
; Rutina auxiliar: _fast_fill_attr
; Rellena BC bytes en (HL) con el valor A.
; P3: Simplified ? all callers pass BC >= 32, so BC==0 checks are dead code.
; Returns: HL = byte after the filled range.
; fast_fill_32 keeps that contract with BC = 32 (one screen row).
; -----------------------------------------------------------------------------
IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
PUBLIC fast_fill_32
ENDIF
ENDIF
fast_fill_32:
    ld bc, 32
_fast_fill_attr:
    ld (hl), a              ; Write first byte
    ld d, h
    ld e, l
    inc de                  ; DE = HL+1
    dec bc                  ; BC = count-1
    ldir
    ex de, hl               ; HL = byte after the filled range
    ret

; =============================================================================
; void cls_fast(void)
; Clears the bitmap through a temporary stack under DI, then paints attributes.
; Does not service UART during the clear; caller owns RX scheduling.
; =============================================================================

_cls_fast:
    ; --- BORRADO DE BITMAP (0x4000..0x57FF) = 6144 bytes ---
    ; Stack clear: 6 * 256 iterations * 2 PUSHes = 6144 bytes.
    ; DI protects the SP=0x5800 trick. We do NOT re-enable interrupts: guarded
    ; waits, ABOUT ticks, and the internal scroll are the only paths that first
    ; install IY=0x5C3A for the ROM ISR.
    ; A bare EI here left the ROM IM1 ISR running with SDCC's garbage IY,
    ; corrupting RAM at boot right when the banner draws (random crash).
    ; frame_wait() re-enables interrupts safely on the first main-loop tick.
    di
    ld (cls_restore_sp + 1), sp
    ld sp, 0x5800
    ld hl, 0
    ld bc, 0x0006
cls_inner:
    push hl
    push hl
    djnz cls_inner
    dec c
    jr nz, cls_inner
cls_restore_sp:
    ld sp, 0

    ; --- ATRIBUTOS ---
    jr _reapply_screen_attributes

; =============================================================================
; uint8_t overlay_header(const char *title) __z88dk_fastcall
; Shared overlay header renderer. Mirrors the former C implementation.
; =============================================================================
_overlay_header:
    push hl                  ; title

    call _clear_main

    ld a, (_theme_attrs + TA_BANNER)
    call banner_top_attr
    ld h, a
    ld l, 3                 ; MAIN_START
    push hl
    call _clear_line

    ld a, (_theme_attrs + TA_BANNER)
    and 0xBF
    ld h, a
    ld l, 4                 ; MAIN_START + 1
    push hl
    call _clear_line

    pop hl                  ; title
    ld a, (_theme_attrs + TA_BANNER)
    push af
    inc sp                  ; attr is a 1-byte callee arg
    push hl
    ld bc, 0x0103           ; y=3, col=1
    push bc
    call _print_big_str

    ld hl, 0x40A0            ; SCREEN_ROW_ADDR(5)
    ld a, 0xFF
    call fast_fill_32

    ld hl, 0x58A0            ; ATTR row 5
    ld a, (_theme_attrs + TA_MSG_TOPIC)
    call fast_fill_32

    ld hl, 6                 ; MAIN_START + 3
    ret

; =============================================================================
; void main_hline(void)
; Draws the 1-pixel main-area separator used by startup/info screens.
; Keeps the C contract: newline first if main_col > 0, draw scanline 3 of
; main_line plus 32 attrs with current_attr, then newline again.
; =============================================================================
IFDEF SPECTALK_NEXT
INCLUDE "spectalk_asm/main_hline.asm"
ELSE
IFDEF SPECTALK_SPECTRANEXT
INCLUDE "spectalk_asm/main_hline.asm"
ENDIF
ENDIF


; =============================================================================
; void uart_drain_to_buffer(void)
; Lee bytes del UART y los mete en el Ring Buffer lo m?s r?pido posible.
; CR?TICO: Minimiza la latencia entre bytes para evitar p?rdida de datos en AY.
; OPTIMIZED: inline ring push. Shadow HL'=head offset, DE'=tail offset;
; main BC stays on the UART port. _rb_head is committed once on exit.
; P11D2: P5-style inline read plus 4-poll inter-byte dwell after non-empty drains.
; =============================================================================

IFDEF SPECTALK_NEXT
DRAIN_UART_STATUS   EQU 0x133B
DRAIN_UART_RX       EQU 0x143B
EXTERN _next_uart_status

; The error path can invalidate global ring indices while this drain caches
; them in the alternate bank. Reload only on that path; AF is preserved.
drain_next_status:
    exx
    ld (_rb_head), hl        ; publish this drain's bytes before appending a gap
    exx
    call _next_uart_status
    bit 6, a
    ret z
    exx
    ld hl, (_rb_head)
    ld de, (_rb_tail)
    exx
    ret
ELSE
DRAIN_ZXUNO_ADDR        EQU 0xFC3B
DRAIN_UART_DATA_REG     EQU 0xC6
DRAIN_UART_STAT_REG     EQU 0xC7
DRAIN_UART_BYTE_RECIVED EQU 0x80
ENDIF

IFDEF SPECTALK_SPECTRANEXT
EXTERN _net_pump_rx
DEFC _uart_drain_to_buffer = _net_pump_rx
ELSE
_uart_drain_to_buffer:
IFNDEF SPECTALK_NEXT
EXTERN _pending_theme
    ld a, (_pending_theme)
    rlca
    ret c
EXTERN _overlay_exec_active
    ld a, (_overlay_exec_active)
    or a
    ret nz
ENDIF
    ; ABOUT owns RX directly, including while Inbox calls an overlay on Next.
    ld a, (_overlay_mode)
    cp 2
    ret z
    ld a, (_uart_drain_limit)
    or a
    jr nz, drain_set_limit

    ; Caso l?mite=0 -> Usar seguridad de 255 iteraciones (suficiente)
    dec a

drain_set_limit:
    ; Caso con l?mite (ej: 32 bytes)
    exx
    ld hl, (_rb_head)
    ld de, (_rb_tail)
    exx                     ; HL'=head offset, DE'=tail offset
    ld d, a                 ; D = remaining byte budget
    ld e, 0                 ; E = 1 once this call has pushed at least one byte
IFDEF SPECTALK_NEXT
    ld bc, DRAIN_UART_STATUS
ELSE
    ld bc, DRAIN_ZXUNO_ADDR
ENDIF

drain_loop_start:
IFDEF SPECTALK_NEXT
    call drain_next_status
    rrca
    jr nc, drain_maybe_wait
ELSE
    ld a, DRAIN_UART_STAT_REG
    out (c), a
    inc b
    in a, (c)
    and DRAIN_UART_BYTE_RECIVED
    jr z, drain_maybe_wait  ; no hay m?s datos -> maybe wait after a byte
ENDIF

drain_read_ready:
    ; Reserve the ring slot before reading. A full ring leaves the byte in the
    ; UART: Classic CTS holds the ESP, and Next keeps it in the hardware FIFO.
    exx
    ld b, h
    ld c, l                 ; BC = current head offset
    inc hl
    res 3, h                ; future head = (head + 1) & 0x07FF
    or a
    sbc hl, de              ; full if future head == tail
    add hl, de              ; restore future head; Z preserved
    jr z, drain_ring_full
    push hl                 ; save future head
    ld hl, _ring_buffer
    add hl, bc              ; HL' = &_ring_buffer[current head]
    exx
IFDEF SPECTALK_NEXT
    inc b
    in a, (c)
    dec b
ELSE
    ; B is $FD after a ready status read; restore address port $FC3B.
    dec b
    ld a, DRAIN_UART_DATA_REG
    out (c), a
    inc b
    in a, (c)
ENDIF
    exx
    ld (hl), a
    pop hl                  ; HL' = future head
    exx
IFNDEF SPECTALK_NEXT
    dec b                   ; port back to $FC3B for the next status select
ENDIF
    ld e, 1
    dec d
    jr nz, drain_loop_start
    jr drain_commit_ret

drain_ring_full:
    ld h, b
    ld l, c                 ; uncommitted current head; the byte stays unread
    ld (_rb_head), hl
    exx
    ret

drain_maybe_wait:
    ld a, e
    or a
    jr z, drain_exit_empty

    ; We already moved at least one byte. The inline path can re-poll before the
    ; next serial byte becomes visible, so wait about one 115200-baud byte time.
IFNDEF SPECTALK_NEXT
    dec b                   ; port back to $FC3B after the failed status read
ENDIF
    ld e, 4
drain_wait_next:
IFDEF SPECTALK_NEXT
    call drain_next_status
    rrca
    jr c, drain_read_ready
ELSE
    ld a, DRAIN_UART_STAT_REG
    out (c), a
    inc b
    in a, (c)
    and DRAIN_UART_BYTE_RECIVED
    jr nz, drain_read_ready
    dec b
ENDIF
    dec e
    jr nz, drain_wait_next
    jr drain_commit_ret

drain_exit_empty:
    ret

drain_commit_ret:
    exx
    ld (_rb_head), hl
    exx
    ret
ENDIF

; =============================================================================
; Internal chat scroll. Only _main_newline calls this after saving IX/IY.
; Keeps the real stack active and installs ROM IY while IM1 is enabled.
; Returns with interrupts disabled; IX/IY are restored by _main_newline.
; =============================================================================
_scroll_main_zone:
IFDEF SPECTALK_NEXT
    ; zxnDMA memory-to-memory, both ports incrementing, 2-cycle timing,
    ; stop at end of block. Reloaded on each scroll in case the OS used it.
    ld bc, ZXN_DMA_PORT
    ld a, 0xC3              ; WR6 RESET
    out (c), a
    ld a, 0x54              ; WR1 port A memory, increment, timing follows
    out (c), a
    ld a, 0x02
    out (c), a
    ld a, 0x50              ; WR2 port B memory, increment, timing follows
    out (c), a
    ld a, 0x02
    out (c), a
    ld a, 0x82              ; WR5 stop at end of block
    out (c), a
ENDIF
    di
    ld iy, 0x5C3A
    ld ixl, 7
    ; A paged overlay may be printing: the Spectranext cartridge then covers
    ; the IM1 vector, and both paged targets run overlays under DI.
IFDEF SPECTALK_SPECTRANEXT
    ld a, (_spxn_rom_held)
    or a
    jr nz, smz_no_ei
ENDIF
IFDEF SPECTALK_NEXT
    ld a, (_next_overlay_active)
    or a
    jr nz, smz_no_ei
ENDIF
    ei
smz_no_ei:
    ld a, (_pane_split)
    or a
    jp nz, scroll_pane

smz_scanline_loop:
    ; Rows 4-7 -> 3-6: 128 bytes
    ld a, 0x40
    add a, ixl
    ld h, a
    ld d, a
    ld l, 0x80
    ld e, 0x60
    ld bc, 128
    call smz_copy16n

    ; Row 8 -> 7: 32 bytes
    ld a, 0x48
    call smz_cross_block

    ; Rows 9-15 -> 8-14: 224 bytes
    ld a, 0x48
    add a, ixl
    ld h, a
    ld d, a
    ld l, 0x20
    ld e, 0x00
    ld bc, 224
    call smz_copy16n

    ; Row 16 -> 15: 32 bytes
    ld a, 0x50
    call smz_cross_block

    ; Rows 17-19 -> 16-18: 96 bytes
    ld a, 0x50
    add a, ixl
    ld h, a
    ld d, a
    ld l, 0x20
    ld e, 0x00
    ld bc, 96
    call smz_copy16n

    dec ixl
    jp p, smz_scanline_loop

    ; Attribute rows 4-19 -> 3-18: 512 bytes.
    ld de, 0x5860
    ld hl, 0x5880
    ld bc, 512
    call smz_copy16n

    ; Clear bitmap row 19: $5060,$5160,...,$5760.
    xor a
    ld hl, 0x5060
smz_clear19_px:
    call fast_fill_32
    inc h
    ld l, 0x60
    bit 3, h                ; $50..$57 cleared; stop at $58.
    jr z, smz_clear19_px

    ; The new empty row uses the chat background, not the preceding message highlight.
    ld hl, 0x5A60
    ld a, (_theme_attrs + 5)
    di
    jp fast_fill_32

; A=source page, IXL=scanline. Copies 32 bytes to the preceding third.
smz_cross_block:
    add a, ixl
    ld h, a
    sub 8
    ld d, a
    ld l, 0x00
    ld e, 0xE0
    ld bc, 32
    jp smz_copy16n

IFDEF SPECTALK_NEXT
ZXN_DMA_PORT EQU 0x006B
; Native Next: one zxnDMA continuous block, 4 T per byte instead of 16, so a
; whole scroll stays well inside the UART FIFO's time budget.
; HL=source, DE=destination, BC=nonzero length. Preserves IX/IY/SP.
smz_copy16n:
    push bc
    ld bc, ZXN_DMA_PORT
    ld a, 0x7D              ; WR0 A->B; port A address and length follow
    out (c), a
    out (c), l
    out (c), h
    pop hl
    out (c), l
    out (c), h
    ld a, 0xAD              ; WR4 continuous; port B address follows
    out (c), a
    out (c), e
    out (c), d
    ld a, 0xCF              ; WR6 LOAD
    out (c), a
    ld a, 0x87              ; WR6 ENABLE: the CPU resumes when the block is done
    out (c), a
    ret
ELSE
; Forward copy in exact 16-byte groups.
; HL=source, DE=destination, BC=nonzero multiple of 16.
; Preserves IX/IY/SP; the 16th LDI leaves P/V set iff data remains.
smz_copy16n:
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    ldi
    jp pe, smz_copy16n
    ret
ENDIF

; =============================================================================
; void main_newline(void)
; Identical behavior to the C version in src/spectalk.c
; Notes:
;  - pagination_pause() is C (sdcc_iy): preserve IY around the call.
;  - _print_str64_char clobbers BC/DE/HL/AF: preserve BC (loop counter) and HL.
;  - micro-opt: keep HL -> _g_ps64_col and store (hl)=c each iteration.
; =============================================================================
PUBLIC _main_clear_indent6
_main_newline:
    ; Suppress output during help overlay
    ld a, (_overlay_mode)
    or a
    ret nz
    push ix
    push iy

    ; Invalidar cache de fila (la fila va a cambiar)
    ld a, 0xFF
    ld (cache_row_y), a

    ; main_col = 0
    xor a
    ld (_main_col), a

    ; If real output advanced from the row reserved just after a channel
    ; divider, that row is no longer reusable for separator repaint/erase.
    ld hl, _channel_context_next_row
    ld a, (_main_line)
    cp (hl)
    jr nz, mn_ctx_keep
    ld (hl), 0
mn_ctx_keep:

    ; Split view, left pane: leaving a row re-asserts attribute cell 15 (the
    ; divider column) to the chat background, whatever column 30 printed.
    ld a, (_pane_w)
    cp 31
    jr nz, mn_divider_ok
    ld a, (_main_line)
    call _compute_attr_base
    ld a, l
    or 15
    ld l, a
    ld a, (_theme_attrs + TA_MAIN_BG)
    ld (hl), a
mn_divider_ok:

    ; if (pagination_active)
    ld a, (_pagination_active)
    or a
    jr z, mn_no_pagination

    ; pagination_lines++
    ld hl, _pagination_lines
    inc (hl)

    ; if (pagination_lines >= MAIN_LINES-1)  (17-1 = 16; 15 in a pane)
    ld a, (_pane_split)     ; 0 or 1
    cpl
    add a, 16               ; the last count that continues: 15, or 14
    cp (hl)
    jr nc, mn_inc_line

    ; if (pagination_pause()) return;
    push iy
    call _pagination_pause
    pop iy
    ld a, l
    or a
    jr nz, mn_ret
    jr mn_indent

mn_no_pagination:
    ld a, (_main_line)
    cp 19               ; MAIN_END = 19
    jr c, mn_inc_line_do
    call _net_pump_rx
    call _scroll_main_zone
    jr mn_indent

mn_inc_line:
    ld a, (_main_line)
    cp 19
    jr nc, mn_indent
mn_inc_line_do:
    inc a
    ld (_main_line), a

mn_indent:
    ; if (wrap_indent > 0) clear the timestamp/wrap indent.
    ld a, (_wrap_indent)
    or a
    call nz, _main_clear_indent6

mn_ret:
    pop iy
    pop ix
    ret

; Clear wrap_indent columns (6 full-width, 3 in a pane) on _main_line,
; preserving the next glyph nibble; set the cursor and prewarm the row cache.
_main_clear_indent6:
    ld a, (_main_line)
    call pane_row_addr
    ld a, (_wrap_indent)        ; 6, or the 3-column gutter in a pane
    rrca
    ld d, a                     ; full bytes; bit 7 marks the final half-byte
    ld b, 8
    ld c, l
mci6_scan:
    ld e, d
    res 7, e
    xor a
mci6_byte:
    ld (hl), a
    inc l
    dec e
    jr nz, mci6_byte
    bit 7, d
    jr z, mci6_next
    ld a, (hl)
    and 0x0F                   ; column 3 belongs to the message
    ld (hl), a
mci6_next:
    ld l, c
    inc h
    djnz mci6_scan

    ld a, (_main_line)
    call pane_attr_addr
    ld a, (_wrap_indent)
    inc a
    srl a                      ; include the partially cleared attribute cell
    ld b, a
    ld a, (_current_attr)
mci6_attr:
    ld (hl), a
    inc l
    djnz mci6_attr

    ld a, (_wrap_indent)
    ld (_main_col), a
    ld hl, _pane_x0
    add a, (hl)
    ld (_g_ps64_col), a
    ld a, (_main_line)
    ld (_g_ps64_y), a
    ld a, (_current_attr)
    ld (_g_ps64_attr), a
    jp p64_get_scr_base

; Split view: scroll the pane at pane_x0, rows 5-19 -> 4-18, 16 bytes per
; scanline and 16 attribute cells, then clear its row 19. Same IY/interrupt
; contract as the full-width scroll; returns with DI.
scroll_pane:
    ; Row 3 scanline 7 holds the top line of a 9-px stamp on row 4: it
    ; takes row 4's scanline 7 when the gutter cell above it is otherwise
    ; blank (the top line of row 5's stamp), else it is cleared.
    ld a, 4
    call pane_row_addr      ; HL = row 4 gutter byte, scanline 0
    ld b, 7
    xor a
sp_gutter:
    or (hl)
    inc h
    djnz sp_gutter
    ld c, (hl)              ; scanline 7
    or a
    jr z, sp_top
    ld c, b                 ; row 4 has its own stamp or text: B = 0
sp_top:
    ld a, l
    sub 32
    ld l, a                 ; row 3, scanline 7
    ld (hl), c
    ld a, 4
    call pane_row_addr      ; HL = row 4
    ex de, hl               ; DE = destination row
    ld a, 5                 ; A = source row
sp_row:
    push af
    call pane_row_addr      ; HL = source row
    push hl                 ; source row becomes next destination
IFDEF SPECTALK_NEXT
    ld ixl, 8
sp_line:
    push hl
    push de
    ld bc, 16
    call smz_copy16n
    pop de
    pop hl
    inc h
    inc d
    dec ixl
    jr nz, sp_line
ELSE
    ; Zigzag: even scanlines copy rightwards and odd ones leftwards, so no
    ; pointer is saved per scanline. BC and the LDI/LDD flags are dead.
    ; The turns use 16-bit steps: a pane ends at byte 15 or 31 and starts at
    ; byte 0 or 16, so on row bases $E0 and $00 the copy has crossed a page.
    ld a, 4
sp_line:
    REPT 16
        ldi
    ENDR
    dec hl
    dec de
    inc h
    inc d
    REPT 16
        ldd
    ENDR
    inc hl
    inc de
    inc h
    inc d
    dec a
    jr nz, sp_line
ENDIF
    pop de                  ; next destination = previous source
    pop af
    inc a
    cp 20
    jr c, sp_row

    ld hl, 0x5880           ; row 4 attributes
    call pane_add_x0
    ex de, hl
    ld hl, 32
    add hl, de
    ld ixl, 15
IFNDEF SPECTALK_NEXT
    ld bc, 16
sp_attr:
    call smz_copy16n        ; advances HL/DE by 16 and leaves BC=0
    ld c, 16
    add hl, bc
    ex de, hl
    add hl, bc
    ex de, hl
    dec ixl
    jr nz, sp_attr
ELSE
sp_attr:
    push hl
    push de
    ld bc, 16
    call smz_copy16n
    pop de
    pop hl
    ld bc, 32
    add hl, bc
    ex de, hl
    add hl, bc
    ex de, hl
    dec ixl
    jr nz, sp_attr
ENDIF
    ld a, 19
    call pane_clear_row
    di
    ret

; A = row: clear the pane's cells on that row to the chat background. The
; left pane (pane_w 31) keeps the divider (x=125) in byte 15.
; Clobbers AF, BC, DE, HL.
SPLIT_DIVIDER EQU 0x04
pane_clear_row:
    push af
    call pane_row_addr
    xor a
    ld d, a
    ld a, (_pane_w)
    cp 31
    jr nz, pcr_div_ok
    ld d, SPLIT_DIVIDER
pcr_div_ok:
    ld c, 8
pcr_line:
    push hl
    ld b, 15
    xor a
pcr_byte:
    ld (hl), a
    inc l
    djnz pcr_byte
    ld (hl), d
    pop hl
    inc h
    dec c
    jr nz, pcr_line
    pop af
    call pane_attr_addr
    ld a, (_theme_attrs + TA_MAIN_BG)
    ld b, 16
pcr_attr:
    ld (hl), a
    inc l
    djnz pcr_attr
    ret

; void pagination_cancel_line(const char *msg) __z88dk_fastcall
; Row 19 (MAIN_END): full-width fast path outside split view, or clear and
; print within the focused pane in split view.
PUBLIC _pagination_cancel_line
_pagination_cancel_line:
    ld a, (_pane_split)
    or a
    jr z, pcl_full
    ld a, (_current_attr)
    push af                     ; ATTR_ERROR for this row only, as in pcl_full
    push hl
    ld a, 19
    call pane_clear_row
    ld a, 19
    ld (_main_line), a
    xor a
    ld (_main_col), a
    call _set_attr_err
    pop hl
    call _main_puts
    pop af
    ld (_current_attr), a
    ret
pcl_full:
    ex de, hl
    ld a, (_theme_attrs + 15)   ; ATTR_ERROR for this row only: current_attr stays
    ld c, a
    ld a, 19
    jp plf_regs

; void pane_reset(void): clear the live pane (rows 4-19) and put its cursor
; on row 4 with no indent; the next stamp is drawn whatever the minute.
PUBLIC _pane_reset
_pane_reset:
    ld a, 3
    call pane_row_addr
    ld h, 0x47              ; row 3, scanline 7: no stamp top above row 4
    ld (hl), 0
    ld a, 4
prs_row:
    push af
    call pane_clear_row
    pop af
    inc a
    cp 20
    jr c, prs_row
    ld a, 4
    ld (_main_line), a
    xor a
    ld (_main_col), a
    ld (_wrap_indent), a
    dec a
    ld (_last_ts_hour), a
    ld (_last_ts_minute), a
    ret

; void split_layout(void): the split screen with both panes empty and their
; cursors on row 4, row 3 blank (split_row3); idle_poll then redraws the
; headers (pane_req bit 0).
; void split_row3(void): row 3 scanlines 0-6 blank and ATTR_MSG_TIME. The
; divider starts on row 4, out of the header's colour. Scanline 7 stays as it
; is: it may hold the top of a stamp on row 4.
PUBLIC _split_layout
PUBLIC _split_row3
_split_layout:
    call _pane_reset
    call pane_swap
    call _pane_reset
    call pane_swap
    ld hl, _pane_req
    set 0, (hl)
    ld hl, 0x4760           ; row 3, scanline 7: no stamp yet
    xor a
    call fast_fill_32
_split_row3:
    ld hl, 0x4060           ; row 3, scanline 0
sl_line:
    xor a
    call fast_fill_32
    ld l, 0x60
    inc h
    ld a, h
    cp 0x47
    jr c, sl_line
    ld hl, 0x5860
    ld a, (_theme_attrs + 12)   ; ATTR_MSG_TIME
    jp fast_fill_32

; void pane_switch(uint8_t idx) __z88dk_fastcall: switch_to_channel() in split
; view. The window of the other pane moves the focus there; any other window
; replaces the focused pane's, which starts empty. The focused pane's context
; becomes live and idle_poll redraws the headers.
PUBLIC _pane_switch
_pane_switch:
    ld c,l
    ld a, (_pane_focus)
    call split_slot_ptr
    ld a,(de)
    cp c
    jr nz, psw_replace
    ld hl,_pane_focus
    ld a,1
    xor (hl)
    ld (hl),a
    jr psw_done
psw_replace:
    push hl
    push bc
    call _pane_restore      ; the focused pane (the caller drained the wrap)
    pop bc
    pop hl
    ld (hl),c
    call _pane_reset
psw_done:
    call _pane_restore
    ld hl, _pane_req
    set 0, (hl)
    ret

; void pane_closed(uint8_t idx) __z88dk_fastcall: remove_channel() in split
; view, after the slots moved up. A pane that showed idx is left empty ($FF)
; for the resident refresh (pane_req bit 1); windows above idx move down a slot.
PUBLIC _pane_closed
_pane_closed:
    ld c, l
    ld hl, _pane_win
    ld b, 2
pcl_pane:
    ld a, (hl)
    cp c
    jr c, pcl_next
    jr nz, pcl_shift
    ld (hl), 0xFF
    ld a, (_pane_req)
    or 2
    ld (_pane_req), a
    jr pcl_next
pcl_shift:
    inc a                   ; an empty pane ($FF) stays empty
    jr z, pcl_next
    dec (hl)
pcl_next:
    inc hl
    djnz pcl_pane
    ret

; A = row -> HL = attribute address of the pane's first cell on that row.
; Clobbers AF, DE.
pane_attr_addr:
    call _compute_attr_base
    jr pane_add_x0

; A = row -> HL = screen address of the pane's first byte on that row.
pane_row_addr:
    call _compute_screen_base
; HL += pane_x0 / 2 (row bases are 32-aligned, so only L changes).
pane_add_x0:
    ld a, (_pane_x0)
    rrca
    add a, l
    ld l, a
    ret


; =============================================================================
; void tokenize_params(char *par) __z88dk_fastcall
; Trocea un string IRC separando por espacios y rellenando el array global irc_params
; Modifica el string 'par' in-situ (reemplaza espacios por NULLs)
; HL = par. Appends after the parser-preloaded params up to IRC_MAX_PARAMS=10.
; =============================================================================
_tokenize_params:
    ld a, (_irc_param_count)
    cp 10
    ret nc
    ld b, a                 ; B = count inicial

    ; Comprobar string vacio
    ld a, (hl)
    or a
    ret z

    ; DE = &_irc_params[irc_param_count]
    push hl
    ld h, 0
    ld l, b
    add hl, hl
    ld de, _irc_params
    add hl, de
    ex de, hl
    pop hl
    ld a, 10
    sub b
    ld b, a                 ; B = slots restantes

    ; --- BUCLE PRINCIPAL DE TOKENIZADO ---
    ; HL = puntero actual en el string
    ; DE = puntero actual en el array irc_params
    ; B  = slots restantes
tp_main_loop:
    ; Guardar inicio del token en irc_params[count]
    ld a, l
    ld (de), a
    inc de
    ld a, h
    ld (de), a
    inc de                  ; avanzar al siguiente slot (2 bytes por puntero)

    ; Decrementar cupo max
    dec b
    jr z, tp_exit           ; si llegamos al max, paramos

    ; Buscar fin del token (espacio o NULL)
tp_scan_word:
    ld a, (hl)
    or a
    jr z, tp_exit           ; OPT: jp?jr
    cp ' '
    jr z, tp_terminate
    inc hl
    jr tp_scan_word

tp_terminate:
    ld (hl), 0              ; terminar token con NULL
    inc hl                  ; avanzar

    ; Saltar espacios entre tokens
tp_skip_spaces:
    ld a, (hl)
    or a
    jr z, tp_exit           ; OPT: jp?jr
    cp ' '
    jr nz, tp_main_loop     ; encontrado siguiente token
    inc hl
    jr tp_skip_spaces

tp_exit:
    ld a, 10
    sub b
    ld (_irc_param_count), a
    ret


; =============================================================================
; char *sb_append(char *dst, const char *src, const char *limit)
; Concatena src en dst asegurando no pasar de limit. Retorna nuevo dst en HL.
; Stack: [IX+4,5]=dst, [IX+6,7]=src, [IX+8,9]=limit
; =============================================================================
_sb_append:
    pop af                  ; return
    pop hl                  ; dst
    pop de                  ; src
    pop bc                  ; limit
    push af                 ; callee-cleaned stack now has only return
    
sba_loop:
    ; Unsigned HL >= BC, including a borrow across page boundaries.
    ld a, l
    sub c
    ld a, h
    sbc a, b
    ret nc                  ; Si no carry, dst >= limit, salir

    ; 2. Leer fuente
    ld a, (de)
    or a
    ret z                   ; Si es NULL, fin del string

    ; 3. Copiar
    ld (hl), a
    inc hl
    inc de
    jr sba_loop

; =============================================================================
; OPTIMIZED C FUNCTIONS REPLACEMENT
; High-performance replacements for spectalk.c bottlenecks
; (EXTERNs already declared at top of file)

