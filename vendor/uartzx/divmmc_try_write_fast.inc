; Optional divMMC / ZX-Uno TX attempt. Include after divmmc_fast.inc, the
; compatible core or the full driver. With divmmc_fast_open.inc place its
; failure destination first. Uses the existing uart_tx_failed byte.
; L = byte. CF=0 accepted. On CF=1, Z=1 means previous failure (no I/O).
; CF=1/Z=0 means TX busy: S=1 if RX was ready, BC=ZXUNO_REG. The byte
; stays in the UART. With room and exclusive RX access, use uart_read_sampled.
; Preserves the latch, DE/HL, IX/IY, alternate registers and IFF.
; Entry to RET: ready 136 T, busy 97 T, latched 47 T. No internal stack.

uart_try_write_fast:
    ld a, (uart_tx_failed)
    or a
    jr nz, uart_try_write_latched
    ld bc, ZXUNO_ADDR
    ld a, UART_STAT_REG
    out (c), a
    inc b
    in a, (c)                   ; S = RX ready (bit 7); busy (bit 6) implies NZ
    rlca
    rlca                        ; CF = TX busy, both rotates preserve S and Z
    jp nc, uart_write_send      ; shared data-port write from L, CF=0
    ret
uart_try_write_latched:
    cp a                        ; Z distinguishes failure from a busy sample
    scf
    ret
