# SpecTalkZX Architecture

## Working tree

| Location | Purpose |
|---|---|
| `src/`, `include/`, `asm/`, `overlay/` | Maintained C/ASM source and interfaces |
| `vendor/uartzx/` | Pinned Classic fast core, selected Next leaves and upstream MIT licence |
| `tools/`, `Makefile` | Generators, build and deterministic checks |
| `release/`, `images/`, `packaging/` | Maintained release inputs and packaging |
| `README.md`, `README{sp,fr,de,zh,ja,pl}.md`, `CHANGELOG.md` | User guide in seven languages (`tools/check_readme_i18n.py` keeps commands, links and anchors in step) and release history |
| `docs/overlay_map.md`, `docs/memory_map.md`, `specs/` | Overlay contracts, memory map per target and port/design specifications |
| `.mex/ROUTER.md`, `.mex/patterns/README.md` | Current handoff and technical lessons by subject |
| `work/` | Dated verification notes and trial evidence cited by the patterns and maps |
| `build/classic/`, `build/next/`, `build/spectranext/` | Last validated development artifacts and linker maps |

Start at `build/verification.md` for local artifacts and their measurements. These folders are ignored by Git and are not releases.
Normal builds retain their existing working-output paths; `make clean` removes
those temporary outputs without removing the saved per-target folders.
Retain one validated set per target; archive obsolete local evidence outside
the checkout instead of accumulating per-session directories.

## Build Shape

- Resident C builds as one SCU: `src/main_build.c` includes `irc_handlers.c`, `user_cmds.c`, `inbox.c`, the target's `net_*.c` and `clock_*.c`, then `spectalk.c`.
- Keep that order: `spectalk.c` owns globals and must stay last.
- `static` symbols are still visible across included modules; check the whole SCU before renaming or deleting.
- `make` runs the BPE pass before compile and restores source copies after compile. If a build is interrupted, run `make restore_bpe`: it replaces only files that still hold what the pass wrote, and a file edited since stops it before anything changes.
- DAT generation tracks `PLATFORM`, including when switching targets without cleaning. The shared startup block is 557 bytes: 309 packed font bytes (glyphs 32..134; 127..134 are `ñ Ñ á é í ó ú ¿`), 100 theme bytes and 148 BPE dictionary bytes (tokens `0x87`..`0xD0`). Native Next omits the Classic Earth block; generated logo/help offsets and embedded DAT bank count follow the resulting size. The 309-byte alternate font (`src/font_alt.bin`) sits just before the help text at `FONT_ALT_OFFSET`; with `font=bow` the cold config load copies it over the startup font after a full read, so RAM use is unchanged. `!font` uses the same loader (`src/font_load.c`) from SPCTLK10 (SPCTLK3 on Spectranext), with `overlay_slot` as scratch and offset 0 for the default font; the resident `cmd_font()` repaints the fixed rows.
- SPCTLK9 owns cold configuration load/apply on all targets. Classic executes this startup-only image at `$4000` before screen initialization, leaving the RX ring available for config input, and builds as two separate Classic targets: `PLATFORM=classic48` (with `PLATFORM=classic` as an alias, defining `SPECTALK_CLASSIC48`, divMMC RAM) and `PLATFORM=classic128` (`SPECTALK_CLASSIC128`, 128K `$7FFD` paging only), with `make classic48` and `make classic128` targets. `src/config_apply.c` remains the shared parser implementation.
- Normal builds use `MAX_ALLOCS_PER_NODE=200000`, the same SDCC allocation budget as `make release`; command-line overrides remain supported.
- Classic's `asm/divmmc_uart.asm` aliases the existing L-input fastcall entry directly to the vendored UartZX `uart_write_fast`, preserving E/HL/IX/IY/IFF while allowing AF/BC/D to change. A ready direct send takes 143 T-states without internal TX stack use. It shares `_uart_tx_failed` without another state byte; one state check precedes I/O and the first timeout tail-jumps to `_uart_tx_fail`. States 1 and 2 reject without I/O or repeated effects. The application retains startup waits, CTS setup, ring/ABOUT reception and the separate raw UDP sender.
- Native Next selects UartZX `next_core_try.inc`, `next_try_write.inc` and `next_flow.inc` at revision `fba3fcb` (HW PENDING). The L adapter shares `_uart_tx_failed` (0/1/2); temporary TX-full does not latch failure, and a single global 4096-attempt budget bounds each byte while servicing RX only with ring space. Every status read captures destructive errors; the distinct one-byte bitmap is transferred to application loss policy before clearing. FIFO recovery stops at empty and has a 1024-sample budget. A final newly captured error stays latched for the next recovery. Startup retains 115200 baud, ten frame waits and 512 reads. Board IDs 2/3 with core family 3.02 revision >=4 may negotiate session-only RTS/CTS; unknown boards/core families and definite ESP rejection retain no-flow fallback. An exact ESP OK and matching UART_CUR query precede FPGA enable. An ambiguous set requires verified no-flow restore or reset. The receive-only ready wait runs with TX fail-stop still active. This is a conservative tested-capability policy, not a claimed silicon minimum. See [integration and physical acceptance](docs/next-uartzx-integration.md).
- `make next` builds only the native Spectrum Next target and emits `build/SPECTALK.NEX`; it does not build Classic.
- Overlays are separate links against generated resident addresses from `tools/gen_overlay_defs.py`; `overlay/overlay_api.h` is their ABI surface.

