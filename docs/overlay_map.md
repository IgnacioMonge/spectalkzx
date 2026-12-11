# Overlay Map

SpecTalkZX has three overlay vocabularies. Keep them separate:

- UI mode: value stored in `overlay_mode`, used by the main loop and render suppression.
- Atlas id: first argument to `overlay_exec(ovl_id, entry_id)`, zero-based entry in the STOA atlas.
- Slot file: build-time `SPCTLK1.OVL` through `SPCTLK11.OVL` (native Next ends at 10); file number is atlas id + 1.

On Classic, `overlay_exec()` loads the atlas payload into `_ring_buffer`, except startup-only `SPCTLK9` at `$4000`. Classic 128K (`PLATFORM=classic128`) uses 128K `$7FFD` paging only: `SPCTLK9` entry 0 (`preload_classic` before `_config_load`) proves banks 1, 3 and 7, stores ids 0–7 in bank 4, id 9 in bank 6 `$C800`, and `SPECTALK.DAT` in banks 1/3/7 (`_dat_ram = 1`), leaving bank 6 `$D000..$D7FF` free to cache `SPCTLK11` (`id 10`); later loads copy cached overlays back without esxDOS, and `SPCTLK11` entry 4 (`overlay_exec(10, 4)`) draws the startup heading and expands the 48 wire frames in banks 3/7. Classic 48K (`PLATFORM=classic48` / `classic`) uses divMMC RAM only: `SPCTLK10` entry 1 (`inbox_init`) probes banks 11–15 (`_dmc_bank_init`), then `SPCTLK9` entry 0 (`preload_classic` before `_config_load`) runs `dmc_extended_init` and (on 128 KiB boards, `!_dmc_extended`) `_dmc_wire_init` for NMI-degradable banks 5–10, preloads all 10 runtime overlays (ids 0–7, 9 in banks 11/14/15 and id 10 in bank 16 or bank 10) plus either the full DAT (`_dat_ram = 2` in banks 16–26) or the partial `dmc_partial_map` DAT (`_dat_ram = 3`); after `config_load()`, `SPCTLK11` entry 4 fills divMMC catalog/command caches and expands the 48 wire frames (banks 27–31 or banks 5–9), and `SPCTLK11` entry 5 draws the startup heading. On Spectranext, misses use the 256-byte atlas bootstrap after the 64-byte header and stage payloads through `_ring_buffer+512` into Page B SRAM. A reusable 4K work page remains available; after Inbox reserves its page, SPCTLK1 and SPCTLK5 can each retain an optional 4K page. Hits map their complete validated payloads without atlas I/O or payload copies; optional allocation failures use the work page. On native Spectrum Next, the NEX expands the atlas into ten dedicated MMU pages (16–23 and 82/83), maps the selected page directly at `$2000`, and stores its exact payload length in the page's final two bytes. `overlay_call()` calls the current image through the target-specific trampoline. Slot addresses, banks and pages per target: `docs/memory_map.md`.

## UI Modes

| UI mode macro | Value | Screen owner | Initial atlas call |
|---|---:|---|---|
| `OVERLAY_NONE` | 0 | normal main UI | none |
| `OVERLAY_HELP` | 1 | help pager | `overlay_exec(0, 0)` -> `SPCTLK1` entry 0 |
| `OVERLAY_ABOUT` | 2 | ABOUT/Earth | `SPCTLK2` entry 0; Spectranext themes 2/4 select `SPCTLK11` directly |
| `OVERLAY_CONFIG` | 3 | config screen | `overlay_exec(4, 0)` -> `SPCTLK5` entry 0 |
| `OVERLAY_STATUS` | 4 | status screen | `overlay_exec(3, 0)` -> `SPCTLK4` entry 0 |
| `OVERLAY_WHATSNEW` | 5 | changelog | `overlay_exec(2, 0)` -> `SPCTLK3` entry 0 |
| `OVERLAY_BOOKMARKS` | 6 | bookmark selector | `overlay_exec(7, 0)` -> `SPCTLK8` entry 0 |
| `OVERLAY_INBOX` | 7 | temporary mention viewer | `overlay_exec(9, 0)` -> `SPCTLK10` entry 0 |
| `OVERLAY_TRANSITION` | 8 | silent session dispatch or ABOUT entry preparation | none; never call an entry in the previous image |

