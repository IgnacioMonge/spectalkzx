/*
 * irc_handlers.c - IRC message parsing and handling (Table-Driven Optimized)
 * SpecTalk ZX - IRC Client for ZX Spectrum
 * Copyright (C) 2026 M. Ignacio Monge Garcia
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 as
 * published by the Free Software Foundation.
 */

#include "../include/spectalk.h"

// =============================================================================
// GLOBAL PARSING CONTEXT (Replaces Stack Args)
// Optimization: Saves pushing 8 bytes to stack for every handler call.
// Handlers access these directly via fast memory loads.
// =============================================================================
static void print_topic_line(char *text) __z88dk_fastcall;
extern char *pkt_usr;
extern char *pkt_par;
extern char *pkt_rest;
extern char *pkt_txt;
extern char *pkt_cmd;

// OPT L7: Cache cmd_id para evitar re-parseo en handlers
extern uint16_t last_cmd_id;

// Empty string sentinel to keep parser globals valid even on malformed lines.
// Must remain zero: parser initialization aliases all empty packet fields here.
extern char pkt_empty[];

// Friend accumulator for one NAMES (353→366) batch notification.
// It must survive unrelated notifications interleaved by the server.
// Classic: free ROM system variables (memory_map.inc MM_SYSVAR_A).
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
static char names_friend_buf[47];
#else
extern char names_friend_buf[47];
#endif
extern uint8_t names_friend_pos;

// =============================================================================

// Forward decl (used by selective numeric handlers)
static void h_numeric_default(void);
static void session_autoidentify_done(void);
static void auth_identified(void);
extern uint8_t names_render_grid(char *p) __z88dk_fastcall;
extern uint8_t names_count_line(char *p) __z88dk_fastcall;
extern uint8_t friend_initial_match(char c) __z88dk_fastcall;
// INTERNAL HELPERS
// =============================================================================

// Notification string builder: global pointer + fastcall = ~6B per call
extern char *nb_p;
#define NB_END() (*nb_p = 0)

extern void nb(const char *s) __z88dk_fastcall;

// Init + first append in one call (saves ~6B per notification vs NB_START+nb)
extern void nb_init(const char *s) __z88dk_fastcall;

static char *split_prefix_nick(char *prefix) __z88dk_fastcall ST_NAKED
{
    (void)prefix;
    __asm
spn_prefix_loop:
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,spn_sep
    jr z,spn_bang
    inc hl
    jr spn_prefix_loop
spn_bang:
    ld (hl),0
    inc hl
spn_host_loop:
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,spn_sep
    inc hl
    jr spn_host_loop
spn_sep:
    ld (hl),0
spn_skip:
    inc hl
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,spn_skip
    cp 127
    jr nc,spn_skip
    ret
    __endasm;
}

static char *split_next_param(char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
split_next_param_scan:
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,split_next_param_found
    inc hl
    jr split_next_param_scan
split_next_param_found:
    ld (hl),0
split_next_param_skip:
    inc hl
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,split_next_param_skip
    ret
    __endasm;
}

static char *split_head_param(char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
split_head_param_scan:
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,split_head_param_found
    cp 127
    jr nc,split_head_param_found
    inc hl
    jr split_head_param_scan
split_head_param_found:
    ld (hl),0
split_head_param_skip:
    inc hl
    ld a,(hl)
    or a
    ret z
    cp 33
    jr c,split_head_param_skip
    ret
    __endasm;
}

static uint8_t is_irc_numeric_cmd(const char *cmd) __z88dk_fastcall ST_NAKED
{
    (void)cmd;
    __asm
    inc hl                  ; c[0] already known to be a digit
    ld a,(hl)
    sub '0'
    cp 10
    jr nc,inc_bad
    inc hl
    ld a,(hl)
    sub '0'
    cp 10
    jr nc,inc_bad
    inc hl
    ld a,(hl)
    or a
    jr nz,inc_bad
    ld l,1
    ret
inc_bad:
    ld l,0
    ret
    __endasm;
}

static void notify_nb(uint8_t attr) __z88dk_fastcall ST_NAKED
{
    (void)attr;
    __asm
    pop     de
    ld      a, l
    ld      hl, (_nb_p)
    ld      (hl), 0
    push    af
    inc     sp
    ld      hl, _temp_input
    push    hl
    push    de
    jp      _notify
    __endasm;
}

// Notify with prefix+value: replaces nb_init+nb+NB_END+notify at each call site
static void notify2(const char *a, const char *b, uint8_t attr) __z88dk_callee
{
    // Save b at end of temp_input — b may point into temp_input (user input)
    st_copy_n(temp_input + 64, b, 56);
    nb_init(a); nb(temp_input + 64);
    notify_nb(attr);
}

// 3-piece notification builder for stable strings/pointers already outside temp_input.
static void notify3(const char *a, const char *b, const char *c, uint8_t attr) __z88dk_callee
{
    nb_init(a); nb(b); nb(c);
    notify_nb(attr);
}

// Helper: Marcar actividad en canales no activos (Deduplicated logic)
// Returns 1 if window idx is on screen (and selects its pane), else 0.
static uint8_t mark_channel_activity(uint8_t idx) __z88dk_fastcall
{
    if (pane_show((uint8_t)idx)) return 1;
    channels[idx].flags |= CH_FLAG_UNREAD;
    other_channel_activity = 1;
    status_bar_dirty = 1;
    return 0;
}

// Helper: Mostrar razón entre paréntesis si existe y forzar salto
static void print_reason_and_newline(void)
{
    if (*pkt_txt) { main_puts2(S_SP_PAREN, pkt_txt); main_putc(')'); }
    wrap_indent = 0;      // FIX: do not carry timestamp indent to next message
    main_newline();
}

// ASM helper: comprobar si un nick está en la lista de amigos (friend1..friend5).
uint8_t is_tracked_friend(const char *nick) __z88dk_fastcall;

// ASM helper: decrement channels[idx].user_count if > 0.
void channel_dec_users(uint8_t idx) __z88dk_fastcall;

// The 8-byte transient scratch of src/spectalk.c. CTCP TIME fills it right
// before send_ctcp_reply(); the UART/socket send paths never touch it, and the
// Classic RTC tick only uses it from the main loop. main_build.c includes this
// file before spectalk.c: both definitions must stay token-identical, so the
// preprocessor rejects any later change made to only one of them.
#define FMT_BUF_ADDR 0x5BE7
#define fmt_buf ((char *)FMT_BUF_ADDR)

// After a reply, CTCP requests are dropped for this many clock ticks
// (2 to 3 seconds): a CTCP flood cannot make us flood the server.
#define CTCP_REPLY_SECONDS 3

// Helper: Respuesta CTCP optimizada
static void send_ctcp_reply(const char *target, const char *tag, const char *data) __z88dk_callee
{
    ctcp_reply_cd = CTCP_REPLY_SECONDS;
    net_send_string(S_NOTICE);
    net_send_string(target);
    net_send_string(" :\x01");
    net_send_string(tag);
    if (data && *data) {
        net_send_byte(' ');
        net_send_string(data);
    }
    net_send_line("\x01");
}

// =============================================================================
// HANDLERS (Void signature - access context via globals)
// =============================================================================

// A shortened IRC destination can identify a different user.
static const char *window_name(const char *name) __z88dk_fastcall
{
    if (st_strlen(name) < sizeof(channels[0].name)) return name;
    return pkt_empty;
}

static const char S_NAME_TOO_LONG[] = "Name >21 chars";

static void rename_pm_target(char *target, const char *new_nick) __z88dk_callee
{
    if (st_stricmp(target, pkt_usr) == 0)
        st_copy_n(target, new_nick, sizeof(channels[0].name));
}

// Return the renamed slot after merging a collision; keep focus or a visible query.
static int8_t rename_query(const char *nick, uint16_t idx) __z88dk_callee ST_NAKED
{
    (void)nick; (void)idx;
    __asm
    EXTERN _l_channel_flags_ptr, _channel_name_ptr, _st_copy_n_reg
    pop bc
    pop hl                  ; nick
    pop de                  ; E = original slot
    push bc
    push hl                 ; keep nick until the final copy
    push de
    call _find_query_slot   ; raw queries exclude Server and real channels
    pop bc                  ; C = survivor, B = duplicate below
    ld a,l
    cp c
    jr z,nq_name            ; case-only rename
    inc a
    jr z,nq_name
    ld b,l
    ld a,(_current_channel_idx)
    cp c
    jr z,nq_merge
    push bc
    call _pane_show
    pop bc
    dec l
    jr nz,nq_merge
    ld a,b
    ld b,c
    ld c,a
nq_merge:
    ld l,b
    call _l_channel_flags_ptr
    ld a,(hl)
    and CH_FLAG_UNREAD | CH_FLAG_MENTION
    push af
    ld l,c
    call _l_channel_flags_ptr
    pop af
    or (hl)
    ld (hl),a
    push bc
    ld l,b
    call _remove_channel    ; closes only the nonfocused duplicate; refills its pane
    pop bc
    ld a,c
    cp b
    jr c,nq_name
    dec c                   ; slots above the removed query moved down
nq_name:
    ld l,c
    ld h,0
    call _channel_name_ptr
    ex de,hl
    pop hl
    push bc
    ld a,22
    call _st_copy_n_reg
    pop hl                  ; L = surviving slot; IX/IY and caller SP unchanged
    ret
    __endasm;
}

