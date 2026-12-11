; =============================================================================
; CACHE DE INPUT
; =============================================================================

; -----------------------------------------------------------------------------
; void input_cache_invalidate(void)
; Rellena input_cache_char (128 bytes) con 0xFF
; -----------------------------------------------------------------------------
_input_cache_invalidate:
    ld hl, _input_cache_char
    ld (hl), 0xFF
    ld d, h
    ld e, l
    inc de
    ld bc, 127
    ldir
    ret

; =============================================================================
; RING BUFFER
; Size: 2048 bytes (0x0800)
; Mask: 0x07FF (Low: 0xFF, High: 0x07)
; =============================================================================

IFNDEF SPECTALK_SPECTRANEXT
; -----------------------------------------------------------------------------
; int16_t rb_pop(void)
; Saca un byte del buffer.
; Retorna: HL = byte le?do (0-255), o -1 si buffer vac?o.
; -----------------------------------------------------------------------------
_rb_pop:
    ; 1. Comprobar si hay datos (Head != Tail)
    ld hl, (_rb_head)
    ld de, (_rb_tail)
    or a                    ; Limpiar carry
    sbc hl, de
    jr z, rb_pop_empty      ; Si resultado es 0, buffer vac?o -> salir
    
    ; 2. Leer el byte: ring_buffer[tail]
    ld hl, _ring_buffer
    add hl, de              ; HL = direcci?n real en memoria (&ring_buffer + tail)
    ld l, (hl)              ; Leemos el byte
    ld h, 0                 ; H=0 para retornar un int16 limpio
    
    ; 3. Avanzar Tail: tail = (tail + 1) & MASK
    inc de                  ; Incrementamos Tail
    ; NOTA: No hacemos AND E, 0xFF porque es redundante
    res 3, d                ; Tail is 0..7FF, inc can only set bit 3
    ld (_rb_tail), de       ; Guardamos nuevo Tail
    
    ret

rb_pop_empty:
    ld hl, -1
    ret
ENDIF

; -----------------------------------------------------------------------------
; uint8_t rb_push(uint8_t b) __z88dk_fastcall
; Mete un byte en el buffer.
; Input: L = byte a guardar
; Retorna: L=1 (?xito), L=0 (Buffer Lleno)
; -----------------------------------------------------------------------------
_rb_push:
IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
EXTERN _overlay_exec_active
    ld a, (_overlay_exec_active)
    or a
    jr nz, rb_push_overlay_drop ; never put a marker in executable overlay bytes
ENDIF
ENDIF
    ld a, l             ; Keep byte in A; OR A below clears Carry without changing it
    
    ; 1. Calcular d?nde ir?a el NUEVO Head = (head + 1) & MASK
    ld hl, (_rb_head)
    ld d, h             ; DE = head actual (guardamos para escribir despu?s)
    ld e, l
    inc hl
    
    ; Aplicar mascara solo a la parte alta (la baja hace overflow natural a 0)
    res 3, h                ; Head is 0..7FF, inc can only set bit 3
    
    ; HL contiene ahora el "Futuro Head"
    ; DE contiene el "Head Actual" (donde escribiremos)
    
    ; 2. Comprobar colisi?n: ?El Futuro Head choca con el Tail actual?
    ld bc, (_rb_tail)
    or a                    ; clear carry for SBC
    sbc hl, bc              ; Z=1 if future head == tail
    add hl, bc              ; restore future head; ADD HL does not alter Z
    jr z, _rb_push_full ; Si son iguales, el buffer est? lleno. Abortar.
    
_rb_push_ok:
    ; 3. Guardar el Futuro Head en la variable global
    ; NOTA: En un sistema con ISR concurrente esto ser?a incorrecto (head antes de write),
    ;       pero aqu? todo es polling s?ncrono, sin riesgo de race condition.
    ld (_rb_head), hl
    
    ; 4. Escribir el dato en la memoria: buffer[head_viejo]
    ld hl, _ring_buffer
    add hl, de              ; HL = direcci?n de escritura (buffer + head_viejo)
    
    ld (hl), a              ; Escribimos en memoria
    
    ld l, 1                 ; Retornar 1 (?xito)
    ret

