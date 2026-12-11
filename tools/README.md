# Tools

Use `make NO_COLOR=1` for normal builds. Call tools directly only when working on the tool or regenerating its specific asset.

Classic Inbox regression: run `test_classic_inbox_ram_cpu.py <artifact-folder>`
for actual banked transfers, capture, SD fallback and overlay isolation. Run
`test_inbox_cpu.py <artifact-folder>` and again with `--classic-ram` for the
same wrapping, thirteen-row capacity, viewer, themes and parser checks on both
backends. These CPU fixtures do not replace hardware validation.

`test_classic_earth_ram_cpu.py <artifact-folder>` compares banked globe frames
against SD in all themes, checks that warm playback does no SD I/O, preserves
the Inbox/SPCTLK10 region, and rejects incomplete cache fills.

## Build tools

- `bpe_build.py`: prepares compressed source and generates `SPECTALK.DAT`.
- `bpe_compress.py`: compresses text intended for the screen.
- `gen_overlay_defs.py`: generates overlay symbols from the program map.
- `gen_whatsnew.py`: builds the What's New data from the files in `release/`.
- `overlay_atlas_probe.py`: packs the overlay files into `SPECTALK.OVL`.

## Other files

- `readme.txt`: Ikkle-4 font license/credit note.

The remaining files are validation tools or standalone experiments. Normal
builds run the required checks automatically; call an individual tool only
when changing or verifying that tool's output.

`probe_divmmc_fonts.py` is an isolated Classic experiment, not a production
build option. It extracts the current renderers and compares RAM fonts with
recoverable bank-15 reads, including paired characters, double-height text,
Ikkle notifications, ABOUT and scroll. Run with the host Python interpreter;
it needs `sjasmplus` and `z88dk-ticks`. Results go to `build/divmmc-fonts/`.
Add `--softrom-root ../SoftROM-ZX` to reuse that project's existing ZEsarUX
lab and `build/esxdos089.zip` for real-firmware/NMI checks. The adapter writes
only inside this worktree's build directory; it needs Pillow and the lab's
existing ZXESPEmu ZEsarUX runtime. It creates a disposable FAT image and a
probe TAP, not a SpecTalkZX release. The bank-15/128-KiB/stock-esxDOS-0.8.9
profile is explicit; this is not automatic allocation or hardware detection.
Measured tradeoffs and limits: `.mex/patterns/rendering.md`, divMMC font probe.
The validated report and screenshot travel with the repository in
`tools/probes/divmmc_fonts.result.json` and `tools/probes/divmmc_fonts.png`.
The optional firmware check depends on the SoftROM-ZX recovery-lab helpers
identified by hash in that report; those helpers and esxDOS are not bundled
here. The CPU comparison runs independently of that external lab.

`test_classic_bank_cache_cpu.py` needs the `z80` Python module
(`python3 -m pip install z80`) because `z88dk-ticks` has no `0x7FFD` paging;
`make check` does not run it. Run it after Classic overlay loader or
esxDOS wrapper changes; it also fails any `F_OPEN` after startup and any
`F_CLOSE` of the startup `SPECTALK.OVL`/`SPECTALK.DAT` handles.