## Atlas Entries

| Atlas id | Slot file | Entries | Primary callers |
|---:|---|---|---|
| 0 | `SPCTLK1.OVL` | 0 help render, 1 banner render, 2 theme confirmation and split timestamp colours | `help_render_page()`, `draw_banner()`, `cmd_theme()` |
| 1 | `SPCTLK2.OVL` | 0 ABOUT render; 1 ABOUT close; 2 globe tick; native Next adds 3 startup resource expansion | `sys_about()`, ABOUT exit paths, ABOUT N-key path, timed ABOUT animation |
| 2 | `SPCTLK3.OVL` | 0 whats-new render; Classic/native Next have 1 bookmark apply, 2 bookmark save and 3 bookmark delete. Spectranext has 1 local settings | `!changelog` recipe; Classic/native Next bookmark load/save/delete |
| 3 | `SPCTLK4.OVL` | 0 status render; 1 config save; Spectranext also has 2 bookmark apply, 3 bookmark save and one linked XFS writer | `!status` recipe, `cmd_save()`; Spectranext bookmark load/save |
| 4 | `SPCTLK5.OVL` | 0 config render; 1 cold RTC seed; 2 `!tz rtc`; 3 numeric `!tz`; native Next has 4 shared bus/ESP reset pulse (called from entry 5) and 5 ESP/flow initialization | `!config` recipe, startup RTC seed, config save refresh, `!tz` recipe, native `esp_init()` initialization and recovery |
| 5 | `SPCTLK6.OVL` | 0 target-dependent clock acquisition (Classic/native Next raw UDP NTP; Spectranext ROM UDP/SNTP); 1 channel switcher render; 2 `/notice`; 3 `/away` | `sntp_udp_fallback()` (Classic/native Next), `clock_sync_fallback()` (Spectranext), `switcher_render()`, `/notice` recipe, `/away` recipe |
| 6 | `SPCTLK7.OVL` | 0 ignore; 1 pass; 2 `/channels`; 3 autoaway; 4 friend; 5 `/id`; 6 `/reply`; 7 `/login`; 8 pagination pause on native Next | cold-command recipes; `send_private()` login capture; native Next `pagination_pause()` |
| 7 | `SPCTLK8.OVL` | 0 bookmark render; 1 rows refresh; 2 list; 3 Spectranext delete (inert on Classic/native Next); 4 cursor; 5 Spectranext catalog and commands to server log SRAM; 6 Classic ESP initialization | `cmd_bookmarks()`, bookmark selector key handlers; `main()` after `inbox_init` on Spectranext; Classic startup and `!init` |
| 8 | `SPCTLK9.OVL` | 0 cold config load/apply (Classic runs startup 128K/divMMC preload first); native Next adds 1 cold startup status/autoconnect prompt | `config_load()` before screen/network initialization; native Next cold startup `main()` |
| 9 | `SPCTLK10.OVL` | 0 inbox screen; 1 temporary inbox initialization; 2 capture on both paged targets (inert on Classic); 3 local settings on Classic/native Next (reserved on cartridge); 4 server log replay; Spectranext only, from the Inbox page copy: 5 split refresh, 6 split focus, 7 split toggle, 8 split off | `cmd_inbox()`, `inbox_key()`, startup, setting recipes, `idle_poll()` / `srvlog_replay()`; `split_refresh()`, `split_action()`, `split_toggle()`, `split_end()` |
| 10 | `SPCTLK11.OVL` | 0 wire ABOUT render, 1 close, 2 tick, 3 startup status (Classic/Spectranext). Classic 128K has 4 startup heading with wire-frame expansion (5 entries). Classic 48K has 4 divMMC catalog/command/wire preload and 5 startup heading (6 entries). Its two startup entries share the separator renderer. | Classic SPCTLK2 entry 0 redirects themes 2/4; Spectranext sys_about selects directly; existing ABOUT exit/tick paths |