## Resident Vs Overlay

- Split controls and header drawing never borrow the receive ring or the partial line, so IRC retains both during focus changes, toggles and pane refills. They are resident on Classic and native Next. Spectranext assembles the same source (`asm/spectalk_asm/45_split_view.asm`, through `overlay/split_ovl.asm`) into SPCTLK10 entries 5–8 and runs them from the private copy in the Inbox page (stubs in `asm/inbox_ram.asm`); `_pane_select_current`, `_split_replacement`, `split_next` and `split_slot_ptr` stay resident. No caller is inside an overlay, so the page switch needs no nesting. Without the Inbox page a toggle prints `Split unavailable` and split view stays off. A focused channel close preserves the draft until the replacement header is visible.
- Resident owns the main loop, UART/ring receive, IRC parser, command lookup, hot rendering, config state, and compact recipes for cold commands. Every target keeps the `!`/`/` name and action tables in `SPECTALK.DAT` (`tools/cmd_table.py`) and its cold messages there as catalog references (`tools/msg_catalog.py`). Spectranext reads both from a copy in the free tail of the server log SRAM page (`_cat_page`, filled by SPCTLK8 entry 5 at startup); without it cold messages print empty and command pages come from the DAT, because printing must never bind a file (`_spxn_xfs_use_keep` closes the active one) while a command lookup may. Classic and Spectranext keep the two yes/no questions, the timeout and the startup-retry feedback resident (`tools/msg_catalog.py`). A refused Inbox page ends the server log reservation too, so the Inbox, split view, the window 0 queue and that copy are lost together. The DAT carries handler addresses of its TAP on every target with a DAT: install both from one build; nothing checks the pair.
- On Classic, `overlay_exec(ovl_id, entry_id)` drains UART outside ABOUT, loads one `SPCTLK*.OVL` payload from `SPECTALK.OVL` into `_ring_buffer`, validates the entry pointer, discards overwritten RX ring bytes, then jumps to the entry. ABOUT has already consumed the queued ring and retains its separate partial line.
- Classic `resources_open()` opens `SPECTALK.OVL` and `SPECTALK.DAT` once at startup, while the launch directory is current, and keeps both esxDOS handles (`_ovl_keep`, `_dat_keep`) for the session: an NMI browser may leave another current directory, and the names are relative. `_ovl_open`/`_dat_open` bind and rewind; `_esx_fclose` leaves the two handles open. A missing file leaves its handle 0 and its loads fail until restart. Config, bookmarks and Inbox use absolute paths and real closes.
- Classic 128K (`PLATFORM=classic128`) uses 128K `$7FFD` paging only: `crt_init` proves banks 4 and 6 and payloads with atlas ids 0–7 and 9 are kept there after their first SD load (bank 4 for ids 0–7, bank 6 for id 9, `$C000 + (id & 7) * 2048`). Later loads of that id copy exactly its length back into `_ring_buffer` through a 64-byte bounce at `$5B80`, without esxDOS. Only `ovl_bank_ldir` in `code_home` (below `$C000`) runs while a bank is paged, with SP moved to `$5B80` so an NMI stacks into the input cache rather than a cached image. Unwritable or aliased banks keep the SD path without falling back to divMMC RAM.
- Classic 48K (`PLATFORM=classic48` / `classic`) uses divMMC RAM only and omits `$7FFD` paging (`classic_bank_probe_start`..`_end`, `ovl_bank_ldir`, `$5B80` bounce). At startup, `SPCTLK10` entry 1 (`_inbox_init`) calls `_dmc_bank_init`, which claims divMMC banks 11–15 through port `$E3`. Each candidate must retain a temporary marker without changing any lower bank, then pass signature and bank-number readback. Banks 5–10 hold only NMI-degradable, signature-checked copies (wire frames and `SPCTLK11` on a 128 KiB divMMC) because entering the esxDOS NMI copies main RAM there. Banks 11, 14 and 15 hold three 2 KiB images at `$2000/$2800/$3000` (`ovl_dmc_slots`: ids 0–2, 3–5 and 6/7/9), bank 15 also holds the Inbox rows at `$3800` and bank 11 the server-window log; every claimed bank gets a signature at `$3DE0` and the esxDOS 0.8.9 NMI bank number at `$3DF9`; `dmc_copy` moves data with a direct `LDIR` under DI, checks the signature and bank number after each copy, makes up to eight attempts when an NMI dropped the mapping and leaves with `OUT ($E3)` from RAM. A fetch that gives up falls back to the SD read; a store that gives up leaves the id SD-only. Addresses, banks and pages per target: `docs/memory_map.md`.
- Classic 128K startup preload: when banks 4 and 6 are proven and banks 1, 3 and 7 each keep their own marker (writable, no alias), SPCTLK9 entry 0 copies every cacheable overlay image to its bank 4/6 slot (plus `SPCTLK11` in bank 6 `$D000..$D7FF`) and then `SPECTALK.DAT` to banks 1/3/7 before `_config_load`, turning an 8-dot ring (one cell per SD block) with `loading...` in the bow font on rows 10–14. Blocks of up to 2048 bytes pass through `_ring_buffer` and `ovl_bank_store`; DAT offset o lands in bank 1, 3 or 7 (o >> 14) at `$C000 + (o & $3FFF)`, so the DAT must stay under 48 KiB. `_dat_ram = 1` and `_dat_len` then make the resident `_esx_fseek_set` and `_esx_fread` serve the kept DAT handle from those banks (`dat_ram_read`: `_dat_pos` is the file position, one `ovl_bank_fetch` per bank piece) with the bytes, counts and end of file the SD would give; other handles still reach esxDOS. A failing probe keeps the lazy overlay cache and the DAT on the SD; an F_READ error or a DAT of 48 KiB or more leaves `_dat_ram` 0 after the overlays are stored. The 48K divMMC preload is described below.
- On Spectranext, overlay misses read the 64-byte atlas header plus a 256-byte bootstrap into `_ring_buffer` (an atlas whose first payload starts inside that bootstrap, as on Classic and native Next, fails the load), then stage the payload through the 512-byte slice at `_ring_buffer+512` into Page B SRAM (`$2000`). One reusable work page remains the fallback. After Inbox has reserved its private page, SPCTLK1 and SPCTLK5 may each reserve one additional 4K cache page. Complete validated images retain their exact lengths; hits map them without atlas reads or payload copies. Failed optional reservations stay on the work path. Reservations last for the process. `_overlay_slot` still aliases `rx_line`; hits preserve queued ring bytes but retain the partial-line resynchronization contract. The resident trampoline maps the active page only while executing an entry.
- Spectranext opens DAT and OVL on the inherited source mount before `/CFG` selects local slot 0. The process owns both descriptors for its lifetime; logical opens bind and rewind, and logical closes detach. HTTPS downloads occur at those two startup opens. Local configuration/bookmark path operations retain the existing slot-0 policy.
- On native Spectrum Next, the NEX holds each overlay in its own 8K page. `overlay_exec()` maps pages 16..23 and 82/83 directly at MMU1 (`$2000`) with no SD read or ring-buffer copy; the final two bytes of each page hold the exact compiled payload length used to reject entry pointers into padding. `SPCTLK2` retains its 512-byte page-tail reservation (`$3DFE..$3FFD`); the colour globe no longer uses it for packets.
- `overlay_call(entry_id)` calls another entry in the already-loaded overlay. Classic executes it from `_ring_buffer`; Spectranext remaps the current Page B SRAM image; native Next remaps the last MMU1 page.
- `overlay_call_timed(entry_id)` is the ABOUT-only variant. Classic enables IM1 during the entry; both paged targets keep overlay execution under DI and `frame_wait()` briefly restores ROM for each interrupt. Native Next overlay and embedded-DAT trampolines always return with the mainline DI contract intact.
- Do not load another overlay from an overlay; it replaces the active execution image.
- `OVERLAY_TRANSITION` silences output without owning a loaded image. ABOUT uses
  it while processing queued lines; manual NAMES uses it only around unrelated
  session handlers. NAMES data/end handlers retain their normal presentation.

