/* Compact helpers keep Classic capture within its resident memory budget. */
static char *inbox_prefix(char *dst, const char *channel) __z88dk_callee __naked
{
    (void)dst; (void)channel;
    __asm
    pop hl
    pop de
    pop bc
    push hl
    push bc
    ex de,hl
    call _format_hhmm
    ld (hl),' '
    inc hl
    ex de,hl
    pop hl
    ld bc,21
    call inbox_prefix_copy
    ; nick
    ld a,' '
    ld (de),a
    inc de
    ld a,'<'
    ld (de),a
    inc de
    ld a,c
    add a,17
    ld c,a
    ld hl,(_pkt_usr)
    call inbox_prefix_copy
    ; close
    ld a,'>'
    ld (de),a
    inc de
    ld a,' '
    ld (de),a
    inc de
    ex de,hl
    ret
inbox_prefix_copy:
    ld a,c
    or a
    ret z
    ld a,(hl)
    or a
    ret z
    ldi
    jr inbox_prefix_copy
    __endasm;
}

/* Return the same word boundary for the sizing pass and the writing pass. */
static uint8_t inbox_span(const char *text, uint8_t width) __z88dk_callee __naked
{
    (void)text; (void)width;
    __asm
    pop de
    pop hl
    pop bc
    dec sp
    push de
    ld b,c
    ld de,0
inbox_span_scan:
    ld a,(hl)
    cp 2
    jr c,inbox_span_done
    ld a,e
    cp b
    jr z,inbox_span_full
    ld a,(hl)
    cp ' '
    jr nz,inbox_span_next
    ld d,e
inbox_span_next:
    inc hl
    inc e
    jr inbox_span_scan
inbox_span_full:
    ld a,(hl)
    cp ' '
    jr z,inbox_span_done
    ld a,d
    or a
    jr nz,inbox_span_space
    ld a,b
    cp 64
    jr z,inbox_span_done
inbox_span_space:
    ld e,d                          ; D = 0 here defers the word
inbox_span_done:
    ld l,e
    ret
    __endasm;
}

/* Frame at IX+: line 0..64 (+65 unused), needed 66, head 67, rows 68, tail 69,
 * clipped 70, old_rows 71, remaining 72, p 73-74, text 75-76. Sizing and
 * writing passes share inbox_span widths. */
