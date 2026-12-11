;; overlay_entry7.asm -- Cold local management commands.

SECTION code_user

EXTERN _ignore_cmd_ovl
EXTERN _pass_cmd_ovl
EXTERN _autoaway_cmd_ovl
EXTERN _friend_cmd_ovl
EXTERN _id_cmd_ovl
EXTERN _reply_cmd_ovl
EXTERN _windows_render_ovl
EXTERN _login_cmd_ovl
IFDEF SPECTALK_NEXT
EXTERN _pagination_pause_ovl
ENDIF

IFDEF SPECTALK_NEXT
    dw 9
ELSE
    dw 8
ENDIF
    dw _ignore_cmd_ovl
    dw _pass_cmd_ovl
    dw _windows_render_ovl    ; entry 2 -> /channels
    dw _autoaway_cmd_ovl
    dw _friend_cmd_ovl
    dw _id_cmd_ovl
    dw _reply_cmd_ovl
    dw _login_cmd_ovl         ; entry 7 -> learn login
IFDEF SPECTALK_NEXT
    dw _pagination_pause_ovl  ; entry 8 -> pagination pause
ENDIF

EXTERN _ignore_count, _ignore_list, _st_stricmp, stcn_loop

PUBLIC _remove_ignore
_remove_ignore:
    ld a, (_ignore_count)
    or a
    jr z, ri_no
    ld b, a
    ld de, _ignore_list
ri_find:
    push bc
    push de
    push hl
    push hl
    push de
    call _st_stricmp
    ld a, h
    or l
    pop hl
    pop de
    pop bc
    jr z, ri_found
    ld a, e
    add a, 16
    ld e, a                 ; all five slots are within the fixed $FD00 page
    djnz ri_find
ri_no:
    ld l, 0
    ret
ri_found:
    ld hl, _ignore_count
    dec (hl)
    dec b
    jr z, ri_yes
    ld h, d
    ld a, e
    add a, 16
    ld l, a
ri_shift:
    push bc
    push hl
    push de
    ld b, 15
    call stcn_loop          ; stop at NUL, preserving the old destination tail
    pop de
    pop hl
    pop bc
    ld a, e
    add a, 16
    ld e, a
    ld a, l
    add a, 16
    ld l, a
    djnz ri_shift
ri_yes:
    ld l, 1
    ret
