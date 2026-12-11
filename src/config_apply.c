#include <stddef.h>
#define CFG_KEYS_LOAD
#include "../overlay/config_keys.h"

#ifndef ST_NAKED
#ifdef __SDCC
#define ST_NAKED __naked
#else
#define ST_NAKED
#endif
#endif

static char *csv_next_tok(char **pp) {
    char *tok = *pp;
    char *comma;
    if (!tok || !*tok) return NULL;
    tok = skip_spaces(tok);
    if (!*tok) return NULL;
    comma = tok;
    while (*comma && *comma != ',') comma++;
    if (*comma) { *comma = '\0'; *pp = comma + 1; }
    else *pp = NULL;
    // Trim trailing spaces
    { char *e = comma; while (e > tok && e[-1] == ' ') e--; *e = '\0'; }
    return tok;
}

// Config helpers: reduce repeated st_copy_n/str_to_u16 patterns
static const char *cfg_vp;  // cached val pointer for helpers

static void cfg_s(char *dst, uint8_t sz) __z88dk_callee ST_NAKED {
    (void)dst; (void)sz;
    __asm
    ; Insert the parsed value between destination and size for st_copy_n.
    pop bc
    pop de
    ld hl,(_cfg_vp)
    push hl
    push de
    push bc
    jp _st_copy_n
    __endasm;
}

// Keep every supported channel; an oversized hand-edited list still ends
// at a whole name, so autojoin never JOINs a truncated fragment.
static void cfg_channels(char *d, uint8_t room) __z88dk_callee ST_NAKED {
    (void)d; (void)room;
    __asm
    pop hl
    pop de                      ; destination
    dec sp
    pop af                      ; packed room argument in A
    push hl
    ld b,a
    push de                     ; whole-name boundary for truncation
    ld hl,(_cfg_vp)
    or a
    jr z,cfgch_limit
cfgch_copy:
    ld a,(hl)
    or a
    jr z,cfgch_keep
    cp ','
    jr nz,cfgch_char
    pop af
    push de
    ld a,','
cfgch_char:
    ld (de),a
    inc de
    inc hl
    djnz cfgch_copy
cfgch_limit:
    ld a,(hl)
    or a
    jr z,cfgch_keep
    cp ','
    jr z,cfgch_keep
    pop de                      ; end of the last complete name
    jr cfgch_end
cfgch_keep:
    pop hl
cfgch_end:
    xor a
    ld (de),a
    ret
    __endasm;
}

static void cfg_b(uint8_t *dst) __z88dk_fastcall {
    *dst = (uint8_t)str_to_u16(cfg_vp) & 1;
}

enum {
    CFGK_NICK, CFGK_NKPASS, CFGK_NCOLOR, CFGK_NICKSERV,
    CFGK_SERVER, CFGK_PORT, CFGK_PASS, CFGK_THEME,
    CFGK_AUTOJOIN, CFGK_AUTOCONN, CFGK_AUTOAWAY,
    CFGK_FRIENDS, CFGK_IGNORES, CFGK_CHANNELS, CFGK_COUNTSYNC,
    CFGK_BEEP, CFGK_CLICK, CFGK_TRAFFIC, CFGK_TS,
    CFGK_TZ, CFGK_TZLAST, CFGK_DIVIDER, CFGK_NOTIF, CFGK_AUTHCMD, CFGK_BOOKMARK,
    CFGK_FONT
};

static uint8_t cfg_key_id(const char *key) __z88dk_fastcall ST_NAKED {
    (void)key;
    __asm
    ld bc,cfg_key_table
cfg_ki_next:
    ld a,(bc)
    inc bc
    ld e,a
    ld a,(bc)
    inc bc
    ld d,a
    or a                        ; high byte of a real key is always nonzero
    jr z,cfg_ki_unknown
    ld a,(de)
    cp (hl)
    jr nz,cfg_ki_next           ; most keys differ in their first letter
    push hl
cfg_ki_match:
    inc de
    inc hl
    ld a,(hl)
    or a
    jr z,cfg_ki_end
    ld a,(de)
    cp (hl)
    jr z,cfg_ki_match
cfg_ki_miss:
    pop hl
    jr cfg_ki_next
cfg_ki_end:
    ld a,(de)
    cp '='
    jr nz,cfg_ki_miss
    pop hl
    ld hl,cfg_key_table
    ld a,c                      ; next row offset, modulo 256 (table <256 B)
    sub l
    rrca
    dec a
    ld l,a
    ret
cfg_ki_unknown:
    ld l,255
    ret
cfg_key_table:
    defw _K_NICK, _K_NKPASS, _K_NCOLOR, _K_NICKSERV
    defw _K_SERVER, _K_PORT, _K_PASS, _K_THEME
    defw _K_AUTOJOIN, _K_AUTOCONN, _K_AUTOAWAY
    defw _K_FRIENDS, _K_IGNORES, _K_CHANNELS, _K_COUNTSYNC
    defw _K_BEEP, _K_CLICK, _K_TRAFFIC, _K_TS
    defw _K_TZ, _K_TZLAST, _K_DIVIDER, _K_NOTIF
    defw _K_AUTHCMD, _K_BOOKMARK, _K_FONT, 0
    __endasm;
}

