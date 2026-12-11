<a id="top"></a>

<p align="center">
  <img src="images/spectalkzx-banner.png" alt="SpecTalkZX" width="90%">
</p>

<h3 align="center">IRC in 64 columns for the ZX Spectrum, the Spectrum Next and the Spectranext cartridge</h3>

<p align="center">
  <a href="https://github.com/IgnacioMonge/SpecTalkZX/releases/latest"><strong>Download</strong></a>
  &nbsp;·&nbsp; <a href="#install"><strong>Install</strong></a>
  &nbsp;·&nbsp; <a href="#start"><strong>Quick start</strong></a>
  &nbsp;·&nbsp; <a href="#commands"><strong>Commands</strong></a>
  &nbsp;·&nbsp; <a href="CHANGELOG.md"><strong>Changelog</strong></a>
</p>

<p align="center">
  <sub><strong>English</strong> · <a href="READMEsp.md">Español</a> · <a href="READMEfr.md">Français</a> · <a href="READMEde.md">Deutsch</a> · <a href="READMEzh.md">简体中文</a> · <a href="READMEja.md">日本語</a> · <a href="READMEpl.md">Polski</a></sub>
</p>

<p align="center">
  <img src="images/readme/iris-platforms.gif" width="100%" alt="Classic ZX, Spectrum Next and Spectranext in a carousel: the platform in front, named below, shows chat, split view, the inbox, About, What’s New and the themes before the next one turns to the front">
</p>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

This guide covers **1.5.0 Iris**. [Download the latest stable release](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).

