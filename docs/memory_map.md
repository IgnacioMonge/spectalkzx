# Memory map

One map per configuration. The constants live in `include/memory_map.inc`
(ASM) and `include/memory_map.h` (C); `tools/test_memory_map.py` checks that
both agree and that the regions below do not overlap, and
`tools/check_memory_layout.py` reads the same constants to check that each
build's linker map places the fixed buffers there. Behaviour contracts stay in
`ARCHITECTURE.md`, `docs/overlay_map.md` and `docs/inbox.md`; this page owns
addresses, banks and pages.

Classic has two dedicated builds: Classic 48K (`PLATFORM=classic48`, with
`PLATFORM=classic` as an alias, requiring a divMMC with at least 128 KiB of
RAM) and Classic 128K (`PLATFORM=classic128`, using 128K `$7FFD` banks without
divMMC RAM). Each bank probe is defensive. On compatible hardware, a failed
catalog read or a lost bank signature is a resource failure.

## 1. Common to every target

| Region | Bank/page | Address | Size | Owner (file:symbol) | Filled when | If it fails |
|---|---|---|---|---|---|---|
| Printer buffer: input cache | main RAM | `$5B00..$5B7F` | 128 B | `_input_cache_char` (`80_ui_runtime.asm`) | every input redraw | invalidated after any reuse |
| Printer buffer: 128K bounce / Spectranext XFS state | main RAM | `$5B80..$5BBF` (`MM_OVL_BOUNCE`) | 64 B | `asm/overlay_loader.asm:OVL_BOUNCE` | each 64-byte bank chunk (Classic 128K) | — |
| Printer buffer: transient scratch | main RAM | `$5BC0..$5BFF` | 64 B | render/BPE/parser | per call | — |
| ROM system variables, block A (Classic) | main RAM | `$5C0B..$5C39` (`MM_SYSVAR_A`: DEFADD..PIP) | 47 B | `00_preamble.asm:_names_friend_buf` | each NAMES batch | friend notification text garbled |
| ROM system variables, block B (Classic) | main RAM | `$5C7B..$5CAF` (`MM_SYSVAR_B`: UDG..MEMBOT) | 53 B (40 used) | `50_main_output.asm:cat_buf` | each catalog string, within one print | — |
| CHANS workspace | main RAM | `$5CB6..$5DB5` (`MM_LINE_BUFFER`, `MM_TEMP_INPUT`) | 2 × 128 B | `80_ui_runtime.asm:_line_buffer`, `_temp_input` | input editing | — |
| Renderer row cache (Classic) | main RAM | `$5DB6..$5DBA` (`MM_CLASSIC_ROW_CACHE`) | 5 B | `00_preamble.asm`: `cache_scr_base`, `cache_atr_base`, `cache_row_y` | row lookup, invalidated at startup | a stale hit can put pixels or colours on the wrong row |
| Resident code, data, BSS | main RAM | `$5DC0` (`ZORG` 24000) .. BSS end | build-dependent | linker | load | default build warns below 128 B free to `$F500` and fails below 96 B |
| RX ring / Classic overlay slot | main RAM | `$F500..$FCFF` (`MM_RING_BASE`, `MM_RING_SIZE`) | 2048 B | `00_preamble.asm:_ring_buffer` | UART/socket RX; Classic overlay loads | ring loss discards to the next LF |
| Ignore list | main RAM | `$FD00..$FD4F` (`MM_IGNORE_BASE`) | 80 B | `00_preamble.asm:_ignore_list` | config load, `/ignore` | — |
| User mode | main RAM | `$FD50..$FD55` (`MM_USER_MODE`) | 6 B | `00_preamble.asm:_user_mode` | registration | — |
| Stack | main RAM | `$FD58..$FF57` | 512 B | CRT (`STACK_SIZE`) | always | — |
| Fixed data (friends, away text) | main RAM (UDG area) | `$FF58..$FFF1` | 154 B | `80_ui_runtime.asm` | config load | — |

The screen (`$4000..$5AFF`) also hosts the Classic startup-only SPCTLK9 at
`$4000` (`MM_SPCTLK9_BASE`) before `init_screen()` clears it.

On Spectranext, the persistent Printer tail holds theme attributes at
`$5B94..$5BA7` and the 22-byte last-PM nick at `$5BA8..$5BBD`.
On native Next and Spectranext the renderer row cache lives in resident BSS.