static void cfg_tz_apply(char *key) __z88dk_fastcall ST_NAKED {
    (void)key;
    __asm
    inc hl
    inc hl
    ld a, (hl)
    cp 'l'
    jr z, cfg_tza_last

    ld hl, (_cfg_vp)
    ld a, (hl)
    cp 'r'
    jr nz, cfg_tza_num
    inc hl
    ld a, (hl)
    cp 't'
    jr nz, cfg_tza_num
    ld a, TZ_RTC
    ld (_sntp_tz), a
    ret

cfg_tza_num:
    call cfg_tza_last           ; tz= also sets the last numeric zone
    ret z
    ld (_sntp_tz), a
    ret

; A = zone. Z: not a number in -12..12, nothing stored.
cfg_tza_last:
    ld hl, (_cfg_vp)
    call cfg_tza_parse
    cp TZ_RTC
    ret z
    ld (_sntp_tz_last), a
    ret

cfg_tza_parse:
    ld a, (hl)
    cp '+'
    jr nz, cfg_tza_sign
    inc hl
cfg_tza_sign:
    ld a, (hl)
    cp '-'
    push af                     ; Z: negative zone
    jr nz, cfg_tza_digits
    inc hl
cfg_tza_digits:
    call _str_to_u16
    pop bc                      ; C = flags of the sign test
    ld a, h
    or a
    jr nz, cfg_tza_bad
    ld a, l
    cp 13
    jr nc, cfg_tza_bad
    bit 6, c
    ret z
    neg
    ret
cfg_tza_bad:
    ld a, TZ_RTC
    ret
    __endasm;
}

// Apply a key=value pair (caller sets cfg_vp = val)
static void cfg_apply(char *key, char *end) __z88dk_callee {
    char *val = cfg_vp;
    uint8_t id = cfg_key_id(key);
    // Spaces at the end of credentials are part of the bytes sent to IRC.
    if (id != CFGK_PASS && id != CFGK_NKPASS && id != CFGK_AUTHCMD) {
        while (end > val && (end[-1] == ' ' || end[-1] == '\t')) *--end = '\0';
    }
    switch (id) {
        case CFGK_NICK: cfg_s(irc_nick, IRC_NICK_SIZE); break;
        /* nickpass and authcmd share one buffer: an empty line must not erase
           the other credential, whatever the line order. */
        case CFGK_NKPASS:
        case CFGK_AUTHCMD:
            if (*val) {
                cfg_s(nickserv_pass, AUTH_COMMAND_SIZE);
                auth_mode = id == CFGK_AUTHCMD ? AUTH_LEARNED : AUTH_LEGACY;
            }
            break;
        case CFGK_NCOLOR: cfg_b(&nick_color_mode); break;
        case CFGK_NICKSERV: cfg_s(nickserv_nick, AUTH_SERVICE_SIZE); break;
        case CFGK_SERVER: cfg_s(irc_server, IRC_SERVER_SIZE); break;
        case CFGK_PORT: cfg_s(irc_port, IRC_PORT_SIZE); break;
        case CFGK_PASS: cfg_s(irc_pass, IRC_PASS_SIZE); break;
        case CFGK_THEME: {
            uint16_t v = str_to_u16(val);
            if ((uint16_t)(v - 1) <= 3) current_theme = (uint8_t)v;
            break;
        }
        case CFGK_BOOKMARK: {
            uint16_t v = (uint8_t)(*val - '0') < 10 ? str_to_u16(val) : 255;
            bookmark_active_slot = ((v & 0xFF7F) <= 5) ? (uint8_t)v : 0x80;
            break;
        }
        case CFGK_AUTOJOIN:
            cfg_b(&autojoin);
            break;
        case CFGK_AUTOCONN:
            cfg_b(&autoconnect);
            break;
        case CFGK_AUTOAWAY: {
            uint16_t v = str_to_u16(val);
            if (v <= 60) autoaway_minutes = (uint8_t)v;
            break;
        }
        case CFGK_FRIENDS: {
            uint8_t idx = 0;
            char *tok, *p = val;
            while (idx < MAX_FRIENDS && (tok = csv_next_tok(&p)) != NULL)
                st_copy_n(friend_nicks[idx++], tok, IRC_NICK_SIZE);
            friend_count = idx;
            break;
        }
        case CFGK_IGNORES: {
            char *tok, *p = val;
            while (ignore_count < MAX_IGNORES && (tok = csv_next_tok(&p)) != NULL)
                add_ignore(tok);
            break;
        }
        case CFGK_CHANNELS:
            cfg_channels(autojoin_channels, AUTOJOIN_CHANNELS_SIZE - 1);
            cfg_channels(search_pattern, SEARCH_PATTERN_SIZE - 1);
            break;
        case CFGK_COUNTSYNC: cfg_b(&count_sync_enabled); break;
        case CFGK_BEEP: cfg_b(&beep_enabled); break;
        case CFGK_CLICK: cfg_b(&keyclick_enabled); break;
        case CFGK_TRAFFIC: cfg_b(&show_traffic); break;
        case CFGK_TS: {
            uint16_t v = str_to_u16(val);
            show_timestamps = (v > 2) ? 1 : (uint8_t)v;
            break;
        }
        case CFGK_TZ:
        case CFGK_TZLAST:
            cfg_tz_apply(key);
            break;
        case CFGK_DIVIDER: cfg_b(&show_channel_separators); break;
        case CFGK_NOTIF: cfg_b(&notif_enabled); break;
        case CFGK_FONT: font_alt = !st_stricmp(val, FONT_NAME_ALT); break;
    }
}
