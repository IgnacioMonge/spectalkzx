/*
 * spectalk_ovl5.c — Config overlay for SpecTalkZX.
 * Loaded into ring_buffer from SPCTLK5.OVL on demand.
 *
 * Entry 0: config_render_ovl. Entries 1-3 (RTC seed, !tz rtc, numeric !tz)
 * and native Next entries 4-5 (ESP reset pulse, ESP/flow initialization)
 * are listed in overlay_entry5.asm.
 */

#include "overlay_api.h"
#include <stddef.h>
#ifdef SPECTALK_RTC_DIAG
#include "rtc_diag_ovl.c"
#endif

#include "config_keys.h"
static const char cl_themefont[] = "theme/font=";

static const char cv_on[]       = "on";
static const char cv_off[]      = "off";
static const char cv_set[]      = "set";
static const char cv_notset[]   = "(not set)";
static const char cv_smart[]    = "smart";
static const char cv_pending[]  = "pending";
static const char cv_autojoin[] = "+autojoin";

static uint8_t cfg_col;

extern void rtc_seed_ovl(void);
extern void overlay_rx_release(void);

void rtc_enable_ovl(void)
{
    int8_t old_tz = (sntp_tz == TZ_RTC) ? sntp_tz_last : sntp_tz;
    sntp_tz_last = old_tz;
    sntp_tz = TZ_RTC;
    rtc_seed_ovl();
    if (sntp_tz == TZ_RTC) {
        sntp_init_sent = 0;
        sntp_waiting = 0;
        sntp_queried = 0;
        sys_puts_print(K_TZ, "RTC");
        status_bar_dirty = 1;
        config_dirty = 1;
    } else {
        sntp_tz = old_tz;
        ui_err("No RTC");
    }
    overlay_rx_release();
}

/* Labels are config keys. Values start at even columns 14/44, so label and
 * value attributes never share a cell; long right-column values clip at 64. */
static void cfg_item(const char *label, const char *val)
{
    uint8_t r = g_ps64_y;
    uint8_t col = cfg_col;

    print_str64(r, col, label, theme_attrs[TATTR_MSG_NICK]);
    print_str64(r, col ? 44 : 14, val,
                theme_attrs[val == cv_notset ? TATTR_MSG_TIME : TATTR_MSG_CHAN]);
    if (col) { g_ps64_y++; cfg_col = 0; }
    else cfg_col = 32;
}

/* Two NUL-terminated runs; C prints the non-boolean rows between them. */
typedef struct {
    const char *key;
    const uint8_t *value;
} CfgFlag;

static const CfgFlag cfg_flags[] = {
    { K_AUTOCONN, &autoconnect },
    { K_AUTOJOIN, &autojoin },
    { 0, 0 },
    { K_NCOLOR, &nick_color_mode },
    { K_TRAFFIC, &show_traffic },
    { K_DIVIDER, &show_channel_separators },
    { K_NOTIF, &notif_enabled },
    { K_BEEP, &beep_enabled },
    { K_CLICK, &keyclick_enabled },
    { K_COUNTSYNC, &count_sync_enabled },
    { 0, 0 }
};

static void cfg_bool_rows(const CfgFlag *p) __z88dk_fastcall __naked
{
    (void)p;
    __asm
ovl5_bool_next:
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld a,b
    or c
    ret z
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ld a,(de)
    ld de,_cv_off
    or a
    jr z,ovl5_bool_value
    ld de,_cv_on
ovl5_bool_value:
    push de
    push bc
    call _cfg_item
    pop af
    pop af
    pop hl
    jr ovl5_bool_next
    __endasm;
}

/* Names are packed one space apart from column 10. A row wraps unless a
 * maximum-length name (stride - 1) still fits, so five names take two rows. */
static void cfg_list(const char *label, const char *name, uint8_t n, uint8_t stride)
{
    uint8_t row = g_ps64_y;
    uint8_t col = 10;

    print_str64(row, 0, label, theme_attrs[TATTR_MSG_NICK]);
    for (; n != 0; n--, name += stride) {
        if (*name) {
            if (col + stride > 65) { row++; col = 10; }
            print_str64(row, col, name, theme_attrs[TATTR_MSG_CHAN]);
            col = g_ps64_col + 1;
        }
    }
    if (col == 10) print_str64(row, col, cv_notset, theme_attrs[TATTR_MSG_TIME]);
    g_ps64_y = row + 1;
}

#ifdef SPECTALK_NEXT
extern void next_esp_reset_ovl(void);

#define STATE_DISCONNECTED 0
#define KEY_BREAK 3

static const char S_AT_READY[] = "ready";
static const char S_AT_ERROR[] = "ERROR";
static const char S_AT_FAIL[] = "FAIL";

