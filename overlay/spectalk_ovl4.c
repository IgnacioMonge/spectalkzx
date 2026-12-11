/*
 * spectalk_ovl4.c — Status + Config Save overlay for SpecTalkZX
 * Loaded from SPCTLK4.OVL on demand (ring_buffer on Classic, Page B on Spectranext).
 *
 * Entry 0: status_render_ovl
 * Entry 1: save_config_ovl
 */

#include "overlay_api.h"
#define CFG_KEYS_SAVE
#include "config_keys.h"

/* ================================================================
 * ENTRY 0 — Status display
 * ================================================================ */

/* Status rendering and its private scratch live in overlay_entry4.asm. */

/* ================================================================
 * ENTRY 1 — Config save to SD
 * Streams through overlay_slot (512B); the transaction owns the open file.
 * ================================================================ */

extern char *cfg_put(char *p, const char *s) __z88dk_callee;
extern char *cfg_kv(char *p, const char *key, const char *val) __z88dk_callee;
extern char *cfg_put_friends(char *p) __z88dk_fastcall;
extern char *cfg_put_ignores(char *p) __z88dk_fastcall;
extern void main_puts(const char *s) __z88dk_fastcall;
extern void main_print(const char *s) __z88dk_fastcall;
extern void set_attr_sys(void);
extern void ui_err(const char *s) __z88dk_fastcall;

extern char *cfg_flush(char *p) __z88dk_fastcall;
extern uint8_t cfg_failed;
extern void cfg_commit_autojoin(void);
extern char *cfg_put_autojoin(char *p) __z88dk_fastcall;

extern void format_tz_tmp(char *tmp, int8_t tz);

typedef struct {
    const char *k;
    const uint8_t *v;
} CfgItem;

static uint8_t cfg_write(void)
{
    char *p = (char *)overlay_slot;
    char tmp[4];
    uint8_t i;
    static const CfgItem flags[] = {
        { K_THEME, &current_theme },
        { K_BEEP, &beep_enabled },
        { K_CLICK, &keyclick_enabled },
        { K_NCOLOR, &nick_color_mode },
        { K_TRAFFIC, &show_traffic },
        { K_DIVIDER, &show_channel_separators },
        { K_TS, &show_timestamps },
        { K_AUTOCONN, &autoconnect },
        { K_AUTOJOIN, &autojoin },
        { K_NOTIF, &notif_enabled },
        { K_COUNTSYNC, &count_sync_enabled }
    };

    cfg_failed = 0;

    if (irc_server[0])    p = cfg_kv(p, K_SERVER, irc_server);
    if (irc_port[0])      p = cfg_kv(p, K_PORT, irc_port);
    if (irc_nick[0])      p = cfg_kv(p, K_NICK, irc_nick);
    if (irc_pass[0])      p = cfg_kv(p, K_PASS, irc_pass);
    if (nickserv_pass[0]) p = cfg_kv(p, auth_mode >= AUTH_LEARNED ? K_AUTHCMD : K_NKPASS, nickserv_pass);
    if (nickserv_nick[0]) p = cfg_kv(p, K_NICKSERV, nickserv_nick);

    /* W15: cfg_kv small-int trick — values 0-9 passed as (const char*)(uint16_t)N.
     * cfg_kv ASM detects D==0 && E<10 and writes single ASCII digit.
     * CONSTRAINT: all values below MUST be 0-9. */
    for (i = 0; i < 11; i++)
        p = cfg_kv(p, flags[i].k, (const char *)(uint16_t)*(flags[i].v));
    p = cfg_kv(p, K_FONT, font_alt ? FONT_NAME_ALT : FONT_NAME_DEF);

    if (bookmark_active_slot && !(bookmark_active_slot & BOOKMARK_INFERRED)) {
        *u16_to_dec(tmp, bookmark_active_slot) = 0;
        p = cfg_kv(p, K_BOOKMARK, tmp);
    }

    if (autoaway_minutes) {
        fast_u8_to_str(tmp, autoaway_minutes); tmp[2] = 0;
        p = cfg_kv(p, K_AUTOAWAY, tmp);
    }

    if (sntp_tz == TZ_RTC) {
        p = cfg_kv(p, K_TZ, "rtc");
        format_tz_tmp(tmp, sntp_tz_last);
    } else {
        format_tz_tmp(tmp, sntp_tz);
        p = cfg_kv(p, K_TZ, tmp);
    }
    p = cfg_kv(p, K_TZLAST, tmp);

    p = cfg_put_autojoin(p);

    p = cfg_put_friends(p);
    p = cfg_put_ignores(p);

    cfg_flush(p);
#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
    /* Classic chunk writes return 0/1; cartridge verification also has an I/O code. */
    return cfg_failed ^ 1;
#else
    return !cfg_failed;
#endif
}

void save_config_ovl(void)
{
    uint8_t saved;
    if (overlay_mode != OVERLAY_BOOKMARKS) {
        set_attr_sys();
        main_puts("Saving config... ");
    }

    saved = esx_replace_generated(K_CFG_PRI, cfg_write);
#ifndef SPECTALK_SPECTRANEXT
    if (saved == 2) saved = esx_replace_generated(K_CFG_ALT, cfg_write);
#endif
    if (saved != 1) {
        ui_err("Cannot write config");
        goto done;
    }
    /* Refresh the full reconnect list only after the CFG transaction commits. */
    cfg_commit_autojoin();
    if (overlay_mode != OVERLAY_BOOKMARKS) main_print("OK");
    config_dirty = 0;

done:
    input_cache_invalidate();
    /* overlay_slot aliases rx_line; cmd_save() owns the post-call discard gate. */
    overlay_rx_release();
}