## STOA Overlay Atlas

- `SPECTALK.OVL` is a variable-length STOA atlas with eleven payloads on Classic/Spectranext and ten on native Next.
- Header: magic `STOA`, version `1`, overlay count, header length, then `<offset,size>` pairs.
- Classic overlays link under 2048 bytes at `_ring_buffer`, except the startup-only SPCTLK9 at `$4000`. Spectranext overlays link under 4096 bytes at `$2000`; its atlas has a fixed 256-byte bootstrap immediately after the 64-byte header. Native Next overlays link under 8190 bytes at `$2000`; the NEX packer expands the atlas into one page per overlay and reserves `$3FFE..$3FFF` for its payload length.
- Keep `SpecTalkZX.tap`, `SPECTALK.OVL`, and `SPECTALK.DAT` from the same build on SD card.
- Native Next uses only `SPECTALK.NEX`; its DAT bytes are embedded behind a two-byte generated length header in pages 24..27.
- Native Next SPCTLK2 entry 3 expands the NEX artwork into pages 28..59 (banks 14..29) before networking starts. The packer stores independent ZX0 page streams in seven 16 KiB banks. Startup stages each stream in page 75 and reconstructs pages in descending order. The original SKIP/COPY codec encodes all 48 RGB333 frames, including wrap; page 30 contains their (page,u16 offset) table. Page 28 holds initial frame 47 and the shared sprite palette. ABOUT reconstructs 6400 bytes in runtime-only page 75, alternating 8-bit sprite patterns 0..24 / 25..49. The 176x24 logo retains sprites 25..46, 4-bit patterns 100..121 and palette entries 80..95 in page-tail storage. MMU0/MMU2 and CPU speed are restored after DI uploads. Close clears sprite attributes and restores video controls. No resident BSS is added. Themes 2/4 instead reconstruct 800-byte monochrome frames in the unused end of page 75 and stream bits directly to transparent/line sprite indices through a 64-byte lookup table in the overlay, avoiding a 6400-byte intermediate RAM copy. Their initial frame, table and deltas occupy only unused heads of pages 53–57; the bank count and colour assets for themes 1/3 remain unchanged.