static void h_nick(void)
{
    char *new_nick = (*pkt_txt) ? pkt_txt : pkt_par;
    if (*new_nick == ':') new_nick++;
    if (!*pkt_usr || !*new_nick) return;

    if (st_stricmp(pkt_usr, irc_nick) == 0) {
        st_copy_n(irc_nick, new_nick, sizeof(irc_nick));
        draw_status_bar();
        notify2("You are now ", irc_nick, ATTR_MSG_SYS);
        if (autojoin_defer_flags & AUTOJOIN_IDENT_SENT) session_autoidentify_done();
        return;
    }

    const char *query_nick = window_name(new_nick);
    rename_pm_target(last_pm_nick, query_nick);
    rename_pm_target(notif_pm_nick, query_nick);
    // find_query maps service/server nicks to slot 0, even without that query.
    int8_t idx = find_query_slot(pkt_usr);
    if (idx < 0) return;
    if (!*query_nick) {
        if ((uint8_t)idx == current_channel_idx) switch_to_channel(0);
        remove_channel((uint8_t)idx);
        ui_err(S_NAME_TOO_LONG);
        return;
    }
    idx = rename_query(query_nick, (uint8_t)idx);
    switcher_invalidate();

    if (mark_channel_activity((uint8_t)idx)) {
        if (pane_split) pane_req |= 1;
        main_print_time_prefix();
        set_attr_sys();
        main_puts2("*** ", pkt_usr);
        main_puts(" is now known as ");
        main_print(new_nick);
    }
    draw_status_bar();
}

static void h_cap(void)
{
    const char *p = pkt_par;
    if (!(p[0] == 'L' && (p[1] == 'S' || p[1] == 0))) {
        p = irc_param(1);
        if (!(p[0] == 'L' && (p[1] == 'S' || p[1] == 0))) return;
    }
    net_send_line(S_CAP_END);
}

static void h_ping(void)
{
    const char *token = pkt_txt;
    if (!*token) token = pkt_par;
    irc_send_pong(token);
}

// All client-managed JOINs keep their names until a server reply or disconnect.
static void send_channel_join(char *csv) __z88dk_fastcall
{
    reserve_join_channels(csv);
    irc_send_cmd1(S_JOIN_CMD, csv);
}

static void session_autojoin_replay(void)
{
    char c = autojoin_channels[0];
    if (autojoin && (c == '#' || c == '&')) {
        notify2("Autojoining ", autojoin_channels, ATTR_MSG_JOIN);
        send_channel_join(autojoin_channels);
        autojoin_defer_flags = (autojoin_defer_flags & AUTOJOIN_IDENT_SENT) | AUTOJOIN_DONE;
    }
}

static void session_autojoin_try(void)
{
    if ((autojoin_defer_flags & (AUTOJOIN_MOTD_DONE | AUTOJOIN_DONE)) != AUTOJOIN_MOTD_DONE) return;
    if (autojoin_defer_flags & AUTOJOIN_IDENT_WAIT) return;
    session_autojoin_replay();
}

static void session_autoidentify_done(void)
{
    if (autojoin_defer_flags & AUTOJOIN_IDENT_WAIT) {
        autojoin_defer_flags &= (uint8_t)~AUTOJOIN_IDENT_WAIT;
        autojoin_ident_grace = 0;
        session_autojoin_try();
    }
}

// PD2: is_ident_success_notice() inlined at single caller (h_privmsg_notice)

static void h_mode(void)
{
    const char *target = pkt_par;
    const char *mode_text = pkt_txt;

    if (!*target) return;

    // --- MODE de usuario ---
    if (irc_nick[0] && st_stricmp(target, irc_nick) == 0) {
        // FIX: pkt_txt puede apuntar al target (troceado por tokenize_params)
        // cuando no hay ':' trailing. Usar irc_param(1) primero.
        const char *modes = irc_param(1);
        if (!*modes) modes = pkt_txt;

        if (*modes) {
            if (*modes == ':') modes++;
            st_copy_n(user_mode, modes, sizeof(user_mode));
            /* +r: the server marks this nick identified (Unreal, InspIRCd,
               ircu, Hybrid, IRC-Hispano). */
            {
                uint8_t adding = 0, identified = 0;
                while (*modes) {
                    if (*modes == '+') adding = 1;
                    else if (*modes == '-') adding = 0;
                    else if (*modes == 'r') identified = adding;
                    modes++;
                }
                if (identified) auth_identified();
            }
            draw_status_bar();
        }
        return;
    }

    // --- MODE de canal ---
    if (IS_CHAN_PREFIX(target[0])) {
        int8_t idx = find_channel(target);
        const char *modes;
        if (idx < 0) return;
        modes = irc_param(1);
        if (*modes) {
            st_copy_n(channels[idx].mode, modes, sizeof(channels[0].mode));
            mode_text = modes;
        }
        if (!pane_show((uint8_t)idx)) return;

        if (!*mode_text) mode_text = "(unknown)";

        /* Human-readable for +b/-b (ban/unban), notify() for the rest */
        if ((mode_text[0] == '+' || mode_text[0] == '-') && mode_text[1] == 'b') {
            { const char *mask = irc_param(2);
              notify3(pkt_usr,
                      mode_text[0] == '+' ? " sets ban on " : " removes ban on ",
                      *mask ? mask : target,
                      ATTR_MSG_SYS); }
        } else {
            nb_init(pkt_usr);
            nb(" sets mode ");
            nb(mode_text);
            nb(" on ");
            nb(target);
            notify_nb(ATTR_MSG_SYS);
        }
        return;
    }

    set_attr_sys();
    main_print_time_prefix();
    main_puts(S_MODE_SP_SCR);
    main_print(pkt_par);
}

static uint8_t is_ctcp_action_tail(const char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
    inc hl
    ld de,is_ctcp_action_tail_key
    ld b,6
fixed_token_bool_loop:
    ld a,(de)
    cp (hl)
    jr nz,fixed_token_bool_no
    inc de
    inc hl
    djnz fixed_token_bool_loop
    ld l,1
    ret
fixed_token_bool_no:
    ld l,0
    ret
is_ctcp_action_tail_key:
    DEFM "CTION "
    __endasm;
}

static uint8_t auth_service_sender(void) ST_NAKED
{
    __asm
    EXTERN _S_GLOBAL, _S_NICKSERV, _S_CHANSERV, _nickserv_nick
    EXTERN _pkt_usr, _pkt_txt, _theme_attrs, _current_attr
    EXTERN _print_topic_line, _srvlog_route, _main_print, irc_tolower
    ld hl, _S_NICKSERV
    call sn_cmp_usr
    ret z
    ld hl, _S_CHANSERV
    call sn_cmp_usr
    ret z
    ld hl, _nickserv_nick
    ld a, (hl)
    or a
    jr z, sn_cmp_miss
sn_cmp_usr:
    ld de, (_pkt_usr)
sn_cmp_loop:
    ld a, (hl)
    cp '@'
    jr nz, sn_cmp_char
    xor a
sn_cmp_char:
    call irc_tolower
    ld b, a
    ld a, (de)
    call irc_tolower
    sub b
    jr nz, sn_cmp_miss
    or b
    jp z, sn_done
    inc hl
    inc de
    jr sn_cmp_loop
sn_cmp_miss:
    ld l, 0
    ret
    __endasm;
}

static uint8_t service_notice(void) ST_NAKED
{
    __asm
    ld hl, _S_CHANSERV
    call sn_cmp_usr
    jr z, sn_chanserv
    ld hl, _S_GLOBAL
    call sn_cmp_usr
    jr z, sn_net
    ld hl, _S_NICKSERV
    call sn_cmp_usr
    jr z, sn_net
    ld hl, sn_memoserv
    call sn_cmp_usr
    jr z, sn_net
    ld hl, sn_infoserv
    call sn_cmp_usr
    ret nz
sn_net:
    ld hl, (_pkt_txt)
    ld a, (hl)
    or a
    jr z, sn_done
    cp '*'
    jr z, sn_done
    cp 'L'
    jr nz, sn_bang
    inc hl
    ld a, (hl)
    cp 'a'
    jr z, sn_done
sn_bang:
    ld c, '!'
    call sn_chr
    jr nz, sn_topic_attr
    ld c, '@'
    call sn_chr
    jr z, sn_done
sn_topic_attr:
    ld a, (_theme_attrs + 13)       ; ATTR_MSG_TOPIC
    jr sn_print
sn_chanserv:
    ld hl, (_pkt_txt)
    ld a, (hl)
    cp '['
    jr nz, sn_srv_attr
    ld c, ']'
    call sn_chr
    jr nz, sn_srv_attr
    inc hl
    ld a, (hl)
    cp ' '
    jr nz, sn_srv_attr
    inc hl
    call _print_topic_line
    jr sn_done
sn_srv_attr:
    ld a, (_theme_attrs + 9)        ; ATTR_MSG_SERVER
sn_print:
    push af
    call _srvlog_route
    pop af
    dec l
    jr nz, sn_done
    ld (_current_attr), a
    ld hl, (_pkt_txt)
    call _main_print
sn_done:
    ld l, 1
    ret
sn_chr:
    ld hl, (_pkt_txt)
sn_chr_loop:
    ld a, (hl)
    cp c
    ret z
    inc hl
    or a
    jr nz, sn_chr_loop
    inc a
    ret
sn_memoserv:
    DEFM "MemoServ"
    DEFB 0
sn_infoserv:
    DEFM "InfoServ"
    DEFB 0
    __endasm;
}

