; =============================================================================
; TEXT BUFFER MANIPULATION (Replaces memmove dependency)
; =============================================================================

; void text_shift_right(char *addr, uint16_t count) __z88dk_callee
; Desplaza memoria hacia ARRIBA (hace hueco). Usa LDDR.
; Entrada: HL = addr (origen), DE = count
; Nota: Callee convention, no pushear nada extra si es posible o limpiar stack.
; Para simplificar en C wrapper: usaremos fastcall pasando puntero y count global o struct?
; Mejor usamos __z88dk_callee est?ndar: Stack: [RetAddr] [Addr] [Count]
PUBLIC _text_shift_right
_text_shift_right:
    pop de          ; Ret address
    pop hl          ; Addr (Inicio del hueco)
    pop bc          ; Count (Bytes a mover)
    push de         ; Restore Ret

    ld a, b
    or c
    ret z
    
    add hl, bc      ; HL = Base + Count
    ld d, h
    ld e, l
    dec hl          ; HL = ?ltimo byte origen
    lddr
    ret

; void text_shift_left(char *addr, uint16_t count) __z88dk_callee
; Desplaza memoria hacia ABAJO (borra hueco). Usa LDIR.
; Stack: [RetAddr] [Addr] [Count]
; Copia desde addr+1 hacia addr.
PUBLIC _text_shift_left
_text_shift_left:
    pop hl          ; Ret
    pop de          ; Addr (Destino)
    pop bc          ; Count
    push hl         ; Restore Ret

    ld a, b
    or c
    ret z
    
    ld h, d
    ld l, e         ; HL = Destino
    inc hl          ; HL = Origen (Destino + 1)
    
    ldir
    ret

; =============================================================================
; STRING COPY WITH LENGTH LIMIT (Replaces strncpy dependency)
; =============================================================================

; void st_copy_n(char *dst, const char *src, uint8_t max_len) __z88dk_callee
; Copies src to dst, max (max_len-1) chars, always null-terminates
; Stack (callee): [ret (2)] [dst (2)] [src (2)] [max_len (1)] -> removes 5 bytes
PUBLIC _st_copy_n
PUBLIC _st_copy_n_reg
_st_copy_n:
    pop af          ; ret addr in AF (temporal)
    pop de          ; dst
    pop hl          ; src
    pop bc          ; C = max_len (1B arg; reads 1 extra byte above stack)
    dec sp          ; compensate extra byte
    push af         ; restore ret addr
    ld a, c         ; A = max_len
; Register entry: HL = src, DE = dst, A = max_len (0..255). Preserves IX/IY.
_st_copy_n_reg:
    or a
    ret z           ; max_len == 0 -> nothing to do
    dec a           ; max_len - 1 = max chars to copy
    ld b, a         ; B = loop counter
    jr z, stcn_term ; If max_len was 1, just write NUL
    
; HL = source, DE = destination, B = maximum characters (1..255).
PUBLIC stcn_loop
stcn_loop:
    ld a, (hl)
    ld (de), a      ; Copy NUL too; then we can return immediately
    or a
    ret z           ; Source ended, terminator already written
    inc hl
    inc de
    djnz stcn_loop
    
stcn_term:
    xor a
    ld (de), a      ; Null-terminate
    ret

; =============================================================================
; FAST CONSECUTIVE STRING OUTPUT (Saves ~4 bytes per call site)
; =============================================================================

; void main_puts2(const char *a, const char *b) __z88dk_callee
; Prints two strings consecutively - saves one CALL overhead per site
PUBLIC _main_puts2
EXTERN _main_puts
EXTERN _main_print
_main_puts2:
    pop bc          ; ret
    pop hl          ; a
    pop de          ; b
    push bc

    push de
    call _main_puts
    pop hl
    ret nz                  ; do not print the second string after cancellation
    jp _main_puts   ; tail call

; OPT: main_puts3 eliminated (no longer called from C)

; =============================================================================
; IRC SEND COMMAND HELPERS
; =============================================================================
EXTERN _connection_state
EXTERN _S_SP_COLON
IFNDEF SPECTALK_SPECTRANEXT
IFDEF SPECTALK_NEXT
EXTERN _next_overlay_restore
EXTERN _next_overlay_suspend
PUBLIC _next_rtc_drvapi
PUBLIC _next_rtc_getdate
ENDIF
; S_CRLF removed ? use uart_send_crlf instead
EXTERN _uart_send_crlf
EXTERN _ay_uart_send

