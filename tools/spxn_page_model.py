"""Spectranext Page B model for linked CPU tests of the private Inbox page.

The split view controls of a Spectranext build run from the copy of SPCTLK10
in the Inbox page (asm/inbox_ram.asm, overlay/split_ovl.asm). install() gives
a flat 64K test image that page: the cartridge entry points become stubs that
track the ROM mapping and the Page B register, and $2000-$2BFF shows the
SPCTLK10 image only while the ROM is paged in with the Inbox page selected.
At any other time the window is filled with RST $38, which lands in a trap,
so code that runs there unmapped stops the probe instead of passing by luck.
Whatever a test puts in the window itself is the shared overlay page: the
model swaps it out and back in.

check() asserts what every caller relies on afterwards: the ROM is paged
out, PAGEIN and PAGEOUT are balanced, nothing ran unmapped and the loader
state names the shared overlay page, not the Inbox one.
"""
import subprocess
import tempfile
from pathlib import Path

WINDOW, SHADOW, SIZE = 0x2000, 0x3000, 0x0C00   # MM_SPXN_PAGE_B .. MM_SPXN_INBOX_BUF
CODE, STATE = 0x3C00, 0x3DF0
ROM, PAGE, SHOWN, INS, OUTS, TRAP, INBOX, NEW = range(STATE, STATE + 8)
INBOX_PAGE, WORK_PAGE = 0xC3, 0xD2
VECTORS = {0x3FF9: "pagein", 0x007C: "pageout", 0x3E36: "setpage",
           0x3E87: "pushpage", 0x3E8A: "poppage", 0x3E9F: "reserve", 0x0038: "trap"}

SOURCE = f"""    org ${CODE:04x}
pagein:
    push af
    push hl
    ld hl,{ROM}
    inc (hl)
    ld hl,{INS}
    inc (hl)
    jr sync_pop
pageout:
    push af
    push hl
    ld hl,{ROM}
    dec (hl)
    ld hl,{OUTS}
    inc (hl)
    jr sync_pop
setpage:
    push af
    push hl
    ld ({PAGE}),a
sync_pop:
    call sync
    pop hl
    pop af
    ret
pushpage:                   ; the previous page stays on the caller's stack
    ld ({NEW}),a
    pop hl
    ld a,({PAGE})
    push af
    push hl
    ld a,({NEW})
    ld ({PAGE}),a
    jr sync
poppage:
    pop hl
    pop af
    ld ({PAGE}),a
    push hl
    jr sync
reserve:                    ; no further page to give
    scf
    ret
trap:
    ld a,1
    ld ({TRAP}),a
    jp 0
sync:                       ; show the Inbox page iff the ROM is in and selects it
    push af
    push bc
    push de
    push hl
    ld a,({ROM})
    or a
    jr z,sync_hide
    ld a,({PAGE})
    ld hl,{INBOX}
    cp (hl)
    ld a,1
    jr z,sync_have
sync_hide:
    xor a
sync_have:
    ld hl,{SHOWN}
    cp (hl)
    jr z,sync_done
    ld (hl),a
    ld hl,{WINDOW}
    ld de,{SHADOW}
    ld bc,{SIZE}
sync_swap:
    ld a,(de)
    push af
    ld a,(hl)
    ld (de),a
    pop af
    ld (hl),a
    inc hl
    inc de
    dec bc
    ld a,b
    or c
    jr nz,sync_swap
sync_done:
    pop hl
    pop de
    pop bc
    pop af
    ret
"""

_assembled = None


def _model():
    """(code, label -> address), assembled once."""
    global _assembled
    if _assembled is None:
        with tempfile.TemporaryDirectory(prefix="spxn-page-model-") as temporary:
            source, binary, labels = (Path(temporary) / name for name in ("m.asm", "m.bin", "m.lab"))
            source.write_text(SOURCE)
            done = subprocess.run(["sjasmplus", "--nologo", "--raw=" + str(binary), "--sym=" + str(labels),
                                   str(source)], capture_output=True, text=True, timeout=30)
            assert done.returncode == 0, done.stdout + done.stderr
            code = binary.read_bytes()
            assert CODE + len(code) <= STATE, "page model overlaps its state"
            found = {}
            for line in labels.read_text().splitlines():    # "name: EQU 0x00003C00"
                name, _, value = line.partition(": EQU ")
                if value:
                    found[name.strip()] = int(value, 16)
            assert set(VECTORS.values()) <= set(found), found
            _assembled = code, found
    return _assembled


def paged_split(symbols):
    """The build runs its split controls from the Inbox page."""
    return "split_no_page" in symbols


def install(memory, symbols, folder, *, page=True):
    """Map SPCTLK10 as the Inbox page copy; page=False: the cartridge refused it."""
    atlas = (Path(folder) / "SPECTALK.OVL").read_bytes()
    assert atlas[:4] == b"STOA"
    offset = int.from_bytes(atlas[8 + 9 * 4:10 + 9 * 4], "little")
    size = int.from_bytes(atlas[10 + 9 * 4:12 + 9 * 4], "little")
    assert size <= SIZE, "SPCTLK10 does not fit below the Inbox rows"
    code, labels = _model()
    memory[CODE:CODE + len(code)] = code
    for address, name in VECTORS.items():
        memory[address:address + 3] = b"\xc3" + labels[name].to_bytes(2, "little")
    memory[WINDOW:WINDOW + SIZE] = b"\xff" * SIZE
    memory[SHADOW:SHADOW + SIZE] = atlas[offset:offset + size].ljust(SIZE, b"\xff")
    memory[STATE:STATE + 8] = bytes(8)
    memory[PAGE], memory[INBOX] = WORK_PAGE, INBOX_PAGE
    memory[symbols["inbox_ram_page"]] = INBOX_PAGE if page else 0
    length = symbols["inbox_ram_code_len"]
    memory[length:length + 2] = (size if page else 0).to_bytes(2, "little")
    memory[symbols["_spxn_page_ready"]] = 1
    memory[symbols["_spxn_overlay_page"]] = WORK_PAGE
    memory[symbols["_spxn_rom_held"]] = 0
    return size


def fence(memory, symbols, *names):
    """Calling any of these resident routines stops the probe as unmapped code does."""
    trap = _model()[1]["trap"]
    for name in names:
        memory[symbols[name]:symbols[name] + 3] = b"\xc3" + trap.to_bytes(2, "little")


def check(result, symbols, *, entered=None):
    """entered: True/False when the caller knows whether the page had to be entered."""
    assert not result[TRAP], "code ran in the Page B window while it was unmapped"
    assert result[ROM] == 0 and result[INS] == result[OUTS], \
        ("cartridge ROM left paged in", result[ROM], result[INS], result[OUTS])
    assert not result[SHOWN], "Inbox page left mapped"
    assert result[symbols["_spxn_rom_held"]] == 0, "ROM-held flag left set"
    assert result[symbols["_spxn_overlay_page"]] != INBOX_PAGE, "loader left on the Inbox page"
    if entered is not None:
        assert bool(result[INS]) == entered, ("Inbox page entered", result[INS], entered)
