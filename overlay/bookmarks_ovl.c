/*
 * bookmarks_ovl.c -- IRC session bookmark storage for SPCTLK8.OVL.
 */

#include "overlay_api.h"

#define BM_USER_SLOTS 5
#define BM_LINE_MAX 256
#define BM_FIRST_ROW 6
#define BM_LAST_ROW 19
#define BM_INDENT 4
#define BM_AUTOLOGIN 0x80
#define BM_OCCUPIED 0x80
#define BM_ROW_MASK 0x7f

extern uint8_t bookmark_sel;
extern uint8_t bookmark_active_slot;
extern uint8_t bookmark_rows[];

#ifdef SPECTALK_SPECTRANEXT
#define BM_PATH "/CFG/SPTBM1.CFG"
#define BM_PATH_SLOT 10
#else
#define BM_PATH "/SYS/CONFIG/SPTBM1.CFG"
#define BM_PATH_SLOT 17
#define BM_PATH_ALT "/SYS/SPTBM1.CFG"
#define BM_PATH_ALT_SLOT 10
#ifndef SPECTALK_NEXT
static char bm_path_buf[] = BM_PATH;
#endif
#endif
static const char bm_title[] = "BOOKMARKS";
static const char bm_footer[] = "ENTER:CONNECT  S:STORE  A:AUTO  D:DELETE  BREAK:SAVE/EXIT";
static const char bm_empty[] = "empty";
static const char bm_autocon[] = " (autocon";
static const char bm_autojoin[] = "/autojoin";

void bookmarks_list_ovl(void);
void bookmarks_cursor_ovl(void);

static const char *bm_path(uint8_t slot) __z88dk_fastcall
{
#ifdef SPECTALK_SPECTRANEXT
    st_copy_n((char *)ring_buffer, BM_PATH, sizeof(BM_PATH));
    ring_buffer[BM_PATH_SLOT] = (uint8_t)('1' + slot);
    return (const char *)ring_buffer;
#elif defined(SPECTALK_NEXT)
    char *path = (char *)overlay_slot + BM_LINE_MAX;
    st_copy_n(path, BM_PATH, sizeof(BM_PATH));
    path[BM_PATH_SLOT] = (uint8_t)('1' + slot);
    return path;
#else
    st_copy_n(bm_path_buf, BM_PATH, sizeof(BM_PATH));
    bm_path_buf[BM_PATH_SLOT] = (uint8_t)('1' + slot);
    return bm_path_buf;
#endif
}

#ifndef SPECTALK_SPECTRANEXT
static const char *bm_path_alt(uint8_t slot) __z88dk_fastcall
{
#ifdef SPECTALK_NEXT
    char *path = (char *)overlay_slot + BM_LINE_MAX;
#else
    char *path = bm_path_buf;
#endif
    st_copy_n(path, BM_PATH_ALT, sizeof(BM_PATH_ALT));
    path[BM_PATH_ALT_SLOT] = (uint8_t)('1' + slot);
    return path;
}
#endif

/* Swap separators only in display scratch; byte 31 stores a literal pipe. */
static void bm_display_fields(char *p) __z88dk_fastcall __naked
{
    (void)p;
    __asm
bm_display_loop:
    ld a,(hl)
    or a
    ret z
    cp '|'
    jr z,bm_display_separator
    cp 31
    jr nz,bm_display_next
    ld (hl),'|'
    jr bm_display_next
bm_display_separator:
    ld (hl),31
bm_display_next:
    inc hl
    jr bm_display_loop
    __endasm;
}

static const char *bm_line(uint8_t slot) __z88dk_fastcall
{
    uint16_t n;

    esx_fopen(bm_path(slot));
#ifndef SPECTALK_SPECTRANEXT
    if (!esx_handle) esx_fopen(bm_path_alt(slot));
#endif
    if (!esx_handle) {
        input_cache_invalidate();
        return 0;
    }

    esx_buf = (uint16_t)overlay_slot;
    esx_count = BM_LINE_MAX - 1;
    esx_fread();
    n = esx_result;
    esx_fclose();
    input_cache_invalidate();
    if (!n || n >= BM_LINE_MAX || !overlay_slot[0]) return 0;
    overlay_slot[n] = 0;
    bm_display_fields((char *)overlay_slot);
    return (const char *)overlay_slot;
}