Classic keeps four 25-byte theme records in main RAM. The DAT tags byte 20
of each record with `$40..$43`. Selecting a theme swaps its record into the
first slot. `theme_attrs` aliases its first 20 bytes and the badge uses byte 21.
The Classic theme command waits for queued IRC and any partial line before
loading either overlay into `$F500`. During the redraw the UART driver leaves
incoming bytes on the flow-controlled interface until the ring is free again.

## 2. Classic 48K (`PLATFORM=classic48` / `classic`), divMMC RAM

Port `$E3` maps divMMC bank *n* at `$2000..$3FFF` with value `$80 | n`
(CONMEM). Classic 48K omits 128K `$7FFD` paging (`_ovl_bank_ok`). First,
`SPCTLK10` entry 1 (`inbox_init`, `overlay_exec(9, 1)`) calls `_dmc_bank_init`
to claim banks 11–15 (`_dmc_bank_ok` bit 0). Next, `config_load()`
(`SPCTLK9` entry 0, `overlay_exec(8, 0)`) runs `preload_classic` before
`_config_load`: it probes extended banks 16–31 (`dmc_extended_init` ->
`_dmc_extended`), and on 128 KiB boards (`!_dmc_extended`) calls
`_dmc_wire_init` (NMI-degradable banks 5–10 -> `_dmc_bank_ok` bit 2), then
preloads overlays and DAT before screen initialization.

| Region | Bank/page | Address | Size | Owner (file:symbol) | Filled when | If it fails |
|---|---|---|---|---|---|---|
| Overlay ids 0–2 | divMMC 11 (`MM_DMC_PORT_OVL_A`) | `$2000/$2800/$3000` (`MM_DMC_WINDOW_HI`) | 3 × 2 KiB | `overlay_loader.asm:ovl_dmc_slots` | `SPCTLK9` entry 0 at startup (before `_config_load`), then on demand after a cache miss | fetch falls back to SD; store leaves the id SD-only |
| Overlay ids 3–5 | divMMC 14 (`MM_DMC_PORT_OVL_B`) | `$2000/$2800/$3000` | 3 × 2 KiB | same | same | same |
| Overlay ids 6, 7, 9 | divMMC 15 (`MM_DMC_PORT_DATA`) | `$2000/$2800/$3000` | 3 × 2 KiB | same | same | same |
| Inbox rows | divMMC 15 | `$3800..$3B4C` (`MM_DMC_INBOX_HI`, `MM_INBOX_SIZE`) | 845 B | `src/inbox_storage.c:inbox_transfer` via `ovl_bank_fetch/store` | each captured mention | Inbox reports an error |
| Server log rows | divMMC 11 (`MM_DMC_PORT_SRVLOG`) | `$3800..$3B4C` (`MM_DMC_INBOX_HI`, `MM_INBOX_SIZE`) | 845 B | `src/inbox_storage.c:inbox_transfer` (`inbox_sel = MM_SRVLOG_SEL`) | each unsolicited server line off window 0 | falls back to live print |
| Message catalog | divMMC 14 (`MM_DMC_PORT_CAT`) | `$3800..$3DB7` (`MM_DMC_CAT_HI`, `MM_DMC_CAT_SIZE`): DAT offset o at `$3600 + o` | 1464 B | `overlay_entry11.asm:cat_cache_fill`; read by `50_main_output.asm:cat_fetch` | startup (`SPCTLK11` entry 4), after `config_load()` and before screen initialization; sets bit 1 of `_dmc_bank_ok` | catalog entries print empty. The disconnect and retry questions, timeout and startup-retry feedback stay resident |
| Command tables | divMMC 13 (`MM_DMC_PORT_CMD`) | `$3800..` (`MM_DMC_CMD_HI`): the DAT pages from `cmd_dat_base & $FF00`, `_cmd_dat_chunks` × 488 B (976 B today) | ≤ 1504 B | `overlay_entry11.asm:cat_cache_fill`; read by `50_main_output.asm:cmd_page_fetch` | startup, with the catalog (same bit 1) | pages come from `SPECTALK.DAT` on the SD |
| Signature `IBXZ` | every claimed bank | `$3DE0..$3DE3` (`MM_DMC_SIG_ADDR`, `MM_DMC_SIG0/1`) | 4 B | `divmmc_ram.asm:dmc_claim_range` | startup | copy makes up to 8 attempts, then gives up |
| esxDOS NMI area | every claimed bank | `$3DF0..$3DFF` (`MM_DMC_RESERVED`), bank number at `$3DF9` (`MM_DMC_NMI_BANK`) | 16 B | esxDOS 0.8.9 | startup writes `$3DF9` only | — |
| Wire frames (128 KiB, NMI-degradable) | divMMC 5–9 (`MM_DMC_PORT_WIRE_STD` .. `+ 4`) | `$2000 + (n % 10) * 608` | 48 × 608 B | `overlay_entry11.asm:cat_cache_fill`, `wire_about_core.asm` | startup (`_dmc_wire_init` in `SPCTLK9` + `SPCTLK11` entry 4) | signature lost (e.g. esxDOS NMI): clears bit 2 of `_dmc_bank_ok`, wire ABOUT streams from SD |
| `SPCTLK11` (`id 10`, 128 KiB, NMI-degradable) | divMMC 10 (`MM_DMC_PORT_OVL11`) | `$3000..$37FF` | ≤ 2 KiB | `overlay_loader.asm:ovl_bank_slot` | startup (`SPCTLK9` entry 0) | signature lost: reloads `SPCTLK11` from SD and retires slot (`$8000`) |

A failed overlay fetch clears its cached length before the SD read. A successful
store publishes the replacement length. After eight failed store attempts the
loader marks that slot SD-only (`$8000`). Restarting clears the marker.

Photo ABOUT (`SPCTLK2`) reads compact packets directly from the virtual DAT when
`_dat_ram` is nonzero or from `SPECTALK.DAT` on SD, without lazily copying
photo packets into bank 12/13.

On a 128 KiB divMMC, `SPCTLK9` entry 0 (before `_config_load`) preloads all ten
runtime overlays (ids 0–7, 9 in banks 11/14/15 and, when `_dmc_wire_init` claims
banks 5–10, `SPCTLK11` in bank 10) and loads the non-wire DAT ranges into the
lower 6 KiB of banks 12/13 and the available tails in banks 11–15 using
`dmc_partial_map` (`_dat_ram = 3`). If `_dmc_wire_init` claimed banks 5–10 (bit 2
of `_dmc_bank_ok`), `SPCTLK11` entry 4 expands all 48 wire frames into banks 5–9;
an NMI overwrites banks 5–10, after which signature checks fall back cleanly to
SD streaming while keeping the partial DAT and all banks 11–15 caches intact.

On a divMMC with 256 KiB or more, a reversible marker test checks every
candidate against lower banks before writing any signatures. A bank-shadow
check then qualifies banks 16–31 (leaving banks 5–10 untouched). `SPCTLK9`
entry 0 (before `_config_load`) copies the complete DAT in 4 KiB pages at
`$2000..$2FFF` in banks 16–26 (`_dat_ram = 2`) and preloads `SPCTLK11` in bank
16 at `$3000..$37FF` alongside ids 0–7, 9. `SPCTLK11` entry 4 expands the 48
wire frames in banks 27–31, ten 608-byte slots per bank. All writes end below the
signatures. The DAT read path retries a failed copy from the original SD offset
and reports the actual count.

Bank 3 belongs to esxDOS; bank 4 is altered by the esxDOS NMI browser.
Entering the NMI copies main RAM `$4000..$FFFF` into banks 5–10, signature
bytes included, on 48K and 128K alike (`work/bank137-20261115/verification.md`,
hardware). The bank probe only reads these lower banks while checking for aliases.

## 3. Classic 48K defensive bank probe

`_dmc_bank_init`, called by `SPCTLK10` entry 1, snapshots one marker byte per bank. For each candidate from 15 down
to 11, it inverts that bank’s byte, verifies it, compares every lower bank
with the snapshot and restores the candidate. A 32/64 KiB wrap or an alias
within the cache banks fails the claim before signatures are written. After
the alias checks, all five banks must retain `IBXZ` and their own bank number
at `$3DF9`. If either check fails, `_dmc_bank_ok` stays zero. Every overlay load then reads `SPECTALK.OVL`, the Inbox lives in
`/SYS/SPTINBOX.DAT`, ABOUT streams Earth from `SPECTALK.DAT`, each command
lookup reads its pages from `SPECTALK.DAT` and message-catalog strings print
empty. The six essential texts remain readable from main RAM. Main RAM follows section 1.

## 4. Classic 128K (`PLATFORM=classic128`; +2, +2A, +3 and compatibles)