Classic SPCTLK2 tail-calls the resident loader for SPCTLK11 in themes 2/4, before opening DAT or drawing. This keeps theme routing outside resident RAM. Only open pays the extra SPCTLK2 load; ticks use the loaded SPCTLK11. Id 10 is cached in bank 6 `$D000` on 128K (when `_dat_ram == 1`), in bank 16 on extended divMMC, and in NMI-degradable bank 10 on 128 KiB divMMC (`_dmc_bank_ok` bit 2). Other Classic machines (or after an NMI overwrites bank 10) reload it from the atlas. Spectranext selects SPCTLK11 directly in `sys_about()` before mapping its work page, avoiding nested ROM PAGEIN/PAGEOUT. This adds 16 resident code bytes; neither target adds resident BSS or a resident frame buffer.

SPCTLK1 indexes help pages using offsets generated from the final padded DAT. Its normal path probes the last segment extent, then reads the requested page segments; anomalous extents retain the original recount/reload recovery. The ten-byte current index lives in SP1, with no resident allocation. Ship the generated index and DAT as one matched build set.

Inbox open/automatic refresh waits for an empty RX ring and no partial line.
Classic/Spectranext skip their pre-load RX pump in UI mode 7, preserving that
safe boundary before reusing the ring and `overlay_slot`.

Classic loads SPCTLK9 at `$4000` exclusively before `init_screen()`. Its fixed
entry table is validated separately; it must never be selected during a session.
Classic with validated 128K paging stores the 845-byte Inbox at bank 6 offsets
0..844. SPCTLK10 remains cached at offsets 2048..4095; the shared copier always
restores bank 0. A 48K with claimed divMMC RAM keeps its Inbox in bank 15.
Classic photo ABOUT (`SPCTLK2`) streams compact packets directly from the virtual DAT when `_dat_ram` is nonzero or from `SPECTALK.DAT` on SD via `earth_packet_load` (the legacy bank 6 / banks 12–13 lazy photo packet cache was removed). Wire ABOUT keeps `_wire_bank_ready` in the high byte of the unused atlas-id-8 cache length and preserves its preloaded frames across theme changes.
Native Next stores SPCTLK9/10 in pages 82/83 (bank 41), retaining pages 16–23
for the original eight overlays and preserving DAT/Earth/Layer 2 placement.
Spectranext copies SPCTLK10 below `$2C00` into its private SRAM page at
startup, before any optional cache reservation; the 845-byte inbox buffer occupies `$2C00..$2F4C` in that same page.
On Spectranext, SPCTLK10 computes row offsets, updates the seek position
and passes its error message to resident `notify()`. The row copier stays
resident while it switches Page B. Capture uses the private copy and
restores the shared overlay page and length.
The split view controls (entries 5–8, `overlay/split_ovl.asm`) use that
private copy the same way, through `inbox_private_call`: no atlas load, no
use of the ring or `rx_line`. The focus, toggle and off stubs first let a
deferred wrap finish; the refresh runs only from `idle_poll()`, which waits
for it. Without the Inbox page a toggle prints `Split unavailable` and the
other entries return. The stubs are never reached from inside an overlay,
which `ovl_spxn_call` could not nest: its return pages the ROM out, so a
nested call would unmap the outer overlay. `tools/spxn_page_model.py` only
requires PAGEIN and PAGEOUT to balance and would not see that; the guarantee
is the absence of such a call path.
The build rejects SPCTLK10 above 3072 bytes on Spectranext.

Cold-command recipes are command-table action words (`tools/cmd_table.py`:
SPECTALK.DAT pages on every target; Spectranext reads them from its SRAM page
copy, or from the DAT when that copy is missing). The
recipe dispatcher preserves argument bounds and the distinction between direct
modal loads and `overlay_exec_rx()`; settings use atlas 9, entry 3 (Spectranext: atlas 2, entry 1). Resident
function pointers remain available for commands with dedicated behavior.

## Common Traps

- Bookmark apply mode 0 loads a profile; modes 1/2 only select it for the next
  startup. Resident `bookmark_startup()` applies the persisted selection after
  screen initialization and before networking, never from inside a config overlay.
- `bookmark_active_slot` uses low six bits for the slot, bit 7 for autojoin
  (`0x80` alone is explicit OFF), and bit 6 for an inferred legacy UI marker.
  Inferred markers are never serialized. `bookmark=` overrides legacy CFG
  startup flags without changing live session flags when **A** is pressed.

