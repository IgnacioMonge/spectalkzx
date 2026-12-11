;; Classic fast UART: L input; clobbers AF/BC/D, preserves E/HL/IX/IY/IFF.
;; No internal TX stack; RX scheduling and disconnect effects stay resident.

SECTION code_user

EXTERN _frame_wait
EXTERN _uart_tx_failed
EXTERN _uart_tx_fail
PUBLIC _ay_uart_init
PUBLIC _ay_uart_send
PUBLIC uartRead
PUBLIC uart_try_write_fast
PUBLIC uart_read_sampled

; Share the application's 0/1/2 latch, including its already-reported state.
DEFC uart_tx_failed = _uart_tx_failed
DEFC uart_tx_fail = _uart_tx_fail
DEFC _ay_uart_send = uart_write_fast
DEFC uartRead = uart_read
INCLUDE "vendor/uartzx/divmmc_fast.inc"
INCLUDE "vendor/uartzx/divmmc_try_write_fast.inc"

_ay_uart_init:
    call uart_init
    ld b, 10
uartInit_wait:
    push bc
    call uartRead
    pop bc
    call _frame_wait
    djnz uartInit_wait

    ld de, 512
uartInit_flush:
    call uartRead
    dec de
    ld a, d
    or e
    jr nz, uartInit_flush
    ret

classic_uart_end:
