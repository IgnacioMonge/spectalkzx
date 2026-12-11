# README screenshots

These scripts regenerate the `images/snapshot-*.png` captures from a real build,
running in ZEsarUX with the ZXESPEmu ESP modem. The client connects to a
fictional network, `irc.example.net` (ExampleNet), served on localhost, so no
public IRC server or account appears in the captures.

Requirements: Python 3, a ZXESPEmu checkout with ZEsarUX installed, and the
`ZXESPEMU` environment variable pointing at it.

```sh
export ZXESPEMU=/path/to/ZXESPEmu
python tools/screenshots/irc_fake.py &          # ExampleNet on 127.0.0.1:6667

# Classic: configuration and What's New (BUILD = a release build/ directory)
python tools/screenshots/shots.py classic BUILD \
  wait:75 'keys:!config' ascii:13 wait:5 shot:config.scr ascii:32 wait:3 \
  'keys:!changelog' ascii:13 wait:5 shot:changes.scr ascii:32
python tools/screenshots/scr2png.py build/screenshots/out/config.scr images/snapshot-config.png
python tools/screenshots/scr2png.py build/screenshots/out/changes.scr images/snapshot-changes.png

# Native Next: About with Layer 2 and sprites, captured as BMP
python tools/screenshots/shots.py next BUILD \
  wait:60 'keys:!about' ascii:13 wait:8 shot:about.bmp ascii:32
python tools/screenshots/bmp2png.py build/screenshots/out/about.bmp images/snapshot-about.png

# Spectranext run-from-the-web loading screen
python tools/screenshots/scr2png.py packaging/spectranext/loading.scr images/snapshot-run-from-web.png
```

`scr2png.py` and `bmp2png.py` produce the gallery format: the 256x192 screen
scaled 2.5x with box filtering, centred on a 682x520 black canvas.
`python tools/screenshots/test_scr2png.py` checks that geometry.

## README animations

`readme_media.py` writes `images/readme/`: the rainbow divider, the opening
carousel of the three platforms, the Next themes and the Spectranext GIFs of
split view, inbox, fonts and About. The carousel and theme animations reuse
the gallery captures `images/iris-*.png`; the carousel's name plate is typed
on the Spectranext input line, so it uses the program's own font. The
Spectranext GIFs need no
emulator window: the Z80 harness of `tools/test_about_entry_rx_cpu.py` runs a
Spectranext RELEASE build, so every frame is drawn by the program's own code.
Pass the directory that holds the build's TAP, OVL, DAT and maps (`build/`
after `make spectranext`):

```sh
python tools/screenshots/readme_media.py build                          # all assets
python tools/screenshots/readme_media.py build images/readme platforms  # one GIF
```

The Spectrum Next GIFs `iris-next-split.gif` and `iris-next-about.gif` come
from headless ZEsarUX sessions of the release NEX, set up as in `shots.py` but
with `channels=#spectrum,#next` and `timestamps=1`, while `irc_fake.py` serves
both channels. Timed `save-screen` bursts give the frames. Split view merges
repeats and keeps each frame's capture interval. ZEsarUX stalls while it saves
a screen, so the bursts caught 35 of the 48 About globe frames; each matched
one frame of `release/about_earth/earth_next_48.zip` pixel for pixel at the
sprite position. The About GIF therefore places all 48 of those frames, in
program order (47, then 0 to 46), on one captured About screen, at the
40 ms globe tick of the main loop (every two frames).

After editing any README, run `python tools/check_readme_i18n.py`: each
translation must keep the English guide's code, links, anchors, tables and
images.

## UART burst measurements

`tools/motd_probe.py --port 6667 --lines 150` replaces `irc_fake.py` for
MOTD/NAMES burst checks (run only one server on the port). It records 30 MOTD
and 12 NAMES PING marks, missing replies and corrupted PONG tokens in
`motd_probe2_results.txt`. A valid run requires `JOIN sent`, denominators 30/12
and `CORRUPT 0`; a session that never registers is not a passing measurement.

For the emulator, select 3.5 MHz before autoconnection:

```sh
python tools/screenshots/shots.py next BUILD \
  'zrcp:tbblue-set-register 7 0' 'zrcp:tbblue-get-register 7' wait:90
```

The installed ZXESPEmu ZEsarUX 13.0 UART bridge does **not** emulate a finite
Next RX FIFO, serial arrival timing or overflow flags: it reads TCP directly, so
emulator runs never lose data and only validate application integration. Burst
integrity needs real hardware. To compare builds without hardware, measure the
per-line cost of the linked image with `tools/next_rx_throughput.py build/next`.
