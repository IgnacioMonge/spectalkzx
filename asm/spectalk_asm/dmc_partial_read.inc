; Locate a logical offset in the minimum-divMMC DAT. The generated table is
; sorted by file offset. Its only gap contains the packed wire masks/patches.
INCLUDE "dmc_partial_map.inc"
dmc_partial_span:
IF DMC_PARTIAL_PLAN
    ld iy,dmc_partial_map
    ld b,DMC_PARTIAL_COUNT
dmc_partial_find:
    ld e,(iy+0)
    ld d,(iy+1)
    or a
    sbc hl,de
    ret c                       ; the next span starts after this offset
    add hl,de
    ld e,(iy+2)
    ld d,(iy+3)
    or a
    sbc hl,de
    jr c,dmc_partial_found
    add hl,de
    ld de,7
    add iy,de
    djnz dmc_partial_find
ENDIF
    scf
    ret
IF DMC_PARTIAL_PLAN
dmc_partial_found:
    add hl,de                   ; restore logical offset
    push hl
    ex de,hl
    or a
    sbc hl,de                   ; available until span end
    ex (sp),hl
    ld e,(iy+0)
    ld d,(iy+1)
    or a
    sbc hl,de
    ld e,(iy+4)
    ld d,(iy+5)
    add hl,de                   ; window address + offset within span, CF clear
    ld a,(iy+6)
    pop de
    ret
ENDIF
