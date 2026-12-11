;; Native ZX Spectrum Next UART backend for the internal ESP.

SECTION code_user

EXTERN _frame_wait
EXTERN _rb_push
EXTERN _overlay_mode
EXTERN _uart_tx_failed
EXTERN _uart_tx_fail
EXTERN _next_uart_gap
EXTERN _rx_loss_pending
EXTERN _rb_head
EXTERN _rb_tail
EXTERN _ring_buffer
EXTERN nextreg_read
PUBLIC _next_uart_status
PUBLIC _ay_uart_init
PUBLIC _ay_uart_send
PUBLIC uartRead
PUBLIC _next_uart_flow_enable
PUBLIC _next_uart_flow_disable
PUBLIC _next_uart_flow_supported

DEFC uart_tx_failed = _uart_tx_failed
DEFC _next_uart_flow_enable = uart_flow_enable
DEFC _next_uart_flow_disable = uart_flow_disable

INCLUDE "vendor/uartzx/next_core_try.inc"
INCLUDE "vendor/uartzx/next_try_write.inc"
INCLUDE "vendor/uartzx/next_flow.inc"

SECTION bss_user
uart_rx_errors: defs 1       ; bitmap, distinct from the application's boolean gap
SECTION code_user

UART_TX_POLL_BUDGET EQU UART_TX_POLLS

;; CF=1/A=byte when RX data is available; CF=0 otherwise.
uartRead:
    ld bc, UART_TX
    call _next_uart_status
    rrca
    ret nc
    inc b
    in a, (c)
    ret

;; Select ESP, set 8N1/115200 for the active video timing and drain startup RX.
_ay_uart_init:
    di                      ; existing application init returns with IFF clear
    call uart_init

    ld b, 10
next_uart_init_wait:
    push bc
    call uartRead
    pop bc
    call _frame_wait
    djnz next_uart_init_wait

    ; Fixed bounded scan: do not stop at the first transient FIFO gap.
    ld de, 512
next_uart_init_flush:
    call uartRead
    dec de
    ld a, d
    or e
    jr nz, next_uart_init_flush
    ret

;; Fastcall byte in L. Bound TX wait and preserve RX progress while resident.
_ay_uart_send:
    ld a, (_uart_tx_failed)
    or a
    scf
    ret nz
    push de                 ; preserve E as well as the fastcall byte in HL
    ld de, UART_TX_POLL_BUDGET
next_uart_send_wait:
    ld a, l
    call uart_try_write
    push af                 ; busy is temporary; only the global budget fails TX
    ld bc, UART_TX
    call _next_uart_status
    ld c, a                 ; retain RX-ready across restoring the TX result
    pop af
    jr nc, next_uart_send_ready
    dec de
    ld a, d
    or e
    jr z, next_uart_send_failed
    ld a, c
    rrca
    jr nc, next_uart_send_wait
    ld a, (_overlay_mode)
    or a
    jr nz, next_uart_send_wait

    ; Leave RX in the FIFO when full; _rb_push cannot recover a consumed byte.
    push hl
    push de
    ld hl, (_rb_head)
    inc hl
    res 3, h
    ld de, (_rb_tail)
    or a
    sbc hl, de
    pop de
    pop hl
    jr z, next_uart_send_wait

    ld bc, UART_RX
    in a, (c)
    push hl
    push de
    ld l, a
    call _rb_push
    pop de
    pop hl
    jr next_uart_send_wait

next_uart_send_ready:
    pop de
    or a
    ret
next_uart_send_failed:
    pop de
    jp _uart_tx_fail         ; only this path runs application failure effects