_rb_push_full:
    ; Keep earlier complete lines (including PING/PONG) readable. A NUL at
    ; the queued tail marks the gap before any subsequently accepted bytes.
    ld hl, (_rb_head)
    dec hl
    ld a, h
    and 7
    ld h, a
    ld de, _ring_buffer
    add hl, de
    ld (hl), 0
    ld a, 1
    ld (_rx_loss_pending), a
    ld l, 0
    ret

IFNDEF SPECTALK_NEXT
IFNDEF SPECTALK_SPECTRANEXT
rb_push_overlay_drop:
    call _rx_discard_pending
    ld l, 0             ; Retornar 0 (Fallo/Lleno)
    ret
ENDIF
ENDIF

; -----------------------------------------------------------------------------
; _try_read_line_nodrain
; Consume el buffer buscando un \n. Si hay desbordamiento, descarta bytes
; de forma segura sin escribir en memoria hasta encontrar el \n.
; -----------------------------------------------------------------------------
_try_read_line_nodrain:
    ; One pass per contiguous ring run. UART drain cannot append meanwhile.
    ld hl, (_rx_pos)
    ld de, _rx_line
    add hl, de
    ex de, hl               ; DE = rx_line write pointer

trln_run:
    ; HL = queued bytes up to the end of the ring.
    ld bc, (_rb_tail)
    ld hl, (_rb_head)
    or a
    sbc hl, bc
    jr z, trln_return_0
    jr nc, trln_have_run
    ld hl, MM_RING_SIZE + 1 ; carry set: SBC leaves size - tail
    sbc hl, bc
trln_have_run:
    push hl
    ld hl, _ring_buffer
    add hl, bc
    ex (sp), hl             ; [source], HL = queued run
    ld b, h
    ld c, l
    ; Copy at most one byte past RX_LINE_MAX: rx_line still holds it, and it
    ; proves the overflow if it is not CR or LF.
    ld hl, _rx_line + RX_LINE_MAX + 1
    or a
    sbc hl, de
    sbc hl, bc
    jr nc, trln_source
    add hl, bc
    ld b, h
    ld c, l
trln_source:
    pop hl

trln_copy:
    ld a, (hl)
    cp 14                   ; LF, CR, NUL and rare control bytes leave the loop
    ldi                     ; keeps carry; P/V = BC != 0
    jr c, trln_control
    jp pe, trln_copy
    jr trln_run_end

trln_control:
    dec de                  ; forget the copy unless the byte belongs in the line
    cp 0x0A
    jr z, trln_run_end
    cp 0x0D                 ; Ignorar \r
    jr z, trln_more
    or a                    ; NUL = UART gap marker: drop this line, resume at LF
    jr nz, trln_keep
    inc a
    ld (_rx_overflow), a
    jr trln_run_end
trln_keep:
    inc de
trln_more:
    ld a, b
    or c
    jp nz, trln_copy

trln_run_end:
    ; A = LF only when the line ended here; a finished run leaves anything else.
    ld bc, 0 - _ring_buffer
    add hl, bc
    res 3, h                ; tail 0..800 wraps at the end of the ring
    ld (_rb_tail), hl
    cp 0x0A
    jr z, trln_newline
    ld hl, _rx_line + RX_LINE_MAX
    or a
    sbc hl, de
    jr nc, trln_run
    dec de                  ; stay at the limit and discard until LF
    ld a, 1
    ld (_rx_overflow), a
    jr trln_run

trln_newline:
    ; Terminar string con NULL
    xor a
    ld (de), a
    ld hl, _rx_overflow
    or (hl)
    jr z, trln_check_valid
    ; If overflow, DISCARD line completa y resetear
    ld (hl), 0
    ld de, _rx_line
trln_next_run:
    jr trln_run

trln_check_valid:
    ; If length > 0, valid line
    ld hl, 0 - _rx_line
    add hl, de
    ld a, h
    or l
    jr z, trln_next_run     ; Ignore empty lines
    ; Guardar longitud de la linea para evitar strlen() en C
    ld (_rx_last_len), hl
    call _rx_pos_reset
    ld l, 1
    ret

trln_return_0:
    ld hl, 0 - _rx_line
    add hl, de
    ld (_rx_pos), hl
    ld l, 0
    ret