- `OVERLAY_STATUS == 4`, but status is atlas id `3`, slot `SPCTLK4`.
- `OVERLAY_CONFIG == 3`, but config render is atlas id `4`, slot `SPCTLK5`.
- Cold config load/apply is linked into `SPCTLK9` on every target (`overlay/config_load_ovl.c`); on Spectranext it reads config into the ring while executing from Page B. DAT and atlas logical closes retain their underlying startup descriptors.
- RTC cold seed and `!tz` live in `SPCTLK5`; they are not status entries. Cold startup config load uses `SPCTLK9` on all targets; config apply helpers retain their target-specific placement.
- Only a native Next `RTC_DIAG=1` build adds SPCTLK5 entries 6 (completed-line
  instrumentation/RTC query) and 7 (volatile laboratory startup settings).
  They use page-local state, never `overlay_slot`/`rx_line` as RTC scratch.
- Native `SPCTLK5` entry 4 performs one reset pulse only; entry 5 (`next_esp_init_ovl`, called by resident `esp_init()`) owns the two-attempt limit and the 251-frame `ready` wait and calls entry 4 within the same image.
- Classic/native Next keep bookmark apply/save/delete in `SPCTLK3`; resident code reloads `SPCTLK8` to refresh the list after successful deletion. Spectranext keeps deletion in `SPCTLK8` and apply/save in `SPCTLK4`, whose 4K slot lets bookmark and config saves share one private XFS writer.
- `SPCTLK6` entry 0 is target-dependent: Classic and native Next use raw UDP NTP, while Spectranext aliases the entry to ROM UDP/SNTP clock acquisition. Do not infer the implementation from the slot number.

## Channel Switcher

`SPCTLK6` entry 1 owns Ikkle-4 label widths and drawing. It reuses the resident
`ikkle_draw()` and XORs a six-scanline cursor within row 2. The previous cursor
span reuses two bytes at `search_pattern[20..21]`; no resident allocation is added.
Labels have one four-pixel gap, optional `+`/`!` activity, and a person marker
for queries except the server slot. The bar uses `TATTR_STATUS`, except theme 3
uses `TATTR_INPUT` for blue ink on white (`39/20/39/07`). Dirty bit 0 invalidates
labels/layout; bit 1 requests cursor movement; moves preserve a pending layout
bit. Add/remove, reset,
query NICK and service-label changes call resident `switcher_invalidate()`.
Cursor-only movement within a viewport XORs the old and new spans without
clear/text calls; changed flags, layout or viewport require a full render.
Classic skips clearing its 65-byte label scratch on cursor moves; paged targets
also skip rebuilding labels. Every target still checks live flags and layout.
The viewport fits backwards from the selection in one pass, preserving the
first label's smaller margin and the trailing gap.
Right-arrow space is reserved only while more labels follow: earlier text ends
before x=244; the final label may reach x=251, with its cursor through x=252.
Resident map, keys, timeout and close behavior are unchanged.

## Build Contract

