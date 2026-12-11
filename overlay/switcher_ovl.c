/*
 * switcher_ovl.c -- channel switcher render entry for SPCTLK6.OVL.
 * Loaded into ring_buffer. State stays resident in spectalk.c.
 */

#include "overlay_api.h"

#define SCREEN_COLS     64

#define sw_map          ((uint8_t *)search_pattern)
#define sw_flags_snap   ((uint8_t *)(search_pattern + 10))
#define sw_cursor_span  (*(uint16_t *)(search_pattern + 20))
#define sw_ch(slot)     (channels + ((uint16_t)(slot) << 5))
/* Includes the trailing gap; reserve the right arrow only before the last tab. */
#define sw_overflows(end, index) \
    ((end) > SCREEN_COLS || ((end) > SCREEN_COLS - 2 && (index) < sw_count - 1))

extern uint8_t sw_sel;
extern uint8_t sw_first;
extern uint8_t sw_count;
extern uint8_t sw_dirty;

extern void switcher_rebuild_map(void);
extern void switcher_close(void);

/* Four-pixel cells, including the gap after each label. */
static uint8_t sw_tab_width(uint8_t slot) __z88dk_fastcall
{
    uint8_t *ch = sw_ch(slot);
    const char *name = (const char *)ch;
    uint8_t width = st_strlen((*name == '#' || *name == '&') ? name + 1 : name) + 3;
    if (slot && (ch[CH_FLAGS_OFF] & CH_FLAG_QUERY)) width++;
    if (ch[CH_FLAGS_OFF] & (CH_FLAG_UNREAD | CH_FLAG_MENTION)) width++;
    return width;
}

/* L/H are label start/end cells; XOR a six-scanline box with a 1px margin. */
static void sw_cursor(uint16_t span) __z88dk_fastcall __naked
{
    (void)span;
    __asm
    ld a,l
    dec a
    srl a
    ld c,a
    ld a,h
    srl a
    sub c
    dec a
    ld d,a
    ld e,1
    bit 0,l
    jr z,sw_cursor_left
    ld e,0x1F
sw_cursor_left:
    ld a,c
    add a,0x40
    ld c,0x80
    bit 0,h
    jr z,sw_cursor_right
    ld c,0xF8
sw_cursor_right:
    ld l,a
    ld h,0x41
    ld b,6
sw_cursor_row:
    push bc
    push hl
    ld a,e
    xor (hl)
    ld (hl),a
    inc l
    ld b,d
    ld a,b
    or a
    jr z,sw_cursor_last
sw_cursor_middle:
    ld a, (hl)
    cpl
    ld (hl), a
    inc l
    djnz sw_cursor_middle
sw_cursor_last:
    ld a,c
    xor (hl)
    ld (hl),a
    pop hl
    inc h
    pop bc
    djnz sw_cursor_row
    ret
    __endasm;
}

void switcher_render_ovl(void)
{
    char buf[SCREEN_COLS + 1];
    uint8_t i, j, pos;
    uint8_t last_shown;
    uint8_t tw;
    uint8_t sel_start = 0, sel_end = 0;
    uint8_t attr = theme_attrs[current_theme == 3 ? TATTR_INPUT : TATTR_STATUS];
    uint8_t old_first = sw_first;
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    uint8_t redraw;
#endif

    switcher_rebuild_map();
    if (sw_count < 2) { switcher_close(); return; }

    /* Traffic can change labels on the same frame as an arrow key. */
    for (i = 0; i < sw_count; i++) {
        uint8_t flags = sw_ch(sw_map[i])[CH_FLAGS_OFF];
        if (flags != sw_flags_snap[i]) sw_dirty = 1;
        sw_flags_snap[i] = flags;
    }

    /* Fit backwards from the selection without rescanning earlier tabs. */
    pos = sw_tab_width(sw_map[sw_sel]) + 3;
    for (i = sw_sel; i > sw_first; i--) {
        pos += sw_tab_width(sw_map[i - 1]);
        if (i == 1) pos -= 2; /* First label needs no left-arrow margin. */
        if (sw_overflows(pos, sw_sel)) break;
    }
    sw_first = i;

#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    redraw = sw_dirty != 2 || sw_first != old_first;
    if (redraw)
#else
    if (sw_dirty != 2 || sw_first != old_first)
#endif
    {
        char *p = buf;
        for (i = SCREEN_COLS; i != 0; i--) *p++ = ' ';
        buf[SCREEN_COLS] = 0;
    }

    pos = (sw_first > 0) ? 3 : 1;
    last_shown = sw_first;

    for (i = sw_first; i < sw_count; i++) {
        uint8_t slot = sw_map[i];
        uint8_t *ch = sw_ch(slot);
        const char *name = (const char *)ch;
        uint8_t flags = ch[CH_FLAGS_OFF];

        if (*name == '#' || *name == '&') name++;
        tw = sw_tab_width(slot);
        if (sw_overflows(pos + tw, i)) break;
        if (i == sw_sel) {
            sel_start = pos;
            sel_end = pos + tw - 1;
        }
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
        if (redraw) {
#endif
        j = pos;
        if (flags & CH_FLAG_MENTION) buf[j++] = '!';
        else if (flags & CH_FLAG_UNREAD) buf[j++] = '+';
        buf[j++] = '0' + slot;
        buf[j++] = ':';
        if (slot && (flags & CH_FLAG_QUERY)) buf[j++] = '@';
        while (*name) buf[j++] = *name++;
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
        }
#endif
        pos += tw;
        last_shown = i;
    }

    if (sw_first > 0) buf[1] = '<';
    if (last_shown < sw_count - 1) buf[62] = '>';

    if (sw_dirty == 2 && sw_first == old_first) {
        sw_cursor(sw_cursor_span);
    } else {
        clear_line(2, attr);
        ikkle_draw(2, 0, buf, attr);
    }
    sw_cursor_span = sel_start | (uint16_t)sel_end << 8;
    sw_cursor(sw_cursor_span);

    sw_dirty = 0;
}

void notice_cmd_ovl(void)
{
    char *target = (char *)overlay_slot;
    char *msg = split_at_space(target);
    if (!msg) { ui_usage("notice nick message"); goto done; }
    autoaway_counter = 0;
    if (autoaway_active) {
        irc_send_cmd2(S_AWAY_CMD, 0, 0);
        autoaway_active = 0;
    }
#ifdef SPECTALK_SPECTRANEXT
    {
        char cmd[7];
        st_copy_n(cmd, "NOTICE", sizeof(cmd));
        irc_send_cmd2(cmd, target, msg);
    }
#else
    irc_send_cmd2("NOTICE", target, msg);
#endif
done:
    overlay_rx_release();
}

void away_cmd_ovl(void)
{
    const char *args = (const char *)overlay_slot;
    irc_send_cmd2(S_AWAY_CMD, 0, *args ? args : 0);
    st_copy_n(away_message, args, 32);
    irc_is_away = (*args != 0);
    if (!*args) autoaway_counter = 0;
    autoaway_active = 0;
    draw_status_bar();
    overlay_rx_release();
}