static void auth_confirm(void)
{
    if (auth_mode == AUTH_PENDING) {
        auth_mode = AUTH_SAVE;
        config_dirty = 1;
    }
}

/* The server reports this nick identified (+r or numeric 900), whatever the
   service said: release autojoin and promote a pending login, which the main
   loop then saves. A rejected password never gets here, so it is not saved. */
static void auth_identified(void)
{
    auth_confirm();
    session_autoidentify_done();
}

extern uint8_t chat_row_fast(void);

// Keep the parser's display policy for commands other than chat messages.
static void sanitize_irc_text(void) ST_NAKED
{
    __asm
    EXTERN _utf8_to_ascii
    ld hl, (_pkt_txt)
    ld a, (hl)
    or a
    ret z
    ld de, (_pkt_cmd)
    ld a, (_overlay_mode)
    or a
    jr z, sit_not_35x
    ld a, (de)
    or 32
    cp 'p'
    ret nz
    inc de
    ld a, (de)
    or 32
    cp 'r'
    ret nz
    jr sit_run
sit_not_35x:
    ld a, (de)
    cp '3'
    jr nz, sit_run
    inc de
    ld a, (de)
    cp '5'
    jr nz, sit_run
    inc de
    ld a, (de)
    cp '3'
    ret z                   ; 353 RPL_NAMREPLY: names stay byte-exact
sit_run:
    jp _utf8_to_ascii
    __endasm;
}

static void h_privmsg_notice(void)
{
    char *target = pkt_par;
    uint8_t is_action = 0, mentioned = 0, sanitize_late = 0;
    if (*pkt_txt) {
        char c = *pkt_txt;
        // Formatting alone can erase the body: preserve the pre-badge return.
        if (c == 2 || c == 3 || c == 15 || c == 22 || c == 31)
            utf8_to_ascii(pkt_txt);
        else
            sanitize_late = 1;
    }
    if (!*target) return;
    if (!*pkt_txt) {
        // Body without ':' (last middle parameter): same cleanup as a trailing
        // one, before the badge, since formatting alone can erase it.
        char *body = (char *)irc_param(1);
        if (!*body) return;
        utf8_to_ascii(body);
        if (!*body) return;
        pkt_txt = body;
    }
    if ((target[0] == '@' || target[0] == '+' || target[0] == '%' || target[0] == '~') &&
        IS_CHAN_PREFIX(target[1])) {
        target++;
    }
    badge_flash_on();

    uint8_t is_notice = (pkt_cmd[0] == 'N');
    uint8_t is_server = is_notice && strchr(pkt_usr, '.') != NULL;

    if (!is_server && is_ignored(pkt_usr)) return;
    if (sanitize_late) utf8_to_ascii(pkt_txt);

    // Durante búsqueda activa, NOTICE del servidor puede ser rate limit.
    // Filtrar drenaje (state=1) para evitar basura de búsqueda cancelada anterior.
    // Imprimir en main area debajo de "Searching..." (visible con notif on/off),
    // y marcar flag para que h_end_of_list no diga "No matches" falsamente.
    if (is_server && pagination_active && search_flush_state != 1) {
        search_saw_server_notice = 1;
        main_newline();         // siempre: garantiza línea propia debajo de "Searching..."
        set_attr_sys();
        main_print(pkt_txt);
        return;
    }

    // Filtrar mensajes de conexión del servidor (Ident, Looking, Checking, ***)
    // Solo durante handshake — después de 001, dejar pasar (ej: AVISO chatzona)
    if (is_server && (target[0] == '*' || !target[0]) &&
        connection_state < STATE_IRC_READY) {
        char c = pkt_txt[0];
        if (c == 'I' || c == 'L' || c == 'C' || c == '*') return;
    }

    // Filtrar NOTICE de servicios de red y ChanServ (topics incluidos)
    if (is_notice && !is_server && service_notice()) return;

    if (pkt_txt[0] == 1 && pkt_txt[1] == 'A' && is_ctcp_action_tail(pkt_txt + 1)) {
        char *end;
        pkt_txt += 8;
        end = strchr(pkt_txt, 1);
        if (end) *end = 0;
        is_action = 1;
    }

    if (IS_CHAN_PREFIX(target[0])) {
        int8_t idx = find_channel(target);
        if (idx < 0) return;
        uint8_t shown = mark_channel_activity((uint8_t)idx);
        if (!is_server && count_sync_enabled) count_sync_idle_frames = 0;

        mentioned = !is_notice && pkt_txt[0] != 1 && irc_nick[0] && st_stristr(pkt_txt, irc_nick);
        if (mentioned) inbox_capture(target);

        if (!shown) {
            // Mención en canal NO activo: marcar flag y salir
            if (!overlay_mode && mentioned) {
                channels[(uint8_t)idx].flags |= CH_FLAG_MENTION;
                status_bar_dirty = 1;
                mention_beep();
                notify3(pkt_usr, " mentioned you in ", target, ATTR_MSG_NICK);
            }
            return;
        }
    } else if (!is_server && count_sync_enabled) {
        count_sync_idle_frames = 0;
    }

    if (is_action) {
        if (!IS_CHAN_PREFIX(target[0])) goto private_message;
        set_attr_chan();
action_line:
        main_print_time_prefix();
        main_puts2(S_ASTERISK, pkt_usr);
        main_putc(' ');
        goto message_body;
    }

    // --- CTCP HANDLING ---
    if (pkt_txt[0] == 1) {
        char *ctcp_cmd = pkt_txt + 1;

        // RFC 1459 4.4.2: never reply automatically to a NOTICE. CTCP
        // replies and other NOTICE-borne CTCP are dropped unrendered, as
        // are requests during the cooldown after a reply.
        if (is_notice || ctcp_reply_cd) return;

        switch (ctcp_cmd[0]) {
            case 'V': // VERSION
                if (*(uint16_t *)(ctcp_cmd + 1) == 0x5245) { send_ctcp_reply(pkt_usr, "VERSION", S_APPSHORT); return; }
                break;

            case 'P': // PING
                if (*(uint16_t *)(ctcp_cmd + 1) == 0x4E49 && ctcp_cmd[3] == 'G') {
                    char *p = ctcp_cmd + 4;
                    char *end;
                    if (*p == ' ') p++;
                    end = strchr(p, 1);
                    if (end) *end = 0;
                    send_ctcp_reply(pkt_usr, "PING", p);
                    return;
                }
                break;

            case 'T': // TIME
                if (*(uint16_t *)(ctcp_cmd + 1) == 0x4D49) {
                    const char *now = "(no rtc)";
                    // SNTP sync, or RTC mode (cleared when the RTC seed fails).
                    if (clock_synced || sntp_tz == TZ_RTC) {
                        *format_hhmm(fmt_buf) = 0;
                        now = fmt_buf;
                    }
                    send_ctcp_reply(pkt_usr, "TIME", now);
                    return;
                }
                break;

        }
        return; // Ignore unhandled CTCP (DCC, CLIENTINFO, etc.)
    }

    // Service messages (NickServ, NiCK, ChanServ, etc.): always main area
    // Prevents long service text from being truncated in ikkle notifications
    if (!IS_CHAN_PREFIX(target[0]) && !is_server) {
        if (auth_service_sender()) {
            if (!srvlog_route()) return;
            current_attr = ATTR_MSG_NICK;
            main_puts2(pkt_usr, S_COLON_SP);
            current_attr = ATTR_MSG_TOPIC;
            deferred_wrap_start(pkt_txt);
            return;
        }
    }

    // --- STANDARD MESSAGE RENDERING ---
    // NOTICE: "*** text" from a server, "-nick- text" from a user (private,
    // or to the active channel); same timestamp, colour and deferred wrap.
    if (pkt_cmd[0] == 'N') {
        if (is_server && !IS_CHAN_PREFIX(target[0]) && !srvlog_route()) return;
        main_print_time_prefix();
        set_attr_sys();  // ATTR_MSG_SYS == ATTR_MSG_SERVER
        if (is_server) {
            main_puts("*** ");
        } else {
            main_putc('-');
            main_puts2(pkt_usr, "- ");
        }
        deferred_wrap_start(pkt_txt);
        return;
    }

    if (IS_CHAN_PREFIX(target[0])) {
        set_attr_chan();
        if (!mentioned && chat_row_fast()) return;
        main_print_time_prefix();

        set_nick_color(pkt_usr);

        // FUSIÓN SEGURA - formato: NICK> mensaje
        main_puts2(pkt_usr, S_PROMPT);

        // Alto inverts only nickname pixels; other themes retain BRIGHT.
        set_attr_chan();
message_body:
        if (!overlay_mode && mentioned) {
            mention_beep();
            if (current_theme == THEME_ALTO) {
                deferred_wrap_start(pkt_txt);
                deferred_wrap_active |= 0x80;
                return;
            }
            current_attr |= 0x40;
        }
        deferred_wrap_start(pkt_txt);
    } else {
private_message:
        // Only PRIVMSG owns /reply. NOTICE ACTION still renders inline.
        if (!is_notice)
            st_copy_n(last_pm_nick, window_name(pkt_usr), sizeof(channels[0].name));
        int8_t query_idx = add_query(pkt_usr);
        if ((query_idx >= 0 && mark_channel_activity((uint8_t)query_idx)) || is_notice) {
            // PM in active query: display normally
            if (is_action) {
                set_attr_priv();
                goto action_line;
            }
            main_print_time_prefix();
            set_nick_color(pkt_usr);
            main_puts2(pkt_usr, S_PROMPT);
            set_attr_priv();
            deferred_wrap_start(pkt_txt);
        } else {
            // PM not in active window
            mention_beep();
            if (notif_enabled) {
                if (overlay_mode != OVERLAY_TRANSITION)
                    memcpy(notif_pm_nick, last_pm_nick, sizeof(channels[0].name));
                // Ikkle: compact notification in footer
                nb_init(pkt_usr); nb(S_COLON_SP); nb(pkt_txt);
                if (notif_pm_nick[0]) nb(" [ENTER]");
                notify_nb(ATTR_MSG_PRIV);
            } else {
                // Classic: full rendering in main area (v1.3.6)
                main_print_time_prefix();
                current_attr = ATTR_MSG_SELF;
                main_puts2(S_ARROW_IN, pkt_usr);
                main_puts(S_COLON_SP);
                set_attr_priv();
                deferred_wrap_start(pkt_txt);
            }
        }
        
        // Auto-reply if away with custom message (global cooldown)
        if (!is_action && irc_is_away && away_message[0] && !away_reply_cd) {
            // Use NOTICE to avoid loops/flood with other clients/bots
            net_send_string(S_NOTICE);
            net_send_string(pkt_usr);
            net_send_string(S_SP_COLON);
            net_send_line(away_message);
            away_reply_cd = 60;  // seconds
        }
    }
}

