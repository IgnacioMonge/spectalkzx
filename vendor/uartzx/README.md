# UartZX selected UART leaves

Both selections contain unmodified upstream files. The shared [MIT licence](LICENSE)
matches both revisions (SHA-256 `0f408ca2d118e0f7b39fbd416b5ad08cf230f2adf8bb40d5a11aafa765ede4fc`).

## Native Next

Source: [UartZX commit `fba3fcb`](https://github.com/IgnacioMonge/UartZX/commit/fba3fcb26ed5e96569c56851f82c23b15ad394d2).

| Upstream path | SHA-256 of vendored bytes |
|---|---|
| `src/next_core_try.inc` | `80ee30314c27a2a8559bcba714c42889787bdec2d18ab0197d4ceb0052fad474` |
| `src/next_try_write.inc` | `1d2a2e736a6c5a5d95534f98af3bf71ff0faa5b398d2adb3a534509d7f40f2bc` |
| `src/next_flow.inc` | `c9425e6a3d68eed4e448014f5bf530b4ff1e3c34fa9e204d7e0452d90b299ab1` |

`asm/next_uart.asm` selects these three leaves. It aliases `uart_tx_failed`
to the existing application byte (states 0/1/2), allocates only the distinct
one-byte `uart_rx_errors` bitmap, and keeps application loss/recovery policy.
`next_core_try.inc` omits the unused blocking `uart_write` writer while
retaining `uart_write_send`, `uart_write_failed`, `uart_init`,
`uart_set_baud`, and the `uart_read` / `uart_read_raw` error gate;
transmission uses immediate attempts with one bounded retry budget.
Faster baud tables, optional block/idle/reset
and quiet-flush helpers are not selected. Recovery uses the core's raw reader
with the application's existing FIFO-empty / 1024-sample limit.

Startup keeps ten frame waits and 512 reads after core init at 115200.
RTS/CTS is opt-in only after board/core capability and ESP confirmation.
Integration contracts, measured costs and the application's pending physical
acceptance plan: [Next integration](../../docs/next-uartzx-integration.md).

To update, extract these paths with `git show <revision>:<path>` as raw bytes,
verify hashes/licence and keep them unchanged. Run the Next build and linked
UART/ESP/ABOUT/UDP checks listed in that document. No external checkout is
needed to build the vendored selection.

## Classic fast core

Source: [UartZX commit `5713d54`](https://github.com/IgnacioMonge/UartZX/commit/5713d54bb7542cd13a5ea8e8e3cba5bd0badd308).

| Upstream path | SHA-256 of vendored bytes |
|---|---|
| `src/divmmc_fast.inc` | `bfb2aa0a9c21a832e45542993cfc8098a7feee98b04136f2ea33395f62fe63fa` |
| `src/divmmc_try_write_fast.inc` | `1232a7c5470a3d8c6adfa0c5755b281d4349a8cfabc567edb050795fd15c705f` |

`asm/divmmc_uart.asm` aliases `_ay_uart_send` to `uart_write_fast` (L input):
AF/BC/D may change; E/HL/IX/IY, alternate registers and IFF are preserved.
This preserves the E lifetime in Classic's inline SNTP two-digit sender.
`uartRead` and `_ay_uart_init` keep their existing contracts.

Direct consumers (ESP-AT, SNTP and raw UDP) retain their receive ownership.
The blocking L-input writer takes 143 T-states when ready, entry through RET,
and uses no internal stack. Initialization keeps ten frame waits and 512 reads.

Classic IRC calls `uart_try_write_fast` once per attempt. NC advances the TX
cursor. C,Z returns a previous failure with the cursor at the first unsent
byte. C,NZ means busy. Only M in that busy sample permits a read. The IRC caller ignores an all-ones status on an undriven bus for RX and still counts it against the TX retry limit. The divTIESUS UART drives status bits 5–0 low. A data byte of `$FF` remains valid ([CPLD implementation](https://github.com/anarsoul/divtiesus_maple/blob/master/cpld/zxunouart.v#L68-L78)). The caller
checks theme, overlay and ABOUT ownership and reserves a ring slot before
restoring BC to $FD3B and calling `uart_read_sampled`. The held byte enters
the ring regardless of the incoming carry. A full ring leaves it under CTS.
The 256th consecutive busy sample runs the app-owned failure handler once.
It sets state 1, disconnects, resets SNTP and marks the status bar dirty.
States 1 and 2 reject further sends before any port I/O.

### Linked Classic comparison

Emulated Z80 at 3.5 MHz, UART at 115200 baud, 8N1 (304 T per byte), one RX
byte held under CTS. All three builds send the same 415-byte PRIVMSG. At the
40th TX data write the model makes the first incoming byte available. Screen
echo and keyboard input are stubbed. The CPU runs the linked send, ring,
line reader and parser on one clock, with the receive loop immediately after
the sender returns. The PING handler writes `PONG irc.test :probe\r\n` to the
emulated UART after the outgoing PRIVMSG's CRLF.

| Measurement (ms unless shown) | `bc7dc7b` | `a8865f3` | UartZX `5713d54` integration |
|---|---:|---:|---:|
| TX, RX empty | 46.35 | 59.99 | 47.60 |
| TX, incoming 46-byte PRIVMSG | 46.35 | 65.40 | 52.44 |
| 46-byte line to parser | 49.75 | 61.20 | 49.37 |
| TX, incoming 13-byte PING | 46.35 | 61.52 | 48.97 |
| PING to parser | 44.73 | 56.87 | 45.46 |
| PING to first PONG byte | 45.73 | 57.88 | 46.46 |
| PING to PONG LF | 48.07 | 60.98 | 48.94 |
| Loaded resident (B) | 35671 | 35799 | 35784 |
| Allocated BSS (B) | 2408 | 2408 | 2408 |
| Free before RX ring (B) | 641 | 513 | 528 |

TX spans the first and last PRIVMSG data writes. Parser and PONG latencies
start at injection and end at parser entry or the indicated UART data write.
Both duplex versions collect all 46 incoming bytes by TX byte 85, and the
PING by TX byte 52. The first RX read takes 510 T (146 µs) on this revision
and 653 T (187 µs) on `a8865f3`. On `bc7dc7b` the UART holds the first byte
until the sender returns.

In the UartZX `5713d54` integration the UART module occupies 113 B and the IRC
byte entry takes 171 T when ready. With TX permanently busy, one byte times out
in 11.00 ms with RX empty, or
37.92 ms with 256 bytes waiting in the fault test. Peak internal stack is 8 B.

Every Classic build uses this variant. It recovers 15 resident bytes and improves
all three send times over `a8865f3`. Compared with `bc7dc7b`, it costs 113
resident bytes. The emulated 46-byte line reaches the parser 0.38 ms earlier
than on `bc7dc7b`, while the complete PONG takes 0.87 ms longer.

To update, extract each listed blob with `git show <revision>:<path>` as raw
bytes and verify its SHA-256 and licence. Build Classic and copy the matching
`SpecTalkZX.map` into `build/`. Run `tools/test_classic_uart_cpu.py build`,
`tools/test_transport_integrity.py` and `tools/test_esp_handshake_cpu.py build`.
To repeat the comparison, append `--compare <bc7dc7b-dir> <a8865f3-dir>` to
the Classic UART test. Each baseline directory needs its own matching TAP,
map and DAT. Physical duplex timing on divMMC/ZX-Uno is pending.
