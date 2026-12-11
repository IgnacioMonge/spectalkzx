# SpecTalkZX changelog

User-visible changes and compatibility notes are listed here.

## [Unreleased]

## [1.5.0] - Iris - 2026-12-11

Changes since the published **1.4.2 Triton** release.

### Added

- **Split view** on Classic ZX, native Spectrum Next and Spectranext: see two
  live windows side by side with `!split` (`!sp`) or INV VIDEO (Caps Shift + 4).
  The current window opens on the left and the previous one on the right.
  TRUE VIDEO (Caps Shift + 3) changes input focus without losing the draft.
  Each pane has its own header, scrolling and smart timestamps; window
  selection, `!clear` and paged results use the focused pane. With EDIT open,
  TRUE VIDEO changes the destination pane and ENTER opens the selected window
  there. Split view needs two open windows and ends when switched off, on
  disconnect or when only one window remains. It is not saved across sessions.
- **Mention inbox**: `!inbox` gathers one screen of recent channel mentions,
  wrapping text between words and removing whole oldest notices when full.
  A blinking envelope marks unread arrivals. The view updates while open;
  `0`–`9` opens an existing window and BREAK closes it. The inbox is temporary
  and clears at startup or disconnect.
- **Server history**: unsolicited server and network-service messages go to
  window `0`, with a `+` unread marker and up to thirteen wrapped rows to
  replay when you return. Requested replies such as WHOIS and channel lists
  stay in the current window. History needs available extra memory; without
  it, server output retains its previous live behaviour.
- **Alto**, a fourth theme: `!theme 4` selects a striped monochrome interface
  with its own connection indicator and mention highlighting. `!save` keeps it.
- **Two chat fonts**: `!font spectalk` selects the original and `!font bow`
  selects the adapted Bow Commander font. `!save` remembers the choice.
  Changing the font clears the focused chat area.
- Both chat fonts display received `Ñ`, `á`, `é`, `í`, `ó`, `ú` and `¿` from
  UTF-8 or Latin-1, alongside the existing `ñ`. Other accented capitals and
  the compact notification font continue to use simplified characters.
- CTCP TIME replies show the local time when the clock has been synchronized
  or a local RTC is in use.
- The user guide is available in French, German, Simplified Chinese, Japanese
  and Polish (`READMEfr.md`, `READMEde.md`, `READMEzh.md`, `READMEja.md`,
  `READMEpl.md`), alongside English and Spanish.

### Changed

- Classic now ships as two builds, each with its own TAP, OVL and DAT:
  **Classic 48K** for a 48K with a divMMC of at least 128 KiB RAM (`make` or
  `make classic48`), and **Classic 128K** for a 128K, +2, +2A or +3
  (`make classic128`), which uses the Spectrum's own RAM banks and no divMMC
  RAM. Files from the two builds cannot be mixed. `make help` lists both
  targets.
- Classic can receive IRC traffic while sending a long message. Each busy TX
  attempt checks TX and RX in one status read and can move one incoming byte
  into the existing ring. A full ring, an executing overlay, About or a theme
  redraw leaves the byte under CTS.
- The EDIT window selector uses compact Ikkle-4 lettering. Window numbers
  have a `!` for a mention or a `+` for other unread activity.
- Notices from other users show the sender as `-nick- message` and follow
  your chat timestamp setting.
- New default `spectalk` banners on all three platforms. Native Next has its
  own Next theme with a rainbow divider and sphere connection indicator.
  The Classic 128K build names the machine as 128K in the banner, startup and
  About.
- About uses a green wireframe globe in Terminal and a black wireframe in
  Alto, with artwork adapted to the theme. The default and blue/red themes
  retain the colour globe. Classic stores both animations more compactly.
  A Spectrum 128K prepares all 48 wire frames at startup. On the Next,
  the NEX stores nine fewer 16 KiB banks and expands the artwork before the
  network starts. What's New presents the Iris highlights.