static uint8_t channel_name_ok(const char *name) __z88dk_fastcall
{
    if (*window_name(name)) return 1;
    ui_err(S_NAME_TOO_LONG);
    return 0;
}

static void h_join(void)
{
    // Channel is first param; fallback to pkt_txt only if pkt_par is empty
    // (some servers send ":nick JOIN :#chan" where chan goes to trailing)
    // IRCv3 extended-join: ":nick JOIN #chan account :realname" — pkt_txt is realname
    const char *p0 = pkt_par;
    char *chan = (char *)(IS_CHAN_PREFIX(p0[0]) ? p0 : pkt_txt);
    if (*chan == ':') chan++;
    if (!*chan) return;  // audit W09: reject malformed JOIN

    if (st_stricmp(pkt_usr, irc_nick) == 0) {
        autojoin_defer_flags |= JOIN_SESSION_KNOWN;
        if (!channel_name_ok(chan)) {
            irc_send_cmd1(S_PART_CMD, chan);
            return;
        }
        int8_t idx = settle_join(chan);
        if (idx < 0) idx = add_channel(chan);
        
        if (idx < 0) {
            irc_send_cmd1(S_PART_CMD, chan);
            ui_err(S_MAXWIN);
            return;
        }
        wrap_indent = 0;
        notify2("Now talking in ", chan, ATTR_MSG_JOIN);
        
        if ((uint8_t)idx != current_channel_idx) switch_to_channel((uint8_t)idx);

        // GUARD: re-copy name to slot — workaround for observed corruption
        // when joining channels rapidly while NAMES flood is in progress
        st_copy_n(channels[idx].name, chan, sizeof(channels[0].name));
        switcher_invalidate();
        
        channels[idx].user_count = 0;
        channels[idx].flags |= CH_FLAG_NAMING;
        if (!show_names_list) {
            counting_new_users = 1;
            st_copy_n(names_target_channel, chan, sizeof(names_target_channel));
            names_pending = 1;
            names_timeout_frames = 0;
        }
        draw_status_bar();
    } else {
        int8_t idx = find_channel(chan);
        if (idx >= 0) {
            channels[idx].user_count++;

            if (!overlay_mode && is_tracked_friend(pkt_usr)) {
                mention_beep();
                nb_init("Friend: "); nb(pkt_usr); nb(S_IN_SP); nb(chan);
                notify_nb(ATTR_MSG_NICK);
            }

            if (pane_show((uint8_t)idx)) {
                if (show_traffic) {
                    main_print_time_prefix();
                    set_attr_join();
                    main_puts2(S_ARROW_OUT, pkt_usr);
                    main_puts(S_JOINED_SP);
                    main_print(chan);
                }
                draw_status_bar();  // Siempre actualizar conteo
            }
        }
    }
}

static void handle_connection_drop(void)
{
    // FIX: Don't trigger disconnect if already disconnecting (e.g., /quit in progress)
    if (disconnecting_in_progress) return;
    net_disconnect();  // ya resetea canales internamente
    status_bar_dirty = 1;
    notify(S_DISCONN, ATTR_ERROR);
}

static void print_departure(const char *verb) __z88dk_fastcall {
    main_print_time_prefix();
    set_attr_join();
    main_puts(S_ARROW_IN);
    main_puts2(pkt_usr, verb);
    print_reason_and_newline();
}

static void h_part(void)
{
    char *chan = pkt_par;
    // "PART :#chan": the channel is the trailing parameter, with no reason.
    if (!*chan) { chan = pkt_txt; pkt_txt = pkt_empty; }
    if (*chan == ':') chan++;

    if (!st_stricmp(pkt_usr, irc_nick)) {
        int8_t idx = settle_join(chan);
        if (idx < 0) return;
        notif_cancel_current();
        notify2(S_YOU_LEFT, chan, ATTR_MSG_JOIN);
        remove_channel((uint8_t)idx);
    } else {
        int8_t idx = find_channel(chan);
        if (idx < 0) return;
        channel_dec_users(idx);
        if (pane_show((uint8_t)idx)) {
            if (show_traffic) print_departure(" left");
            draw_status_bar();
        }
    }
}

static void h_quit(void)
{
    // audit L09: notify friend quit
    if (!overlay_mode && is_tracked_friend(pkt_usr))
        notify2(pkt_usr, S_QUIT_SUFFIX, ATTR_MSG_NICK);

    if (show_traffic && current_channel_idx) {
        print_departure(S_QUIT_SUFFIX);
    }

    {
        int8_t qidx = find_query(pkt_usr);
        if (qidx > 0) {
            /* W13: close query window when other user QUITs */
            remove_channel((uint8_t)qidx);
        }
    }

    // Decrementar user_count si solo hay 1 canal
    // NOTA: Con múltiples canales no decrementamos porque IRC QUIT no indica
    // en qué canales estaba el usuario. Marcamos los canales como sucios para
    // una resincronización ligera por LIST #canal cuando el runtime esté quieto.
    {
        uint8_t joined_cnt = 0, target_idx = 0;
        ChannelInfo *ch = &channels[1];
        uint8_t i;
        for (i = 1; i < MAX_CHANNELS; i++, ch++) {
            if ((ch->flags & (CH_FLAG_ACTIVE | CH_FLAG_QUERY)) == CH_FLAG_ACTIVE) {
                joined_cnt++;
                target_idx = i;
                if (count_sync_enabled) ch->flags |= CH_FLAG_COUNT_DIRTY;
            }
        }
        if (joined_cnt == 1) {
            if (count_sync_enabled) {
                channels[target_idx].flags &= (uint8_t)~CH_FLAG_COUNT_DIRTY;
                count_sync_quits = 0;
            }
            channel_dec_users(target_idx);
        } else if (count_sync_enabled && joined_cnt > 1 && count_sync_quits != 255) {
            count_sync_quits++;
        }
    }
    draw_status_bar();
}

static void h_kick(void)
{
    // tokenize_params() ya ha separado los params en irc_params[] y ha eliminado espacios en pkt_par.
    const char *channel = pkt_par;
    const char *target  = irc_param(1);

    if (!*channel || !*target) return;

    int8_t idx;
    if (st_stricmp(target, irc_nick) == 0) {
        idx = settle_join(channel);
        nb_init("Kicked from "); nb(channel);
        nb(" by "); nb(pkt_usr);
        if (*pkt_txt) { nb(S_COLON_SP); nb(pkt_txt); }
        notify_nb(ATTR_ERROR);
        // remove_channel() YA llama a draw_status_bar()
        // NOTE-L4: idx > 0 (not >= 0) is correct: channel 0 is Server, can't be kicked from it
        if (idx > 0) remove_channel((uint8_t)idx);
    } else {
        idx = find_channel(channel);
        if (idx >= 0) {
            channel_dec_users(idx);
            if (pane_show((uint8_t)idx)) {
                nb_init(S_ASTERISK);
                nb(target);
                nb(" kicked by ");
                nb(pkt_usr);
                if (*pkt_txt) {
                    nb(S_SP_PAREN);
                    nb(pkt_txt);
                    nb(")");
                }
                notify_nb(ATTR_MSG_SYS);
                draw_status_bar();
            }
        }
    }
}



static void h_kill(void)
{
    if (st_stricmp(pkt_par, irc_nick) == 0) {
        nb_init("Killed by "); nb(pkt_usr);
        if (*pkt_txt) { nb(S_COLON_SP); nb(pkt_txt); }
        notify_nb(ATTR_ERROR);
        handle_connection_drop();
    } else {
        main_print_time_prefix();
        set_attr_join();
        main_puts(S_ASTERISK);
        main_puts(pkt_par);
        main_puts2(" killed by ", pkt_usr);
        print_reason_and_newline();  // FIX BUG-03: faltaba newline
    }
}