/* Match the endpoint without applying a bookmark or changing live config. */
static uint8_t bm_server_eq(const char *p) __z88dk_fastcall __naked
{
    (void)p;
    __asm
    ld a,h
    or l
    jr z,bm_endpoint_no
    ld de,_irc_server
bm_host_loop:
    ld a,(de)
    or a
    jr z,bm_host_end
    cp (hl)
    jr z,bm_host_next
    xor (hl)
    cp 32
    jr nz,bm_endpoint_no
    ld a,(de)
    or 32
    sub 'a'
    cp 26
    jr nc,bm_endpoint_no
bm_host_next:
    inc hl
    inc de
    jr bm_host_loop
bm_host_end:
    ld a,(hl)
    cp 31
    jr nz,bm_endpoint_no
    inc hl
    ld de,_irc_port
bm_port_loop:
    ld a,(de)
    or a
    jr z,bm_port_end
    cp (hl)
    jr nz,bm_endpoint_no
    inc hl
    inc de
    jr bm_port_loop
bm_port_end:
    ld a,(hl)
    cp 31
    jr nz,bm_endpoint_no
    ld hl,1
    ret
bm_endpoint_no:
    ld hl,0
    ret
    __endasm;
}

static const char *bm_skip_field(const char *p)
{
    while ((uint8_t)*p >= 32) p++;
    if (*p == 31) p++;
    return p;
}

static void bm_server_row(uint8_t slot, uint8_t row, const char *p) __naked
{
    (void)slot; (void)row; (void)p;
    __asm
    push ix
    ld ix,0
    add ix,sp
    ld hl,-65                       ; line[64], then saved attribute at IX-1
    add hl,sp
    ld sp,hl
    ld l,(ix+6)
    ld h,(ix+7)
    ld a,h
    or l
    ld a,(_theme_attrs+TATTR_MSG_JOIN)
    jr nz,bms_attr
    ld a,(_theme_attrs+TATTR_MSG_TIME)
bms_attr:
    ld (ix-1),a
    ld a,(_theme_attrs+TATTR_MAIN_BG)
    ld b,a
    ld c,(ix+5)
    push bc
    call _clear_line
    ld hl,0
    add hl,sp
    ex de,hl                        ; DE = q
    ld a,(_bookmark_sel)
    cp (ix+4)
    ld a,' '
    jr nz,bms_mark
    ld a,'>'
bms_mark:
    ld (de),a
    inc de
    ld a,(ix+4)
    add a,'1'
    ld (de),a
    inc de
    ld a,'.'
    ld (de),a
    inc de
    ld a,' '
    ld (de),a
    inc de
    ld c,58                         ; bytes left before line+62
    ld l,(ix+6)
    ld h,(ix+7)
    ld a,h
    or l
    jr nz,bms_server
    ld hl,_bm_empty
    call bms_copy
    jr bms_print
bms_server:
    call bms_copy
    ld a,(hl)
    or a
    jr z,bms_port
    cp 31
    jr z,bms_port
    dec de
    ld a,'>'
    ld (de),a
    inc de
bms_port:
    ld a,(hl)
    cp 31
    jr nz,bms_port_test
    inc hl
bms_port_test:
    ld a,(hl)
    cp 32
    jr c,bms_skip_port
    ld a,c
    or a
    jr z,bms_skip_port
    ld a,':'
    ld (de),a
    inc de
    dec c
    call bms_copy
bms_skip_port:
    ld a,(hl)
    cp 32
    jr c,bms_password
    inc hl
    jr bms_skip_port
bms_password:
    cp 31
    jr nz,bms_password_test
    inc hl
bms_password_test:
    ld a,(hl)
    cp 32
    jr c,bms_active
    ld a,c
    cp 2
    jr c,bms_active
    ld a,' '
    ld (de),a
    inc de
    ld a,'P'
    ld (de),a
    inc de
    dec c
    dec c
bms_active:
    ld a,(_bookmark_active_slot)
    and BOOKMARK_SLOT_MASK
    ld b,a
    ld a,(ix+4)
    inc a
    cp b
    jr nz,bms_print
    ld hl,_bm_autocon
    call bms_copy
    ld a,(_bookmark_active_slot)
    and BM_AUTOLOGIN
    jr z,bms_close
    ld hl,_bm_autojoin
    call bms_copy
bms_close:
    ld a,c
    or a
    jr z,bms_print
    ld a,')'
    ld (de),a
    inc de
bms_print:
    xor a
    ld (de),a
    ld hl,0
    add hl,sp
    ld a,(ix-1)
    push af
    inc sp
    push hl
    ld c,(ix+5)
    ld b,0
    push bc
    call _print_str64
    ld sp,ix
    pop ix
    ret
    ; The three fixed labels also contain only bytes >=32 before their NUL.
bms_copy:
    ld a,(hl)
    cp 32
    ret c
    ld a,c
    or a
    ret z
    ld a,(hl)
    ld (de),a
    inc de
    inc hl
    dec c
    jr bms_copy
    __endasm;
}