**Get started** · [What’s new](#whats-new) · [Tour](#tour) · [Requirements](#requirements) · [Installation](#install) · [Quick start](#start)<br>
**Using SpecTalkZX** · [Interface](#interface) · [Keyboard](#keyboard) · [IRC](#irc) · [Service login](#login) · [Commands](#commands) · [Configuration](#config)<br>
**Reference** · [Spectranext limits](#spectranext) · [Build](#build) · [Troubleshooting](#help) · [License](#credits)

<a id="whats-new"></a>

## What’s new in Iris

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-split.gif" width="100%" alt="Two channel panes receive messages side by side; the focus tag moves between them"><br>
      <strong>Split view</strong> · Spectranext · <code>!split</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-inbox.gif" width="100%" alt="A mention makes the envelope blink in the status bar; the inbox lists recent mentions"><br>
      <strong>Mention inbox</strong> · Spectranext · <code>!inbox</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-themes.gif" width="100%" alt="The same chat in the four themes, from the platform banner to Alto"><br>
      <strong>Four themes</strong> · Spectrum Next · <code>!theme 1</code>–<code>4</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-fonts.gif" width="100%" alt="The same chat in Alto, switching between the Spectalk and Bow Commander fonts"><br>
      <strong>Two chat fonts</strong> · Spectranext · <code>!font bow</code>
    </td>
  </tr>
</table>

1. **Split view.** With two windows open, press **Caps Shift + 4** or type `!split` to follow both conversations side by side. Each pane scrolls independently. Press **Caps Shift + 3** to switch the pane you type in and keep your draft.

2. **Mention inbox.** A blinking envelope tells you someone mentioned you in a channel. Open `!inbox` to read recent mentions, then press the channel’s window number to jump back into the conversation.

3. **Server history in window `0`.** Server and network-service notices collect here. A `+` marks unread activity. Return to window `0` to read up to 13 lines of recent output. Replies to commands such as `/whois` stay in the window where you asked for them.

4. **Faster 64-column chat.** Iris draws text faster and keeps up better with incoming messages as the screen scrolls, especially in busy channels.

5. **Paged memory on 48K, 128K and Spectrum Next.** Classic now comes as two builds. The **48K** build preloads modules, fonts, Help and both globes into divMMC RAM at startup, so a normal session reads nothing more from SD. With 256 KiB or more, the entire `SPECTALK.DAT` resource file also stays in divMMC RAM. The **128K** build preloads the modules and the entire `SPECTALK.DAT` into the Spectrum's own RAM banks. The **Next** now executes ten modules directly from MMU pages, up from eight in Triton. All three keep the mention inbox and server history in banked RAM.

6. **Alto and new platform banners.** Alto, the fourth theme, pairs a striped header with a monochrome chat display. All three platforms have new banners. The native Next has its own Layer 2 design, rainbow divider and sphere connection indicator.

7. **A second chat font.** Choose the Bow Commander lettering with `!font bow` or return to the original with `!font spectalk`. Both display `á é í ó ú ñ Ñ ¿` in incoming messages. `!save` remembers your choice.

> [!TIP]
> Upgrading from Triton? Keep your configuration and bookmarks. Classic has separate 48K and 128K ZIPs: install the program, OVL and DAT from one of them. On Spectranext, install all three from the same release. Native Next comes as one NEX. [Full changelog](CHANGELOG.md).

<a id="tour"></a>

## A tour of Iris

Theme 1 uses each platform’s own banner. Themes 2, 3 and 4 are The Terminal, The Commander and Alto. You can use either chat font with any theme. Changing the font clears the active chat pane.

<table>
  <tr>
    <td width="33%" align="center">
      <a href="images/iris-classic-theme.png"><img src="images/iris-classic-theme.png" width="100%" alt="Chat under the Classic banner with its four slanted stripes"></a><br>
      <strong>Classic ZX</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-next-theme.png"><img src="images/iris-next-theme.png" width="100%" alt="Black chat area with a rainbow divider and dark blue input line"></a><br>
      <strong>Spectrum Next</strong>
    </td>
    <td width="33%" align="center">
      <a href="images/iris-spectranext-theme.png"><img src="images/iris-spectranext-theme.png" width="100%" alt="Chat under the Spectranext banner"></a><br>
      <strong>Spectranext</strong>
    </td>
  </tr>
</table>

Open `!about` for the rotating globe or `!changelog` for the Iris release highlights.

<table>
  <tr>
    <td width="50%" align="center">
      <img src="images/readme/iris-about.gif" width="100%" alt="The wireframe globe of The Terminal theme turns, then the colour globe of theme 1"><br>
      <strong>About</strong> · Spectranext · <code>!about</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-about.gif" width="100%" alt="The photographic Earth turns over the Layer 2 star field on Spectrum Next"><br>
      <strong>About</strong> · Spectrum Next · <code>!about</code>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <a href="images/iris-next-changelog.png"><img src="images/iris-next-changelog.png" width="100%" alt="Portrait of Iris beside the release highlights on Spectrum Next"></a><br>
      <strong>What’s New</strong> · Spectrum Next · <code>!changelog</code>
    </td>
    <td width="50%" align="center">
      <img src="images/readme/iris-next-split.gif" width="100%" alt="Two channel panes on Spectrum Next fill with new messages as they arrive"><br>
      <strong>Split view</strong> · Spectrum Next · <code>!split</code>
    </td>
  </tr>
</table>

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="requirements"></a>

## What you need

| Target | Computer | Storage | Network |
|---|---|---|---|
| Classic 48K | ZX Spectrum 48K or compatible | Boots from divMMC/esxDOS SD storage. The divMMC requires at least 128 KiB of its own RAM | ZX-Uno-compatible UART, such as divTIESUS, with an ESP8266 running ESP-AT at 115200 baud |
| Classic 128K | ZX Spectrum 128K, +2, +2A, +3 or compatible | Boots from divMMC/esxDOS SD storage | Same as Classic 48K |
| Native Next | ZX Spectrum Next with NextZXOS/esxDOS | SD card for the NEX and writable `/SYS/CONFIG` or `/SYS` | Configured internal ESP |
| Spectranext | ZX Spectrum model supported by the Spectranext cartridge | Local cartridge XFS for configuration and bookmarks | Cartridge Wi-Fi; firmware `1.0` or later |

Each Classic build uses <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> and
<code>SPECTALK.DAT</code>. Keep all three files from the same release and the same build: 48K and 128K files do not mix.
Native Next uses one self-contained <code>SPECTALK.NEX</code>. Spectranext installs
its matching files in cartridge storage from the web; its
<code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code> and
<code>SPECTALK.DAT</code> must also come from the same release.

<a id="install"></a>

## Installation

### Classic ZX / divMMC

1. Download the **Classic 48K** ZIP for a 48K, or the **Classic 128K** ZIP for a
   128K, +2, +2A or +3, from the
   [latest published release](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Copy <code>SpecTalkZX.tap</code>, <code>SPECTALK.OVL</code> and
   <code>SPECTALK.DAT</code> into the same directory on the SD card.
3. Configure the ESP-AT bridge for **115200 baud**. Wi-Fi credentials can be
   prepared with [NetManZX](https://github.com/IgnacioMonge/NetManZX) or an
   equivalent ESP-AT setup tool. If the ESP has CTS flow control disabled, the
   first startup attempt reports `FAIL`; press a key and the retry enables it
   for the session.
4. Load <code>SpecTalkZX.tap</code>, wait for the network indicator and connect
   to IRC.

### Native Spectrum Next

1. Download the **Spectrum Next** ZIP from the
   [latest published release](https://github.com/IgnacioMonge/SpecTalkZX/releases/latest).
2. Configure the Spectrum Next internal ESP for the desired Wi-Fi network.
3. Copy <code>SPECTALK.NEX</code> to the Next SD card.
4. Launch it from the NextZXOS browser. Configuration and bookmarks are written
   under <code>/SYS/CONFIG</code>, with <code>/SYS</code> as a fallback.

### Spectranext cartridge

Both options need cartridge firmware `1.0` or later and a Wi-Fi connection.
With older firmware SpecTalkZX stops at startup with
`FIRMWARE OUTDATED: SEE README`; update the cartridge firmware first.
Configuration and bookmarks always stay in local XFS under <code>/CFG</code>.

**Run from the web.** Nothing is installed, and you always get the published
release.

1. In the Spectranext menu, select **Load Resource URL** and enter:
   <code>https://ignaciomonge.github.io/spectalkzx/</code>.
2. SpecTalkZX starts after a short loading screen; any key skips it.

**Install for use without the web.**

1. Select **Load Resource URL** and enter:
   <code>https://ignaciomonge.github.io/spectalkzx/install/</code>.
2. The guided installer validates the package, writes
   <code>SPECTALK.TAP</code>, <code>SPECTALK.OVL</code>,
   <code>SPECTALK.DAT</code> and <code>SPCTX.ZX</code> to local XFS, then
   launches the client.
3. Afterwards start <code>SPCTX.ZX</code> from local XFS. To update, run the
   installer again; <code>/CFG/SPECTALK.CFG</code> and the five bookmark files
   are preserved.

<a id="start"></a>

## Quick start

```text
/nick YourNick
/server irc.libera.chat 6667
/join #spectrum
```

Useful first setup:

```text
!theme 1
!timestamps smart
!notif on
!nickcolor on
!save
```

To save a complete session, open `!bm`. In bookmarks: **UP/DOWN** selects a slot, **S** stores the current server/channel snapshot, **A** marks it for startup, **ENTER** connects, **D** deletes, and **BREAK** saves/exits. **A** cycles autoconnect, autoconnect with autojoin, and off for the next startup; it also works while connected without changing the current session.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="interface"></a>

## Using SpecTalkZX

The status bar shows your nick, the active window, network, modes, user count, clock, away indicator and connection state. Window `0` belongs to the server. Windows `1`–`9` hold channels or private chats. Switch directly with `/0`–`/9` or `!0`–`!9`. Channel names can be up to 21 characters including the leading `#` or `&`. Longer names produce an error. If a server forces you to join one, the client leaves it.

**While chatting.** Bottom-row notifications use the small Ikkle-4 font. Press **ENTER** on a private-message notification to open the conversation. Channel mentions collect in `!inbox` for the current session. **BREAK** closes the inbox, and disconnecting empties it.

**Reading the chat.** Use `!nickcolor` for per-nick colours, `!timestamps` for off, on or smart timestamps, and `!divider` for channel separators. In split view the timestamps stack beside each pane. The highlighted header shows where your next message will go.

<a id="keyboard"></a>

### Keyboard controls

| Key | Action |
|-----|--------|
| **ENTER** | Send message, run command, or accept an action |
| **EDIT** | Open or close the channel selector. `!` marks a mention and `+` marks other unread activity. |
| **INV VIDEO** (Caps Shift + 4) | Turn split view on or off (`!split`) |
| **TRUE VIDEO** (Caps Shift + 3) | In split view, focus the other pane. With EDIT open, the highlighted tab stays selected. ENTER opens it in the focused pane. |
| **DELETE** | Delete character behind cursor |
| **LEFT/RIGHT** | Move cursor or selection |
| **UP/DOWN** | Command history or row selection |
| **Symbol Shift + LEFT/RIGHT** | Word-by-word cursor movement |
| **Symbol Shift + DELETE** | Delete previous word |
| **BREAK** | Dismiss notification, cancel paging (also after 75 to 90 seconds without a key), or leave a secondary screen |
| **ENTER on PM notification** | Open a private chat with the sender |

<a id="irc"></a>

## IRC behaviour

- Supports the usual IRC workflow: `JOIN`, `PART`, `QUIT`, `NICK`, `PRIVMSG`, `NOTICE`, `TOPIC`, `MODE`, `KICK`, `WHO`, `WHOIS`, `LIST`, and `NAMES`.
- Supports CTCP `VERSION`, `PING`, `TIME`, and `ACTION`. After a reply,
  further CTCP requests get none for 2 to 3 seconds.
- Notices from other users appear as `-nick- message`, with a timestamp when enabled.
- NickServ can be used manually with `/id` or automatically with `nickpass=`, which is sent after the MOTD.
- `nickserv=` can override the service nick when a network does not use standard `NickServ` naming.
- Friends are monitored through `!friend`; JOIN/NAMES results generate compact notifications.
- Ignores are managed with `/ignore`, including `-nick` removal.
- Away state supports manual `/away` and idle `!autoaway`.
- Connection checks detect silent disconnects and remain active during About.
- Own nicks are limited to 17 characters. `/nick` shortens longer names; a longer nick set with `/raw` on a server that allows it is not recognised as your own (your JOIN, PART, KICK and MODE lines) until you reconnect.
- Long sessions keep channel user counts more stable through NAMES handling and optional `!countsync`.

<a id="login"></a>

### Service login

Identify as usual on any network and SpecTalkZX learns how you did it:

```text
/msg NickServ IDENTIFY account secret
/msg NiCK IDENTIFY account secret
/msg Q@CServe.quakenet.org AUTH account secret
```

- **Detection.** A private message whose first word is `IDENTIFY`, `AUTH` or
  `LOGIN`, in any case, is a login, whether you type it with `/msg` or in the
  service's query window. It is sent without showing the password on screen.
  `/login service command [arguments]` does the same for any other command
  word.
- **Confirmation.** The server, not the service's wording, confirms it: user
  mode `+r` on your nick (UnrealIRCd, InspIRCd, ircu, Hybrid, IRC-Hispano) or
  numeric `900` (Solanum, Libera). A rejected password produces neither, so it
  is never saved. Until then the login is pending, and `!save` and bookmark
  `S:STORE` reject it.
- **Saving.** A confirmed login is saved automatically: into the bookmark it
  was loaded from, or into the current configuration after a manual `/server`
  connection, where `S:STORE` can link it to a bookmark. A failed write is
  reported and left for a manual `!save`.
- **Next connection.** The saved login, or `nickpass=`, is sent once after
  the MOTD. Autojoin waits for `+r` or `900`, or 5 seconds if neither comes.
- **Retrying.** A new login replaces a pending one, so a mistyped password can
  be corrected straight away. A pending login is discarded on disconnect (or by
  an `/id` too long to store), and the login in use before it, if any, comes
  back for the next connection. The last confirmed one also stays on disk.
- **Limits.** One service destination of up to 31 characters and a command of
  up to 63; channels, several destinations and `|` are rejected. The command is
  replayed verbatim and stored as plaintext in configuration and bookmark
  files, so only reusable credentials work. SASL, CertFP and changing OTP/TOTP
  codes are not supported. `/pass` handles the IRC server password separately;
  `/raw` does not teach a service login.
- `/id` and `nickpass=` remain available as the classic IDENTIFY path.

<a id="commands"></a>

## Command reference

### Local commands

| Command | Alias | Description |
|---------|-------|-------------|
| `!help` | `!h` | Show command help |
| `!status` | `!s` | Show connection, latency, uptime, and window status |
| `!init` | `!i` | Restart the network connection |
| `!config` | `!cfg` | Show all current settings |
| `!theme N` | | Switch theme `1`, `2`, `3`, or `4` |
| `!font NAME` | | Switch main font `spectalk` (default) or `bow`; clears the focused chat area, `!save` keeps it |
| `!about` | | Animated About screen |
| `!changelog` | | What's New screen |
| `!bookmarks` | `!bm` | Open the IRC bookmark manager |
| `!inbox` | | Read recent mentions; envelope = unread; `0`–`9` opens a window |
| `!split` | `!sp` | Split view: the current window on the left (focused), the previous one on the right; the selector, `/0-9` and `/close` act on the focused pane; needs two windows |
| `!save` | `!sv` | Save config and current session |
| `!autoconnect` | `!ac` | Toggle startup server connection |
| `!autojoin` | | Toggle replay of saved channels after registration |
| `!tz` | | Show/set timezone `-12`..`+12`; `rtc` uses a supported local RTC |
| `!timestamps` | `!ts` | Cycle off/on/smart timestamp modes |
| `!notif` | `!nf` | Toggle notifications |
| `!beep` | | Toggle mention sound |
| `!click` | | Toggle key click |
| `!traffic` | | Toggle JOIN/PART/QUIT presence noise |
| `!divider` | | Toggle channel context separators |
| `!countsync` | `!cs` | Toggle idle user-count resync |
| `!autoaway` | `!aa` | Auto-away after N minutes, `0` disables |
| `!friend` | | List or toggle tracked friends |
| `!nickcolor` | `!nc` | Toggle per-nick colours |
| `!clear` | `!cls` | Clear chat area |

Toggle commands with no argument alternate their state; they accept `on`/`off`/`1`/`0`.
`!timestamps` also accepts `smart`.

### IRC commands

| Command | Alias | Description |
|---------|-------|-------------|
| `/server [host [port]\|host:port]` | `/connect` | No args: show state or reconnect saved server; otherwise connect to the given host |
| `/nick [name]` | | View or set nick |
| `/pass [password\|clear\|none]` | | Show password status, set the next connection password, or remove it with `clear`/`none` |
| `/id [password]` | | Identify with NickServ or configured service nick |
| `/login service command [arguments]` | | Send a service login command; server `+r` or `900` confirms it |
| `/join channel\|#channel\|&channel` | `/j` | Join a bare, `#`- or `&`-prefixed channel |
| `/part [#channel\|&channel] [message]` | `/p` | Leave the current or named `#`/`&` channel |
| `/msg nick text` | `/m` | Send private message |
| `/reply text` | | Reply to the last PM sender |
| `/notice target text` | | Send IRC NOTICE |
| `/query nick` | `/q` | Open a private query window |
| `/close` | | Close current query or part current channel |
| `/quit [message]` | | Disconnect, with confirmation guard |
| `/me action` | | Send CTCP ACTION |
| `/away [message]` | | Set or clear away |
| `/raw command` | | Send raw IRC command |
| `/whois nick` | `/wi` | Show WHOIS information |
| `/who [channel\|nick]` | | Search users; defaults to the current channel |
| `/list pattern` | `/ls` | List channels |
| `/names [#channel\|&channel]` | | Paginated grid of users in the current or named channel |
| `/topic [#channel] [text]` | | View/set topic; target and text are optional |
| `/mode [args]` | | View/set channel or target modes |
| `/search #pattern\|nick` | | Search LIST channels with `#pattern` or WHO users with `nick` |
| `/ignore [nick]` | | List, add, or remove ignored nicks (`-nick`) |
| `/kick nick [reason]` | `/k` | Kick from current channel |
| `/channels` | `/w` | List open windows |
| `/0`..`/9` | | Switch to a numbered window |

`/pass password` prepares the password for the next connection, including a new
host or port selected with `/server`. The client sends IRC `PASS` during
registration. The password then belongs to that host and port. Changing
either clears the inherited password unless you prepare another with `/pass`
first. Selecting a bookmark loads its own password, replacing any prepared one.

Manual server names can contain up to 31 characters. The port accepts up to
five decimal digits and defaults to 6667.

The numeric `!0`..`!9` and `/0`..`/9` forms select numbered windows directly.

See [Service login](#login) for how `/login` learns and replays a
login.

<a id="config"></a>

## Configuration

SpecTalkZX writes the current configuration with `!save`. Classic and native
Next load `SPECTALK.CFG` from `/SYS/CONFIG/`, with `/SYS/` as a fallback.
Spectranext loads `/CFG/SPECTALK.CFG` from local cartridge XFS.

Copy [SPECTALK.CFG.example](SPECTALK.CFG.example) as `SPECTALK.CFG` to start
with an editable configuration.

```ini
nick=MyNick
server=irc.libera.chat
port=6667
pass=
nickpass=myNickServPassword
nickserv=NickServ
autoconnect=1
autojoin=1
channels=#spectrum,#zx
theme=1
font=spectalk
timestamps=2
autoaway=15
beep=1
click=1
traffic=1
divider=1
countsync=1
tz=1
notif=1
nickcolor=1
friends=Friend1,Friend2
ignores=NoisyNick
```

<details>
<summary><strong>All supported settings</strong></summary>

| Setting | Values | Notes |
|---------|--------|-------|
| `nick` | IRC nick | Default nick |
| `server` | Hostname/IP | IRC server |
| `port` | Decimal port | Default IRC port is `6667` |
| `pass` | Text or empty | Server password |
| `nickpass` | Text or empty | NickServ password for `/id` / auto-identify |
| `authcmd` | Text | Confirmed `/login` command, written by SpecTalkZX as plaintext; an empty value is ignored |
| `nickserv` | Nick or empty | Service nick override, for non-standard networks |
| `autoconnect` | `0`/`1` | Connect to saved server at startup |
| `autojoin` | `0`/`1` | Join saved `channels` after IRC registration |
| `bookmark` | `0`, `1`–`5`, `128`–`133` | Startup choice saved by **A**; overrides the current profile at boot |
| `channels` | Comma-separated channels | Session restore channel list |
| `theme` | `1`, `2`, `3`, `4` | Colour theme |
| `font` | `spectalk`, `bow` | Main font, read at startup; other values use `spectalk` |
| `timestamps` | `0`, `1`, `2` | Off, on, smart |
| `beep` | `0`/`1` | Mention sound |
| `click` | `0`/`1` | Key click sound |
| `traffic` | `0`/`1` | JOIN/PART/QUIT traffic display |
| `divider` | `0`/`1` | Channel context separators |
| `countsync` | `0`/`1` | Idle user-count resync |
| `notif` | `0`/`1` | Bottom-row notifications |
| `nickcolor` | `0`/`1` | Per-nick colours. Without it the theme decides; `!theme` applies the new theme's choice |
| `autoaway` | `0`-`60` | Idle minutes, `0` disables |
| `tz` | `-12`..`+12` or `rtc` | Numeric SNTP offset or a local RTC where supported |
| `tzlast` | `-12`..`+12` | Last numeric timezone used when leaving RTC mode |
| `friends` | Comma-separated nicks | Up to five tracked friends |
| `ignores` | Comma-separated nicks | Up to five ignored nicks |

</details>

Notable settings:

- `bookmark=1`–`5` selects a stored server for startup; `129`–`133` also enables autojoin. `128` disables both; absent or `0` uses the ordinary configuration. **A** saves this choice with **BREAK**. A missing selected bookmark prevents automatic connection. Explicit `!autoconnect` or `!autojoin` commands return to the current profile.
- `autoconnect=1` connects to the saved server on startup.
- `!save` keeps up to nine channel names in `channels=`, including when the configuration exceeds 512 bytes.
- `autojoin=1` replays the saved `channels=` list after IRC registration and after any required NickServ grace period.
- On Classic and native Next, `tz=rtc` uses a detected local RTC. Spectranext
  has no Z80-visible RTC: it uses UDP/SNTP and falls back from `rtc` to
  `tzlast`.
- `divider=0` hides future channel context separators.
- `countsync=0` disables idle count refresh after long sessions.
- `friends=` and `ignores=` hold up to five nicks each.

Bookmark files use `/SYS/CONFIG/SPTBM1.CFG` through `SPTBM5.CFG` on Classic
and native Next, falling back to `/SYS/SPTBM1.CFG` through `SPTBM5.CFG` when
`/SYS/CONFIG` is absent. Spectranext uses `/CFG/SPTBM1.CFG` through
`SPTBM5.CFG`.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<a id="spectranext"></a>

## Spectranext limits

- IRC uses plaintext on the configured server port. The cartridge exposes TLS
  only on its fixed port-443 service, so IRC TLS on port 6697 is unavailable.
- The cartridge exposes no RTC to Z80 software. Spectranext uses UDP/SNTP;
  `tz=rtc` falls back to the last numeric timezone stored in `tzlast`.
- SpecTalkZX uses one cartridge network connection at a time. Clock
  synchronization runs before the IRC connection opens.
- Configuration and bookmarks are saved in XFS. A power loss during a write can
  leave the file incomplete.

<a id="build"></a>

## Building from source

Requirements: z88dk with SDCC support, GNU Make, Python 3.10 or newer, and a
POSIX-compatible shell toolset. On Windows, w64devkit provides the required
Make and shell utilities. Pillow >=9.1 is required for the image tools and
preflight checks. Install it for the interpreter selected by `PYTHON`:

```sh
export PYTHON=python3.10
"$PYTHON" -m pip install -r requirements-build.txt
make check NO_COLOR=1
```

```sh
# Classic 48K (same as make classic48)
make NO_COLOR=1

# Classic 128K
make classic128 NO_COLOR=1

# Native Spectrum Next
make next NO_COLOR=1

# Spectranext, and its run-from-the-web resource in build/spectranext-direct/
make spectranext NO_COLOR=1 SPXN_DIR=/path/to/Spectranext/driver
make spectranext-direct NO_COLOR=1 SPXN_DIR=/path/to/Spectranext/driver

# Release builds
make release NO_COLOR=1
make release NO_COLOR=1 PLATFORM=classic128
make release NO_COLOR=1 PLATFORM=next
make release NO_COLOR=1 PLATFORM=spectranext SPXN_DIR=/path/to/Spectranext/driver
```

Build outputs:

- `build/SpecTalkZX.tap`
- `build/SPECTALK.OVL`
- `build/SPECTALK.DAT`
- `build/SPECTALK.NEX` from `make next` (self-contained native Next image)
- `build/spectranext-direct/` from `make spectranext-direct` (`boot.zx`, TAP,
  OVL, DAT and listing, ready to host over HTTPS)

Both Classic builds use the same TAP, OVL and DAT names: copy one build's
files elsewhere before you make the other.

The Spectranext target also needs the `driver` directory from the
**SpectraNext v1.0.0 SDK**, selected with `SPXN_DIR`.

<a id="help"></a>

## Troubleshooting

| Problem | Check |
|---|---|
| Classic indicator stays red | ESP-AT bridge wiring, power and 115200 baud |
| Classic startup shows `FAIL` once | Press a key: the retry enables ESP CTS flow control for the session |
| Spectranext cartridge is not detected | Cartridge present and local XFS `/CFG` available |
| Spectranext shows `FIRMWARE OUTDATED: SEE README` | Update the cartridge firmware to `1.0` or later |
| Indicator is ready but IRC will not connect | Wi-Fi credentials, hostname and plaintext IRC port |
| Startup stops on esxDOS/DAT | Classic divMMC mounted; all three files together and from one build |
| Help/About/bookmarks fail | `SPECTALK.OVL` or `SPECTALK.DAT` is missing or stale |
| Every command answers `Unknown command`, or messages are blank or garbled | The program and `SPECTALK.DAT` are not from the same build: install all the files of one release again |
| Spectranext: some messages are blank but commands work, and the Inbox or split view is unavailable | The cartridge did not grant its memory pages, which may happen after several restarts: try switching the Spectrum off and on |
| Spectranext does not start or install | Firmware `1.0` or later, Wi-Fi connected, and **Load Resource URL** `https://ignaciomonge.github.io/spectalkzx/` (or `/install/`) |
| Clock remains at `00:00` | SNTP access and numeric timezone; Classic and native Next may also use `!tz rtc` |
| NickServ identify fails | Use `/id`, `nickpass=` or the `nickserv=` override |
| Too much JOIN/PART noise | Toggle `!traffic` |
| Channel counts drift | Keep `!countsync` enabled or run `/names` |
| Accented text looks odd | Chat supports Spanish accents and `ñ`/`Ñ` from UTF-8 or Latin-1; other characters and notifications use simplified forms |
| `/reply` has no target | Receive a PM first so its sender can be remembered |

<a id="credits"></a>

## License and credits

SpecTalkZX is free software released under the **GNU General Public License
v2.0**.

Includes code derived from:

- **BitchZX** IRC client.
- Einar Saukas’s ZX0 decoder for the native Next artwork. [BSD 3-Clause license](release/about_earth/ZX0-LICENSE.txt).
- UART driver work by **Nihirash**.
- **Ikkle-4** mini font by Jack Oatley.
- The `bow` main font, adapted from the 4×8 font of **Bow Commander**
  (Shrek / MB Maniax, 2026), as shipped in the Spectranext firmware 1.3
  browser; public domain.

<p align="center"><img src="images/readme/iris-divider.svg" width="100%" height="4" alt=""></p>

<p align="center">
  <strong>M. Ignacio Monge Garcia</strong> · 2025–2026<br>
  <em>Connecting the ZX Spectrum to IRC since 2025.</em><br>
  <sub><a href="#top">Back to top</a></sub>
</p>