- Each `SPCTLK*.OVL` must be <= 2048 bytes on Classic, <= 4096 bytes on Spectranext or <= 8190 bytes on native Spectrum Next; native reserves `$3FFE..$3FFF` for the exact payload length used by entry validation. Native `SPCTLK2` is additionally bounded below `$3DFE`, whose 512-byte tail stays reserved but unused.
- Classic/Spectranext `SPCTLK2` omits its trailing 647-byte `bss_user` workspace from the stored payload: frame buffer 587 B, attributes 44 B and theme lookup 16 B. The build checks the **full linked RAM extent** against the slot limit before cutting at `__bss_user_head` / `_earth_frame_buffer`; addresses stay unchanged and all three entry pointers must fit the retained prefix. ABOUT open initializes the workspace before use. Spectranext SPCTLK11 similarly omits its 608-byte frame workspace. On Classic the wire frame occupies the last 608 bytes of the slot, overlapping startup-only code and strings. The packer retains those bytes and checks the live assembly stays below the frame. Native Next has a different renderer and is not trimmed. Animation ticks call the already loaded overlay, so this reduces storage and load/copy work, not per-tick reload work.
- `SPECTALK.OVL` is packed as a variable-length STOA atlas; do not seek fixed pages at runtime. The Spectranext atlas alone reserves a fixed 256-byte bootstrap after its header.
- Any new overlay entry must update this file, the matching `overlay_entry*.asm`, and callers using `overlay_exec()` or inline trampoline bytes.
- If an overlay uses `_overlay_slot`, preserve the caller's RX discard contract; `_overlay_slot` aliases `_rx_line`.
- Native Next overlay pages persist for the process lifetime; every entry and failure exit must initialize writable overlay-local state before it is read again.
- Spectranext cached SPCTLK1/SPCTLK5 images also persist. Every reused entry must initialize its writable state; do not extend the cache to other images without checking all their entries. Hits preserve the RX ring but still honor the separate `overlay_slot`/`rx_line` discard and partial-line contract. Inbox capture restores the exact active page and length.
- Native Next ABOUT uses 48 RGB333 SKIP/COPY sprite-frame deltas (resource pages 28..59, reconstruction page 75), plus a 176x24 colour wordmark in spare sprite patterns/page padding, with sprite controls restored on close. Its legacy page-tail packet reservation remains reserved but unused. Themes 1/3 retain the original colour globe on every target. Themes 2/4 use 48 line-only frames, green/black respectively. Next packs 30,450 B of mono data in previously unused page heads 53–57; its 800-byte scratch occupies page 75 offsets 6400–7199, after the existing sprite buffer. Mono bits stream directly to sprite indices 0 (transparent) and 1 through a 64-byte overlay lookup table, without writing an intermediate 6400-byte frame; the theme’s ULA paper is visible through the globe. Classic SPCTLK11 copies 74 scanline spans from a 608-byte frame. Its DAT stores four shared masks and 48 bounded SKIP/COPY patches. A 48K with 128 KiB of divMMC RAM expands the frames into banks 5–9 at startup; only after an NMI overwrites those banks does it read one mask and patch from SD per displayed frame, keeping its preloaded DAT ranges and overlays. An extended divMMC and a Spectrum 128K expand the same frames in banked RAM at startup. All three fetch one frame per tick. Spectranext streams a 608-byte frame from the DAT on each tick. Help remains at EOF. Short reads or failed wrap seeks stop animation before partial data can be displayed.
- Native Next themes 1 and 3 reconstruct the oval starfield in Layer 2 banks 38..40 from page tails 31..58 at open; those destination banks are not stored in the NEX. Its palette is in page 30 padding. Its saved video controls live in SPCTLK2 and are restored on close; globe ticks do not touch the background.
- On Spectranext, `overlay/xfs_write_ovl.asm` is linked only into `SPCTLK4.OVL`; `_esx_replace_write` is a private helper and has no atlas entry or resident-map ABI. Configuration and bookmark writes commit a sibling `.NEW`, verify it in 32-byte slices, rename it and verify the visible target. A write failure leaves the old target intact. If the last verification cannot read the installed file, the save reports an error and the new file may already be visible. The overlay includes the driver members of the transaction (`freplace`, `fwrite`, `commit`, `fseek_end`, `frename` and their helpers), which reach the resident adapter through `xfs_open_selected`, `xfs_opendir_selected`, `xfs_mkdir_selected` and `xfs_select_slot0` (`tools/gen_overlay_defs.py`). `overlay/xfs_unlink_ovl.asm` (`esx_funlink`) is linked into `SPCTLK4.OVL` and `SPCTLK8.OVL`. Neither passes an overlay address to the ROM.
- Classic/native Next link `overlay/esx_write_ovl.asm` privately into `SPCTLK3.OVL` and `SPCTLK4.OVL`. It stages `.NEW`, checks write/close, and uses `.BAK` for replacement/rollback. Native Next keeps firmware paths in resident memory or stack scratch while MMU1 is suspended.
- Resident esxDOS wrappers preserve IX/IY even when firmware destroys them; private writers rely on that boundary. Native Next shares an AF-preserving mapping restore helper, costing one additional return address at those call sites.
- SPCTLK7 imports the resident plain-text NickServ constant through the generated ABI; it must remain outside BPE-safe constants.
- Spectranext XFS directory operations use a 256-byte scratch range but intentionally preserve only the 128-byte source at `$5CB6`, backed up through the input-cache alias `$5B00..$5B7F`. The resident `_input_cache_invalidate` boundary remains caller-owned after runtime esxDOS transactions; do not widen the preserve range to 256 bytes.