static uint8_t bm_channel_row(const char *p, uint8_t row)
{
    char line[64];
    uint8_t n;

    if ((uint8_t)*p < 32) return row;
    p = skip_spaces((char *)p);
    line[0] = ' ';
    line[1] = ' ';
    line[2] = ' ';
    line[3] = ' ';
    n = BM_INDENT;
    while ((uint8_t)*p >= 32 && n < 62) {
        line[n++] = *p++;
        if (p[-1] == ',' && n > 45) break;
    }
    line[n] = 0;
    print_str64(row++, 0, line, theme_attrs[TATTR_MSG_CHAN]);
    return row;
}

static uint8_t bm_item(uint8_t slot, uint8_t row)
{
    const char *p = bm_line(slot);

    if (!bookmark_active_slot && autoconnect && irc_server[0] && bm_server_eq(p)) {
        bookmark_active_slot = (uint8_t)(slot + 1) | BOOKMARK_INFERRED;
        if (autojoin) bookmark_active_slot |= BM_AUTOLOGIN;
    }
    bookmark_rows[slot] = p ? (uint8_t)(row | BM_OCCUPIED) : row;
    bm_server_row(slot, row++, p);
    if (!p || row > BM_LAST_ROW) return row;
    p = bm_skip_field(p);
    p = bm_skip_field(p);
    p = bm_skip_field(p);
    return bm_channel_row(p, row);
}

void bookmarks_render_ovl(void)
{
    overlay_header(bm_title);
    bookmarks_list_ovl();
    notif_center(bm_footer, theme_attrs[TATTR_MSG_SYS]);
    overlay_rx_release();
}

void bookmarks_list_ovl(void)
{
    uint8_t i;
    uint8_t row = BM_FIRST_ROW;

    clear_zone(BM_FIRST_ROW, BM_LAST_ROW - BM_FIRST_ROW + 1, theme_attrs[TATTR_MAIN_BG]);
    for (i = 0; i < BM_USER_SLOTS && row <= BM_LAST_ROW; i++)
        row = bm_item(i, row);
    overlay_rx_release();
}

void bookmarks_rows_ovl(void)
{
    uint8_t prev_slot = overlay_slot[0];
    if (prev_slot < BM_USER_SLOTS)
        bm_server_row(prev_slot, bookmark_rows[prev_slot] & BM_ROW_MASK, bm_line(prev_slot));
    if (prev_slot != bookmark_sel)
        bm_server_row(bookmark_sel, bookmark_rows[bookmark_sel] & BM_ROW_MASK, bm_line(bookmark_sel));
    overlay_rx_release();
}

static void bm_cursor_char(uint8_t slot, uint8_t c)
{
    uint8_t row = bookmark_rows[slot];
    print_char64(row & BM_ROW_MASK, 0, c,
                 (row & BM_OCCUPIED) ? theme_attrs[10] : theme_attrs[TATTR_MSG_TIME]);
}

void bookmarks_cursor_ovl(void)
{
    uint8_t prev_slot = overlay_slot[0];
    if (prev_slot < BM_USER_SLOTS) bm_cursor_char(prev_slot, ' ');
    bm_cursor_char(bookmark_sel, '>');
    overlay_rx_release();
}

void bookmarks_delete_ovl(void)
{
#ifndef SPECTALK_SPECTRANEXT
    overlay_slot[0] = 0;
    overlay_rx_release();
#else
    if (!(bookmark_rows[bookmark_sel] & BM_OCCUPIED)) {
        overlay_slot[0] = 0;
        overlay_rx_release();
        return;
    }

    esx_funlink(bm_path(bookmark_sel));
    if (!esx_result) {
        input_cache_invalidate();
        overlay_slot[0] = 0;
        ui_err("Delete error");
        overlay_rx_release();
        return;
    }
    input_cache_invalidate();
    if ((bookmark_active_slot & BOOKMARK_SLOT_MASK) == bookmark_sel + 1) {
        bookmark_active_slot = BM_AUTOLOGIN;  // explicit OFF; preserve live session
        config_dirty = 1;
    }
    bookmarks_list_ovl();
    overlay_slot[0] = 1;
#endif
}