PUBLIC _net_send_string
PUBLIC _net_send_byte
PUBLIC _net_send_crlf
PUBLIC _net_pump_rx
PUBLIC _net_frame_wait
DEFC _net_pump_rx = _uart_drain_to_buffer
DEFC _net_frame_wait = _frame_wait_drain
IFDEF SPECTALK_NEXT
DEFC _net_send_string = _uart_send_string
DEFC _net_send_byte = _ay_uart_send
DEFC _net_send_crlf = _uart_send_crlf
ELSE
EXTERN uart_try_write_fast
EXTERN uart_read_sampled
PUBLIC _net_send_line
_net_send_line:
    call _net_send_string
    ret c
_net_send_crlf:
    ld hl, net_crlf
_net_send_string:
    ld a, (hl)
    or a
    ret z
    push hl
    ld l, a
    call _net_send_byte
    pop hl
    ret c                   ; HL still points at the unsent byte
    inc hl
    jr _net_send_string
net_crlf:
    defb 13, 10, 0

_net_send_byte:
    ld d, 0                 ; 256 TX attempts per byte, including the first
net_tx_retry:
    call uart_try_write_fast
    ret nc
    ret z                   ; latched failure, carry still set
    jp p, net_tx_count      ; TX busy, no held RX byte in the same sample
    inc a                   ; rotating an undriven $FF status still gives $FF
    jr z, net_tx_count      ; skip the phantom RX byte, count this TX attempt
    push de
    push hl                 ; keep L, the retry budget and the fastcall ABI
    call net_rx_one
    pop hl
    pop de
net_tx_count:
    dec d
    jr nz, net_tx_retry
    jp _uart_tx_fail

net_rx_one:
    ld a, (_pending_theme)
    rlca
    ret c
    ld a, (_overlay_exec_active)
    or a
    ret nz
    ld a, (_overlay_mode)
    cp 2                    ; ABOUT keeps the ring between overlay calls
    ret z
    ld hl, (_rb_head)
    ld d, h
    ld e, l
    inc hl
    res 3, h
    ld bc, (_rb_tail)
    or a
    sbc hl, bc
    ret z                   ; leave the held byte in the UART for CTS
    add hl, bc
    ld bc, 0xfd3b           ; ring check used BC; sampled read needs ZXUNO_REG
    call uart_read_sampled   ; byte in A, carry unchanged
    jp _rb_push_ok
ENDIF
ELSE
EXTERN _net_send_byte
EXTERN _net_send_string
EXTERN _net_send_crlf
EXTERN _net_pump_rx
EXTERN _net_frame_wait
ENDIF

; Private sender: DE = cmd, BC = p1, HL = p2; preserves IX/IY.
; Sends: CMD [p1] [ :p2]\r\n. Only the public wrappers call this entry.
PUBLIC _irc_send_cmd_internal
_irc_send_cmd_internal:
    ld a, (_connection_state)
    cp 2                    ; STATE_TCP_CONNECTED
    ret c                   ; public wrappers already consumed their arguments

    push hl                 ; keep p2 without borrowing the C frame pointer
    ex de, hl               ; HL = cmd
    push bc                 ; keep p1 across caller-saved transport registers
    call _net_send_string
    pop de                  ; DE = p1

    ; Check p1
    ld a, d
    or e
    jr z, isci_check_p2
    ld a, (de)
    or a
    jr z, isci_check_p2
    
    ; Send " " + p1
    push de
    ld l, ' '
    call _net_send_byte
    pop hl
    call _net_send_string
    
isci_check_p2:
    pop hl                  ; p2 (saved before sending cmd)
    ld a, h
    or l
    jr z, isci_crlf

    ; Send " :" + p2. NULL omits p2; non-NULL empty emits an empty trailing param.
    push hl
    ld hl, _S_SP_COLON
    call _net_send_string
    pop hl
    call _net_send_string
    
isci_crlf:
    jp _net_send_crlf       ; tail call (saves 3B: no string load needed)


