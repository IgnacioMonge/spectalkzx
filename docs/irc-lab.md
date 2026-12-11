# IRC test laboratory

`tools/irc_lab.py` is the maintained, controllable test server for SpecTalkZX.
It runs on Python **3.11+**, using only the standard library. One IRC client
connects at a time; separate terminal commands start, inspect and stop tests
without restarting its connection. Classic, native Next, Spectranext and emulator
clients use the same IRC interface. No firmware, client build or saved CFG changes
are required.

The older `burst_probe.py` and `motd_probe.py` remain available for reproducing
historical measurements. The screenshot server keeps its fictional chat script.

## Start and connect

Windows PowerShell, from the repository root:

```powershell
$py = 'C:/Program Files/Python311/python.exe'
& $py tools/irc_lab.py serve --bind 0.0.0.0
```

The default bind is localhost; `--bind 0.0.0.0` admits a physical ZX on the LAN.
The ready JSON gives the IRC and control listener addresses. IRC defaults to
6667; command control is always localhost, port 7668. Override `--port` or
`--control-port` when another probe already uses them. Every subsequent control
command must use the same `--control-port` if changed. No firewall rules are
created by the tool. Permit the IRC port on the private network if Windows asks.

On the ZX, use a **test nickname**, connect and join:

```text
/server <PC-LAN-IP> 6667
/join #test
```

Use `/nick act` or `/nick version` for the CTCP keyword regression. The lab does
not implement authentication; avoid saving this temporary server over a real
bookmark. It does not retain PASS, USER details, authentication or chat bodies.
Reports contain peer IP, nickname, test label and generated PING identifiers.

For unattended agent operation on Windows, start the same command with
`Start-Process -WindowStyle Hidden`, redirect stdout/stderr into `build/`, and
use the control commands below. The ready JSON and `status` establish readiness;
`shutdown` stops the process cleanly. No GUI interaction is needed on the host.

## Control and machine-readable results

```powershell
& $py tools/irc_lab.py status
& $py tools/irc_lab.py run burst --count 1000 --rate 10000 --label 'Classic ded7d72 chat'
& $py tools/irc_lab.py wait
& $py tools/irc_lab.py run mentions --count 80 --rate 1000 --label 'Next ABOUT theme 4'
& $py tools/irc_lab.py wait
& $py tools/irc_lab.py stop
& $py tools/irc_lab.py shutdown
```

`run` acknowledges that a test started; it does **not** report a passing test.
`wait` waits for completion, prints JSON and exits **0 = pass, 1 = fail,
2 = incomplete/no run**. Its default deadline is 180 seconds; `--timeout` changes
that deadline. A control/network error or wait deadline returns 1 without a test
verdict. `status` is nonblocking and includes live counters and the latest run.
Only one run can be active. After disconnect, the server accepts another client.

Each completed, stopped or failed run writes a distinct JSON file under
`build/irc-lab/` (`serve --output` changes the directory). Include the target,
build commit, UI mode and theme in `--label`; these cannot be inferred remotely.
The report records configuration, UTC start, bytes accepted by the PC TCP stack,
lines, PINGs sent, matching PONGs, unanswered tokens, unexpected/duplicate replies,
mean/max response latency, sending time and total elapsed time. Byte throughput
includes settling; use `bytes_accepted / sending_seconds` for sending throughput.

PING tokens include a run identifier, sequence and checksum. Matching is exact;
torn, altered or stale tokens cannot satisfy an expected reply. A final PING
covers the end of every test, even short runs. `--settle` is the maximum wait
after sending for outstanding replies (default 5 seconds). A test with all
replies may finish earlier. Late replies after completion do not revise a report.

**Pass covers PING/PONG only.** It does not prove that all surrounding text was
received or rendered. Unanswered tokens may be lost, delayed beyond the deadline,
or ignored by the client: the tool does not claim to distinguish those causes.
Queued bytes do not measure UART throughput. Fragmented writes exercise stream
framing, but TCP may coalesce them; they do not dictate physical packet boundaries.

## Scenarios and bounds