Port `$7FFD` values; `crt_init` proves banks 4 and 6 and sets `_ovl_bank_ok`.
Copies go through the 64-byte bounce at `$5B80` with SP moved there; only
`ovl_bank_ldir` (`code_home`, below `$C000`) runs while a bank is paged.
divMMC RAM is not used on these machines.

| Region | Bank/page | Address | Size | Owner (file:symbol) | Filled when | If it fails |
|---|---|---|---|---|---|---|
| Overlay ids 0–7 | bank 4 (`MM_128_PORT_OVL`) | `$C000 + id * 2048` (`MM_128_SLOT_HI`) | 8 × 2 KiB | `overlay_loader.asm:ovl_bank_slot` | startup preload (SPCTLK9), else first SD load of each id | — (cannot fail once proven) |
| Inbox rows | bank 6 (`MM_128_PORT_DATA`) | `$C000..$C34C` (`MM_128_INBOX_HI`) | 845 B | `src/inbox_storage.c:inbox_seek` | each captured mention | — |
| Server log rows | bank 6 (`MM_128_PORT_DATA`) | `$C400..$C74C` (`MM_128_SRVLOG_HI`) | 845 B | `src/inbox_storage.c:inbox_seek` (`inbox_sel = MM_SRVLOG_SEL`) | each unsolicited server line off window 0 | — |
| Overlay id 9 (SPCTLK10) | bank 6 | `$C800..$CFFF` | 2 KiB | `ovl_bank_slot` | startup preload, else first SD load | — |
| Overlay id 10 (`SPCTLK11`) | bank 6 | `$D000..$D7FF` | ≤ 2 KiB | `ovl_bank_slot` | startup (`_dat_ram == 1`) | if `_dat_ram == 0`, reloads from SD |
| `SPECTALK.DAT` | banks 1, 3, 7 (`MM_128_PORT_DAT0/1/2`) | offset o at `$C000 + (o & $3FFF)` of bank 1, 3 or 7 for o >> 14 | under 48 KiB | `overlay_entry9.asm:pre_run`; reads `60_protocol_storage.asm:dat_ram_read` | startup, inside `SPCTLK9` entry 0 before `_config_load` | `_dat_ram` 0: the DAT stays on the SD, message-catalog strings print empty and command lookups read their pages from the SD; `tools/bpe_build.py` keeps the DAT under 48 KiB |
| Wire frames | DAT banks 3 and 7 in the current layout | 48 generated slots of 608 B, each within one 16 KiB bank | 29,184 B | SPCTLK11, startup heading | startup after DAT preload | incompatible DAT size or insufficient slots keeps bounded RAM decoding |
| Normal paging | ROM 1 (ROM 3 on +2A/+3), bank 0 | — | — | `MM_128_PORT_NORMAL` | always restored | — |

Free: `$C34D..$C3FF`, `$C74D..$C7FF` and `$D800..$FFFF` of bank 6 and unused bytes of bank 7 after reserving the wire frames. Banks 1, 3 and 7 kept their contents across file I/O and NMI on
a 128K (`work/bank137-20261115/verification.md`), and the preload of
`SPECTALK.DAT` into them ran correctly on a +3 and a grey +2
(`work/preload-128k-20261115/verification.md`). Bank 5 is the screen and bank 2 is fixed at `$8000`.

Classic startup and `!init` use SPCTLK8 for ESP setup. Its private UART reader keeps incoming bytes away from the overlay code in the RX ring. The result is saved before the resident wrapper clears the RX buffers. On Classic 48K, `SPCTLK11` entry 4 copies the message catalog and command pages to divMMC RAM (`cat_cache_fill`); on Classic 128K both are read from the DAT in banks 1/3/7. Each command record holds its name, optional alias, one validation byte and the two-byte action. The two chains occupy fourteen 40-byte pages. Ship TAP, OVL and DAT from the same build.

Classic SPCTLK11 reconstructs one wire frame at `$FAA0..$FCFF`, sharing
space with startup-only code and strings. Calling a
startup entry reloads its code from the atlas. On a 48K with a 128 KiB divMMC, wire ABOUT
reads the indexed mask and patch for the current frame from SD and decodes
them in this workspace when NMI has overwritten banks 5–10. The partial DAT and overlay slots remain available. On a 128K the startup heading (`SPCTLK11` entry 4) expands
all 48 frames into DAT banks 3 and 7 (`wire_bank_slot128`). It writes the first frames above the DAT and the rest over
already consumed patch bytes. The masks, alternate font and help remain
readable. Subsequent openings use a ready flag in the high byte of the
unused atlas-id-8 length. Spectranext streams the 608-byte frames into its private
overlay workspace.

