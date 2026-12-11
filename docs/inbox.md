# Temporary inbox

`!inbox` shows a temporary, single-screen inbox of received channel mentions.
It captures ordinary PRIVMSG and `/me` actions in joined channels, including
while another screen is open. Ignored senders, NOTICE and non-text CTCP requests
are excluded. Existing nickname matching remains a case-insensitive substring
match. Private conversations and keyword rules are outside this change.

## Screen capacity and lifetime

The inbox has **13 visible rows of 64 characters**, rows 6–18 beneath its title.
Each notice starts with `HH:MM #channel <nick> ` followed immediately by its
text. Text wraps between words at the display width. The number of retained messages varies
with their length; there is no fixed 32-message capacity and no next/previous
message pages. Incoming notices evict complete oldest notices until the new
notice fits. Counting and storage use the same word-wrap routine, including
the space left at line ends. A single notice exceeding the thirteen rows is
shortened to that screen and ends with `...`, without cutting its last word.
Only a token longer than a full 64-column line is split across lines.

Every notice uses one theme colour for all its rows, including its prefix.
The cycle uses the channel/time/private/nick/self attributes; theme 1 therefore
shows grey, cyan, green, magenta and yellow notices. Monochrome themes retain
their own palette. The controls use the usual centred Ikkle-4 notification row
20, with the theme's topic/highlight attribute (yellow in theme 1). It shows
`0-9:WINDOW  BREAK:CLOSE`; automatic refresh needs no instruction.

The envelope at logical status columns 52–53 appears for one second and
disappears for one second while the inbox contains unread notices. It shares
the existing clock phase used by the background-channel `!` marker; the
one-second tick redraws only the envelope's eight bitmap bytes. No additional
timer or state is needed, and every status attribute retains its original colour.

Opening shows every retained notice, oldest first. New notices refresh the
open viewer automatically, coalescing arrivals from the same receive batch.
Only new rows are printed. When complete old notices are evicted, the retained
bitmap and attributes move upward together; their colours stay unchanged.
Unused bottom rows are cleared if evicting a wrapped notice leaves a gap.
The title, separator and footer are drawn on opening, explicit refresh or
recovery after a read failure, not on ordinary arrivals. Reopening restarts the
colour cycle from the oldest notice.
The envelope stays hidden while the viewer is open, including the frame before
a refresh. Only a successful complete read acknowledges the notices; a failed
read or closing before display leaves them unread, so the envelope appears
again outside the viewer. **ENTER** remains available to retry a refresh and
**BREAK** closes the viewer. A digit **0**–**9** naming an open window closes
the viewer exactly like BREAK, then switches to that window, or reports
`Already in` for the current one. Digits of closed slots are ignored and the
viewer stays open. The viewer does not send JOIN or chat messages.
Reading does not remove notices; capacity pressure or session reset does.

Startup and the centralized IRC disconnect path empty the inbox and its read
state. Disconnecting while viewing also closes the viewer. Nothing is restored
from an earlier IRC connection or an earlier run of the program.

## Shared geometry: window 0 server log

Unsolicited server output (`srvlog_route()` in `src/inbox.c`, `srvlog_replay_ovl()` in `overlay/inbox_ovl.c`) reuses the same 13×65-byte circular row geometry, `inbox_capture()`, `inbox_seek()`/`inbox_read()`/`inbox_write()`, and `inbox_reset()` (with `InboxState srvlog` linked right after `inbox`) by selecting `inbox_sel = MM_SRVLOG_SEL` (4). It never modifies Inbox rows, Inbox state, `INBOX_DIRTY`, or `/SYS/SPTINBOX.DAT`, and uses its own per-target RAM slots (`docs/memory_map.md`). Classic machines without 128K paging or claimed divMMC RAM, or Spectranext cartridges that refuse the second SRAM page, print server lines live as before. On Spectranext that page also holds the message catalog and command-table copy at `$2400..$2BFF`, above the rows (`docs/memory_map.md`).

## Per-platform storage

Addresses, banks and pages: `docs/memory_map.md`.

| Target | Message storage | Resident/paging boundary |
| --- | --- | --- |
| Classic 48K or 128K without proven RAM | Temporary `/SYS/SPTINBOX.DAT`, at most 845 bytes | Capture and I/O remain resident; viewer/init use SPCTLK10 |
| Classic 48K with claimed divMMC RAM | 845 bytes at `$3800` of divMMC bank 15 through the `$2000` window | Resident `dmc_copy` (direct `LDIR`, signature check, up to eight attempts); SPCTLK10 claims banks 11–15 at startup |
| Classic 128K with validated paging | 845 bytes at the start of RAM bank 6 | Shares the overlay bank copier; SPCTLK10's cached image starts at bank offset 2048 |
| Spectranext | One allocated 4 KB cartridge SRAM page, 845 bytes used | Capture code and 845-byte buffer share this page; resident copier restores Page B. The split view controls run from the same SPCTLK10 copy (entries 5–8) |
| Native Next | One 8 KB data page, physical page 84, 845 bytes used | Resident copier saves/restores MMU1; capture/view execute in SPCTLK10 |