; =============================================================================
; ABOUT OVERLAY UART PUMP
; =============================================================================

IFDEF SPECTALK_SPECTRANEXT
PUBLIC _about_pump
EXTERN _spectranext_about_pump
DEFC _about_pump = _spectranext_about_pump
ELSE
EXTERN uartRead
EXTERN _rx_line
EXTERN _rx_pos
EXTERN _rx_pos_reset
EXTERN _rx_last_len
EXTERN _rx_overflow
EXTERN _parse_irc_message

IFDEF SPECTALK_NEXT
DEFC ABOUT_PUMP_BYTE_BUDGET = 224
DEFC ABOUT_PUMP_FIRST_POLLS = 64
DEFC ABOUT_PUMP_GAP_POLLS   = 64
ELSE
; CTS holds Classic input between bounded slices; leave time for the globe.
DEFC ABOUT_PUMP_BYTE_BUDGET = 96
DEFC ABOUT_PUMP_FIRST_POLLS = 1
DEFC ABOUT_PUMP_GAP_POLLS   = 4
ENDIF
DEFC ABOUT_PUMP_LINE_MAX    = 510

; void about_pump(void)
; While ABOUT owns ring_buffer, feed complete UART lines directly into rx_line
; and dispatch them through the normal IRC parser. Earth packets use SPCTLK2's
; ABOUT-only dead-code packet slot, so rx_line can keep a partial IRC line while
; the globe tick runs.
; Clobbers AF/BC/DE/HL; preserves IX/IY.
PUBLIC _about_pump
_about_pump:
    ld b, ABOUT_PUMP_BYTE_BUDGET
    ld c, ABOUT_PUMP_FIRST_POLLS ; do not wait for an idle Classic UART
    ld hl, (_rx_pos)
    ld de, _rx_line
    add hl, de
    ex de, hl                 ; DE = next rx_line write pointer
ap_poll:
    push bc
    call uartRead             ; CF=1 and A=byte if data available
IFDEF SPECTALK_NEXT
    push af
    ld a, (_next_uart_gap)
    or a
    jr z, ap_no_gap
    ld (_rx_overflow), a
    xor a
    ld (_next_uart_gap), a
ap_no_gap:
    pop af
ENDIF
    pop bc
    jr c, ap_have_byte
    dec c
    jr nz, ap_poll
    jr ap_store_pos_ret

ap_have_byte:
    cp 13
    jr z, ap_continue
    cp 10
    jr z, ap_line

    ; Store byte if rx_pos < ABOUT_PUMP_LINE_MAX, otherwise discard until LF.
    ld hl, _rx_line + ABOUT_PUMP_LINE_MAX
    or a
    sbc hl, de                ; max write pointer - current write pointer
    jr c, ap_overflow
    jr z, ap_overflow

    ld (de), a
    inc de
    jr ap_continue

ap_overflow:
    ld a, 1
    ld (_rx_overflow), a
    jr ap_continue

ap_line:
    xor a
    ld (de), a

    ld a, (_rx_overflow)
    or a
    jr nz, ap_overflow_line

    ex de, hl                 ; HL = end pointer
    ld bc, _rx_line
    or a
    sbc hl, bc                ; HL = line length
    ld a, l
    or h
    jr z, ap_reset
    ld (_rx_last_len), hl

    ld hl, 0
    ld (_server_silence_frames), hl
    ld hl, _rx_line
    call _parse_irc_message
    ; PD1: fall through to ap_reset (jr removed, -2B)

ap_overflow_line:
ap_reset:
    xor a
    ld (_rx_overflow), a
    jp _rx_pos_reset            ; tail-call yields after one complete/discarded line

ap_continue:
    ld c, ABOUT_PUMP_GAP_POLLS
    djnz ap_poll

ap_store_pos_ret:
    ex de, hl                 ; HL = next rx_line write pointer
    ld bc, _rx_line
    or a
    sbc hl, bc                ; HL = rx_pos
    ld (_rx_pos), hl
    ret
ENDIF


; =============================================================================
; esxDOS FILE I/O - Parameter passing via globals (zero ABI risk)
;
; All parameters are set in C globals before calling.
; No stack manipulation whatsoever. IY preserved via push/pop.
; IX set = HL for F_OPEN (esxDOS requirement).
; =============================================================================

