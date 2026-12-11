#include "../include/inbox.h"
#include "../include/memory_map.h"

InboxState inbox;
InboxState srvlog;          // must follow inbox: inbox_reset() clears both
uint8_t inbox_flags;
uint16_t inbox_position;
uint8_t inbox_sel;
#ifndef INBOX_RAM
static const char inbox_path[] = "/SYS/SPTINBOX.DAT";
#endif

void inbox_reset(void)
{
    memset(&inbox, 0, 2 * sizeof(inbox));
#ifndef INBOX_RAM
#ifdef SPECTALK_CLASSIC128
    if (!ovl_bank_ok) {
#else
    if (!dmc_bank_ok) {
#endif
        esx_funlink(inbox_path);
        input_cache_invalidate();
    }
    inbox_flags = INBOX_NEW;
#else
    inbox_flags &= INBOX_ERROR;
#endif
    status_bar_dirty = 1;
}

#ifndef SPECTALK_SPECTRANEXT
#include "inbox_storage.c"
#endif

#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
#define inbox_capture inbox_capture_classic
#include "inbox_capture.c"
#undef inbox_capture

/* Capture runs inside the IRC parser, including while ABOUT owns a DAT handle. */
void inbox_capture(const char *channel) __z88dk_fastcall ST_NAKED
{
    (void)channel;
    __asm
    push hl
    ld a,(_esx_handle)
    push af
    ld hl,-16
    add hl,sp
    ld sp,hl
    ex de,hl
    ld hl,_pkt_usr
    ld bc,16
    ldir
    inc de
    inc de
    ex de,hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    call _inbox_capture_classic
    ld hl,0
    add hl,sp
    ld de,_pkt_usr
    ld bc,16
    ldir
    ld sp,hl
    pop af
    ld (_esx_handle),a
    pop hl
    ret
    __endasm;
}
#else
const char *inbox_target;
#ifdef SPECTALK_NEXT
void inbox_capture(const char *channel) __z88dk_fastcall ST_NAKED
{
    (void)channel;
    __asm
    EXTERN next_overlay_page
    ld (_inbox_target),hl
    ld a,(next_overlay_page)
    push af
    ld hl,0x0209
    push hl
    call _overlay_exec
    pop af
    ld (next_overlay_page),a
    ret
    __endasm;
}
#endif
#endif

/* Unsolicited server output belongs to window 0. Returns 1 when the caller
 * prints the line now: window 0 without a backlog, or no usable log (SD-only
 * Classic, no Spectranext page, capture stopped by an error). Otherwise the
 * line goes to the log and Server gets its unread marker. The logging half,
 * from srvlog_capture, uses the Inbox capture code with an empty channel, so
 * rows read "HH:MM  <sender> text". */
uint8_t srvlog_route(void) ST_NAKED
{
    __asm
    EXTERN _pkt_empty
    ld a,(_srvlog+1)     ; rows: a pending replay keeps the order
    or a
    jr nz,srvlog_route_log
    ld l,a               ; window 0 on screen: the current one, or a pane
    call _pane_show
    dec l
    ld l,1
    ret z
srvlog_route_log:
    ld l,1
    ld a,(_inbox_flags)
    and INBOX_ERROR
    ret nz
#if defined(SPECTALK_SPECTRANEXT)
    EXTERN _srvlog_page
    ld a,(_srvlog_page)
    or a
    ret z
#elif defined(SPECTALK_CLASSIC128)
    ld a,(_ovl_bank_ok)
    or a
    ld l,1
    ret z
#elif defined(SPECTALK_CLASSIC48)
    ld a,(_dmc_bank_ok)
    or a
    ld l,1
    ret z
#endif
    ld l,0
    call _mark_channel_activity
_srvlog_capture:
    ld a,MM_SRVLOG_SEL
    ld (_inbox_sel),a
    ld hl,_pkt_empty
    call _inbox_capture
    xor a
    ld (_inbox_sel),a
    ld l,a
    ret
    __endasm;
}

#ifndef SPECTALK_SPECTRANEXT
/* Run SPCTLK10 entry 4 in UI mode 7: the Classic loader then leaves new bytes
 * in the UART (the caller waited for an empty ring and no partial line), and
 * the entry returns to mode 0 before printing. */
void srvlog_replay(void) ST_NAKED
{
    __asm
    ld a,7               ; OVERLAY_INBOX
    ld (_overlay_mode),a
    ld hl,0x0409
    push hl
    call _overlay_exec
    ret
    __endasm;
}
#endif

void inbox_draw(void) ST_NAKED
{
    __asm
    ld de,inbox_envelope
    ld hl,0x50BA          ; INFO_LINE 21, physical column 26
    ld b,8
    ld a,(_overlay_mode)
    sub 7
    jr z,inbox_envelope_mask
    ld a,(_inbox+1)
    or a
    jr z,inbox_envelope_mask
    ld a,(_inbox+2)
    or a
    jr z,inbox_envelope_mask
    ld a,(_time_second)
    and 1
    xor 1
inbox_envelope_mask:
    ld c,0
    jr z,inbox_envelope_line
    dec c
inbox_envelope_line:
    ld a,(de)
    and c
    ld (hl),a
    inc de
    inc h
    djnz inbox_envelope_line
    ret
inbox_envelope:
    defb 0,126,66,102,90,66,126,0
    __endasm;
}
