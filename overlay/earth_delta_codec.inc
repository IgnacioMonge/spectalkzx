; Bounded SKIP/COPY validator and the matching apply pass.

earth_apply_delta:
        ld a,(hl)
        inc hl
        or a
        ret z
        jp m,earth_delta_copy
        ld c,a
        ld b,0
        ex de,hl
        add hl,bc
        ex de,hl
        jr earth_apply_delta

earth_delta_copy:
        and $7F
        inc a
        ld c,a
        ld b,0
        ldir
        jr earth_apply_delta

IFNDEF SPECTALK_NEXT

earth_validate_delta:
        ld (earth_delta_remaining),de
earth_validate_next:
        ld a,b
        or c
        jr z,earth_validate_bad
        ld a,(hl)
        inc hl
        dec bc
        or a
        jr z,earth_validate_end
        ld e,a
        ld d,0
        jp p,earth_validate_dest
        res 7,e
        inc e
        push hl
        ld h,b
        ld l,c
        or a
        sbc hl,de
        jr c,earth_validate_bad_pop
        ld b,h
        ld c,l
        pop hl
        add hl,de
earth_validate_dest:
        push hl
        ld hl,(earth_delta_remaining)
        or a
        sbc hl,de
        jr c,earth_validate_bad_pop
        ld (earth_delta_remaining),hl
        pop hl
        jr earth_validate_next
earth_validate_end:
        ld a,b
        or c
        ret z
earth_validate_bad:
        scf
        ret
earth_validate_bad_pop:
        pop hl
        jr earth_validate_bad

earth_delta_remaining:
        defw 0
ENDIF