IFNDEF SPECTALK_SPECTRANEXT

; -----------------------------------------------------------------------------
; uint8_t esx_detect(void)
; Returns 1 if esxDOS/divMMC is present, 0 otherwise.
; Uses M_GETSETDRV (RST 8 / 0x89) with a custom error handler
; to catch the case where RST 8 falls through to ROM ERROR_1.
; -----------------------------------------------------------------------------
_esx_detect:
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    ld hl, (23613)        ; save ERR_SP
    push hl
    ld hl, esx_det_fail   ; set our error handler
    push hl
    ld (23613), sp        ; ERR_SP = SP (points to our handler addr)
    ld a, 0xFF            ; get current drive (no change)
    rst 8
    defb 0x89             ; M_GETSETDRV
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
    ; If we get here, esxDOS is present (RST 8 was trapped by divMMC)
    pop hl                ; remove our handler from stack
    ld a, 1               ; return 1 (detected)
    jr esx_det_end
esx_det_fail:
    ; ROM ERROR_1 jumped here via ERR_SP ? no esxDOS
    xor a                 ; return 0 (not detected)
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
esx_det_end:
    pop hl                ; restore original ERR_SP (was pushed before handler)
    ld (23613), hl
    pop iy
    ld l, a
    ret

PUBLIC _esx_fopen
IFNDEF SPECTALK_NEXT
PUBLIC _esx_fopen_update
ENDIF
PUBLIC _esx_fread
PUBLIC _esx_fclose
PUBLIC _esx_fcreate
PUBLIC _esx_fwrite
IFNDEF SPECTALK_NEXT
PUBLIC _esx_fseek_set
ENDIF
PUBLIC _esx_funlink
PUBLIC _esx_frename
IFNDEF SPECTALK_NEXT
PUBLIC _resources_open
PUBLIC _dat_open
PUBLIC _ovl_open
EXTERN _K_DAT
ENDIF

; Globals for parameter passing (set from C before calling)
PUBLIC _esx_handle
PUBLIC _esx_buf
PUBLIC _esx_count
PUBLIC _esx_result

SECTION bss_user
; Not CRT-zeroed: esx_* globals are set by callers/wrappers before each read.
_esx_handle:  defs 1
_esx_buf:     defs 2
_esx_count:   defs 2
_esx_result:  defs 2
IFNDEF SPECTALK_NEXT
; SPECTALK.DAT and SPECTALK.OVL stay open from startup: an NMI browser may
; change the current directory, and their names are relative to it.
_dat_keep:    defs 1
_ovl_keep:    defs 1          ; follows _dat_keep for esx_fclose
_dat_pos:     defs 2          ; DAT offset of the next dat_ram_read
ENDIF

SECTION code_user

; -----------------------------------------------------------------------------
; void esx_fopen(const char *path) __z88dk_fastcall
; Input:  HL = path string
; Output: _esx_handle = file handle (0 on error)
; Preserves IY. Sets IX = HL (esxDOS needs both).
; -----------------------------------------------------------------------------
_esx_fopen:
    ld b, 0x01          ; FA_READ
    jr esx_open_common

IFNDEF SPECTALK_NEXT
_esx_fopen_update:
    ld b,0x03          ; FA_READ | FA_WRITE, existing file without truncation
    jr esx_open_common
ENDIF

_esx_fcreate:
    ld b, 0x0E          ; FA_WRITE | FA_CREATE_AL (0x02 write + 0x0C create/trunc)

esx_open_common:
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    push ix
    push hl
    pop ix              ; IX = HL = path (esxDOS wants both)
    ld a, '*'           ; default drive
    rst 8
    defb 0x9A           ; F_OPEN
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
    jr nc, esx_open_ok
    ld l,a
    ld h,0
    ld (_esx_result),hl ; preserve OPEN errno (5=ENOENT)
    xor a               ; error ? handle = 0
esx_open_ok:
    ld (_esx_handle), a
    jr esx_pop_ix_iy_ret