- In themes 1 and 3, the oval starfield is stored in globe-page tails 31..58 (seven scanlines per page, three in the last) and copied once per ABOUT open into Layer 2 banks 38..40, which are omitted from the NEX. The copy restores MMU0/MMU2 under DI. The static screen appears behind the sprites and above ULA; only (8,24)..(247,103) contains nontransparent pixels. Its second RGB333 palette occupies page 30 offset 6400. ABOUT saves/restores Layer 2 bank, mode, scroll, clip coordinates/index, access/visibility and global transparency. No resident allocation or per-frame background copy.
- Themes 2 and 4 hide Layer 2 while ABOUT is visible, showing the ULA paper
  through and around the globe. Opening skips the starfield upload; closing
  restores the saved Layer 2 access byte. The sprite palette still gives
  Terminal green lines and Alto black lines with an inverted-grey wordmark.
  Stars use the original palette. In the starfield themes, palette index zero
  uses reserved RGB332 key `$E2` for Layer 2 transparency.
- Native Next theme 1 (`Next`): SPCTLK1 `next_banner_l2` shows the Layer 2
  640x256x4 banner from banks 30..34, clipped to ULA rows 0..1, and loads a
  14-byte frame-restarting Copper list (`tools/next_banner.py`, which also draws
  the two Ikkle-4 text lines and `VERSION` over the PNG). The Copper writes
  NextREG `$70` (Layer 2 palette offset: rainbow divider on line 16) and `$4A`
  (fallback colour: flat deep blue input rows, seen through ULA paper 1, which
  is set to the global transparency colour). The connection indicator is
  sprite 127 with 4-bit patterns 122..126 (`tools/next_indicator.py`), drawn by
  resident `next_ind_draw`; `_fatal_msg` hides it. ABOUT hides the indicator,
  rewrites the Copper tail from `NEXT_COPPER_TAIL` for its starfield and, on
  close, restores paper 1, the 10-byte main Copper tail and the indicator.
  Themes 2..4 stop the Copper and restore ULA paper 1.

## Overlay Map

- `SPCTLK1`: help, banner, `/theme` message (entries 0..2). Classic/Spectranext
  theme 1 draws the ULA wordmark of `release/ula_banner.txt` (112x17, y=1..15
  packed by `tools/next_banner.py --ula-header`); "talk" starts on the cell
  edge x=64 for the white/cyan split. Row 16 is the y=16 rule with the `p`
  descender notch, `BANNER_RULE_NOTCH` at 0x4041: the banner and the resident
  `switcher_close()` restore it after each rule repaint. Two Ikkle-4 caption
  rows start at x=112; the overlay moves the first down to y=4..7. Native
  Next takes the same shape from `banner_512x16.png`, its tip in rainbow
  palette index 15.
- `SPCTLK11` (Classic/Spectranext): line-only ABOUT for themes 2/4, selected by a tail-call from SPCTLK2 entry 0 on Classic without resident routing code. Spectranext selects directly in `sys_about()` (16 resident code bytes) to avoid nested ROM mapping. Each tick presents the prepared 608-byte frame and fetches the next one. Classic caches the decoded frames in banked RAM. Its frame buffer reuses startup code in the reloaded overlay. Spectranext streams the frames from the DAT into its private work page. Green/black lines use the existing theme paper; no filled globe is added.
- `SPCTLK2`: ABOUT open/close and globe tick. Native Next uploads banked colour frames to hardware sprites. Classic/Spectranext Earth packets use private ABOUT storage, not `overlay_slot`. Their 647-byte trailing workspace is initialized at open and omitted from the stored payload, while retaining its linked addresses and full RAM limit. Ticks call the already loaded image.
- `SPCTLK3`: whats-new; on Classic/native Next it also owns bookmark apply/save/delete; on Spectranext it owns local settings and `!font`.
- `SPCTLK4`: status and config save; on Spectranext it also owns bookmark apply/save so the XFS replace-write helper is linked only once. That helper (`overlay/xfs_write_ovl.asm`) includes the driver's `esx_freplace`, `esx_fwrite` and `esx_commit`; `esx_funlink` (`overlay/xfs_unlink_ovl.asm`) is linked into `SPCTLK4` and `SPCTLK8`. The resident XFS adapter is the project aggregate `asm/spxn_xfs_resident.asm`: open, read, seek, close, mkdir, opendir and the kept-descriptor entries.
- `SPCTLK5`: config screen, RTC seed, `!tz rtc`, numeric `!tz`; native Next also owns ESP/flow initialization (entry 5) and the shared bus/ESP reset pulse it uses for bounded recovery (entry 4).
- `SPCTLK6`: raw UDP NTP fallback, channel switcher render, `/notice`, `/away`.
- `SPCTLK7`: cold local commands: ignore, pass, `/channels` (entry 2), autoaway, friend, `/id`, `/reply`, `/login` candidate capture (entry 7, also used by `send_private()`).
- `SPCTLK8`: bookmark selector render/rows/list/cursor; Spectranext also owns bookmark delete here.
- `SPCTLK9`: cold configuration load/apply (Classic startup screen RAM; paged targets use their normal overlay address).
- `SPCTLK10`: local settings (entry 3; SPCTLK3 on Spectranext), temporary inbox initialization and single-screen view, and server-window log replay (entry 4, called from resident `idle_poll()` via `srvlog_replay()`); both paged targets also execute inbox/log capture here (Spectranext keeps a private startup copy), while Classic keeps capture resident. On Spectranext entries 5–8 are the split view controls, run only from that private copy. See `docs/inbox.md`.