- Classic 48K now shows the 128K loading spinner while it preloads the
  reusable modules and resources into divMMC RAM. With 128 KiB of divMMC
  RAM, Help, fonts, the colour globe, the wire module (`SPCTLK11` in bank 10)
  and all 48 decoded wire frames (in NMI-degradable banks 5–9) are ready at
  startup, so normal sessions read nothing from SD after startup; if an esxDOS
  NMI overwrites banks 5–10, wire About and `SPCTLK11` fall back cleanly to SD
  while preserving all banks 11–15 caches. With 256 KiB or more, the entire
  DAT, `SPCTLK11` and all 48 decoded wire frames stay in banks 16–31. The
  Classic 128K build preloads its modules and DAT into the Spectrum's own RAM,
  caches `SPCTLK11` in bank 6 when the DAT preload succeeds, and reads the
  colour globe packets directly from its banked DAT. Both machines also use
  banked RAM for the mention inbox and server history. Physical 48K + divMMC
  and 128K + divMMC checks (2026-12-01, including NMI round-trip) passed.
- Native Spectrum Next now runs ten modules directly from 8 KiB MMU pages,
  up from eight in Triton. A separate page holds mentions and server history.
- Faster text rendering and more responsive reception under heavy traffic,
  including native Next chat scrolling and Classic receive scheduling.
- Classic DivTIESUS with a detected PCF8563 and native Next refresh their RTC
  clock during sessions without resetting uptime or application timers.
- Paged output closes after 75–90 seconds without a key, like BREAK, avoiding
  an unattended MORE prompt holding the session indefinitely. CTCP replies
  have a short cooldown to prevent request floods from provoking disconnection.
- The executable, `SPECTALK.OVL` and `SPECTALK.DAT` formats have changed: install
  the complete matching set for Classic or Spectranext. Native Next remains
  a self-contained NEX. Existing configuration and bookmarks need no migration;
  `font=` is optional. Spectranext still requires firmware 1.0 or later.
- Source builds require Python 3.10 or newer and Pillow 9.1 or newer.
- The README has a new Iris layout for light and dark GitHub themes under the
  original SpecTalkZX logo. It opens with a carousel of Classic ZX, Spectrum
  Next and Spectranext: the platform in front, named below, turns through the
  program's screens before the next one comes forward. It also animates split
  view, the mention inbox, themes, fonts and About. Every
  screen is the program's own output: Spectranext frames come from its release
  code on an emulated Z80 (`tools/screenshots/readme_media.py`), Classic and
  Next frames from ZEsarUX captures of the release builds.
  `tools/check_readme_i18n.py` checks that each translation keeps the
  commands, links and anchors of the English guide.

### Fixed

- Classic 48K rejects aliased or unwritable divMMC cache banks at startup and
  retries bank copies if an NMI switches to another signed bank.
- A disconnected divTIESUS returning `$FF` during an IRC send no longer fills
  the receive ring.
- On Classic, a command lookup that falls back to SD now invalidates the input
  display cache, even if the seek or read fails.
- On a Classic 48K, an overlay whose divMMC copy fails loads from SD. If the
  replacement cannot be cached either, later loads skip that slot.
- Saved sessions keep all nine channel slots, including pending joins and
  configurations over 512 bytes. Saving after the last channel closes clears
  the old autojoin list, and later MOTD replies do not repeat autojoin.
- Confirmed service logins save to the correct profile or bookmark without
  replacing its channel list. Unconfirmed logins cannot overwrite a saved
  login; retries, failed writes and confirmation during lists or navigation
  preserve the previous credentials. Saved passwords retain trailing spaces
  and tabs; `/id` and `nickpass=` accept up to 63 characters.
- IRC server passwords belong to their host and port. `/pass` prepares a
  password for the next connection and the client sends IRC PASS at
  registration; changing servers clears an inherited password unless another
  was explicitly prepared. Selecting a bookmark loads its own password.
- `/reply` follows the latest private message, including private actions.
  Nick changes update open queries and reply destinations. `/query` rejects
  channel names, and overlong channel names are rejected without truncation.
- The client uses the nickname confirmed by the server, handles trailing
  PART arguments, and keeps joined channels open after a non-fatal numeric 477.
- Opening or closing About, the inbox and split panes preserves queued
  messages and incomplete IRC lines. Split focus, close and disconnect paths
  keep text in the correct pane and preserve input drafts.
- Receive overflows retain complete earlier lines without joining damaged
  fragments. Native Next handles UART faults and malformed time replies;
  Spectranext handles socket closure and failed opens more reliably.
- Classic screens remain available after navigating to another directory in
  the esxDOS NMI browser. Replacing program files or swapping the SD card
  during a session requires restarting SpecTalkZX.
