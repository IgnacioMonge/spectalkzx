# Terminal About: wireframe Earth study

Standalone TAP for a ZX Spectrum 48K, standard 256×192 ULA at 3.5 MHz.
The green wireframe Earth keeps all 48 original 80×80 raster frames exactly:
simplified coastlines, dotted graticule, hidden back faces and a 12° tilt.
The existing About logo and Ikkle font are reused. The application now reuses these line frames for themes 2/4; its production
renderers and measured constraints are described in `docs/overlay_map.md`.

From the checkout root:

```sh
"$PYTHON" tools/mockup_wireframe.py
"$PYTHON" tools/test_wireframe_cpu.py
ZXESPEMU=/path/to/ZXESPEmu "$PYTHON" tools/test_mockup_wireframe.py
```

Build requirements: existing Pillow and z88dk (`z80asm`, `z88dk-appmake`);
CPU checks additionally use `z88dk-ticks`. No new dependencies are installed.
Outputs are under `build/wireframe/`. Load `WireGlobe.tap` with `LOAD ""`.
The tape contains its screen and all animation data; no network, SD or esxDOS.

- **SPACE:** pause/resume.
- **M:** advance one frame while paused.
- **Q:** return to BASIC.

## Representation and cadence

The first study stored 38400 B of complete frames and waited five interrupts
per frame (10 fps). The current build deduplicates the graticule into seven
exact raster variants, then encodes each complete frame as changes from its
selected graticule. It reuses the project's `about_earth_polish.encode_delta`
and the same SKIP/COPY byte format as production `earth_apply_delta`.

A shared set of 74 scanline spans covers every potentially lit pixel, reducing
each raster to 608 B. Preparation copies the graticule into a private buffer
and applies the pre-composed replacement bytes; there is no runtime OR or
trigonometry. Presentation copies the prepared spans into the ULA under DI.
Preparation runs with IM1 enabled. ROM FRAMES sets a two-tick deadline instead
of adding HALTs after rendering: nominally 25 fps and 1.92 seconds per turn.

The locally generated, linked streams are trusted internal assets. The build
round-trips every stream and the CPU test checks exact pixels and write bounds.
The production Classic/Spectranext renderer instead streams fixed-size compact
frames and rejects short reads; this standalone experiment keeps all data in RAM.

## Measured comparison

| Metric | Raw baseline | Current |
|---|---:|---:|
| TAP | 46204 B | 29111 B (-37.0%) |
| Loaded payload | 39165 B | 22072 B (-43.6%) |
| Animation payload + workspace | 39165 B | 22680 B (-42.1%) |
| Presentation rate in ZEsarUX 48K | 10 fps | 25 fps |
| Linked renderer, no IRQ/contention | 18034 T | 37264–46528 T |

The current renderer averages 41857.8 T. It spends more CPU than raw frame
copying in exchange for storage savings. The visible speed gain comes from
the shorter frame deadline, not a claim of fewer cycles than the raw baseline.
An intermediate ZX0 coast decode plus full-raster OR measured 87619–103396 T
and was replaced by the faster SKIP/COPY design. No ZX0 dependency remains.

The independent Gemini/Antigravity review through Agent Bridge identified the
shared graticule, circular spans and pre-composed SKIP/COPY route. Its proposed
figures were treated as estimates; the numbers above come from local builds,
linked CPU execution and ZEsarUX. Claude did not join the review.

## Memory map

| Region | Address / bytes |
|---|---|
| Screen, loaded separately | `$4000..$5AFF`, 6912 B |
| Code and initialized state | `$6000..$6315`, 790 B |
| 48 pairs of patch/grid pointers | `$6316..$63D5`, 192 B |
| Seven compact graticules | `$63D6..$7475`, 4256 B |
| Patch streams | `$7476..$B637`, 16834 B |
| Runtime frame buffer (BSS, omitted from TAP) | `$B638..$B897`, 608 B |
| BSS end | `$B898` |
| Free before stack reserve | 17512 B to `$FD00` |
| Private stack | `$FD00..$FEFF`, SP initially `$FF00` |
| Distance from BSS end to initial SP | 18024 B |

`SPCTLK*.OVL` and `SPECTALK.OVL` are **N/A** for this standalone build.
The frame buffer is fully initialized from the selected graticule before use.
The stack and all source data lie outside the decoder destination.

## Verification and remaining limits

- All 48 globe frames equal the retained raw baseline byte for byte.
- Linked CPU execution: 48 exact outputs; writes confined to globe spans,
  frame buffer and the test stack. `cpu.json` records per-frame timings.
- ZEsarUX 13.0: clean 48K TAP boot; 75 consecutive transitions in 3 seconds;
  all 48 complete screens match expected pixels and attributes; pause, step,
  wrap, resume and exit pass. `verification.json` includes the TAP SHA-256.
- `emulator.png` is native 256×192; `emulator-4x.png` and `emulator.gif` use
  nearest-neighbour 1024×768. The GIF assembles verified paused captures at
  40 ms/frame; it is not a physical timing recording.

The raw baseline and its CPU results are retained locally in
`build/wireframe-baseline/`. **HW PENDING:** physical cadence, tearing, keyboard
behaviour and a second emulator are unverified. IRC/UART coexistence and a
full application build are outside this isolated prototype. Production will
need its own storage, buffer ownership and timing budget. Coastlines are an
original simplified sketch, not cartographic data.