; -----------------------------------------------------------------------------
; uint8_t esx_fclose(void)
; Input:  _esx_handle = file handle
; Output: L = 0 on success, 1 on error.
; Preserves IY and IX.
; -----------------------------------------------------------------------------
_esx_fclose:
IFNDEF SPECTALK_NEXT
    ; Closing a startup resource only ends this use of it: a real F_CLOSE
    ; would let esxDOS hand its number to another file.
    ld a, (_esx_handle)
    or a
    jr z, esx_close_file
    ld hl, _dat_keep
    cp (hl)
    jr z, esx_close_kept
    inc hl
    cp (hl)
    jr nz, esx_close_file
esx_close_kept:
    ld l, 0
    ret
esx_close_file:
ENDIF
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    push ix
IFDEF SPECTALK_NEXT
    ld a, (_esx_handle) ; Classic arrives with A = _esx_handle
ENDIF
    rst 8
    defb 0x9B           ; F_CLOSE
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
    pop ix
    pop iy
    ld hl, 0
    ret nc
    inc l
    ret

; esx_fcreate: now merged with esx_fopen above (esx_open_common)

; -----------------------------------------------------------------------------
; uint8_t esx_fseek_set(uint16_t offset) __z88dk_fastcall
; Input:  HL = absolute offset from file start
; Output: L = 1 on success, 0 on error. Preserves IX/IY.
; Classic virtual DAT handles seek by updating the logical _dat_pos.
; -----------------------------------------------------------------------------
IFNDEF SPECTALK_NEXT
_esx_fseek_set:
    push iy
    push ix
    ld e, l
    ld d, h
    call dat_ram_active ; A = _esx_handle; Z and CF clear: the DAT is in RAM
    jr nz, esx_seek_sd
    ld (_dat_pos), de
    jr esx_fseek_done   ; L = 1
esx_seek_sd:
    ld bc, 0
    ld ix, 0
    rst 8
    defb 0x9F           ; F_SEEK, mode=SET in IXL
ENDIF
esx_fseek_done:
    pop ix
    pop iy
    sbc hl, hl
    inc hl
    ret

; -----------------------------------------------------------------------------
; void esx_fwrite(void)
; Input:  _esx_handle = file handle
;         _esx_buf    = source pointer
;         _esx_count  = bytes to write
; Preserves IY and IX.
; -----------------------------------------------------------------------------
_esx_fwrite:
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    push ix
IFDEF SPECTALK_NEXT
    ld a, (_esx_handle)
    ld ix, (_esx_buf)   ; IX = source buffer
    ld bc, (_esx_count)
ELSE
    call esx_prep_rw
ENDIF
    rst 8
    defb 0x9E           ; F_WRITE
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
    jr esx_io_epilogue

; -----------------------------------------------------------------------------
; void esx_fread(void)
; Input:  _esx_handle = file handle
;         _esx_buf    = destination pointer
;         _esx_count  = max bytes to read
; Output: _esx_result = bytes actually read (0 on error), also in BC
; Preserves IY and IX.
; Classic reads a retained DAT from Spectrum banks or divMMC spans (dat_ram_read).
; -----------------------------------------------------------------------------
_esx_fread:
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    push ix
IFDEF SPECTALK_NEXT
    ld a, (_esx_handle)
    ld ix, (_esx_buf)   ; esxDOS F_READ needs buffer destination in IX
    ld bc, (_esx_count)
ELSE
    call esx_prep_rw    ; Z: the DAT is in RAM
    jr z, dat_ram_read
ENDIF
    rst 8
    defb 0x9D           ; F_READ
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF

esx_io_epilogue:
    jr nc, esx_io_ok
    ld bc, 0            ; Error: 0 bytes read/written
esx_io_ok:
    ld (_esx_result), bc ; Save bytes actually read/written
esx_pop_ix_iy_ret:
    pop ix
    pop iy
    ret

; -----------------------------------------------------------------------------
; void esx_funlink(const char *path) __z88dk_fastcall
; Output: _esx_result = 1 on success, 0 on error.
; -----------------------------------------------------------------------------
_esx_funlink:
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    push ix
    push hl
    pop ix
    ld a, '*'
    rst 8
    defb 0xAD           ; F_UNLINK
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
    sbc hl, hl
    inc hl
    ld b, h
    ld c, l
    jr esx_io_ok