| Scenario | Generated traffic / condition |
|---|---|
| `burst` | Numbered channel PRIVMSG lines; client must have joined `--channel` |
| `motd` | 375 / numbered 372 / 376 sequence, with PING markers |
| `names` | 353 batches including `alice`, `bob` and generated nicks, then 366; requires JOIN |
| `mentions` | Eight-case cycle: normal mention, NOTICE, mentioned ACTION, NOTICE ACTION, unmentioned ACTION, CTCP VERSION, CTCP PING, ordinary text; requires JOIN |
| `private` | Private messages from Alice to the connected nickname |
| `keepalive` | PING-only traffic for idle/modal ownership checks |
| `server` | Four-case cycle for the server window: server NOTICE to the nickname, NickServ NOTICE, server WALLOPS, then a channel PRIVMSG; requires JOIN |

Defaults: 100 records, 2000 bytes/s, one PING per five records, 60 filler
characters, no fragmentation, 120-second total run deadline. `keepalive` sends
one PING per record plus the final marker. `--rate 0` saturates the connection;
`--pad 350` exercises longer legal IRC lines. `--fragment 1` sends one byte per
write with a 1 ms yield; values through 512 are accepted. All generated IRC lines
fit the 512-byte wire limit. Inputs are bounded; no arbitrary line injection or
public-network relay is provided. `--timeout` on `run` includes sending and settling.
A blocked socket drain times out after five seconds; timeout, stop and disconnect
produce **incomplete**, never pass. Use a larger overall timeout for long runs.
A stop between complete lines leaves the connection open. Interrupting a write
or a fragment closes it, so a partial line cannot contaminate the next run;
reconnect the ZX before continuing. After any incomplete run, allow queued traffic
to drain or reconnect before another measurement. Late replies cannot satisfy
the next run's tokens.

For a real registration burst, start with:

```powershell
& $py tools/irc_lab.py serve --bind 0.0.0.0 --startup-motd-lines 150
```

After NICK and USER, the server sends a full-speed measured MOTD before the first
376. The reader remains active for PONGs and auto-JOIN. Manual `run motd` replays
a MOTD on an already registered connection. `run names --count 60` reproduces the
NAMES workload after JOIN. Its final marker adds one PING beyond the legacy probes.

## Hardware regression recipes

Run each separately, recording the client build and observations:

1. **ABOUT / bookmarks / Inbox:** open `!about`, `!bookmarks` or `!inbox` on the ZX;
   launch `mentions`, then `private`, then `burst`. Check PONG reports, responsive
   keys/BREAK, one stored copy per eligible channel mention, rotating globe and
   clean screen restoration. A server cannot determine which overlay is open.
2. **Sparse friends:** `!friend alice`, `!friend bob`, `!friend alice`, then
   `/join #test`. The initial NAMES includes bob; confirm the join notification.
3. **Mention semantics:** repeat `mentions --count 8` in active and inactive
   channels with themes 1–4. Only the normal mention and mentioned ACTION should
   notify/capture for a nickname absent from the other bodies. With nick `act` or
   `version`, CTCP tags alone must not alert. Private messages are not Inbox items.
4. **Pressure:** start at `--rate 1000`, then 10000, then 0; increase `--count`
   and `--pad`. Compare deadlines and unanswered tokens; stop promptly via control.
   Repeat with `--fragment 1` for stream parsing. A paused/NMI client may need a
   longer settle period; a five-second blocked send deliberately ends incomplete.
5. **Spectranext silence:** keep ABOUT open while a paced run lasts over three
   minutes; use `--timeout 300` and `wait --timeout 310`. Inspect `status`'s PING
   command count. Extra client keepalives are evidence to investigate, not an
   automatic failure: the lab replies to them normally.

Visual, SD, sprite/Layer 2, physical FIFO/backpressure and stack behavior remain
**HW PENDING** until exercised on the corresponding hardware. The existing linked
CPU tests provide the separate parser/rendering/ABI evidence.

## Self-test

```powershell
& 'C:/Program Files/Python311/python.exe' tools/test_irc_lab.py
```

Loopback clients exercise all scenarios, fragmented registration/output, startup
MOTD/JOIN, control validation, keepalive replies and report persistence. Negative
controls omit, corrupt or duplicate PONGs, stop between fragments, exceed a
deadline, stop reading and disconnect. Reconnection is checked after an interrupted
fragment. No Z80 build or physical hardware is needed for these host-tool tests.