static uint8_t next_wait_for_response(const char *expected, uint16_t max_frames) __z88dk_callee
{
    uint16_t frames = 0;
    rx_pos = 0;

    while (frames < max_frames) {
        if (uart_tx_failed && expected != S_AT_READY) return 0;
        frame_wait_drain();

        if (in_inkey() == KEY_BREAK) return 0;

        if (try_read_line_nodrain()) {
            if (expected && *expected == ',') {
                const char *baud = rx_line + sizeof("+UART_CUR:11") - 1;
                if ((uint8_t)(*baud - '4') <= 2 &&
                    st_stristr(rx_line, "+UART_CUR:11") == rx_line) {
                    do { baud++; } while ((uint8_t)(*baud - '0') <= 9);
                    if (baud == rx_line + 16 && !st_stricmp(baud, expected)) return 1;
                }
            } else if (!st_stricmp(rx_line, expected ? expected : S_OK)) return 1;
            if (!st_stricmp(rx_line, S_AT_ERROR) || !st_stricmp(rx_line, S_AT_FAIL)) return 0;
            rx_pos = 0;
        }

        frames++;
    }

    return 0;
}

static uint8_t next_esp_at_cmd(const char *cmd) __z88dk_fastcall
{
    uart_send_line(cmd);
    return next_wait_for_response(S_OK, 30);
}

static void next_esp_hard_cmd(const char *cmd) __z88dk_fastcall
{
    uart_send_line(cmd);
    next_wait_for_response(NULL, 30);
    rx_pos = 0;
}

static uint8_t next_esp_uart_mode(const char *expected) __z88dk_fastcall
{
    flush_all_rx_buffers();
    uart_send_line("AT+UART_CUR?");
    return next_wait_for_response(expected, 30) && next_wait_for_response(S_OK, 30);
}

static uint8_t next_esp_flow_init(void)
{
    if (!next_uart_flow_supported()) return 1;
    flush_all_rx_buffers();
    if (next_esp_at_cmd("AT+UART_CUR=115200,8,1,0,3")) {
        if (next_esp_uart_mode(",8,1,0,3")) {
            next_uart_flow_enable();
            return 1;
        }
    } else if (!st_stricmp(rx_line, S_AT_ERROR) || !st_stricmp(rx_line, S_AT_FAIL)) {
        flush_all_rx_buffers();
        return next_esp_at_cmd(S_AT_CMD);
    }
    if (in_inkey() == KEY_BREAK) return 0;
    flush_all_rx_buffers();
    return next_esp_at_cmd("AT+UART_CUR=115200,8,1,0,0") &&
           next_esp_uart_mode(",8,1,0,0");
}

void next_esp_init_ovl(void)
{
    uint8_t reset_tries = 2;
    uint8_t wifi_probes = 0;
    uint16_t frames;

    if (uart_tx_failed) goto next_esp_reset;
next_esp_start:
    ay_uart_init();
    flush_all_rx_buffers();

    // Fast path: reuse an ESP already in command mode at 115200 baud.
    uart_send_line(S_AT_CMD);
    if (!next_wait_for_response(NULL, 4)) {
        if (in_inkey() == KEY_BREAK) goto esp_init_fail;
        goto next_esp_reset;
    }

    // 2. Initialization commands
    next_esp_hard_cmd(S_AT_CIPMODE0);
    next_esp_hard_cmd(S_AT_CIPCLOSE);
    next_esp_hard_cmd("ATE0");
    next_esp_hard_cmd(S_AT_CIPSERVER0);
    if (!next_esp_at_cmd(S_AT_CIPMUX0)) {
        if (in_inkey() == KEY_BREAK) goto esp_init_fail;
        goto next_esp_reset;
    }
    rx_pos = 0;
    if (!next_esp_flow_init()) {
        if (in_inkey() == KEY_BREAK) goto esp_init_fail;
        goto next_esp_reset;
    }

next_wifi_probe:
    // 3. Test final AT
    uart_send_line(S_AT_CMD);
    rx_pos = 0;

    for (frames = 0; frames < 150; frames++) {
        if (uart_tx_failed) goto next_esp_reset;
        frame_wait_drain();
        if (in_inkey() == KEY_BREAK) goto esp_init_fail;

        if (try_read_line_nodrain()) {
            if (rx_last_len >= 2 && rx_line[0] == 'O' && rx_line[1] == 'K') {
                uart_send_line("AT+CIFSR");
                rx_pos = 0;
                {
                    uint8_t has_ip = 0;
                    uint8_t w;
                    for (w = 0; w < 100; w++) {
                        if (uart_tx_failed) goto next_esp_reset;
                        frame_wait_drain();
                        if (in_inkey() == KEY_BREAK) goto esp_init_fail;
                        if (try_read_line_nodrain()) {
                            if (rx_last_len >= 1 && rx_line[0] == '+' && st_stristr(rx_line, "STAIP")) {
                                if (!st_stristr(rx_line, "0.0.0.0")) has_ip = 1;
                            }
                            if (rx_last_len >= 2 && rx_line[0] == 'O' && rx_line[1] == 'K') break;
                            rx_pos = 0;
                        }
                    }
                    closed_reported = 0;
                    if (has_ip) {
                        /* A non-zero station IP is sufficient for this IRC
                         * client and covers firmwares that reject CWJAP?. */
                        connection_state = STATE_WIFI_OK;
                    } else {
                        connection_state = STATE_DISCONNECTED;
                    }
                }
                if (connection_state != STATE_WIFI_OK) {
                    if (wifi_probes) {
                        wifi_probes--;
                        if (wifi_probes) {
                            wait_drain(25);
                            flush_all_rx_buffers();
                            goto next_wifi_probe;
                        }
                    }
                    if (reset_tries) goto next_esp_reset;
                }
                if (uart_tx_failed) goto esp_init_fail;
                overlay_slot[0] = 1;
                return;
            }
            rx_pos = 0;
        }
    }

next_esp_reset:
    sntp_init_sent = 0;
    next_uart_flow_disable();
    if (!reset_tries) goto esp_init_fail;
    reset_tries--;
    next_esp_reset_ovl();
    flush_all_rx_buffers();
    if (!next_wait_for_response(S_AT_READY, 251)) {
        if (in_inkey() == KEY_BREAK) goto esp_init_fail;
        goto next_esp_reset;
    }
    wifi_probes = 12;
    goto next_esp_start;

esp_init_fail:
    next_uart_flow_disable();
    connection_state = STATE_DISCONNECTED;
    overlay_slot[0] = 0;
}
#endif

