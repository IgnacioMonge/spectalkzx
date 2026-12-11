/* Inbox storage operations. Spectranext compiles its RAM helpers in SPCTLK10. */
uint16_t inbox_offset(uint8_t row) __z88dk_fastcall
{
    return ((uint16_t)row << 6) + row;
}

#ifdef INBOX_RAM
uint8_t inbox_seek(uint16_t offset) __z88dk_fastcall
{
    inbox_position = offset;
    return 1;
}
#else
uint8_t inbox_seek(uint16_t offset) __z88dk_fastcall ST_NAKED
{
    (void)offset;
    __asm
#ifdef SPECTALK_CLASSIC128
    ld a,(_ovl_bank_ok)
    or a
    jp z,_esx_fseek_set
    ld a,(_inbox_sel)
    or MM_128_INBOX_HI   ; bank 6: Inbox $C000, server log $C400 (MM_128_SRVLOG_HI)
#else
    ld a,(_dmc_bank_ok)
    or a
    jp z,_esx_fseek_set
    ld a,MM_DMC_INBOX_HI ; $3800..$3B4C: Inbox in bank 15, server log in bank 11
#endif
    or h
    ld h,a
    ld (_inbox_position),hl
    jp inbox_ram_done
    __endasm;
}

uint8_t inbox_read(void *dst, uint16_t n) __z88dk_callee ST_NAKED
{
    (void)dst; (void)n;
    __asm
    ld hl,_esx_fread
    jr inbox_transfer
    __endasm;
}

uint8_t inbox_write(const void *src, uint16_t n) __z88dk_callee ST_NAKED
{
    (void)src; (void)n;
    __asm
    ld hl,_esx_fwrite
inbox_transfer:
    pop af
    pop de
    pop bc
    push af
    ld (_esx_buf),de
    ld (_esx_count),bc
#ifdef SPECTALK_CLASSIC128
    ld a,(_ovl_bank_ok)
#else
    ld a,(_dmc_bank_ok)
#endif
    or a
    jr nz,inbox_ram_transfer
    push bc              ; keep the requested count across the firmware call
    EXTERN l_jphl
    call l_jphl
    pop de
    ld hl,(_esx_result)
    or a
    sbc hl,de
    ld l,0
    ret nz
    inc l
    ret
inbox_ram_transfer:
    ld a,b
    or c
    jr z,inbox_ram_done
#ifdef SPECTALK_CLASSIC128
    ld a,MM_128_PORT_DATA ; 128K bank 6: Inbox $C000, server log $C400, below SPCTLK10
#else
    ld a,(_inbox_sel)
    xor MM_DMC_PORT_DATA  ; divMMC $3800..$3B4C: Inbox bank 15, server log bank 11
#endif
    push de
    ld de,_esx_fread
    or a                 ; A keeps the port value through the moves below
    sbc hl,de            ; Z selects read; ADD HL below preserves it
    pop de
    ld hl,(_inbox_position)
    push hl
    add hl,bc
    ld (_inbox_position),hl
    pop hl
    EXTERN ovl_bank_fetch, ovl_bank_store
    jr z,inbox_ram_fetch
    ex de,hl
    call ovl_bank_store
    jr inbox_ram_status
inbox_ram_fetch:
    call ovl_bank_fetch
inbox_ram_status:
    ld l,0
    ret c                ; a divMMC copy lost its bank eight times
inbox_ram_done:
    ld l,1
    ret
    __endasm;
}
#endif

#ifndef INBOX_RAM
uint8_t inbox_open(uint8_t writing) __z88dk_fastcall ST_NAKED
{
    (void)writing;
    __asm
#ifdef SPECTALK_CLASSIC128
    ld a,(_ovl_bank_ok)
#else
    ld a,(_dmc_bank_ok)
#endif
    or a
    jp nz,inbox_ram_done
    ld a,l
    ld hl,_inbox_path
    or a
    jr z,inbox_open_read
    ld a,(_inbox_flags)
    rrca
    jr c,inbox_open_create
    call _esx_fopen_update
    jr inbox_open_check
inbox_open_read:
    call _esx_fopen
    jr inbox_open_check
inbox_open_create:
    call _esx_fcreate
inbox_open_check:
    ld a,(_esx_handle)
    or a
    jr z,inbox_open_fail
    ld hl,_inbox_flags
    res 0,(hl)           ; clear INBOX_NEW only after a successful open
    jp inbox_ram_done
inbox_open_fail:
    call _input_cache_invalidate
    ld l,0
    ret
    __endasm;
}

uint8_t inbox_close(void)
{
#ifdef SPECTALK_CLASSIC128
    if (ovl_bank_ok) return 1;
#else
    if (dmc_bank_ok) return 1;
#endif
    uint8_t ok = !esx_fclose();
    input_cache_invalidate();
    return ok;
}
#endif

#ifndef INBOX_RAM
static
#endif
void inbox_error(void)
{
    inbox_flags |= INBOX_ERROR;
    status_bar_dirty = 1;
    notify("Inbox unavailable", theme_attrs[TATTR_ERROR]);
}