static void h_error(void)
{
    split_end();
    set_attr_err();
    main_puts("*** Server: ");
    main_print(*pkt_txt ? (const char *)pkt_txt : S_DISCONN);
    handle_connection_drop();
}

static void h_numeric_401(void)
{
    const char *bad_nick = irc_param(1);
    
    set_attr_err();
    main_puts("Error: ");
    if (*bad_nick) { main_puts(bad_nick); main_putc(' '); }  // audit L06
    main_print(pkt_txt);

    if (*bad_nick) {
        int8_t idx = find_query(bad_nick);
        if (idx > 0) {
            // remove_channel() YA llama a draw_status_bar()
            remove_channel((uint8_t)idx);
        }
    }
}

// 433 ERR_NICKNAMEINUSE: Try alternative nick during registration
static void h_numeric_433(void)
{
    // Only auto-retry if not yet registered
    if (connection_state >= STATE_IRC_READY) {
        notify("Nick already in use", ATTR_ERROR);
        return;
    }
    
    // Append underscore to nick and retry
    // OPT-P2-B: use shared helper
    nick_try_alternate();
    draw_status_bar();
}

static void h_numeric_451(void)
{
    if (pagination_active || search_mode != SEARCH_NONE) {
        cancel_search_state();
        ui_err("Search aborted (not registered)");
        return;
    }

    split_end();
    ui_err("*** Session expired");
    handle_connection_drop();
    set_attr_sys(); main_print("Use /server to reconnect");
}

static void h_numeric_305_306(void)
{
    // 305 = RPL_UNAWAY ("You are no longer marked as being away")
    // 306 = RPL_NOWAWAY ("You have been marked as being away")
    // OPT L5: comparar tercer carácter ('5' vs '6') en lugar de str_to_u16
    uint8_t is_306 = (pkt_cmd[2] == '6');
    irc_is_away = is_306;
    
    if (!is_306) {
        // Ya no away (305) - resetear sistema de auto-away
        autoaway_active = 0;
        autoaway_counter = 0;
    }
    
    draw_status_bar();
    if (is_306 && away_message[0])
        notify2("Away: ", away_message, ATTR_MSG_SYS);
    else
        notify(is_306 ? "Away" : "You are back", ATTR_MSG_SYS);
}

// 324 RPL_CHANNELMODEIS: :server 324 nick #channel +modes
static void h_numeric_324(void)
{
    const char *chan = irc_param(1);
    const char *modes = irc_param(2);
    if (!*chan || !*modes) return;
    int8_t idx = find_channel(chan);
    if (idx < 0) return;
    st_copy_n(channels[idx].mode, modes, sizeof(channels[0].mode));
    if (!pane_show((uint8_t)idx)) return;
    draw_status_bar();
    nb_init(S_MODE_SP_SCR);
    nb(chan);
    nb(" ");
    nb(modes);
    notify_nb(ATTR_MSG_SYS);
}

static void print_topic_line(char *text) __z88dk_fastcall
{
    current_attr = ATTR_MSG_TOPIC;
    main_print_time_prefix();
    main_puts(S_TOPIC_PFX);
    deferred_wrap_start(text);
}

static void h_numeric_332(void)
{
    if (*pkt_txt) print_topic_line(pkt_txt);
}

// Helper: incrementa pagination_count con check de overflow
// Retorna 0 si OK, 1 si overflow (y cancela búsqueda)
static uint8_t pagination_inc(void) ST_NAKED {
    __asm
    ld hl, (_pagination_count)
    ld de, PAGINATION_MAX_COUNT
    or a
    sbc hl, de
    jr nc, paginc_limit
    add hl, de
    inc hl
    ld (_pagination_count), hl
    ld l, 0
    ret

paginc_limit:
    call _cancel_search_state
    ld hl, paginc_limit_msg
    call _ui_err
    ld l, 1
    ret

paginc_limit_msg:
    DEFM "Result limit"
    DEFB 0
    __endasm;
}

// Keep the delimiter nulled only across lookup/copy; restore the IRC line exactly.
static void names_scan_friends(void) ST_NAKED
{
    __asm
    ld a,(_overlay_mode)
    or a
    ret nz
    ld a,(_friend_count)
    or a
    ret z
    ld a,(_names_friend_pos)
    cp 47
    jr c,nsf_start
    xor a
    ld (_names_friend_pos),a
nsf_start:
    ld hl,(_pkt_txt)
nsf_token:
    ld a,(hl)
    or a
    ret z
nsf_prefix:
    cp '@'
    jr z,nsf_prefix_next
    cp '+'
    jr z,nsf_prefix_next
    cp '~'
    jr z,nsf_prefix_next
    cp '%'
    jr z,nsf_prefix_next
    cp '&'
    jr nz,nsf_begin
nsf_prefix_next:
    inc hl
    ld a,(hl)
    jr nsf_prefix
nsf_begin:
    ld e,l
    ld d,h
nsf_end:
    ld a,(hl)
    or a
    jr z,nsf_lookup
    cp ' '
    jr z,nsf_lookup
    inc hl
    jr nsf_end
nsf_lookup:
    push hl
    push de
    ld a,(de)
    ld l,a
    call _friend_initial_match
    ld a,l
    pop de
    pop hl
    or a
    jr z,nsf_spaces
    push hl
    or a
    sbc hl,de
    pop hl
    jr z,nsf_spaces
    push hl
    ld a,(hl)
    push af
    ld (hl),0
    push de
    ex de,hl
    call _is_tracked_friend
    ld a,l
    pop de
    or a
    jr z,nsf_restore
    ld a,(_names_friend_pos)
    or a
    jr z,nsf_dest
    cp 44
    jr nc,nsf_restore
nsf_dest:
    ld c,a
    ld b,0
    ld hl,_names_friend_buf
    add hl,bc
    ld b,c
    or a
    jr z,nsf_copy
    ld (hl),','
    inc hl
    ld (hl),' '
    inc hl
    inc b
    inc b
nsf_copy:
    ld a,b
    cp 46
    jr nc,nsf_done
    ld a,(de)
    or a
    jr z,nsf_done
    ld (hl),a
    inc hl
    inc de
    inc b
    jr nsf_copy
nsf_done:
    ld (hl),0
    ld a,b
    ld (_names_friend_pos),a
nsf_restore:
    pop af
    pop hl
    ld (hl),a
nsf_spaces:
    ld a,(hl)
    cp ' '
    jp nz,nsf_token
    inc hl
    jr nsf_spaces
    __endasm;
}

static void h_numeric_353(void)
{
    const char *msg_chan = irc_param(2);
    const char *target = names_target_channel[0] ? names_target_channel : irc_channel;
    if (!target[0]) return;
    if (st_stricmp(msg_chan, target) != 0) {
        int8_t ci = find_channel(msg_chan);
        if (ci >= 0 && (channels[ci].flags & CH_FLAG_NAMING)) {
            channels[ci].user_count += names_count_line(pkt_txt);
        }
        return;
    }

    names_timeout_frames = 0;

    // After Cancelled/incomplete, manual /names still owns the stream until
    // 366, but pagination_active is off. Keep consuming 353 without output.
    if (show_names_list && !pagination_active) {
        names_pending = 1;
        return;
    }

    // Accumulate user count in temp variable (only committed on 366)
    {
        uint8_t count = names_count_line(pkt_txt);

        if (counting_new_users || !names_pending) {
            names_count_acc = count;
            names_friend_pos = 0;
            counting_new_users = 0;
        } else {
            names_count_acc += count;
        }
    }
    names_pending = 1;

    // Render /names
    if (show_names_list) {
        if (names_render_grid(pkt_txt)) return;

        if (pagination_inc()) return;
        pagination_timeout = 0;
        if (search_data_lost) {
            names_print_summary(1);
            return;
        }
    }

    names_scan_friends();
}


static void h_numeric_366(void)
{
    const char *msg_chan = irc_param(1);
    int8_t ci = find_channel(msg_chan);

    if (ci >= 0) {
        channels[ci].flags &= (uint8_t)~CH_FLAG_NAMING;
    }

    const char *target = names_target_channel[0] ? names_target_channel : irc_channel;

    if (!target[0]) return;
    if (st_stricmp(msg_chan, target) != 0) return;

    names_pending = 0;
    names_target_channel[0] = '\0';
    
    // Commit user count to status bar:
    // - JOIN automático (names_was_manual=0): siempre actualizar
    // - /names manual (names_was_manual=1): solo si no hubo pérdida de datos ni cancelación
    // FIX BUG-10: write user_count to the channel named in 366, not current channel
    // PD1: collapse update flag — direct condition equivalent
    if (names_count_acc > 0 && (!names_was_manual || !search_data_lost)) {
        if (ci >= 0) channels[ci].user_count = names_count_acc;
    }
    
    // Finalizar paginación de /names
    if (show_names_list && pagination_active) {
        names_print_summary(search_data_lost);
    }

    // 366 ends this list; queued session lines still need their normal handlers.
    show_names_list = 0;
    names_was_manual = 0;  // Reset flag

    // Batch friend notification (accumulated during 353 chunks)
    if (names_friend_pos >= sizeof(names_friend_buf)) names_friend_pos = 0;
    if (names_friend_pos > 0) {
        if (!overlay_mode && !search_data_lost) {
            mention_beep();
            notify3(names_friend_buf, S_IN_SP, msg_chan, ATTR_MSG_NICK);
        }
        names_friend_pos = 0;
    }

    search_data_lost = 0;  // Reset aquí después de usarlo

    draw_status_bar();
}