- Bookmark deletion works on esxDOS 0.8.9; saved bookmarks preserve literal
  pipes and distinguish matching hosts with different ports.
- Lists, searches, help and confirmation prompts recover from cancellation,
  response timeouts and incoming notifications without corrupting drafts or
  drawing over their controls.
- Saved nick colours apply at startup; theme changes, separators, window
  selection and Alto status indicators render consistently. Friend detection
  still works after removing an earlier friend. Channel actions containing
  your nick trigger mention alerts; NOTICE and other CTCP packets do not.
- `!init` closes the old connection and clears the previous session;
  `!status` hides stale server and latency data until reconnection.
- Spectranext reports incompatible overlay files and unavailable memory
  features instead of continuing with invalid resources. If cartridge memory
  pages are unavailable, the inbox, split view and server history are disabled;
  a power cycle can restore those pages.
- A keepalive reply lost during active traffic no longer disconnects the
  session once the channel goes quiet: the client sends a fresh check first.
- During connection, a server PING with a numeric token gets its PONG instead
  of being read as a numeric reply.
- `Cannot join` errors keep the channel and reason on one line, and
  `/names #channel` ignores words after the channel name.
- A join refused with numeric 437, 470 (channel forward) or 479 no longer
  holds a hidden window slot until disconnect, and `!save` and bookmarks no
  longer keep the refused channel in the autojoin list.
- The cursor stays visible when typing on a full input line, and Caps Shift + 9
  (GRAPHICS) no longer moves the cursor left.
- A truncated UTF-8 sequence no longer swallows the plain character after it.
- Classic and native Next ignore an SNTP reply with an empty timestamp instead
  of setting a wrong clock. Native Next resets the ESP and retries when a
  startup command cannot be sent.
- Spectranext clock synchronization can be interrupted with BREAK, and Wi-Fi
  shows as ready only when the cartridge reports a connected controller.

## [1.4.2] - Triton - 2026-10-06

### Changed

- Spectranext now needs cartridge firmware 1.0 or later, including for
  installed copies. Older firmware stops at startup with
  `FIRMWARE OUTDATED: SEE README` instead of failing later; the package
  metadata states the same minimum.

### Fixed

- Spectranext runs SpecTalkZX straight from the web over HTTPS. **Load
  Resource URL** with `https://ignaciomonge.github.io/spectalkzx/` starts it
  without installing; firmware 1.0 fixes the cartridge seek that stopped 1.4.1
  with `DAT NOT FOUND!`. The installer is at
  `https://ignaciomonge.github.io/spectalkzx/install/`.
- Corrected the Spectranext GitHub Pages URLs after the repository rename to
  `spectalkzx`.

## [1.4.1] - Triton - 2026-10-05

### Added

- Spectranext runs SpecTalkZX straight from the web. Choose **Load Resource
  URL** and enter `https://ignaciomonge.github.io/spectalkzx/`: the client
  starts without being installed, after a short loading screen that any key
  skips. Configuration and bookmarks still live in local cartridge storage.
  The guided installer, for starting without a network, is now at
  `https://ignaciomonge.github.io/spectalkzx/install/`.
- Service logins are learned on any network. A private `IDENTIFY`, `AUTH` or
  `LOGIN` sent to a service, with `/msg`, from its query window or with
  `/login service command`, is remembered once the server marks the nick
  identified (user mode `+r` or numeric 900), whatever language the service
  uses; a rejected password is never saved. It is stored with the bookmark or
  current configuration and sent automatically after the MOTD of the next
  connection. The password is no longer shown on screen, and a new attempt
  replaces a pending one. Only reusable credentials are supported.
- Native Next About shows a new animated colour globe and wordmark over a
  starfield.

### Changed

- What's New presents the 1.4.1 Triton highlights with a new Triton portrait.
- `!config` labels every setting with its configuration-file name, such as
  `nickpass`, `nickcolor`, `autoaway` and `tz`, and adds `nickserv` and the
  startup `bookmark`. The server appears as `host:port` on its own row, and
  values are aligned in two columns. A learned `/login` appears as `authcmd`,
  or `pending` until the service confirms it; passwords still show only
  whether they are set.
- Text draws faster: about 25% for chat lines and about 15% for single
  characters such as nicks and timestamps.

- `SPECTALK.DAT` uses a new font layout. Install the TAP or NEX, `SPECTALK.OVL`
  and `SPECTALK.DAT` files from the same release.