## Memory Map And Aliases

Addresses, banks and pages per target, free space and the rules for adding
content live in `docs/memory_map.md`; the constants are in
`include/memory_map.inc` / `include/memory_map.h`. This section keeps the
ownership and aliasing contracts.

- The temporary inbox stores only the complete notices that fit thirteen 64-character rows (845 bytes including line markers). Native Next uses data page 84, outside the NEX banks and not allocated through NextZXOS; Spectranext allocates one extra SRAM page through the ROM allocator. Both copiers restore the previous mapping. Existing overlays, DAT, Earth and Layer 2 keep their pages. Classic 128K (`PLATFORM=classic128`) uses bank 6 offsets 0..844 when the 128K probe succeeds, below SPCTLK10's cached slot at offset 2048, and shares the overlay copier's 64-byte bounce/NMI protection. Classic 48K (`PLATFORM=classic48` / `classic`), once `SPCTLK10` claims divMMC banks, uses bank 15 at `$3800` through the same `ovl_bank_fetch`/`ovl_bank_store`. Without proven RAM on either target it retains the auxiliary SD file deleted at startup/disconnect. Unsolicited server-window lines reuse the same 845-byte circular log format selected by `inbox_sel` (`MM_SRVLOG_SEL = 4`): Classic 128K bank 6 `$C400..$C74C`, Classic 48K divMMC bank 11 `$3800..$3B4C`, native Next page 84 `$2800..$2B4C`, and a second reserved Spectranext SRAM page `$2000..$234C` (whose tail `$2400..$2BFF` holds the message catalog and command-table copy) (without touching the SD file or Inbox state/`INBOX_DIRTY`). See `docs/inbox.md`.

- `_ring_buffer = $F500..$FCFF` is 2048 bytes. Classic also uses it as the overlay execution area. Spectranext uses it only for the transient paging bootstrap and ROM-safe staging, then executes overlays from cartridge SRAM.
- Native Next leaves `_ring_buffer` available for RX and executes overlays at MMU1. Resident code starts at `$5DC0`, so MMU3 (`$6000`) is not a legal overlay slot.
- BSS must end before `$F500`; the Makefile fails if `__BSS_END_tail >= $F500` or the guard is too small.
- Classic bank copies leave bank 0 mapped for the ordinary half of each 64-byte bounce, using only one page-in/page-out for the other half. The paged kernel preserves HL' on the bank-0 stack, retains that SP in HL', and moves SP to `$5B80` until bank 0 is restored. The kernel returns carry clear; the chunk loop relies on that contract. No resident SP-save variable is needed; the paged path uses two more temporary main-stack bytes.
- Classic and native Next clear compiler and ASM BSS before loading DAT, including the UART failure latch and overlay state. Spectranext retains its driver-state clear through `_spxn_rom_held`.
- At Classic 48K startup, `SPCTLK10` entry 1 probes divMMC banks 11–15 (`_dmc_bank_init`), then `SPCTLK9` entry 0 runs `dmc_extended_init` (banks 16–31) and, on a 128 KiB divMMC (`!_dmc_extended`), `_dmc_wire_init` for NMI-degradable banks 5–10 (bit 2 of `_dmc_bank_ok`), before preloading all 10 runtime overlays and filling either the full extended DAT (`_dat_ram = 2` in banks 16–26, with `SPCTLK11` in bank 16) or the non-wire partial DAT (`_dat_ram = 3`, `dmc_partial_map`, with `SPCTLK11` in bank 10). After `config_load()`, `SPCTLK11` entry 4 copies catalog/command caches and expands all 48 wire frames into banks 27–31 (extended) or banks 5–9 (128 KiB). Because entering the esxDOS 0.8.9 NMI overwrites banks 5–10 with main RAM, signature checks fall back cleanly to SD streaming for wire ABOUT and `SPCTLK11` after an NMI while keeping the partial DAT and all banks 11–15 caches intact. Software seeks move the kept DAT handle's logical cursor, a failed transfer retries from SD, and the shared spinner advances across modules, DAT blocks and extended wire frames.
- Classic 128K (`PLATFORM=classic128`) uses banks 1/3/7 for its DAT (`_dat_ram = 1`). Startup (`SPCTLK11` entry 4) expands the 48 wire frames over consumed patches and space above the DAT. Photo ABOUT (`SPCTLK2`) streams packets from the virtual DAT or SD without lazily copying into bank 6.
- `_overlay_slot = _rx_line`; it is a 512-byte scratch buffer and is mutually exclusive with active IRC line receive.
- ABOUT's direct parser owns native Next RX even when a mention calls the Inbox
  overlay: the ordinary UART drain must leave subsequent bytes in the FIFO.