; HL=old path, DE=new path. Returns L=1 on success, 0 on error.
_esx_frename:
IFDEF SPECTALK_NEXT
    call _next_overlay_suspend
ENDIF
    push iy
    push ix
    push hl
    pop ix
    ld a, '*'
    rst 8
    defb 0xB0           ; F_RENAME
IFDEF SPECTALK_NEXT
    call next_rtc_restore
ENDIF
    jr esx_fseek_done

IFNDEF SPECTALK_NEXT
EXTERN _dat_ram, _dat_len, ovl_bank_fetch
; IX = _esx_buf and BC = _esx_count, then dat_ram_active.
esx_prep_rw:
    ld ix, (_esx_buf)
    ld bc, (_esx_count)
; Return A = current handle, Z and CF clear for the virtual DAT.
dat_ram_active:
    ld a, (_dat_ram)
    sub 1
    ld a, (_esx_handle)
    ret c                       ; mode zero: NZ, always physical
    ld hl, _dat_keep
    cp (hl)
    ret

IFDEF SPECTALK_CLASSIC128
drr_done:
    pop af
    pop hl
    pop bc              ; bytes read
    jr esx_io_ok

; F_READ of BC bytes at _dat_pos from the DAT copy: offset o sits in bank
; 1, 3 or 7 (o >> 14) at 0xC000 + (o & 0x3FFF). Same bytes, count and EOF
; as the SD; IX is the destination cursor.
dat_ram_read:
    ld hl, (_dat_len)
    ld de, (_dat_pos)
    sbc hl, de          ; CF clear from dat_ram_active
    jr c, esx_io_epilogue ; past the end: 0 bytes
    sbc hl, bc
    jr nc, drr_count
    add hl, bc          ; BC = what is left
    ld b, h
    ld c, l
drr_count:
    ld h, d
    ld l, e
    add hl, bc
    ld (_dat_pos), hl
    push bc
    ld a, d             ; A & 6 = 0, 2 or 6 for o >> 14 = 0, 1 or 2
    srl a
    or d
    rlca
    rlca
    rlca
    set 7, d
    set 6, d
    ex de, hl           ; HL = source
drr_piece:
    and 6
    or 0x11
    push hl
    push af
    ld a, b
    or c
    jr z, drr_done
    add hl, bc          ; CF: the rest lies in the next bank
    jr c, drr_split
    sbc hl, hl
drr_split:
    ld a, c             ; BC = this piece, HL = the rest
    sub l
    ld c, a
    ld a, b
    sbc a, h
    ld b, a
    pop af
    ex (sp), hl         ; HL = source, (SP) = the rest
    push af
    push ix
    pop de
    add ix, bc
    call ovl_bank_fetch
    pop af
    pop bc
    ld hl, 0xC000
    add a, a            ; then 0x13 after 0x11, 0x17 after 0x13
    jr drr_piece
ENDIF

; Both divMMC geometries split a read at physical spans and commit its cursor
; after all pieces survive. The physical retry overwrites the original buffer.
IFDEF SPECTALK_CLASSIC48
EXTERN dmc_copy
dat_ram_read:
dmc_dat_read:
    ld hl,(_dat_len)
    ld de,(_dat_pos)
    or a
    sbc hl,de
    jp c,esx_io_epilogue
    sbc hl,bc
    jr nc,dmc_read_count
    add hl,bc
    ld b,h
    ld c,l
dmc_read_count:
    ld a,b
    or c
    jp z,esx_io_ok
    push de
    push bc
    ex de,hl
dmc_read_piece:
    push hl                     ; logical cursor
    push bc                     ; remaining request
    call dmc_dat_span           ; HL source, DE available, A port, CF for a wire gap
    jr c,dmc_read_gap
    pop bc
    push bc
    push af
    ex de,hl
    or a
    sbc hl,bc
    jr nc,dmc_read_fits
    add hl,bc
    ld b,h
    ld c,l
dmc_read_fits:
    ex de,hl
    pop af
    push bc
    push ix
    pop de
    call dmc_copy
    jr c,dmc_read_fail
    pop de
    add ix,de
    pop bc
    ld a,c
    sub e
    ld c,a
    ld a,b
    sbc a,d
    ld b,a
    pop hl
    add hl,de
    ld a,b
    or c
    jr nz,dmc_read_piece
    ld (_dat_pos),hl
    pop bc
    pop de
    jp esx_io_ok