static void h_numeric_321(void)
{
    if (search_mode != SEARCH_CHAN) return;
    search_header_rcvd = 1;
    pagination_timeout = 0;
    // 321 es solo el header, no hacemos nada visible
    // (ya mostramos "Searching..." al inicio)
}

static uint8_t is_network_param(const char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
    ld de,is_network_param_key
    ld b,8
    jp fixed_token_bool_loop
is_network_param_key:
    DEFM "NETWORK="
    __endasm;
}

static void h_end_of_list(void)
{
    if (search_flush_state == 1) return;  // Todavía drenando

    // OPT L6: Verificar segundo carácter ('2' para 323, '1' para 315)
    uint8_t c1 = pkt_cmd[1];
    if (search_mode == SEARCH_CHAN && c1 != '2') return;  // 323
    if (search_mode == SEARCH_USER && c1 != '1') return;  // 315
    if (search_mode == SEARCH_NONE) return;

    uint8_t data_lost = search_data_lost;

    // Disable pagination BEFORE printing summary to avoid
    // triggering "Any key: more" when there's nothing more to show
    pagination_active = 0;

    set_attr_sys();
    if (pagination_count > 0) {
        main_print(data_lost ? "Done (incomplete)" : "Done");
    } else if (search_saw_server_notice) {
        // NOTICE ya se imprimió vía h_privmsg_notice con newline final;
        // no añadir mensaje falso. Cursor ya está en línea limpia.
    } else if (search_header_rcvd == 1 || search_mode == SEARCH_USER) {
        main_print("No matches");
    } else {
        ui_err("Search denied");
    }

    cancel_search_state();
}

// D9: Shared preamble for search result index rendering
static void search_render_index(void) {
    char buf[6];
    search_index++;
    set_attr_sys();
    main_putc(' ');
    u16_to_dec(buf, search_index);
    main_puts(buf);
    main_puts(S_DOT_SP);
    set_attr_nick();
}

static void list_count_update(const char *chan, const char *users) __z88dk_callee
{
    int8_t ci;
    ci = find_channel(chan);
    if (ci >= 0) {
        channels[ci].user_count = str_to_u16(users);
        channels[ci].flags &= (uint8_t)~CH_FLAG_COUNT_DIRTY;
        if ((uint8_t)ci == current_channel_idx) draw_status_bar();
    }
}

static void h_numeric_322_352(void)
{
    const char *chan, *users, *nick, *user, *host, *t;
    uint8_t len;

    if (!pagination_active) {
        if (!count_sync_enabled) return;
        if (pkt_cmd[1] == '2') { // 322 from silent count LIST
            list_count_update(irc_param(1), irc_param(2));
        }
        return;
    }

    if (search_mode != (pkt_cmd[1] == '2' ? SEARCH_CHAN : SEARCH_USER)) return;
    search_header_rcvd = 2;
    pagination_timeout = 0;

    // Primera entrada: saltar a línea nueva si "Searching... " dejó cursor mid-línea
    if (pagination_count == 0 && main_col) main_newline();

    if (search_mode == SEARCH_CHAN) { // 322
        chan = irc_param(1);
        users = irc_param(2);

        if (!chan[0]) return;
        if (search_pattern[0]) {
            if (IS_CHAN_PREFIX(search_pattern[0])) {
                if (st_stricmp(chan, search_pattern) == 0)
                    list_count_update(chan, users);
            } else if (!st_stristr(chan, search_pattern)) {
                return;
            }
        }

        search_render_index();
        main_puts(chan);

        // Align to even column so attr change falls on cell boundary
        if (main_col & 1) main_putc(' ');

        set_attr_chan();
        main_puts2(S_SP_PAREN, users);
        main_putc(')');

        if (*pkt_txt) {
            set_attr_chan();
            main_putc(' ');
            t = pkt_txt;
            len = 0;
            while (*t && len < 20) { main_putc(*t++); len++; }
            if (*t) main_puts(S_DOTS3);
        }

        main_newline();
        pagination_inc();
        return;
    }

    if (search_mode == SEARCH_USER) { // 352
        // RFC 1459: nick=param[5], host=param[3]
        user = irc_param(2);
        host = irc_param(3);
        nick = irc_param(5);

        if (!nick || !nick[0]) nick = "?";
        if (!host || !host[0]) host = "?";

        if (search_pattern[0]) {
            if (!st_stristr(nick, search_pattern) && !st_stristr(user, search_pattern)) return;
        }

        search_render_index();
        main_puts(nick);

        // Align to even column so attr change falls on cell boundary
        if (main_col & 1) main_putc(' ');

        set_attr_chan();
        main_puts2(S_SP_LBRACKET, user);
        main_putc('@');
        main_puts2(host, "]");

        main_newline();
        pagination_inc();
        return;
    }
}


// 001: the session is registered under the nick the server confirms, which
// may be shorter than the one sent (hybrid and UnrealIRCd truncate it).
static void session_registered(const char *nick) __z88dk_fastcall
{
    if (nick && *nick) st_copy_n(irc_nick, nick, sizeof(irc_nick));
    connection_state = STATE_IRC_READY;
    if (autojoin && nickserv_pass[0]) {
        autojoin_defer_flags |= AUTOJOIN_IDENT_WAIT;
        autojoin_ident_grace = 0;
    }
}

static void h_numeric_1(void)
{
    if (connection_state >= STATE_IRC_READY) return;

    session_registered(pkt_par);
    cursor_visible = 1;
    draw_status_bar();
    notify2("Connected to ", irc_server, ATTR_MSG_SYS);
}

static void h_logged_in(void)
{
    /* RPL_LOGGEDIN: Solanum (Libera) reports identification this way. */
    if (st_stricmp(pkt_par, irc_nick) == 0) auth_identified();
}

// End of MOTD / no MOTD: delayed autojoin, then friend ISON.
static void h_motd_done(void)
{
    autojoin_defer_flags |= AUTOJOIN_MOTD_DONE;
    /* Send the stored login once, legacy nickpass included; +r or 900 then
       ends the wait, or the grace period does if the server never says so. */
    if (auth_mode != AUTH_PENDING && nickserv_pass[0] &&
        !(autojoin_defer_flags & AUTOJOIN_IDENT_SENT)) {
        send_identify(nickserv_pass);
        autojoin_defer_flags |= AUTOJOIN_IDENT_SENT;
        if (autojoin) autojoin_defer_flags |= AUTOJOIN_IDENT_WAIT;
    }
    if (autojoin_defer_flags & AUTOJOIN_IDENT_WAIT)
        autojoin_ident_grace = AUTOJOIN_IDENT_GRACE_FRAMES;
    session_autojoin_try();
    irc_check_friends_online();
}

// RPL_ISON (303): show friends online via ikkle notification
static void h_numeric_303(void)
{
    char *p = pkt_txt;
    char *e;
    if (!p || !*p) return;
    if (*p == ':') p++;
    if (!*p) return;
    // Trim trailing spaces from ISON response
    e = p; while (*e) e++; while (e > p && e[-1] == ' ') e--; *e = 0;
    if (!*p) return;

    notify2("Friends online: ", p, ATTR_MSG_NICK);
}

static void h_numeric_5(void)
{
    // Busca "NETWORK=" en los params tokenizados (no en pkt_par raw)
    uint8_t pi;
    const char *net = NULL;
    irc_params_ensure();
    for (pi = 1; pi < irc_param_count; pi++) {
        const char *p = irc_params[pi];
        if (is_network_param(p)) {
            net = p + 8;
            break;
        }
    }
    if (net) {
        st_copy_n(network_name, net, sizeof(network_name));
        draw_status_bar();
    }
}

// 404 ERR_CANNOTSENDTOCHAN: banned or +m without voice — NOT a join error
static void h_cannotsend(void)
{
    const char *chan = irc_param(1);
    notify2("Cannot send to ", *chan ? chan : S_CHANNEL_WORD, ATTR_ERROR);
}

static void h_join_error(void)
{
    const char *bad_chan = irc_param(1);

    set_attr_err();
    main_puts("Cannot join ");
    main_puts(*bad_chan ? bad_chan : (const char *)S_CHANNEL_WORD);
    main_puts(S_COLON_SP);
    main_print(*pkt_txt ? (const char *)pkt_txt : "Access denied");

    // SEGURIDAD: Si la ventana existe (estado zombie), forzar su cierre inmediato.
    // Esto corrige el bug visual de la barra de estado.
    if (*bad_chan) {
        int8_t idx = settle_join(bad_chan);
        if (idx > 0) {
            remove_channel((uint8_t)idx);
        }
    }
}