- Existing configuration and bookmark files need no migration. The new
  optional keys `authcmd` and `bookmark` are written by `/login` and the
  bookmark manager.
- Classic needs a ZX-Uno-compatible UART, such as divTIESUS, whose RTS line
  reaches the ESP CTS input. SpecTalkZX enables ESP CTS flow control for the
  session when it is missing.
- Spectranext requires cartridge firmware `0.9-6fc153a3` or later. A 1.4.0
  installation keeps working; reinstall from `/install/` to update it.

### Fixed

- Classic holds incoming IRC data in the ESP when the receive buffer fills,
  avoiding discarded blocks of up to 2 KB.
- Native Next keeps up with larger MOTD and NAMES bursts: it receives during
  frame waits, drains up to 255 UART bytes per call, scrolls the chat with the
  Next's DMA (more than twice as fast) and parses bigger blocks while a burst
  is queued. Detected UART overflows discard damaged lines without joining
  their fragments or leaving reception muted.
- Native Next plays the mention beep with the same pitch and length at any
  CPU speed, and the key click now sounds like the NextZXOS click instead of
  a barely audible tick.
- Classic now works with an ESP whose CTS flow control is disabled, for
  example after a factory reset. Previously every ESP initialization attempt
  failed; now a failed attempt enables CTS for the current session, so the
  next retry or `!init` succeeds. The ESP's saved settings are never changed.
- Bookmark **A:AUTO** works while connected again. It saves the next startup
  choice without replacing the live server, channels or login credentials.
- `/msg` to a nick whose query window is open in the background no longer
  leaves the sent text, including service passwords, drawn in the input line.
- `!config` no longer labels the autojoin setting as `autologin`.
- An empty `nickpass=` or `authcmd=` line in the configuration file no longer
  erases the other service login.
- A failed configuration or bookmark save or delete keeps the previous file
  instead of leaving a damaged one.
- The native Next clock follows the active video frame rate, so it keeps
  correct time in 60 Hz and other video modes.
- Spectranext `!init` retries the clock synchronization as soon as the
  cartridge reports an IP address, keeping the active timezone.
- Quit, mode, channel and disconnect notifications no longer show garbled
  text. Friends found in a channel's name list are no longer missed while
  another notification is on screen.

## [1.4.0] - Proteus - 2026-09-04

### Added

- Native ZX Spectrum Next support as a self-contained `SPECTALK.NEX` file.
- Use of the Spectrum Next internal ESP and real-time clock.
- Target-specific About screens for Classic ZX, native Spectrum Next and the
  Spectranext cartridge.

### Changed

- Spectranext now keeps secondary screens and commands separate from incoming
  IRC data through cartridge memory paging.
- Native Next embeds help, themes, What's New and About data in the NEX file;
  no separate OVL or DAT files are needed.
- Native Next startup and `!init` can recover from an inherited or unresponsive
  ESP state. BREAK cancels initialization.
- Classic ZX and native Next try `/SYS` for bookmark files when
  `/SYS/CONFIG` is unavailable.
- The Spectranext installer artwork and package have been updated for 1.4.0.

### Release verification

- Classic: TAP **35,386 bytes**; BSS ends at **0xEFDD**, leaving **1,315
  bytes** before the receive ring; overlays **1705 / 1902 / 1573 / 1745 / 1934
  / 1798 / 1816 / 1973 bytes**; packed `SPECTALK.OVL` **14,510 bytes**.
- Native Next: `SPECTALK.NEX` **147,968 bytes**; resident **35,466 bytes**; BSS
  ends at **0xF086**, leaving **1,146 bytes**; overlays **1688 / 1882 / 1581 /
  1745 / 1965 / 1787 / 1816 / 1994 bytes**; embedded data **16,633 bytes**.
- Spectranext: TAP **36,512 bytes**; BSS ends at **0xF420**, leaving **224
  bytes**; overlays **1705 / 1922 / 746 / 2532 / 1490 / 1937 / 1816 / 1906
  bytes**; packed `SPECTALK.OVL` **14,374 bytes**.
- Spectranext resource: `SPCTX.INS` **3,296 bytes**, `SPCTX.PKG` **43,785
  bytes**, `SPCTX.SCR` **6,912 bytes**.

### Compatibility