## 5. Native Next

| Region | Bank/page | Address | Size | Owner (file:symbol) | Filled when | If it fails |
|---|---|---|---|---|---|---|
| Overlays SPCTLK1–8 | pages 16–23 (`MM_NEXT_OVL_PAGE`) | MMU1 `$2000` (`MM_NEXT_MMU1_REG`) | 8 KiB each | `asm/next_overlay_loader.asm` | NEX load | — |
| Embedded DAT | pages 24–27 (`MM_NEXT_DAT_PAGE`) | MMU0 `$0000` (`MM_NEXT_MMU0_REG`) | ≤ 32766 B | `asm/next_data.asm` | NEX load | — |
| Earth sprite frames | pages 28–59 (banks 14–29, `MM_NEXT_EARTH_PAGE`; frame table in page 30, `MM_NEXT_EARTH_TABLE_PAGE`) | MMU0 `$0000` | 32 × 8 KiB | SPCTLK2 entry 3 | startup, from the compressed NEX banks | — |
| Layer 2 banner (theme 1, Next) | banks 30–34 (pages 60–69, `MM_NEXT_BANNER_BANK`) | Layer 2 640×256×4, column-major; only bytes 32–48 of columns 32–287 are set (row 48: rainbow separator) | 5 × 16 KiB | `tools/next_banner.py`; enabled by SPCTLK1 `banner_render_ovl` | NEX load | — |
| Wire Earth data | page heads 53–57 (`MM_NEXT_WIRE_PAGE`), offsets below 6400 | MMU0 `$0000` | 30,450 B in existing Earth pages | `next_earth.py:pack_wireframe` | startup expansion | build rejects overlap |
| Wire reconstruction | page 75, offsets 6400–7199 (`MM_NEXT_WIRE_BUFFER`) | MMU2 `$5900..$5C1F` | 800 B in existing page | SPCTLK2 | ABOUT ticks | — |
| Layer 2 starfield | banks 38–40 (`MM_NEXT_STARFIELD_BANK`) | MMU2 `$4000` while unpacked (`MM_NEXT_MMU2_REG`) | 3 × 16 KiB | SPCTLK2 | each ABOUT open | — |
| Earth reconstruction | page 75 (`MM_NEXT_EARTH_BUFFER_PAGE`) | MMU2 `$4000` | 8 KiB | SPCTLK2 | staging during startup expansion, frame reconstruction during ABOUT | — |
| SPCTLK9/10 | pages 82/83 (bank 41, `MM_NEXT_OVL_PAGE_HI`) | MMU1 `$2000` | 8 KiB each | NEX packer | NEX load | — |
| Inbox rows | page 84 (`MM_NEXT_INBOX_PAGE`) | MMU1 `$2000..$234C` | 845 B | `asm/inbox_ram.asm` | each captured mention | — |
| Server log rows | page 84 (`MM_NEXT_INBOX_PAGE`) | MMU1 `$2800..$2B4C` (`MM_NEXT_SRVLOG_HI`) | 845 B | `asm/inbox_ram.asm` (`inbox_sel = MM_SRVLOG_SEL`) | each unsolicited server line off window 0 | — |

Each overlay page keeps its exact payload length at `$3FFE..$3FFF`.
`tools/gen_next_nex.py`, `tools/next_earth.py` and `tools/next_banner.py` place the NEX banks;
`tools/test_memory_map.py` checks that the `MM_NEXT_*` pages match them and
do not overlap.

## 6. Spectranext