- Classic/Spectranext ABOUT drains queued lines before loading, leaves new bytes in the transport during the load, and preserves the partial IRC line and resynchronization flag through entry, failed loads and exit. The logo loads before the globe using its existing frame buffer on Classic or the ROM-safe ring staging area on Spectranext; it never borrows `rx_line`.
- Ordinary RX pumps leave reception to ABOUT's direct parser for its entire lifetime. On Classic this guard belongs in the bulk UART receiver: RTC polling calls it between animation entries, when `overlay_exec_active` is already clear but the ring still holds the globe's code and buffers. Spectranext's ordinary socket pump follows the same ownership rule.
- Before `!save` borrows `rx_line`, it processes queued lines on Classic and Spectranext. Native Next keeps its queue and only completes a partial line. A lost fragment resynchronizes at LF.
- Cold overlay exits use `overlay_rx_release()`, which preserves resynchronization. Classic and Spectranext cold loads discard overwritten ring bytes; Spectranext cache hits and native Next keep the queued ring bytes. `reset_rx_state()` is reserved for explicit session/transport resets.
- NAMES friend accumulation owns a separate 47-byte buffer; it must survive notifications arriving between `353` and `366`. Notification builders consume plain text before UTF-8 conversion, so their shared strings must stay outside BPE `SAFE_CONSTANTS`.
- High fixed RAM: `_ignore_list = $FD00..$FD4F`; stack reserve starts above the fixed area.
- The Printer buffer holds the invalidated input cache at `$5B00..$5B7F` and transient render/BPE/parser scratch at `$5BC0..$5BFF`. Classic uses `$5B80..$5BBF` for transient 128K overlay copies, with the input cache below it as the copy's NMI stack. Spectranext keeps XFS state at `$5B80..$5B93` and persistent theme/PM bytes at `$5B94..$5BBD`. Classic persistent notification/NAMES/PLF state belongs in compiler BSS.
- Spectranext aliases the XFS directory scratch to the disposable CHANS input workspace `$5CB6..$5DB5`, and fixes `user_mode[6]` at `$FD50..$FD55` between the ignore list and stack. The linker-map gate proves every target-only owner and the unchanged 2K ring/512B stack boundaries. A command handler must not read parser arguments in `temp_input` after starting an XFS directory transaction; `READDIR` may overwrite that half of the scratch. Current storage-writing handlers either ignore their arguments or consume them before I/O.
- `line_buffer` and `temp_input` occupy the CHANS workspace at `$5CB6..$5DB5`. On Classic the five-byte renderer row cache follows at `$5DB6..$5DBA`. On native Next and Spectranext it lives in resident BSS.

## Validation

- A full software ring marks the newest queued byte as a gap. Earlier complete lines still reach the parser. At the gap, the parser discards the broken line through LF. Outside the parser the main loop sends a fallback PONG and retries an outstanding silence probe once.
- UART drains reserve a ring slot before reading the data port. A full ring leaves the byte in the UART: the Classic ZX-Uno-style UART holds one byte and raises RTS to the ESP CTS input, so the ESP waits and TCP backpressures the server; native Next keeps the byte in its hardware FIFO until an overflow flag triggers the discard above. Classic IRC uses the UartZX immediate writer. On BUSY, a pending byte can enter the ring when IRC owns it. An all-ones status from an undriven port skips the RX read. TX retries the same byte for up to 256 attempts. Direct UART sends leave RX to their callers. Classic reception depends on ESP CTS flow control (`AT+UART_CUR` fifth field 2 or 3). If the ESP init `AT` probe gets no `OK`, Classic sends `AT+UART_CUR=115200,8,1,0,2` (session only; flash `UART_DEF` is untouched) before reporting the failure, so the next attempt can pass.
- Native Next uses a bounded 255-byte resident drain (`DRAIN_NORMAL=0`) and
  polls RX throughout the resident main-loop frame wait. Its chat scroll copies
  each block with the zxnDMA (port `$6B`, continuous, 2-cycle ports): 36,116 T
  per scroll instead of 86,829, inside the FIFO budget without draining mid
  scroll. While more than 1 KB is queued and no key is held, one
  `process_irc_data` call parses up to 2 KB instead of 512 bytes, so the idle
  frame wait recurs less often during a burst. Classic and Spectranext keep the
  LDI scroll, the 32-byte drain and 512-byte budget; Classic overlays execute
  in the ring. At the main-loop boundary, Classic and Spectranext wait only
  when the low byte of FRAMES still equals `last_frames_lo`. A resident scroll
  can already have serviced IM1. Protocol and firmware delays wait explicitly
  on both targets. The ring capacity is 2048 bytes.
- Classic permits one additional deferred row after its normal parse-or-wrap
  service when more than 512 bytes remain queued, the connection is active,
  no modal/pagination/NAMES/channel selector owns the screen and no key is held.
  It drains RX between rows, keeps at most one parser call per outer pass and
  retains the pending row's ownership of `rx_line`. The extra row does not
  change the existing frame gate or the Next/Spectranext schedulers.
- Native Next also resumes deferred chat inside that single parser call. With
  more than 512 queued bytes and no held key, at most four wrapped rows share
  the existing line/byte budgets per main-loop pass. A pending row owns
  `rx_line` until its wrap finishes; parsing cannot reuse it earlier. Low
  backlog or held keys keep the previous one-step cadence. The outer frame
  wait and existing pre-scroll/post-row UART service points are unchanged.