; Read all clear-on-read error flags at every status access.
; On a fault, mark the gap in the ring, then drain the hardware FIFO in one
; bounded pass. Raw discard reads outpace 115200-baud arrivals, so the FIFO
; empties and the bytes around the gap are
; gone before reception resumes. A new error in the final sample is retained
; for the next recovery; a persistent gate must never mute all later reception.
; BC=$133B. Preserves BC/DE/HL, returns status with RX hidden and bit6 set
; whenever the caller must reload cached ring indices after invalidation.
; https://wiki.specnext.dev/UART_TX (bits 7/6/5/2)
_next_uart_status:
    in a, (c)
    push af
    and 0xE4
    jr nz, next_uart_rx_fault
    ld a, (uart_rx_errors)   ; a TX sample may already have cleared the hardware
    or a
    jr nz, next_uart_rx_fault
    pop af
    ret
next_uart_rx_fault:
IFDEF SPECTALK_RTC_DIAG
    EXTERN _rtc_diag_faults
    push hl
    ld hl, (_rtc_diag_faults)
    inc hl
    ld a, h
    or l
    jr z, next_diag_fault_saturated
    ld (_rtc_diag_faults), hl
next_diag_fault_saturated:
    pop hl
ENDIF
    pop af
    call uart_latch_rx_error ; capture the saved sample before any further status read
    push hl
    push de
    call next_uart_mark_gap
    xor a                   ; transfer the bitmap before reopening raw recovery
    ld (uart_rx_errors), a
    ld de, 1024             ; fixed global sample budget, including empty/error reads
next_uart_rx_flush:
    call uart_read_raw      ; bypass the damaged-stream gate only while discarding
    jr c, next_uart_rx_count
    ld a, (uart_rx_errors)
    or a
    jr z, next_uart_rx_hidden
    xor a                   ; this new error is inside the marked discard interval
    ld (uart_rx_errors), a
next_uart_rx_count:
    dec de
    ld a, d
    or e
    jr nz, next_uart_rx_flush
next_uart_rx_hidden:
    ld bc, UART_TX
    in a, (c)
    call uart_latch_rx_error
    pop de
    pop hl
    and 0xFE
    or 0x40
    ret

; Append a NUL gap marker (IRC never sends NUL) so complete lines already
; queued survive: the parser drops the line holding the marker and resumes
; after the next LF. A full ring overwrites its newest byte instead.
; Direct UART consumers use a separate latch; parser discard starts at the NUL.
; ABOUT owns direct RX and must not leave a marker for the later ring parser.
; Clobbers AF/DE/HL; preserves BC (the UART port).
next_uart_mark_gap:
    ld a, 1
    ld (_next_uart_gap), a
    ld a, (_overlay_mode)
    cp 2                    ; OVERLAY_ABOUT; transition still uses the ring
    ret z
    ld a, 1
    ld (_rx_loss_pending), a
    ld de, (_rb_head)
    ld hl, (_rb_tail)
    dec hl
    ld a, h
    and 0x07
    ld h, a                 ; HL = (tail - 1) & 0x7FF
    or a
    sbc hl, de              ; Z: ring full
    ex de, hl               ; HL = head, flags kept
    jr nz, nmg_room
    dec hl
    ld a, h
    and 0x07
    ld h, a                 ; newest queued byte
    jr nmg_write
nmg_room:
    ld d, h
    ld e, l
    inc hl
    res 3, h
    ld (_rb_head), hl
    ex de, hl               ; HL = old head
nmg_write:
    ld de, _ring_buffer
    add hl, de
    ld (hl), 0
    ret

; Conservative capability policy: known Issue 4/5 and tested core family 3.02.04+.
; Unknown board/core families use the existing no-flow transport.
_next_uart_flow_supported:
    ld a, i
    push af
    di
    ld l, 0
    ld a, 0x0F
    call nextreg_read
    and 0x0F
    cp 2
    jr z, next_flow_core
    cp 3
    jr nz, next_flow_done
next_flow_core:
    ld a, 0x01
    call nextreg_read
    cp 0x32
    jr nz, next_flow_done
    ld a, 0x0E
    call nextreg_read
    cp 4
    jr c, next_flow_done
    inc l
next_flow_done:
    pop af
    ret po
    ei
    ret