| Region | Bank/page | Address | Size | Owner (file:symbol) | Filled when | If it fails |
|---|---|---|---|---|---|---|
| Atlas header + bootstrap | main RAM ring | `$F500..$F63F` | 64 + 256 B | `overlay/spxn_page_loader.asm` | cache miss | load fails |
| Staging slice | main RAM ring | `$F700..$F8FF` | 512 B | same | cache miss | load fails |
| Overlay work page | one SRAM page at Page B | `$2000..$2FFF` (`MM_SPXN_PAGE_B`) | 4 KiB (`MM_SPXN_PAGE_SIZE`) | `overlay_loader.asm:_spxn_work_page` | uncached overlay load | overlay load fails |
| SPCTLK1 cache | optional SRAM page | same Page B window | 4 KiB | `overlay_loader.asm:spxn_cache_help` | first valid load after Inbox reservation | use work page |
| SPCTLK5 cache | optional SRAM page | same Page B window | 4 KiB | `overlay_loader.asm:spxn_cache_config` | first valid load after Inbox reservation | use work page |
| Inbox page: SPCTLK10 copy (Inbox capture, split view controls) | own SRAM page | `$2000..$2BFF` | ≤ 3 KiB | `inbox_ram.asm:_inbox_ram_init` | startup | Inbox disabled; split view refused (`Split unavailable`); the server log page below is not reserved either (`inbox_ram.asm`: one refusal ends both reservations), so window 0 lines print live, cold messages print empty and each command lookup reads the DAT |
| Inbox rows | same page | `$2C00..$2F4C` (`MM_SPXN_INBOX_BUF`) | 845 B | `inbox_ram.asm` | each captured mention | — |
| Server log rows | own SRAM page (`_srvlog_page`) | `$2000..$234C` (`MM_SPXN_SRVLOG_BUF`) | 845 B | `inbox_ram.asm` (`inbox_sel = MM_SRVLOG_SEL`) | each unsolicited server line off window 0 | falls back to live print |
| Message catalog and command tables | same page (`_cat_page` once filled) | `$2400..$2BFF`: DAT offset o of `MM_SPXN_CAT_DAT`.. at `MM_SPXN_CAT_HI * 256 + o` | 2048 B (`MM_SPXN_CAT_SIZE`; DAT 557..2230 used today) | `overlay_entry8.asm:cat_cache_fill`; read by `50_main_output.asm:cat_fetch` | startup, after `inbox_init` | cold messages print empty, except the resident prompt, timeout and startup-retry texts (`tools/msg_catalog.py`); command pages come from `SPECTALK.DAT`. The copy has no signature: nothing detects a page changed after startup |
| Catalog fetch buffer | main RAM (BSS) | `cat_buf`, `_cat_page` | 40 + 1 B | `50_main_output.asm` | each catalog string or command page | — |

The active image is tracked by `_spxn_overlay_page` and its exact length. Work and Inbox reservations take priority over at most two optional cache pages (8 KiB). The process retains its reservations; an optional failure falls back without retrying on reconnect. Seven additional resident BSS bytes hold the work-page ID and two page/length records. The pinned SDK allocator uses IDs `$C1..$D9`; cache markers `0/$FF` are outside that range.

ROM entry points (`SPXN_PAGEIN`, `SPXN_PAGEOUT`, `SPXN_SET_PAGE_B`,
`SPXN_PUSH_PAGE_B`, `SPXN_POP_PAGE_B`, `SPXN_RESERVE_PAGE`) are in
`include/memory_map.inc`.

## Free space per configuration

| Configuration | Free and usable | Not usable |
|---|---|---|
| Classic 48K, divMMC 128 KiB | none reserved: the bank 11–15 tails hold the partial DAT (`dmc_partial_map`) and banks 5–10 the NMI-degradable wire frames and `SPCTLK11` | banks 0–3 (esxDOS), 4 (NMI browser); 5–10 are overwritten on NMI |
| Classic 128K | bank 6 `$C34D..$C3FF`, `$C74D..$C7FF` and `$D800..$FFFF`; unused bank 7 space outside the wire slots | divMMC RAM (not used by the 128K build) |
| Native Next | pages not listed above | — |
| Spectranext | further SRAM pages through `SPXN_RESERVE_PAGE`; Inbox page `$2F4D..$2FFF`; server log page `$234D..$23FF` and `$2C00..$2FFF` | — |

## Rules for adding content

- divMMC banks: keep persistent data in banks that survive the esxDOS 0.8.9
  NMI on hardware (11–15, plus 16–31 on a divMMC of 256 KiB or more; ZEsarUX
  wrongly keeps 5–10 intact). Banks 5–10 may hold only signature-checked
  copies that reload after an NMI. Store data only, keep code and stack in
  main RAM, and reserve `$3DF0..$3DFF` for esxDOS. The claimed range must
  pass `dmc_claim_range` before use, including signature and bank-number readback.
- Copy through `dmc_copy` (or `ovl_bank_fetch`/`ovl_bank_store`, which on the 48K build
  jump straight to `dmc_copy`) so NMI retries and the bank-number and signature checks
  apply.
- 128K: copy through the bounce; never leave a bank paged while code above
  `$C000`, BSS, the ring or the stack is needed.
- Change `include/memory_map.inc`, `include/memory_map.h`, this page and
  `tools/test_memory_map.py` together.