The Classic 128K build (`PLATFORM=classic128`) uses bank 6 only when the
overlay-cache probe validates banks 4 and 6. The Classic 48K build
(`PLATFORM=classic48`) uses bank 15 only after SPCTLK10's startup probe claims divMMC RAM, proving that each bank from 11 to 15 is writable, distinct from every lower bank, and holds its own signature and bank number. When its RAM is not proven, either build keeps the Inbox on SD, with
the same thirteen rows and controls.
RAM accesses use the existing 64-byte bank copier and NMI stack protection;
they restore bank 0 before accessing resident code, data or the main stack.
The 845-byte Inbox at bank offset 0 does not overlap SPCTLK10 at offset 2048.

Only the Classic SD path uses a file for inbox messages. It deletes the
auxiliary file at startup/disconnect and recreates/truncates it on the first
notice. A hard power cut cannot execute deletion: a subsequent SD-mode startup
discards any leftover file; RAM mode ignores it. Neither mode restores old
notices. SD I/O failures stop capture with `Inbox unavailable`; failed reads
leave the envelope pending.
Capture saves the live IRC parser context and any active ABOUT DAT descriptor
across Classic firmware calls. Failed opens also invalidate the input cache.

Spectranext obtains its extra page through `RESERVEPAGE` with a nonzero owner
tag. It never claims an occupied page or changes the existing overlay page's
ownership. An allocation failure disables only the inbox; reconnects reuse the
same allocated page. No XFS writes or flash commits are used. Native Next page
84 is separate from overlay pages 16–23/82–83, embedded DAT, Earth and Layer 2.
Neither paged target saves inbox messages to a file.

## Buffer and runtime contract

The buffer contains thirteen circular slots of 65 bytes: a one-byte message
height followed by 64 display characters. Only the first line of a notice has
a nonzero height; continuation lines have zero. The writer computes the actual
row count with a dry run of the same word-boundary routine used to write its lines,
advances past whole oldest notices and commits the
resident `head/rows/unread` state only after a complete successful write.
The viewer validates line grouping and acknowledges only a complete read.
Data is uncompressed and already formatted for the inbox screen.

Opening and refreshing wait until the RX ring is empty and no partial IRC line
remains. Classic/Spectranext loaders then leave new bytes in the transport
instead of pumping them into memory that the overlay is about to overwrite.
Busy or fragmented input postpones the refresh until that safe boundary; no
additional message buffer is allocated. A failed render
is retried on ENTER or the next captured notice, avoiding continuous SD retries.

Resident state is six bytes (`head`, retained rows, unread, new retained rows,
shown rows and the next colour), plus an error/creation/refresh flag and the
small platform copier state. The new-row count saturates at the retained row
count, so a burst may wrap the entire ring without mistaking old pixels for
surviving notices. A failed incremental read leaves notices unread and requests
a full reconstruction on the next retry. There is no resident
message-text array. File/bank copies use the existing `esx_buf/esx_count`
workspace synchronously under the foreground DI contract.

Classic read/write entries share argument setup and the full 16-bit transfer
count check, keeping their existing callee ABI and error behavior. This saves
53 resident bytes without moving code into another overlay or changing paging.
The status bar, channel separators and inbox prefixes also share one five-byte
`HH:MM` writer; status packing retains only the lengths needed to fit its fields.
Build checks enforce the Classic BSS-to-ring guard; the separate 512-byte stack
reserve is unchanged.

SPCTLK9 continues to own cold configuration parsing/apply; Classic executes it
at `$4000` before screen initialization. SPCTLK10 owns inbox initialization, rendering and capture on the paged targets.
Spectranext copies its code below `$2C00` into the private SRAM page once at
startup; its buffer is at `$2C00..$2F4C`. The build caps that code at 3072 bytes.
Its capture wrapper restores the previous shared overlay page and exact payload
length, preserving ABOUT animation calls. Next capture stays in page 83 and
uses separate data page 84. Classic capture remains resident, using RAM or SD
according to the bank probe. All existing paged resources retain their
placement. No CFG or bookmark format is changed.

Linked CPU checks cover word wrapping, exact-width boundaries, oversized-message
ellipsis, capacity, whole-message eviction, reset,
read acknowledgement, per-message colours across wrapped rows, all four themes,
the centred Ikkle-4 footer's exact pixels/attributes, file failures and the bank copier's ABI/page restoration.
The blink checks cover empty/read/unread states, both clock phases and minute
wrap, failed-read acknowledgement, and preservation of all other pixels and
status colours. The timed banner colour effect and manual cursor visibility
have different lifetimes and behavior; they do not need a generic blink helper.
Full status-bar pixel references also cover maximum nick/mode/channel/server
lengths, ten tabs, query markers, 65535 users, activity/mentions, clock values,
and all five LED patterns and three LED colours with the envelope on/off/read.
Classic transfers cover zero and short I/O, byte-count boundaries, guard bytes
and SP/IX/IY restoration.
Resident-format checks cover 524 field-packing vectors and all 1440 minute
values. The complete pixels, attributes and line/time/context state of 48
channel-separator scenes per platform match the previous implementation.
New code, UI and SD/paging behavior remain **HW PENDING**. No additional physical
traffic campaign is requested.
