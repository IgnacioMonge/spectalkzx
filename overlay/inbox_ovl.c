#include "overlay_api.h"
#include "../include/inbox.h"
#include "../include/memory_map.h"
#ifdef SPECTALK_SPECTRANEXT
extern uint16_t inbox_position;
#include "../src/inbox_storage.c"
#elif defined(SPECTALK_NEXT)
extern void inbox_error(void);
#endif

#ifndef SPECTALK_CLASSIC128
void inbox_init(void)
{
#ifdef INBOX_RAM
    if (!inbox_ram_init()) inbox_error();
#elif defined(SPECTALK_CLASSIC48)
    dmc_bank_init();
#endif
    inbox_reset();
}
#endif

extern void inbox_scroll_rows(uint8_t rows) __z88dk_fastcall;

void inbox_render_ovl(void)
{
    static const uint8_t colours[] = {
        TATTR_MSG_CHAN, TATTR_MSG_TIME, TATTR_MSG_PRIV, TATTR_MSG_NICK, TATTR_MSG_SELF
    };
    char line[INBOX_LINE_SIZE + 1];
    uint8_t row, slot, ok = 1, remaining = 0, message = inbox.colour, attr = 0;
    if (inbox_flags & INBOX_FULL) {
        overlay_header("INBOX");
        notif_center("0-9:WINDOW  BREAK:CLOSE", theme_attrs[TATTR_MSG_TOPIC]);
        inbox.shown = 0;
        inbox.added = inbox.rows;
        message = 0;
    }
    if (inbox_flags & INBOX_ERROR) {
        print_str64(7, 0, "Inbox unavailable. Capture is stopped.", theme_attrs[TATTR_MSG_SYS]);
        return;
    }
    if (!inbox.rows) {
        print_str64(7, 0, "No notices.", theme_attrs[TATTR_MSG_SYS]);
        inbox_flags &= ~INBOX_FULL;
        return;
    }
    if (!inbox_open(0)) ok = 0;
    else {
        row = inbox.rows - inbox.added;
        if (!(inbox_flags & INBOX_FULL) && !inbox.shown)
            clear_line(7, theme_attrs[TATTR_MAIN_BG]);
        if (row && inbox.shown > row) inbox_scroll_rows(inbox.shown - row);
        if (inbox.shown > inbox.rows)
            clear_zone(6 + inbox.rows, inbox.shown - inbox.rows, theme_attrs[TATTR_MAIN_BG]);
        slot = inbox.head + row;
        if (slot >= INBOX_ROWS) slot -= INBOX_ROWS;
        line[INBOX_LINE_SIZE] = 0;
        for (; row < inbox.rows; row++) {
            ok = inbox_seek(inbox_offset(slot)) && inbox_read(line, INBOX_LINE_SIZE);
            if (!ok) break;
            if (!remaining) {
                remaining = (uint8_t)line[0];
                if (!remaining || remaining > inbox.rows - row) { ok = 0; break; }
                attr = theme_attrs[colours[message]];
                if (++message == sizeof(colours)) message = 0;
            } else if (line[0]) { ok = 0; break; }
            remaining--;
            print_str64(6 + row, 0, line + 1, attr);
            if (++slot == INBOX_ROWS) slot = 0;
        }
        if (!inbox_close()) ok = 0;
    }
    if (ok) {
        inbox.shown = inbox.rows;
        inbox.added = 0;
        inbox.colour = message;
        inbox_flags &= ~INBOX_FULL;
        inbox.unread = 0;
        status_bar_dirty = 1;
    } else {
        // A partial read may have moved pixels; rebuild once on the next retry.
        inbox_flags |= INBOX_FULL;
        print_str64(7, 0, "Cannot read inbox; notices remain unread.", theme_attrs[TATTR_MSG_SYS]);
    }
    overlay_rx_release();
}

/* ENTRY 4: print the server log in window 0's main area, oldest row first,
 * then empty it. srvlog_replay() enters in UI mode 7 so the Classic loader
 * leaves new bytes in the UART; main_print draws only in mode 0. While an
 * overlay runs, Classic UART drains are no-ops, so scrolling cannot pump RX
 * into the ring this code runs from. */
void srvlog_replay_ovl(void) __naked
{
    __asm
    EXTERN _time_hour, _time_minute, _overlay_mode, _inbox_sel, _srvlog
    EXTERN _inbox_read, _overlay_slot
    EXTERN _set_attr_sys, _main_print_time_prefix, _set_nick_color
    EXTERN _main_puts, _main_print
    ld a, (_time_hour)
    ld e, a
    ld a, (_time_minute)
    ld d, a
    push de
    xor a
    ld (_overlay_mode), a
    ld a, MM_SRVLOG_SEL
    ld (_inbox_sel), a
    ld bc, (_srvlog)                ; C = srvlog.head, B = srvlog.rows
sro_loop:
    ld a, b
    or a
    jp z, sro_done
    push bc
    ld l, c
    call _inbox_offset
    call _inbox_seek
    ld a, l
    or a
    jr z, sro_pop_done
    ld hl, 65
    push hl
    ld hl, _overlay_slot
    push hl
    call _inbox_read
    ld a, l
    or a
    jr z, sro_pop_done
    ld hl, _overlay_slot + 65
sro_trim:
    dec hl
    ld a, (hl)
    cp ' '
    jr z, sro_trim
    inc hl
    ld (hl), 0
    call _set_attr_sys
    ld hl, _overlay_slot
    ld a, (hl)
    inc hl
    or a
    jr z, sro_print
    call sro_dec2
    ld (_time_hour), a
    call sro_dec2
    ld (_time_minute), a
    call _main_print_time_prefix
    ld hl, _overlay_slot + 9
sro_find_gt:
    ld a, (hl)
    or a
    jr z, sro_no_gt
    cp '>'
    jr z, sro_found_gt
    inc hl
    jr sro_find_gt
sro_no_gt:
    ld hl, _overlay_slot + 8
    jr sro_print
sro_found_gt:
    ld (hl), 0
    push hl
    ld hl, _overlay_slot + 9
    call _set_nick_color
    pop hl
    ld (hl), '>'
    inc hl
    ld a, (hl)
    cp ' '
    jr nz, sro_put_nick
    inc hl
sro_put_nick:
    ld a, (hl)
    ld (hl), 0
    push hl
    push af
    ld hl, _overlay_slot + 8
    call _main_puts
    call _set_attr_sys
    pop af
    pop hl
    ld (hl), a
sro_print:
    call _main_print
    pop bc
    inc c
    ld a, c
    cp 13
    jr c, sro_next
    ld c, 0
sro_next:
    dec b
    jp nz, sro_loop
    jr sro_done
sro_pop_done:
    pop bc
sro_done:
    pop de
    ld a, e
    ld (_time_hour), a
    ld a, d
    ld (_time_minute), a
    xor a
    ld (_inbox_sel), a
    ld hl, _srvlog
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    ret
sro_dec2:
    ld a, (hl)
    sub '0'
    ld b, a
    add a, a
    add a, a
    add a, b
    add a, a
    inc hl
    add a, (hl)
    sub '0'
    inc hl
    inc hl
    ret
    __endasm;
}

#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
extern char *pkt_txt, *pkt_usr;
extern const char *inbox_target;
extern uint8_t is_ctcp_action_tail(const char *p) __z88dk_fastcall;
#define inbox_capture inbox_capture_ovl
#include "../src/inbox_capture.c"
void inbox_capture_entry(void) { inbox_capture_ovl(inbox_target); }
#endif
