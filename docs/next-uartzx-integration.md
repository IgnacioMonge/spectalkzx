# Native Next UartZX integration

The application uses the three unmodified leaves recorded in
[`vendor/uartzx/README.md`](../vendor/uartzx/README.md), pinned to UartZX revision
`fba3fcb26ed5e96569c56851f82c23b15ad394d2` (HW PENDING). The measurements and hardware results
below describe the initial integration at `7353cad`. They predate `2008a04`,
which moved to `fba3fcb` and saved 37 resident bytes.
The operator confirmed Wi-Fi startup and normal operation on the delivered
`build/next-uartzx-wifi/SPECTALK.NEX` on 2026-11-17. BridgeZX confirmed the
492032-byte transfer. The image SHA-256 is
`7d5391c691e3f01fdee6161e8db5d81ca5676a1acf3a05df687076468e746908`.
Physical stress, RTS/CTS readback and fault injection remain pending.

## Contracts

- `_ay_uart_init` selects ESP/8N1 at 115200, clears the shared TX latch through
  `uart_init`, keeps ten `_frame_wait` calls and 512 startup reads, and returns
  DI. The consumer's bounded ESP reset/boot recovery remains in place.
- `_ay_uart_send` still takes its byte in L and preserves E/HL, IX/IY,
  alternate registers and IFF. Carry clear means queued; carry set means
  failed. The adapter retries `uart_try_write` at most 4096 times for one
  byte. RX activity never restarts that budget. Busy is temporary and sets
  no failure state. Only budget exhaustion invokes `_uart_tx_fail`; states
  1/2 reject subsequent sends without ports or repeated effects.
- There is one TX failure byte: `uart_tx_failed = _uart_tx_failed`, with
  values 0/1/2. `next_core_try.inc` omits the unused blocking writer while
  retaining the shared send/failure epilogues for `uart_try_write`. No second failure latch or flow-state cache
  is allocated.
- `uartRead` keeps CF=1/A=byte or CF=0/no byte and preserves DE/HL/IFF.
  `_next_uart_status` keeps BC/DE/HL/IFF. It retains the application's E4
  error policy and checks UartZX's separate 44 bitmap, including errors
  captured by a TX status sample before hardware cleared them.
- A loss first reaches `next_uart_gap` and, when the ring owns RX, its NUL
  marker. Only then may the bitmap be cleared. Recovery uses raw reads solely
  for discard, stops at FIFO-empty and counts every poll against its global
  1024-sample budget. A late destructive error in the final status sample
  remains latched for the next call. No persistent error gate silences RX.
- The 2048-byte ring, complete queued lines, full-ring newest-byte marker,
  discard through LF and synthetic bit 6 for cached-index reload are retained.
  The bulk drain publishes its cached head before status/recovery, so a loss
  later in that same drain preserves the complete lines it just received.
  TX service reserves room before reading a byte. ABOUT owns direct RX and
  gets the separate gap latch without a ring marker. Raw UDP keeps its own
  overlay-safe sender, 192-poll bound and sticky whole-response invalidation.
  It accepts decimal `+IPD` lengths from 48 to 255 bytes, including IPv4
  endpoint metadata, and consumes the announced tail within a shared receive
  budget. Closing TX and a final status check follow the complete datagram
  and precede timestamp conversion and clock commit.