dmc_read_fail:
    pop bc
    pop bc
    pop hl
    pop bc
    pop de
    jp dat_sd_retry

dmc_read_gap:
    pop bc
    pop hl
    pop bc
    pop de
    jr dat_sd_read_at_pos

; HL = logical offset. Return a contiguous readable span, or carry on a gap.
dmc_dat_span:
    ld a,(_dat_ram)
    cp 3
    jp z,dmc_partial_span
    ld a,h
    rrca
    rrca
    rrca
    rrca
    and $0f
    or MM_DMC_PORT_DAT
    ld b,a
    ld a,h
    and $0f
    or $20
    ld h,a
    ld de,$3000
    ex de,hl
    sbc hl,de                   ; $3000 minus physical source, carry clear
    ex de,hl
    ld a,b
    ret

; An invalid mapping is abandoned after the complete physical retry succeeds.
; If the seek or read fails, keep the logical position for a subsequent retry.
dat_sd_retry:
    call dat_sd_transfer
    jp c,esx_io_epilogue
    xor a
    ld (_dat_ram),a             ; the independent extended wire frames remain valid
    ld hl,0
    ld (_dat_len),hl
    jp esx_io_ok
dat_sd_read_at_pos:
    call dat_sd_transfer
    jp esx_io_epilogue
dat_sd_transfer:
    push de                     ; original logical offset
    ld bc,0
    ld ix,0
    ld a,(_esx_handle)
    rst 8
    defb $9f
    jr c,dat_sd_seek_failed
    ld ix,(_esx_buf)
    ld bc,(_esx_count)
    ld a,(_esx_handle)
    rst 8
    defb $9d
    pop de
    ret c
    ex de,hl
    add hl,bc
    ld (_dat_pos),hl
    or a
    ret
dat_sd_seek_failed:
    pop de
    ret

INCLUDE "spectalk_asm/dmc_partial_read.inc"
ENDIF

; Open the immutable resources once, while the launch directory is current.
; Later opens only bind and rewind; a missing file leaves its handle 0.
_resources_open:
    ld hl, ovl_filename
    call _esx_fopen
    ld a, (_esx_handle)
    ld (_ovl_keep), a
    ld hl, _K_DAT
    call _esx_fopen
    ld a, (_esx_handle)
    ld (_dat_keep), a
_dat_open:
    ld a, (_dat_keep)
    jr storage_bind
_ovl_open:
    ld a, (_ovl_keep)
storage_bind:
    ld (_esx_handle), a
    or a
    ret z
    ld hl, 0
    call _esx_fseek_set
    dec l
    ret z
    xor a               ; seek failed: the kept handle stays owned
    ld (_esx_handle), a
    ret

ovl_filename:
    defm "SPECTALK.OVL", 0
ENDIF

IFDEF SPECTALK_NEXT
;; Overlay-safe direct NextZXOS RTC calls. The resident return point survives
;; low-memory automapping and restores the executing MMU1 overlay before RET.
_next_rtc_drvapi:
    push af
    call _next_overlay_suspend
    pop af
    rst 8
    defb 0x92
    jr next_rtc_restore

_next_rtc_getdate:
    push af
    call _next_overlay_suspend
    pop af
    rst 8
    defb 0x8E

next_rtc_restore:
    ; Shared AF-preserving remap adds one return word (2B) at file-I/O sites.
    di
    push af
    call _next_overlay_restore
    pop af
    ret
ENDIF

ELSE

; =============================================================================
; SPECTRANEXT XFS PRODUCT POLICY
; =============================================================================

PUBLIC _esx_detect
PUBLIC _esx_fseek_set
EXTERN _spxn_rom_detect
EXTERN _spxn_rom_ixcall
EXTERN _spxn_regs
EXTERN _font_lut
EXTERN _esx_fclose
EXTERN _esx_opendir
EXTERN _esx_mkdir
EXTERN _esx_handle
EXTERN _spxn_xfs_fseek
EXTERN _spxn_xfs_open_keep
EXTERN _spxn_xfs_use_keep
EXTERN _spxn_xfs_release_keep
EXTERN _spxn_xfs_close_active
EXTERN _K_DAT
PUBLIC _dat_open
PUBLIC _ovl_open
PUBLIC _resources_release
PUBLIC _dat_keep
PUBLIC _ovl_keep
DEFC _esx_fseek_set = _spxn_xfs_fseek