- Native Next UART status reads share one error-aware helper. Framing/overflow/break/error-marker conditions drain the hardware FIFO in one bounded pass and append a NUL gap marker when the ring owns RX. Complete lines already queued survive; the parser drops the line holding the marker and resumes after the next LF. The separate `next_uart_gap` latch invalidates raw UDP responses and signals the direct ABOUT parser; it never mutes later UART reads. ABOUT faults leave no ring marker. Reset clears the latch, raw UDP clears it at transaction start, and ABOUT clears an old ring-owned latch after draining queued lines before taking direct ownership.
- Classic overlay entry/return trampolines prevent RX producers from overwriting executing ring code, including cold output that scrolls with no modal UI. The guard costs one BSS byte and two stack bytes during an entry.
- Spectranext uses its ROM clock service; UART SNTP response parsing and fallback code are excluded from that resident.
- Classic DivTIESUS caches the successful cold PCF8563 input mask in the
  resident reader's AND operand. With `tz=rtc`, `classic_clock_tick()` reads
  seconds/minutes/hours once per serviced second, only on the last catch-up
  tick. Three bytes of the clock's existing transient `fmt_buf` hold the sample;
  RX, CHANS and overlay data are not reused. Numeric `!tz` clears the cached mask.
  Direct I2C never calls firmware or loads an overlay; UART drains bracket
  the transaction and the existing CTS backpressure remains in force.
  Valid BCD/VL samples replace wall HH:MM; failures keep the existing software
  minute phase. Uptime, cooldowns and software seconds are not reset. Numeric
  timezones and Classic RTCs found only through firmware retain software time.
- Native Next accumulates serviced FRAMES ticks in units of 1/64 frame. Its second threshold follows NextReg `$11`/`$03`/`$05` and core 3.x VGA/HDMI timing, including 60Hz and accelerated VGA modes. SNTP resets both accumulator bytes. FRAMES cannot recover interrupts masked for an entire frame.
- Normal native Next builds refresh `tz=rtc` once per serviced second, at most
  once per outer pass. The resident reader preserves IX/IY, DI and the pending
  mention's `pkt_txt`, invalidates the input cache, and commits only validated
  date/time results. It neither loads an overlay nor touches `rx_line`.
  `rtc_seconds` carries wall-clock phase separately from uptime and timers.
  Modal screens and a nonempty input line defer firmware reads; software
  advances the last RTC phase until the next successful read. Numeric timezones
  and other targets retain the existing clock path. `RTC_DIAG` retains its
  separate host-driven measurement path.
- The opt-in `RTC_DIAG=1` native Next build adds instrumentation in the existing
  embedded SPCTLK5 page and three resident state bytes. Its laboratory requests
  read NextZXOS RTC before parsing the completed IRC line, update only the wall
  clock, and leave the software timer phase independent. This measurement path
  is separate from normal autonomous RTC polling;
  protocol, scope and one-run instructions are in `docs/rtc-single-run.md`.