The port definitions distinguish clear-on-read overflow/framing (bits 2/6)
from the next-byte error marker and break (bits 5/7):
[official UART status reference](https://wiki.specnext.dev/UART_TX).
No change to Classic's fast L entry, Spectranext, IRC, UI or saved formats is
required.

## Negotiation and fallback

The conservative capability predicate accepts board IDs 2/3 and core family
3.02 with subversion >=4. It rejects unknown boards and other core families.
This follows the upstream probe's known-board predicate and tested 3.02.04
core; it does not claim that 3.02.04 is the first silicon implementation of
flow control. Capability checks preserve IFF and serialize NextReg access.

FPGA flow starts off. After basic ESP command-mode/CIPMUX confirmation,
the application sends `AT+UART_CUR=115200,8,1,0,3` and checks for a complete
`OK` line. `AT+UART_CUR?` must report a six-digit baud from 114000 to 116999,
the exact framing and mode suffix `,8,1,0,3`, and a terminal `OK` before FPGA
flow is enabled. The reported baud can reflect clock division. Espressif
documents 115273 for a request of 115200. The same range applies when verifying
mode 0. See the [ESP8266 AT command reference, §3.2.7](https://www.espressif.com/sites/default/files/documentation/4a-esp8266_at_instruction_set_en.pdf).
A definite `ERROR` or `FAIL` requires a
fresh AT probe so older firmware can continue. An uncertain reply or failed
readback requires a set and query of mode 0 while FPGA flow is still off.
An `OK` that arrived late cannot establish the mode on its own.

Failure uses up to two reset pulses. The receive-only `ready` wait can run
with a TX failure latched. Only after `ready` does UART init clear the latch
and allow sending again. Reset and terminal failure disable FPGA flow. The
mode change applies to the current ESP session at 115200 baud.

The leaves preserve selection/divisor/frame fields and IFF as described by
their upstream contract. Flow does not enlarge the ring, drain it for the
parser or replace any deadline. Actual GPIO routing, ESP firmware and CTS/RTS
electrical operation still need application hardware evidence.

## Software verification

Use host Python `C:/Program Files/Python311/python.exe` (the short spelling
below keeps Make recipes free of path-space quoting). `next-all` currently
runs `clean`; this integration explicitly uses its incremental component
targets, retaining the existing memory/overlay guards:

```powershell
make PLATFORM=next NO_COLOR=1 PYTHON=C:/PROGRA~1/Python311/python.exe next-check
make PLATFORM=next NO_COLOR=1 PYTHON=C:/PROGRA~1/Python311/python.exe EVIDENCE=1 next-info
make PLATFORM=next NO_COLOR=1 PYTHON=C:/PROGRA~1/Python311/python.exe restore_bpe
```

The image target runs memory and NEX reconstruction checks. The focused CPU
suite uses `tools/test_next_uart_audit_cpu.py` both linked and with
`--source-driver`: that mode assembles the actual vendored includes with
repository include paths, plus the maintained drain status helper. Other relevant gates are transport integrity,
UDP timeout, frame-wait RX, ESP handshake, Next data/runtime, ABOUT/Inbox,
session/startup and network seam. Software evidence cannot retire HW PENDING.

The previous complete UART module was 267 B; the integrated module emits
537 B of code/read-only data (+270 B), including the mandatory unused core
entries and the capability predicate. One bitmap byte is added to BSS; the
TX latch remains shared. The predicate reuses the resident `nextreg_read`
helper under DI. Publishing the drain head adds 6 resident bytes and
24 plain Z80 T-states per drain status poll, with no new state or stack.
CPU-observed internal UART stack excludes the caller's two-byte return:

| Path | Previous backend | Integrated backend |
|---|---:|---:|
| Ready send | 4 B | 8 B |
| Busy with RX service | 6 B | 8 B |
| Error and raw recovery | 8 B | 16 B |
| New error nested inside raw recovery | 8 B | 18 B |
| TX timeout | 4 B | 8 B |

The measured UART peak grows by 10 B. This is stack writes in CPU fixtures,
not a physical interrupt/NMI or whole-application high-water measurement.
The existing 512-byte stack reservation and all memory/overlay guards apply.
Ready TX takes 405 plain Z80 T-states versus 163 in the previous backend,
excluding the caller's CALL: the preserving immediate API and post-TX RX
integrity check sample status twice instead of once. At 28 MHz this is
below one 115200-baud byte interval. These CPU-model
counts exclude contention, interrupts and physical Next port waits.

NORMAL link (2026-11-17, integration over `7525aa5`):

| Item | Measured result |
|---|---:|
| Native image | NEX 492032 B; TAP not produced for this target |
| Resident code/data | 36417 B, +90 B over the previously sent build |
| BSS span | 2199 B, end `$F498` |
| Space to ring / mandatory guard / usable | 104 / 96 / 8 B (memory warning) |
| RX ring / stack reservation | 2048 / 512 B, unchanged |
| Packed `SPECTALK.OVL` | 19355 B, +67 B for Next UDP length and tail validation |
| Embedded DAT | 3344 B |

All ten linked overlay payloads and margins (SPCTLK2's smaller limit retains
its reserved 512-byte tail; other slots retain the final length word):

| Slot | Bytes | Limit | Margin |
|---|---:|---:|---:|
| SPCTLK1 | 2200 | 8190 | 5990 |
| SPCTLK2 | 1727 | 7678 | 5951 |
| SPCTLK3 | 1762 | 8190 | 6428 |
| SPCTLK4 | 1697 | 8190 | 6493 |
| SPCTLK5 | 3150 | 8190 | 5040 |
| SPCTLK6 | 2027 | 8190 | 6163 |
| SPCTLK7 | 1665 | 8190 | 6525 |
| SPCTLK8 | 1165 | 8190 | 7025 |
| SPCTLK9 | 1494 | 8190 | 6696 |
| SPCTLK10 | 2404 | 8190 | 5786 |

Observed passing commands, with `$py` set to the full host Python path:

```powershell
& $py tools/test_next_uart_audit_cpu.py build --source-driver
& $py tools/test_next_uart_audit_cpu.py build
& $py tools/test_esp_handshake_cpu.py build
& $py tools/test_next_data_cpu.py build
& $py tools/test_next_about_inbox_rx_cpu.py build
& $py tools/test_session_audit_cpu.py build --only about
& $py tools/test_init_session_cpu.py build --only init
& $py tools/test_startup_screen_cpu.py build
& $py tools/test_next_chat_budget_cpu.py build build/next --same-budget
& $py tools/test_next_wait_rx.py
```

The source-driver gate uses the maintained driver and drain helper. The final
linked gate executes their linked counterparts and the updated UDP overlay.
ESP covers fourteen flow, fallback and recovery scripts plus the existing 30
stream scripts. ABOUT
covers three real Inbox/MMU/PONG cases and six session transitions. The DAT
gate checks 18 boundary cases and all eight baud traces. Startup passes its
eight DAT/config-order cases; the scheduler retains exact baseline pixels,
budgets and 50/50 streamed messages. `test_init_session_cpu.py` now selects
Z80N for native artifacts: its earlier Z80-only execution failed on the
unchanged baseline too, because Next `ADD BC,A` was interpreted incorrectly.
Its original teardown/state/credential assertions remain intact.

`next-check`, memory/overlay guards and full NEX reconstruction pass; no guard
or slot was relaxed. The final NEX/map/atlas/DAT, extracted slot payloads,
source hashes, compiler record and successful gate logs are retained in
`build/next-uartzx-wifi/`. The preceding build sent to the device remains in
`build/next-uartzx-fixed/` for comparison. Its exact baud comparison reproduces
startup failure on a 115273 readback before the station IP check. The manifests
identify each set. The build retains
the existing const-qualifier and Inbox unreachable-code warnings.

## Physical stress and fault validation plan

Run this plan only in a later authorized hardware session, after reserving
the shared Next. Use this build's NEX and hashes, not the upstream UXPROBE.
Keep 115200 baud and a test nickname; do not save laboratory server settings.
Do not repeat the upstream endurance battery.

1. Record the NEX/map/atlas/DAT SHA-256 values and the device's board ID,
   core, ESP firmware, video timing, CPU selection and UART frame readback.
   Use a capable board for the flow-on run. Capture frame bit 5 after
   negotiation; ESP OK alone is insufficient evidence of both ends.
2. Start the existing IRC lab with automatic JSON evidence and registration
   MOTD. Power/launch the application once it is available on the device.
   This document does not authorize sending or launching it now.

   ```powershell
   $py = 'C:/Program Files/Python311/python.exe'
   $buildId = (Get-FileHash build/SPECTALK.NEX).Hash.Substring(0, 12)
   $evidence = Join-Path (Get-Location) "build/next-uartzx-hardware-$buildId"
   New-Item -ItemType Directory -Force -Path $evidence | Out-Null
   Get-FileHash build/SPECTALK.NEX, SpecTalkZX.map, build/SPECTALK.OVL, build/SPECTALK.DAT |
       ConvertTo-Json | Set-Content -LiteralPath "$evidence/artifacts.json"
   Start-Process -FilePath $py -WindowStyle Hidden -ArgumentList @(
       'tools/irc_lab.py', 'serve', '--bind', '0.0.0.0',
       '--startup-motd-lines', '150', '--output', "`"$evidence`""
   ) -RedirectStandardOutput "$evidence/server.stdout.log" `
     -RedirectStandardError "$evidence/server.stderr.log"
   & $py tools/irc_lab.py status
   ```

   Connect `/server <PC-LAN-IP> 6667`, then `/join #test`. Wait for the
   startup report; all PING tokens must receive exact matching PONGs.
3. Run the following sequence. Each `run` must be followed by `wait`; retain
   every automatic JSON report, including failures/incomplete runs. Labels
   must identify NEX hash prefix, flow readback, UI mode and theme.

   ```powershell
   & $py tools/irc_lab.py run motd --count 150 --rate 0 --label "Next $buildId main flow-on"
   & $py tools/irc_lab.py wait
   & $py tools/irc_lab.py run names --count 60 --rate 0 --label "Next $buildId NAMES flow-on"
   & $py tools/irc_lab.py wait
   & $py tools/irc_lab.py run burst --count 600 --rate 10000 --pad 350 --settle 15 --label "Next $buildId duplex main"
   & $py tools/irc_lab.py wait
   ```

   During the burst, type/send several messages and commands. The host
   reports automatic PING/PONG duplex evidence; separately record exact
   displayed line sequence, responsiveness and the sent-message observations.
   PONG success alone does not prove every chat line was rendered intact.
4. Open `!about` in themes 1 and 4. For each, run `mentions --count 80
   --rate 10000 --settle 15`, then `keepalive --count 60 --rate 1000`.
   Wait after each. Check mention/Inbox capture, following PINGs, animation,
   BREAK, and intact reception after returning to chat. Save observations
   alongside the automatic reports.
5. Exercise fallback on a known unsupported board/core or an ESP firmware
   that returns definite ERROR/FAIL for UART_CUR. Confirm frame bit 5 stays
   clear and repeat MOTD/NAMES plus ABOUT keepalive. For uncertain replies,
   use an agreed UART fixture to suppress acknowledgement: confirm bounded
   flow-off restore or at most two resets and a visible terminal failure.
6. Fault injection requires a UART fixture or agreed diagnostic monitor;
   ordinary IRC/TCP traffic cannot force framing/break or prove destructive
   status capture. In a controlled lab, inject overflow and framing, including
   one during local TX and one during raw UDP time acquisition. Automatically
   capture fixture timestamps/status/bytes and lab reports. Verify queued
   complete lines survive, the damaged line/entire UDP response is rejected,
   no clock commit occurs on damaged UDP, RX resumes after LF, and TX timeout
   reports once without retransmitting a partial command. Confirm recovery
   with a new exact keepalive run. If no fixture is available, retain this
   phase explicitly pending; host-only corruption is not an equivalent test.
7. Interrupt a fragmented lab run (`run burst --count 200 --fragment 1`;
   `stop` during transmission). Keep its **incomplete** report. Reconnect
   the application, rerun the registration MOTD, join and run a fresh NAMES
   and keepalive challenge. Old/stale PONGs must not satisfy new tokens.
   Run `shutdown` after collection, preserving all evidence and flow/board
   observations. A completed plan requires every planned pass and explicit
   fault/fallback outcomes; missing phases cannot be reported as HW PASS.

The collector already writes distinct reports, exact/checksummed PING tokens,
latency, duplicates and unanswered-token counts; see
[`docs/irc-lab.md`](irc-lab.md). No new collector or physical execution is
needed for software integration closure.