SECTION bss_user
_dat_keep: defs 1
_ovl_keep: defs 1
resources_release_failed: defs 1
SECTION code_user

storage_ovl_path:
    defm "SPECTALK.OVL", 0

; Immutable resources are opened once on the inherited source mount, before
; directory operations select local slot 0. Logical opens only bind and rewind.
_dat_open:
    ld a, (_dat_keep)
    jr storage_resource_open
_ovl_open:
    ld a, (_ovl_keep)
storage_resource_open:
    ld l, a
    call _spxn_xfs_use_keep
    ld a, l
    or a
    jr z, storage_resource_fail
    ld hl, 0
    call _esx_fseek_set
    ld a, l
    or a
    ret nz
    call _esx_fclose
storage_resource_fail:
    xor a
    ld (_esx_handle), a
    ret

_resources_release:
    xor a
    ld (resources_release_failed), a
    ; Public handle zero can still hide a failed CLOSE; the adapter owns it.
    call _spxn_xfs_close_active
    call storage_release_status
    ld a, (_dat_keep)
    or a
    jr z, storage_release_ovl
    ld l, a
    call _spxn_xfs_release_keep
    call storage_release_status
    jr nz, storage_release_ovl
    xor a
    ld (_dat_keep), a
storage_release_ovl:
    ld a, (_ovl_keep)
    or a
    jr z, storage_release_done
    ld l, a
    call _spxn_xfs_release_keep
    call storage_release_status
    jr nz, storage_release_done
    xor a
    ld (_ovl_keep), a
storage_release_done:
    ld a, (resources_release_failed)
    ld l, a
    ret
storage_release_status:
    ld a, l
    or a
    ret z
    ld a, 0xFF
    ld (resources_release_failed), a
    or a
    ret

resources_close_error:
    defm "RESOURCE CLOSE FAILED", 0

storage_cfg_dir:
    defm "/CFG", 0

; Detect the cartridge, ensure /CFG, verify it with OPENDIR, then close it.
_esx_detect:
    call _spxn_rom_detect
    dec hl
    ld a, h
    or l
    jr nz, storage_false
    ; Firmware 1.0 adds SPECTRANEXT operation 15 (build version); older
    ; firmware returns carry. The 32-byte reply uses font_lut before DAT loads.
    ld a, 15
    ld (_spxn_regs), a
    ld hl, _font_lut
    ld (_spxn_regs + 5), hl
    ld hl, 0x3EF0
    call _spxn_rom_ixcall
    bit 0, l
    jr nz, storage_firmware_old
    ld hl, _K_DAT
    call _spxn_xfs_open_keep
    ld a, l
    ld (_dat_keep), a
    or a
    jr z, storage_dat_failed
    ld hl, storage_ovl_path
    call _spxn_xfs_open_keep
    ld a, l
    ld (_ovl_keep), a
    or a
    jr z, storage_ovl_failed
    ld hl, storage_cfg_dir
    call _esx_opendir
    ld a, (_esx_handle)
    or a
    jr nz, storage_detect_close
    ld hl, storage_cfg_dir
    call _esx_mkdir
    ld hl, storage_cfg_dir
    call _esx_opendir
    ld a, (_esx_handle)
    or a
    jr z, storage_false
storage_detect_close:
    call _esx_fclose
    ld a, l
    or a
    jr nz, storage_false
    ld l, 1
    ret
storage_false:
    call _resources_release
    ld l, 0
    ret


storage_firmware_old:
    ld hl, storage_firmware_error
    jp _fatal_msg
storage_dat_failed:
    ld hl, storage_dat_error
    jp _fatal_msg
storage_ovl_failed:
    ld hl, storage_ovl_error
    jp _fatal_msg
storage_firmware_error:
    defm "FIRMWARE OUTDATED: SEE README", 0
storage_dat_error:
    defm "DAT OPEN FAILED", 0
storage_ovl_error:
    defm "OVL OPEN FAILED", 0

ENDIF