static void h_numeric_default(void)
{
    // OPT L7: usar last_cmd_id en lugar de re-parsear
    uint16_t num = last_cmd_id;

    if (num == 311) {
        const char *nick = irc_param(1);
        const char *user = irc_param(2);
        const char *host = irc_param(3);

        set_attr_nick();
        main_puts(*nick ? nick : "?");
        set_attr_chan();
        main_puts(S_SP_LBRACKET);
        main_puts(*user ? user : "?");
        main_putc('@');
        main_puts(*host ? host : "?");
        main_putc(']');

        if (*pkt_txt) {
            set_attr_sys();
            main_puts(S_COLON_SP);
            main_print_wrapped_clean(pkt_txt);
        } else {
            main_newline();
        }
        return;
    }

    if (num == 319) {
        set_attr_sys();
        main_puts("Channels: ");
        main_print_wrapped_clean(pkt_txt);
        return;
    }

    // Filtrar ruido de conexión y canal (silencioso)
    // 001-005: welcome/server info, 250-266: stats, 329: channel creation time,
    // 333: topic who/time, 396: host hidden
    // H1: underflow trick — single 8-bit-fitting comparison vs dual 16-bit
    if ((uint16_t)(num - 250) <= 16 ||
        num == 329 || num == 333 || num == 396) {
        return;
    }

    // 2. Gestión de Errores (400-599)
    if ((uint16_t)(num - 400) <= 199) {
        // Si estábamos paginando o buscando, cancelamos para ver el error
        if (pagination_active || search_mode != SEARCH_NONE) cancel_search_state();

        set_attr_err();
        main_puts2("Err ", pkt_cmd); main_puts(S_COLON_SP);

        goto print_tail;
    }

    // 3. Mensajes Informativos Genéricos (Para /raw version, time, etc.)
    if (num == 372 || num == 375 || num == 376) current_attr = ATTR_MSG_MOTD;
    else current_attr = ATTR_MSG_SERVER;

print_tail:
    // Imprimir parámetros intermedios (saltando el 0 que es nuestro nick)
    // H12: outer guard removed — for loop self-protects (1 < 0/1 = false)
    // H9: bypass irc_param() accessor — loop already bounds-checks vs irc_param_count
    {
        uint8_t i;
        irc_params_ensure();
        for (i = 1; i < irc_param_count; i++) {
            const char *p = irc_params[i];
            if (p && *p) {
                main_puts(p);
                main_putc(' ');
            }
        }
    }

    // Imprimir texto final si existe
    if (*pkt_txt) {
        main_print(pkt_txt);
    } else {
        main_newline();
    }
}


static void h_default_cmd(void)
{
    const char *p = pkt_cmd;
    // Ignore single-char command tails
    if (!p[1]) return;

    // Ignore corrupted/fragmented lines: IRC commands are ALL UPPERCASE
    // If any lowercase letter exists, it's likely a fragment (e.g., "PublicWiFi", "spectalk")
    while (*p) {
        if ((uint8_t)(*p - 'a') <= 25) return;
        p++;
    }

    // Unknown no-prefix commands are mid-line fragments (e.g. RIVMSG tails).
    if (pkt_usr == irc_server) return;

    // FIX: Suprimir output de comandos no reconocidos durante búsqueda activa
    // (incluye fase de drenaje donde search_mode es SEARCH_NONE) y durante la
    // ventana de silencio post-cancel (residuos de lista cancelada).
    if (pagination_active || post_cancel_quiet) return;
    if (!srvlog_route()) return;

    set_attr_sys();
    main_print_time_prefix();
    main_puts2(">< ", pkt_cmd);
    if (*pkt_par) { main_putc(' '); main_puts(pkt_par); }
    if (*pkt_rest) { main_putc(' '); main_puts(pkt_rest); }
    if (*pkt_txt) { main_puts2(S_SP_COLON, pkt_txt); }
    main_newline();
}

// =============================================================================
// DISPATCH TABLES
// =============================================================================

static void h_ignore(void) { /* Intentional no-op: suppress numerics 2,3,4 */ }

static void h_pong(void)
{
    // Calculate latency from keepalive_timeout (frames since PING)
    // 50 frames = 1 second
    // H17: segregated byte evaluation (high-byte short-circuits 16-bit cmp)
    if ((uint8_t)(keepalive_timeout >> 8) || (uint8_t)keepalive_timeout >= 40) {
        ping_latency = 2;       // High: > 800ms
        notify("High lag", ATTR_ERROR);
    } else if ((uint8_t)keepalive_timeout >= 20) {
        ping_latency = 1;       // Medium: 400-800ms
    } else {
        ping_latency = 0;       // Good: < 400ms
    }
    status_bar_dirty = 1;       // Redraw indicator
    
    // FIX ChatGPT audit: Borrar keepalive_ping_sent SOLO con PONG
    keepalive_ping_sent = 0;
    keepalive_timeout = 0;
}

typedef struct {
    uint16_t id;
    void (*fn)(void);
} CmdEntry;

// NAMES owns presentation, while session handlers still update live state.
static void dispatch_session_handler(void (*fn)(void)) __z88dk_fastcall
{
    uint8_t quiet = show_names_list && !overlay_mode;
    if (quiet) overlay_mode = OVERLAY_TRANSITION;
    fn();
    if (quiet) overlay_mode = OVERLAY_NONE;
}

// Exact case-insensitive text-command dispatch. Each record is a
// high-bit-terminated command followed by its handler pointer. Bit 5 of the
// final record byte marks chat handlers, which sanitize after the ignore gate.
static void dispatch_text_cmd(void) ST_NAKED
{
    __asm
    ld de,dtc_records
dtc_scan:
    ld a,(de)
    or a
    jr z,dtc_unknown
    ld hl,(_pkt_cmd)
dtc_match:
    ld a,(de)
    inc de
    ld c,a
    and 0x5f
    ld b,a
    ld a,(hl)
    and 0xdf
    cp b
    jr nz,dtc_mismatch
    bit 7,c
    jr nz,dtc_end
    inc hl
    jr dtc_match
dtc_mismatch:
    bit 7,c
    jr nz,dtc_skip_handler
dtc_mismatch_skip:
    ld a,(de)
    inc de
    add a,a
    jr nc,dtc_mismatch_skip
dtc_skip_handler:
    inc de
    inc de
    jr dtc_scan
dtc_end:
    inc hl
    ld a,(hl)
    or a
    jr nz,dtc_skip_handler
dtc_call:
    ld a,(de)
    inc de
    ld l,a
    ld a,(de)
    ld h,a
    bit 5,c
    jr nz,dtc_dispatch
    push hl
    call _sanitize_irc_text
    pop hl
dtc_dispatch:
    jp _dispatch_session_handler
dtc_unknown:
    ld a,(_show_names_list)
    or a
    ret nz
    call _sanitize_irc_text
    jp _h_default_cmd

dtc_records:
    DEFB 'P','R','I','V','M','S','g'+128
    DEFW _h_privmsg_notice
    DEFB 'N','O','T','I','C','e'+128
    DEFW _h_privmsg_notice
    DEFB 'P','I','N','G'+128
    DEFW _h_ping
    DEFB 'P','O','N','G'+128
    DEFW _h_pong
    DEFB 'P','A','R','T'+128
    DEFW _h_part
    DEFB 'N','I','C','K'+128
    DEFW _h_nick
    DEFB 'J','O','I','N'+128
    DEFW _h_join
    DEFB 'Q','U','I','T'+128
    DEFW _h_quit
    DEFB 'K','I','C','K'+128
    DEFW _h_kick
    DEFB 'K','I','L','L'+128
    DEFW _h_kill
    DEFB 'M','O','D','E'+128
    DEFW _h_mode
    DEFB 'E','R','R','O','R'+128
    DEFW _h_error
    DEFB 'C','A','P'+128
    DEFW _h_cap
    DEFB 0
    __endasm;
}

// Some servers also return these numerics for a message to an active channel.
static void h_join_restriction(void)
{
    (void)settle_join(irc_param(1));
    h_numeric_default();
}

const CmdEntry CMD_TABLE[] = {
    // Comandos Numéricos (0x0001 - 0x03E7)
    { 353, h_numeric_353 },
    { 366, h_numeric_366 },
    { 322, h_numeric_322_352 },
    { 352, h_numeric_322_352 },
    { 323, h_end_of_list },
    { 315, h_end_of_list },
    { 1,   h_numeric_1 },
    { 2,   h_ignore },
    { 3,   h_ignore },
    { 4,   h_ignore },
    { 900, h_logged_in },        // RPL_LOGGEDIN (after NickServ IDENTIFY)
    { 5,   h_numeric_5 },
    { 303, h_numeric_303 },
    { 305, h_numeric_305_306 },
    { 306, h_numeric_305_306 },
    { 321, h_numeric_321 },
    { 324, h_numeric_324 },
    { 332, h_numeric_332 },
    { 376, h_motd_done },
    { 401, h_numeric_401 },
    { 433, h_numeric_433 },
    { 422, h_motd_done },
    { 451, h_numeric_451 },

    { 403, h_join_error },
    { 404, h_cannotsend },
    { 405, h_join_error },
    { 471, h_join_error },
    { 473, h_join_error },
    { 474, h_join_error },
    { 475, h_join_restriction },
    { 476, h_join_restriction },
    { 477, h_join_restriction },
    { 489, h_join_restriction },
    { 437, h_join_restriction },
    { 470, h_join_restriction },
    { 479, h_join_restriction },
    { 0,   NULL }
};

// =============================================================================
// MAIN PARSING FUNCTIONS
// =============================================================================