void config_render_ovl(void)
{
    char buf[13];
    uint8_t v;

    g_ps64_y = overlay_header("Config");
    cfg_col = 0;

    /* Full-width row: a 31-character host plus :port stays visible. */
    if (irc_server[0]) {
        cfg_item(K_SERVER, irc_server);
        print_char64(g_ps64_y, g_ps64_col, ':', theme_attrs[TATTR_MSG_CHAN]);
        print_str64(g_ps64_y, g_ps64_col + 1, irc_port, theme_attrs[TATTR_MSG_CHAN]);
    } else {
        cfg_item(K_SERVER, cv_notset);
    }
    g_ps64_y++;
    cfg_col = 0;

    cfg_item(K_NICK, irc_nick[0] ? (const char*)irc_nick : cv_notset);
    cfg_item(K_NICKSERV, nickserv_nick[0] ? (const char*)nickserv_nick : cv_notset);
    cfg_item(K_PASS, irc_pass[0] ? cv_set : cv_notset);
    /* Same key selection as config save; a pending /login is never saved. */
    cfg_item(auth_mode >= AUTH_PENDING ? K_AUTHCMD : K_NKPASS,
             !nickserv_pass[0] ? cv_notset :
             auth_mode == AUTH_PENDING ? cv_pending : cv_set);
    cfg_bool_rows(cfg_flags);

    /* Mirrors the saved bookmark= value; inferred UI marks are not saved. */
    v = bookmark_active_slot;
    if (!v || (v & BOOKMARK_INFERRED)) {
        cfg_item(K_BOOKMARK, cv_notset);
    } else if (!(v & BOOKMARK_SLOT_MASK)) {
        cfg_item(K_BOOKMARK, cv_off);
    } else {
        char *p = buf;
        const char *s = cv_autojoin;
        *p++ = '0' + (v & BOOKMARK_SLOT_MASK);
        if (v & 0x80) while ((*p++ = *s++) != 0) ;
        else *p = 0;
        cfg_item(K_BOOKMARK, buf);
    }

    if (autoaway_minutes) {
        fast_u8_to_str(buf, autoaway_minutes); buf[2] = 'm'; buf[3] = 0;
        cfg_item(K_AUTOAWAY, buf);
    } else {
        cfg_item(K_AUTOAWAY, cv_off);
    }

    /* One grid cell: "theme/font= 2 / spectalk" keeps both columns aligned. */
    {
        char *p = buf;
        const char *s = font_alt ? FONT_NAME_ALT : FONT_NAME_DEF;
        *p++ = '0' + current_theme; *p++ = ' '; *p++ = '/'; *p++ = ' ';
        while ((*p++ = *s++) != 0) ;
    }
    cfg_item(cl_themefont, buf);
    cfg_item(K_TS, show_timestamps == 0 ? cv_off :
                    show_timestamps == 1 ? cv_on : cv_smart);
    cfg_bool_rows(cfg_flags + 3);

    if (sntp_tz == TZ_RTC) {
        buf[0] = 'R'; buf[1] = 'T'; buf[2] = 'C'; buf[3] = 0;
    } else if (sntp_tz < 0) {
        buf[0] = '-'; fast_u8_to_str(buf + 1, (uint8_t)(-sntp_tz)); buf[3] = 0;
    } else {
        buf[0] = '+'; fast_u8_to_str(buf + 1, (uint8_t)sntp_tz); buf[3] = 0;
    }
    cfg_item(K_TZ, buf);

    /* Worst case ends on row 19: five friends and five ignores, two rows each. */
    cfg_list(K_FRIENDS, friend_nicks[0], MAX_FRIENDS, IRC_NICK_SIZE);
    cfg_list(K_IGNORES, ignore_list[0], ignore_count, 16);

    notif_center(config_dirty ? "(S)AVE TO SD | ANY KEY TO EXIT" : S_ANYKEY,
                theme_attrs[TATTR_MSG_SYS]);
    overlay_rx_release();
}
