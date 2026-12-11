; Duplex core without the blocking writer, for consumers whose single-byte
; TX is uart_try_write (next_try_write.inc). Needs next_vars.inc.
;
; The code is that of next_core.inc, which documents every contract, minus
; uart_write: only its send and failure epilogues remain, for
; next_try_write.inc. A test holds the shared bytes alike. Leaves that call
; uart_write (next_write_block.inc, send.inc and its parts) need next_core.inc.
; Neither file includes another, so both build without an include path.

UART_TX             EQU 0x133B  ; read: status, write: byte to send
UART_RX             EQU 0x143B  ; read: received byte, write: baud divisor
UART_SELECT         EQU 0x153B
UART_FRAME          EQU 0x163B
UART_RX_READY       EQU 0x01
UART_TX_FULL        EQU 0x02
UART_RX_OVERFLOW    EQU 0x04
UART_RX_FRAMING     EQU 0x40
UART_ERROR_MASK     EQU 0x44    ; the two bits a status read destroys
UART_STATUS_MASK    EQU 0x47    ; errors, TX full, RX ready
; Bit 6 clear selects the ESP; bit 4 latches divisor bits 16..14 as zero. The
; core ignores bit 5, which every application has always set.
UART_SELECT_ESP     EQU 0x30
UART_FRAME_RESET    EQU 0x98    ; empty the FIFOs, 8N1
UART_FRAME_8N1      EQU 0x18    ; 8N1, no hardware flow control
NEXTREG_SELECT      EQU 0x243B
NEXTREG_DATA        EQU 0x253B
NEXTREG_RESET       EQU 0x02    ; bit 7 holds the ESP and the expansion bus in reset
NEXTREG_VIDEO_TIMING EQU 0x11

; Samples of a full TX FIFO before uart_write gives up: over ten byte times
; at 9600 baud and 28 MHz.
UART_TX_POLLS       EQU 4096
; uart_flush ends after this many clean empty samples in a row: 3.8 ms at
; 28 MHz, 30 ms at 3.5 MHz, without physical waits or interrupt handlers.
UART_FLUSH_QUIET    EQU 2048
UART_FLUSH_MAX      EQU 4096    ; active samples allowed before one more gives up
; uart_read_block gives up after this many samples without a byte: over two
; byte times at 115200 baud and 28 MHz.
UART_IDLE_POLLS     EQU 96
UART_RESET_FRAMES   EQU 25      ; about half a second

uart_init:
    xor a
    ld (uart_tx_failed), a
    ld (uart_rx_errors), a
    ld bc, UART_SELECT
    ld a, UART_SELECT_ESP
    out (c), a
    inc b                       ; UART_FRAME
    ld de, UART_FRAME_RESET * 256 + UART_FRAME_8N1
    out (c), d
    out (c), e
    ld hl, uart_baud_115200

uart_set_baud:
    ld bc, NEXTREG_SELECT
    ld d, 0                     ; 256 tries, so a machine without NextRegs returns
uart_set_baud_timing:
    ld a, NEXTREG_VIDEO_TIMING
    out (c), a
    inc b                       ; NEXTREG_DATA
    in e, (c)
    dec b
    in a, (c)                   ; a handler may have selected another register
    cp NEXTREG_VIDEO_TIMING
    jr z, uart_set_baud_index
    dec d
    jr nz, uart_set_baud_timing
    ; All 256 selections were displaced. Protect one final select/read pair.
    ld a, i                     ; P/V = IFF2
    di
    push af
    ld a, NEXTREG_VIDEO_TIMING
    out (c), a
    inc b
    in e, (c)
    pop af
    jp po, uart_set_baud_index
    ei
uart_set_baud_index:
    ld a, e
    and 7                       ; timings 0..6 VGA, 7 HDMI
    add a, a
    ld e, a
    ld d, 0
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a                     ; HL = divisor
    ld b, UART_SELECT / 256     ; C is already the low byte of every port here
    ld d, UART_SELECT_ESP
    out (c), d                  ; select ESP and clear divisor bits 16..14
    dec b                       ; UART_RX
    and 0x7F
    out (c), a                  ; bits 6..0
    add hl, hl
    set 7, h
    out (c), h                  ; bits 13..7
    ret

; Divisors for 115200 baud, indexed by NextReg 0x11 (video timing).
uart_baud_115200:
    defw 243, 248, 256, 260, 269, 278, 286, 234

uart_latch_rx_error:
    push af
    push hl
    and UART_ERROR_MASK
    ld hl, uart_rx_errors
    or (hl)
    ld (hl), a
    pop hl
    pop af
    ret

uart_read:
    ld a, (uart_rx_errors)
    or a
    ret nz                      ; CF=0: no byte from a damaged stream
uart_read_raw:
    ld bc, UART_TX
    in a, (c)
    and UART_ERROR_MASK + UART_RX_READY
    ret z                       ; empty, CF=0
    cp UART_RX_READY + 1        ; only clean RX-ready sets carry
    jr nc, uart_latch_rx_error  ; return for this read with CF=0
    inc b                       ; UART_RX
    in a, (c)                   ; IN and INC keep CF
    ret

; Epilogues of uart_write in next_core.inc, shared with uart_try_write.
uart_write_send:
    pop af
    out (c), a
    pop bc
    or a                        ; CF=0
    ret
uart_write_failed:
    pop af
    pop bc
    scf
    ret