- IRC text commands match their complete name case-insensitively before dispatch; a matching two-character prefix is insufficient.
- Config save streams through the 512-byte overlay slot. Its autojoin field holds nine 21-character channel names plus separators. Bookmarks retain their 63-character field and store whole names. Spectranext commits and verifies a sibling `.NEW` in XFS, renames it and checks the visible target.
- Classic/native Next config and bookmark saves close a sibling `.NEW` file before replacing the target through `.BAK`. A failed install rolls back or leaves `.BAK` recoverable; config stays dirty on failure. Alternate paths are attempted only when staging and opening the primary target both fail. This handles reported I/O errors, not power-loss atomicity. Firmware-facing Next paths must remain outside the mapped-out MMU1 overlay; the writer uses 32 bytes of stack scratch.
- Classic/native Next bookmark deletion commits an empty tombstone through the same writer before clearing active-bookmark state. Resident code then reloads `SPCTLK8` to redraw; an overlay never loads another overlay while executing.
- Resident UART TX reports success/failure in carry and latches failure. String sends stop on the first unsent byte; subsequent sends remain blocked, including raw UDP fallback. The session is disconnected and the UI requests an ESP reset and client restart; partially sent commands are never retried automatically.
- Spectranext latches socket failure in its descriptor state. TX remains blocked while complete received lines drain; closure is reported separately from IRC bytes, and a trailing partial line is discarded. Close still owns the descriptor, and a successful reconnect enables TX again.
- Connection and IRC registration waits count every frame, including short lines and PING/CAP/nickname-retry responses, toward their absolute timeout.
- Classic/native Next advance from the terminal CIPMODE OK to CIPSEND without a further fixed delay. The two preceding 20-frame drains still separate earlier command responses; CIPSEND waits for its own prompt. Escape guards, timeouts and TX fail-stop remain unchanged. This sequencing relies on the terminal-response contract of the ESP firmware.
- Automatic password identification accepts only the configured `nickserv=` sender, or exact `NickServ` when unset, compared case-insensitively. Incoming notices never populate the trusted service name.
- `/login`, and any private `/msg` or query-window text whose first word is `IDENTIFY`, `AUTH` or `LOGIN` (`send_private()` in `user_cmds.c`), captures a service destination (31 bytes) and PRIVMSG payload (63 bytes) through the same overlay, which sends it without echo. Only the server's identified signals promote the pending candidate: own-nick user mode `+r` (`h_mode`) or numeric 900 (`h_logged_in`), both through `auth_identified()`, which also ends the autojoin wait. Service NOTICE text is never interpreted, so a rejected password is never saved; a new capture replaces a pending one. Stored logins, legacy `nickpass` included, are sent once at end of MOTD; the autojoin wait then ends on `+r`/900 or after `AUTOJOIN_IDENT_GRACE_FRAMES`. Pending methods cannot auto-send or be saved. The first capture copies the method it replaces (`nickserv_pass`, `nickserv_nick` and `auth_mode`, adjacent in that order: `AUTH_LOGIN_SIZE` bytes) to resident `auth_backup`, outside the zero-reset session block; disconnect, or an `/id` too long to store, drops the pending method and copies that one back. The copy is read only while a method is pending, so a bookmark load or endpoint change, which leave none pending, cannot bring back the method of another server. Confirmation saves from the resident main loop after IRC processing, never from the NOTICE handler or inside another overlay.
- `authcmd=` preserves a learned payload verbatim; `nickpass=` retains legacy IDENTIFY behavior. Bookmark records append `service|payload|mode` to the four original fields; old records load with empty authentication fields. Bookmark **A** only changes the persisted startup preference (`bookmark=`) and never alters the live server, channels or credentials; ENTER retains its disconnect confirmation. A loaded or explicitly stored bookmark associates subsequent confirmed methods with that slot. Manual server/port selection clears that association and changing the endpoint clears its auth method. Storage errors leave settings dirty for an explicit `!save` retry.
- Bookmark fields encode a literal `|` as byte `$1F`; separators remain `|`, and records without literal pipes are byte-identical to the old format. Older clients cannot decode newly escaped fields. Legacy startup inference compares the host case-insensitively and also matches the port.
- Spectranext NTP conversion interprets seconds in the era from 1968 to 2104, including the 2036 wrap; a zero transmit timestamp remains invalid.
- Startup config parsing/apply runs in SPCTLK9 before networking and uses the RX ring for file input. Classic links this one image at `$4000`; its loader validates the fixed entry table before execution. Native Next maps SPCTLK9/10 to pages 82/83 (bank 41), outside the Earth reconstruction page 75 and Layer 2 banks 38–40.
- Overlay entries must follow a complete entry table and lie below the exact payload end. Native lengths are bounded to 8190 bytes; embedded DAT is bounded to 32766 bytes.
- The 148-byte BPE dictionary is loaded completely and validated before use. Its 74 pairs contain two nonzero literals/earlier tokens; unused generated entries are padded with literal pairs. Expansion uses the existing 16-byte scratch stack for pending right operands and their depths, bounded to eight levels. Display expansion skips bytes above `0xD0`, the last of the 74 tokens `0x87..0xD0`. After each literal, `_main_puts()` continues through the self-modified `puts_opt_cont` jump: every expansion points it at `puts_bpe_pop`, and only `puts_bpe_drained` (slow-path entry, or a pop that finds the stack empty) restores `puts_opt_loop`, so plain text never re-checks an empty stack.
- `puts_u8_nolz()` accepts 0..99; its current callers bound autoaway to 60 and absolute numeric timezone to 12. Ikkle drawing requires cleared destination glyph areas: spaces only update attributes and odd columns OR pixels into the existing byte.
- `str_to_u16()` preserves decimal-prefix parsing and saturates at 65535 on overflow. Config `theme`, `autoaway` and `timestamps` validate that 16-bit result before narrowing. Invalid themes/autoaway preserve the current setting; invalid timestamps select mode 1.
- `main_puts()` returns Z on completion (including a full column-64 row), NZ on cancellation/suppression. ASM string wrappers preserve this distinction and stop before further drawing; `main_print()` still clears wrap indentation on cancellation. After a newline, the slow renderer restores both its cached attribute and `g_ps64_attr`.
- Word-wrap entry points accept one decoded IRC/input line without internal LF/BPE tokens. A NUL exactly at the available width completes the line before considering a word break. `print_line64_fast()` rejects start-byte offsets >=32, resetting its optional caller state without screen writes.
- `redraw_input_full()` invalidates the input cache before the full ASM redraw. Cursor hiding draws the character without the cache and then updates the cached cell; preserve those existing caller contracts.

- Before edits: `git status --short --branch`.
- Required checks for native Next code changes: `git diff --check` and `make next NO_COLOR=1`. `next-check` runs the shared source/BPE/COPT/storage contracts used by this target; do not add a redundant Classic build when shared Classic behaviour was untouched.
- `check_memory_layout.py --platform next` owns resident/BSS/stack boundaries; `test_next_nex_image.py` separately owns native bank order, page payloads, entry bounds and embedded DAT layout.
- Report TAP bytes, BSS guard/free bytes, individual `SPCTLK*.OVL` sizes, and `SPECTALK.OVL` size. Keep only the current verified baseline in `.mex/ROUTER.md`; Git history owns superseded measurements.
- Docs-only changes are `HW N/A`. Any code, timing, memory, UART, SD I/O, or user-visible behavior change is at least `HW PENDING` until tested on hardware.