void inbox_capture(const char *channel) __z88dk_fastcall __naked
{
    (void)channel;
    __asm
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    EXTERN _is_ctcp_action_tail, _pkt_txt, _inbox_write, _inbox_sel, _srvlog
#endif
    EXTERN _skip_spaces
    ld a,(_inbox_flags)
    and 2                           ; INBOX_ERROR
    ret nz
    ex de,hl                        ; DE = channel
    ld hl,(_pkt_txt)
    ld a,(hl)
    dec a
    jr nz,ibc_lead
    push de
    push hl
    inc hl
    call _is_ctcp_action_tail
    ld a,l
    pop hl
    pop de
    or a
    ret z
    ld bc,8
    add hl,bc
ibc_lead:
    call _skip_spaces
    push ix
    push hl                         ; text at ix+75
    ld hl,-75
    add hl,sp
    ld sp,hl
    push hl
    pop ix                          ; IX = line
    push de
    inc hl
    push hl
    call _inbox_prefix              ; HL = p
    ld (ix+73),l
    ld (ix+74),h
    push ix
    pop de
    ld a,e
    add a,65
    sub l
    ld c,a                          ; width left on the first row
    ld l,(ix+75)
    ld h,(ix+76)
    ld (ix+66),0                    ; needed
ibc_size:
    push hl
    ld a,c
    push af
    inc sp
    push hl
    call _inbox_span
    ld a,l
    pop hl
    add a,l
    ld l,a
    jr nc,ibc_size_gap
    inc h
ibc_size_gap:
    call _skip_spaces
    ld c,64
    inc (ix+66)
    ld a,(ix+66)
    cp 13
    jr nc,ibc_sized
    ld a,(hl)
    cp 2
    jr nc,ibc_size
ibc_sized:
    ld a,(hl)
    cp 2
    sbc a,a
    cpl
    ld (ix+70),a                    ; clipped: text remains after 13 rows
#ifndef INBOX_RAM
    ld l,1
    call _inbox_open
    ld a,l
    or a
    jp z,ibc_error
#endif
    call ibc_state                  ; HL = Inbox or server log state
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                          ; L = head, H = rows
    ld (ix+67),l
    ld (ix+68),h
ibc_evict:
    ld a,(ix+68)
    add a,(ix+66)
    jr c,ibc_evict_read            ; rows + needed > 255: evict like the 16-bit C compare
    cp 14
    jr c,ibc_place
ibc_evict_read:
    ld l,(ix+67)
    call _inbox_offset
    call _inbox_seek
    ld a,l
    or a
    jp z,ibc_fail
    ld hl,1
    push hl
    push ix
    pop hl
    ld de,71
    add hl,de
    push hl
    call _inbox_read                ; old_rows at ix+71
    ld a,l
    or a
    jp z,ibc_fail
    ld a,(ix+71)
    or a
    jp z,ibc_fail
    ld b,a
    ld a,(ix+68)
    sub b
    jp c,ibc_fail
    ld (ix+68),a
    ld a,(ix+67)
    add a,b
    cp 13
    jr c,ibc_evict_head
    sub 13
ibc_evict_head:
    ld (ix+67),a
    jr ibc_evict
ibc_place:
    ld a,(ix+67)
    add a,(ix+68)
    cp 13
    jr c,ibc_tail
    sub 13
ibc_tail:
    ld (ix+69),a
    ld a,(ix+66)
    ld (ix+0),a                     ; line[0] = needed on the first row
    ld (ix+72),a                    ; remaining
ibc_row:
    ld e,(ix+73)
    ld d,(ix+74)                    ; DE = p
    push ix
    pop hl
    ld a,l
    add a,65
    sub e
    ld c,a                          ; width = line + 65 - p
    call ibc_last_clipped
    jr nz,ibc_width
    dec c
    dec c
    dec c
ibc_width:
    ld l,(ix+75)
    ld h,(ix+76)                    ; HL = text
    push de
    push hl
    ld a,c
    push af
    inc sp
    push hl
    call _inbox_span
    ld c,l
    ld b,0
    pop hl
    pop de
    ld a,c
    or a
    jr z,ibc_copied
    ldir
ibc_copied:
    call ibc_last_clipped
    jr nz,ibc_pad
    ld a,'.'
    ld (de),a
    inc de
    ld (de),a
    inc de
    ld (de),a
    inc de
ibc_pad:
    push ix
    pop bc
    ld a,c
    add a,65
    sub e
    jr z,ibc_padded
    ld b,a
    ld a,' '
ibc_pad_loop:
    ld (de),a
    inc de
    djnz ibc_pad_loop
ibc_padded:
    call _skip_spaces
    ld (ix+75),l
    ld (ix+76),h
    ld l,(ix+69)
    call _inbox_offset
    call _inbox_seek
    ld a,l
    or a
    jr z,ibc_fail
    ld hl,65
    push hl
    push ix                         ; line
    call _inbox_write
    ld a,l
    or a
    jr z,ibc_fail
    ld a,(ix+69)
    inc a
    cp 13
    jr nz,ibc_tail_next
    xor a
ibc_tail_next:
    ld (ix+69),a
    ld (ix+0),0
    push ix
    pop hl
    inc hl
    ld (ix+73),l
    ld (ix+74),h                    ; p = line + 1
    dec (ix+72)
    jp nz,ibc_row
#ifndef INBOX_RAM
    call _inbox_close
    ld a,l
    or a
    jr z,ibc_error
#endif
    ld a,(ix+68)
    add a,(ix+66)
    ld b,a
    call ibc_state
    ld a,(ix+67)
    ld (hl),a                       ; head
    inc hl
    ld (hl),b                       ; rows
    jr nz,ibc_done                  ; server log leaves unread, added and INBOX_DIRTY untouched
    inc hl
    ld (hl),1                       ; unread
    inc hl
    ld a,(hl)
    add a,(ix+66)
    cp b
    jr c,ibc_added
    ld a,b
ibc_added:
    ld (hl),a                       ; added = min(added + needed, rows)
    ld hl,_inbox_flags
    set 2,(hl)                      ; INBOX_DIRTY
    jr ibc_done
ibc_fail:
#ifndef INBOX_RAM
    call _inbox_close
#endif
ibc_error:
    call _inbox_error
ibc_done:
    ld a,1
    ld (_status_bar_dirty),a
    ld hl,77
    add hl,sp
    ld sp,hl
    pop ix
    ret
ibc_state:                          ; HL = &inbox, or &srvlog while inbox_sel picks the log
    ld hl,_inbox
    ld a,(_inbox_sel)
    or a
    ret z
    ld hl,_srvlog
    ret
ibc_last_clipped:                   ; Z: final row of a clipped notice
    ld a,(ix+72)
    dec a
    ret nz
    ld a,(ix+70)
    cpl
    or a
    ret
    __endasm;
}