- Classic ZX remains compatible with the 1.3.9 configuration format and
  command set. It still requires matching `SpecTalkZX.tap`, `SPECTALK.OVL` and
  `SPECTALK.DAT` files from one build.
- Native Next requires NextZXOS and a configured internal ESP.
- Existing Classic and Spectranext configuration and bookmark files need no
  migration.
- Spectranext requires cartridge firmware `0.9-6fc153a3` or later.

## [1.3.9.1] - Spectranext installation fix - 2026-08-30

The client remains SpecTalkZX 1.3.9 Juno. This maintenance release changes only
the Spectranext installer and storage handling.

### Fixed

- Installed program files now remain available after a power cycle.
- Later configuration changes now remain available after a power cycle instead
  of reverting to an earlier saved copy.
- Installation now starts through **Load Resource URL** in the Spectranext menu.

The installer labels this package `1.3.9-2`, the three-component form accepted
by the cartridge package format. Classic ZX is unchanged.

## [1.3.9] - Juno - 2026-08-28

### Added

- Native support for ZX Spectrum models equipped with the Spectranext
  cartridge.
- Guided Spectranext installation from
  `https://ignaciomonge.github.io/spectalkzx/`.
- Cartridge storage for configuration and five bookmark slots under `/CFG`.
- UDP/SNTP clock synchronization for Spectranext.
- Target-specific startup and About identification.

### Improved

- UART and UDP operations no longer wait indefinitely when hardware stops
  responding.
- Partial UDP sends stop safely instead of continuing with an incomplete
  packet.
- Configuration keys must match their complete names; unknown or truncated
  names are ignored.
- Long friend and ignore lists fit the configuration screen.
- File access no longer leaves stale keyboard input or damages visible
  interface state.
- About rejects incomplete animation data and remains responsive to IRC
  connection traffic.
- IRC registration errors and status messages display more reliably.

### Compatibility

- The Classic release uses `SpecTalkZX.tap`, `SPECTALK.OVL` and
  `SPECTALK.DAT`; all three files must come from the same release.
- Spectranext IRC is plaintext. IRC TLS on port 6697 is not supported by this
  target.
- Spectranext has no Z80-visible RTC. Selecting `tz=rtc` uses the last numeric
  timezone with SNTP.
- A power loss during a configuration or bookmark write can leave the file
  incomplete.

## [1.3.8] - Hermes - 2026-06-25

### Added

- Five-slot IRC bookmark manager with store, connect, delete and automatic
  startup controls.
- Session saving for server, port, joined channels and startup policy.
- `/mode`, `/reply`, `/notice` and direct `/0` through `/9` window switching.
- Paginated four-column `/names` view.
- Optional long-session channel count refresh with `!countsync`.
- Optional channel context separators with `!divider`.
- Local RTC clock mode with `!tz rtc` where supported.
- Animated, theme-aware About screen.

### Improved

- Bookmark slots keep their channel lists isolated.
- Autojoin waits for IRC registration and NickServ identification.
- `/names`, `/list` and `/search` handle long results and paging more clearly.
- NickServ identification accepts non-standard service names.
- Help paging, command prompts, IRC formatting and accented text handling are
  more reliable.
- About continues processing keepalive traffic while open.
- Notifications, cursor movement, status information and key repeat are more
  consistent.

### Compatibility

- esxDOS/divMMC storage is required.
- `SpecTalkZX.tap`, `SPECTALK.OVL` and `SPECTALK.DAT` must be copied together.

## [1.3.7] - Artemis II - 2026-04-06

### Added

- On-demand Help, About, Config, Status and What's New screens.
- Compact notifications for private messages, mentions and friends.
- Per-nick colours, word navigation, key repeat and an animated globe.
- Expanded connection and channel status information.

### Compatibility

- esxDOS/divMMC became mandatory.
- Releases from this version onward require the TAP, OVL and DAT files from the
  same archive.

Earlier releases are available on the
[GitHub Releases page](https://github.com/IgnacioMonge/SpecTalkZX/releases).

[1.5.0]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.5.0
[1.4.2]: https://github.com/IgnacioMonge/spectalkzx/releases/tag/v1.4.2
[1.4.1]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.4.1
[1.4.0]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.4.0
[1.3.9.1]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.3.9.1
[1.3.9]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.3.9
[1.3.8]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.3.8
[1.3.7]: https://github.com/IgnacioMonge/SpecTalkZX/releases/tag/v1.3.7