// Numeric lookup keeps NAMES presentation outside the quiet session wrapper.
static void dispatch_numeric_cmd(uint16_t id) __z88dk_fastcall ST_NAKED
{
    (void)id;
    __asm
    ld b,h
    ld c,l
    ld hl,_CMD_TABLE
dnc_scan:
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,d
    or e
    jr z,dnc_unknown
    ld a,e
    cp c
    jr nz,dnc_next
    ld a,d
    cp b
    jr z,dnc_found
dnc_next:
    inc hl
    inc hl
    jr dnc_scan
dnc_found:
    ld e,(hl)
    inc hl
    ld d,(hl)
    ex de,hl
    ld a,b
    dec a                           ; only 0x01xx numerics
    jr nz,dnc_session
    ld a,c
    cp 97                           ; 353 RPL_NAMREPLY & 255
    jr z,dnc_names
    cp 110                          ; 366 RPL_ENDOFNAMES & 255
    jr z,dnc_names
dnc_session:
    jp _dispatch_session_handler
dnc_names:
    jp (hl)
dnc_unknown:
    ld a,(_show_names_list)
    or a
    ret nz
    jp _h_numeric_default
    __endasm;
}

void parse_irc_message(char *line) __z88dk_fastcall
{
    char *cmd_start, *params, *rest, *p;
    const char *c;

    pane_restore();   // ungated output goes to the focused pane

    // Populate Globals directly (always initialize to safe values)
    pkt_usr = irc_server;
    pkt_par = pkt_empty;
    pkt_rest = pkt_empty;
    pkt_txt = pkt_empty;
    pkt_cmd = pkt_empty;
    irc_param_count = 0;
    irc_params_dirty = 0;
    
    if (!line || !*line) return;

    while (*line && (line[0] == '>' || (uint8_t)*line <= 32 || (uint8_t)*line >= 127)) line++;

    if (line[0] == '@') {
        while ((uint8_t)*line > 32) line++;
        while (*line && ((uint8_t)*line <= 32 || (uint8_t)*line >= 127)) line++;
        if (line[0] == '@') return;
    }
    if (!*line) return;

    if (line[0] == ':') {
        pkt_usr = line + 1;
        cmd_start = split_prefix_nick(pkt_usr);
        if (*cmd_start == 0) return;
    } else {
        cmd_start = line;
    }

    pkt_cmd = cmd_start;

    {
        params = split_head_param(cmd_start);
        if (*params) {
            if (params[0] == ':') {
                *params++ = 0;
                pkt_txt = params;
            } else {
                pkt_par = params;
                rest = split_next_param(params);
                irc_params[0] = pkt_par;
                irc_param_count = 1;
                if (*rest) {
                    if (rest[0] == ':') {
                        *rest = 0;
                        pkt_txt = rest + 1;
                    } else {
                        p = rest;
                        while (*p) {
                            if (p[0] == ' ' && p[1] == ':') {
                                *p = 0;
                                pkt_txt = p + 2;
                                break;
                            }
                            p++;
                        }
                        irc_params_dirty = 1;
                    }
                    pkt_rest = rest;
                }
            }
        }
    }

    c = pkt_cmd;

    // --- UNIFIED DISPATCHER ---
    {
        uint16_t cmd_id;
        uint8_t c0 = c[0];
        uint8_t c1 = c[1];
        if ((uint8_t)(c0 - '0') <= 9) {
            sanitize_irc_text();
            if (!is_irc_numeric_cmd(c)) return;
            cmd_id = str_to_u16(pkt_cmd);
        } else if ((uint8_t)((c0 | 0x20) - 'a') <= 25 &&
                   (uint8_t)((c1 | 0x20) - 'a') <= 25) {
            // Normalize to uppercase: 0xDF clears bit 5 (a→A, A→A, \0→\0)
            pkt_cmd[0] = c0 & 0xDF; pkt_cmd[1] = c1 & 0xDF;
            dispatch_text_cmd();
            return;
        } else {
            sanitize_irc_text();
            return;
        }
        
        last_cmd_id = cmd_id;  // OPT L7: guardar para handlers

        dispatch_numeric_cmd(cmd_id);
    }
}


void process_irc_data(void)
{
    uint16_t bytes_this_call = 0;
    uint8_t lines_this_call = 0;
    uint8_t max_lines;
    uint16_t backlog;
    uint8_t refill_limit;
    uint8_t refills_left;
    uint8_t closed_detected = 0;
#ifdef SPECTALK_NEXT
    uint8_t wrap_budget;

    /* A pending wrap owns rx_line even after disconnect or in a modal UI. */
    if (!deferred_wrap_active) {
#endif
    if (clock_poll_rx()) return;

    if (connection_state < STATE_TCP_CONNECTED) return;
#ifdef SPECTALK_NEXT
    }
#endif

    // Drain UART first, then measure real backlog
    net_pump_rx();

    backlog = (uint16_t)(rb_head - rb_tail) & RING_BUFFER_MASK;
#ifdef SPECTALK_SPECTRANEXT
    closed_detected = net_take_closed();
#endif

    // Early-out when nothing to process
    if (backlog == 0 && rx_pos == 0 && !closed_detected
#ifdef SPECTALK_NEXT
        && !deferred_wrap_active
#endif
    ) return;

    // Scale parse budget to real backlog
    if (backlog > 1024)      { max_lines = 32; }
    else if (backlog > 512)  { max_lines = 24; }
    else if (backlog > 256)  { max_lines = 16; }
    else if (backlog > 128)  { max_lines = 10; }
    else                     { max_lines = 6;  }

    // Raw peek only; read_key() still owns debounce/consumption.
    refill_limit = 4;
#ifdef SPECTALK_NEXT
    wrap_budget = backlog > 512 ? 4 : 0;
#endif
    if (in_inkey()) { max_lines = 4; refill_limit = 1; }
#ifdef SPECTALK_NEXT
    if (refill_limit == 1) wrap_budget = 0;
#endif
    refills_left = refill_limit;

    while (1) {
#ifdef SPECTALK_NEXT
        if (deferred_wrap_active) {
            if (overlay_mode) break;
            deferred_wrap_step();
            net_pump_rx();
            ++lines_this_call;
            if (!wrap_budget || !--wrap_budget || lines_this_call >= max_lines || in_inkey()) break;
            if (deferred_wrap_active) continue;
        }
        if (connection_state < STATE_TCP_CONNECTED) break;
#endif
        if (!try_read_line_nodrain()) {
            if (!rx_pos || !refills_left || deferred_wrap_active) break;

            backlog = rb_head;
            net_pump_rx();
            if (rb_head == backlog) break;

            --refills_left;
            continue;
        }

        refills_left = refill_limit;

        // FIX: Skip all message processing if disconnect is in progress
        // This prevents ERROR/CLOSED from server triggering reentrant handlers
        if (disconnecting_in_progress) continue;

        // FIX P0-1: Verificar longitud antes de acceder a índices fijos
        // "CLOSED" via 16-bit reads (Z80 little-endian: 'C','L' = 0x4C43)
        if (rx_last_len >= 6 &&
            *(uint16_t*)(rx_line) == 0x4C43 &&
            *(uint16_t*)(rx_line+2) == 0x534F &&
            *(uint16_t*)(rx_line+4) == 0x4445) {
            // FIX P0-2: Solo marcar, no actuar dentro del bucle
            if (!closed_reported) {
                closed_detected = 1;
            }
        } else {
            // Reset silence counter on ANY server activity
            server_silence_frames = 0;
            // FIX ChatGPT audit: NO borrar keepalive_ping_sent aquí
            // Solo debe borrarse al recibir PONG (se hace en handler de PONG)
#ifdef SPECTALK_RTC_DIAG
            /* Before parsing: firmware may overwrite the previous packet context. */
            overlay_exec(4, 6);
#endif
            parse_irc_message(rx_line);
        }

        // Resident-only cooperative drain: keep UART/ESP from backing up while
        // handlers/rendering consume a burst. Do not move this into frame_wait().
        net_pump_rx();

        // The replacement can receive the very next line in this same batch.
        if (pane_req & 2) idle_poll();
#ifndef SPECTALK_NEXT
        if (deferred_wrap_active) break;
#endif

        lines_this_call++;

        {
            uint16_t current_budget = RX_TICK_PARSE_BYTE_BUDGET;
            if (pagination_active) current_budget = RX_TICK_PARSE_BYTE_BUDGET * 8;
#ifdef SPECTALK_NEXT
            /* No CTS: while a burst is queued and no key is held, parse four
               times as much between frame waits, which idle until the next
               interrupt. */
            else if (max_lines == 32) current_budget = RX_TICK_PARSE_BYTE_BUDGET * 4;
#endif
            bytes_this_call += (rx_last_len + 1);
            if (bytes_this_call >= current_budget) break;  // FIX P0-2: break en vez de return
        }

        if (lines_this_call >= max_lines) break;  // FIX P0-2: break en vez de return
#ifdef SPECTALK_NEXT
        /* Keep the low-backlog/key-held cadence; batch only under pressure. */
        if (deferred_wrap_active && !wrap_budget) break;
#endif
    }

#ifdef SPECTALK_SPECTRANEXT
    if (net_take_closed()) closed_detected = 1;
#endif
    // FIX P0-2: Actuar DESPUÉS de salir del bucle de consumo
    if (closed_detected) {
        closed_reported = 1;
        split_end();
        ui_err("Connection closed by server");
        net_disconnect();
        draw_status_bar();
    }
}
