/*
 * user_cmds.c - User command parsing and handling (SIZE OPTIMIZED)
 * SpecTalk ZX - IRC Client for ZX Spectrum
 * Copyright (C) 2026 M. Ignacio Monge Garcia
 *
 * This program is free software; you can redistribute it and/or modify
 * it under the terms of the GNU General Public License version 2 as
 * published by the Free Software Foundation.
 *
 * This program is distributed in the hope that it will be useful,
 * but WITHOUT ANY WARRANTY; without even the implied warranty of
 * MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
 * GNU General Public License for more details.
 *
 * You should have received a copy of the GNU General Public License
 * along with this program. If not, see <https://www.gnu.org/licenses/>.
 *
 * Portions of this code are derived from BitchZX, also licensed under GPLv2.
 */

#include "../include/spectalk.h"
void cmd_quit(const char *args) __z88dk_fastcall;

extern const char S_DEFAULT_PORT[];
extern uint8_t autoconnect;

// Config key strings exported to overlays through overlay_defs.
static const char K_NICK[]     = "nick=";
static const char K_SERVER[]   = "server=";
static const char K_PASS[]     = "pass=";
static const char K_NKPASS[]   = "nickpass=";
static const char K_AUTOAWAY[] = "autoaway=";
static const char K_TOPIC[]    = "TOPIC";
static const char K_MODE_SP[]  = "MODE ";
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
#ifdef SPECTALK_SPECTRANEXT
static const char K_CFG_PRI[]  = "/CFG/SPECTALK.CFG";
#else
static const char K_CFG_PRI[]  = "/SYS/CONFIG/SPECTALK.CFG";
#endif
static const char K_CFG_ALT[]  = "/SYS/SPECTALK.CFG";
#endif
static const char K_TZ[]       = "tz=";
static const char K_NICKSERV[] = "nickserv=";
static const char K_AUTHCMD[] = "authcmd=";
static const char K_BOOKMARK[] = "bookmark=";

// PD1: cut_at_space() removed — split_at_space() does same buffer cut

static char *split_at_space(char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
split_at_space_scan:
    ld a,(hl)
    or a
    jr z,split_at_space_none
    cp 32
    jr z,split_at_space_found
    inc hl
    jr split_at_space_scan
split_at_space_found:
    ld (hl),0
    inc hl
    ld a,(hl)
    or a
    jr z,split_at_space_none
split_at_space_skip:
    ld a,(hl)
    cp 32
    ret nz
    inc hl
    jr split_at_space_skip
split_at_space_none:
    ld hl,0
    ret
    __endasm;
}

static char *ping_params_start(char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
    ld de,ping_params_start_key
    ld b,4
ping_params_start_loop:
    ld a,(de)
    cp (hl)
    jr nz,ping_params_start_no
    inc de
    inc hl
    djnz ping_params_start_loop
    ret
ping_params_start_no:
    ld hl,0
    ret
ping_params_start_key:
    DEFM "PING"
    __endasm;
}

static char *cap_params_start(char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
    inc hl
    ld de,cap_params_start_key
    ld b,3
    jp ping_params_start_loop
cap_params_start_key:
    DEFM "CAP"
    __endasm;
}

#ifndef SPECTALK_SPECTRANEXT
static uint8_t is_ban_numeric_at(char *p) __z88dk_fastcall ST_NAKED
{
    (void)p;
    __asm
    ld a,(hl)
    cp '4'
    jr nz,is_ban_numeric_at_no
    inc hl
    ld a,(hl)
    cp '6'
    jr nz,is_ban_numeric_at_no
    inc hl
    ld a,(hl)
    cp '5'
    jr z,is_ban_numeric_at_yes
    cp '6'
    jr z,is_ban_numeric_at_yes
is_ban_numeric_at_no:
    ld l,0
    ret
is_ban_numeric_at_yes:
    ld l,1
    ret
    __endasm;
}
#endif

static void prompt_poll(void)
{
    net_frame_wait();
    if (deferred_wrap_active) deferred_wrap_step();
    else process_irc_data();
}

// Generic yes/no prompt with 500-frame timeout. Returns 1 on y/Y, 0 on n/N or timeout.
// Drains UART/parser between key polls to keep IRC state consistent during the wait.
// Caller is responsible for any "Cancelled"/"Aborted" message on a 0 return.
static uint8_t prompt_yn(const char *q) __z88dk_fastcall
{
    uint16_t tmout = 500;

    set_attr_err();
    main_puts(q);
    while (tmout--) {
        uint8_t k = in_inkey();
        prompt_poll();
        if (k == KEY_BREAK) { main_newline(); return 0; }
        k |= 32;
        if (k == 'y' || k == 'n') {
            main_putc(' ');
            main_putc(k);
            main_newline();
            while (in_inkey()) {
                prompt_poll();
            }
            return (k == 'y');
        }
    }
    main_print(" Timeout!");
    main_newline();
    return 0;
}

static uint8_t confirm_disconnect(void)
{
    if (prompt_yn("Disconnect (y/n)?")) return 1;
    ui_err(S_CANCELLED);
    return 0;
}

static void disconnect_with_feedback(void)
{
    set_attr_sys();
    main_print("Disconnecting...");
    net_disconnect();
    draw_status_bar();
}

static void err_maxwin(void)
{
    ui_err(S_MAXWIN);
    main_print("Use /close first.");
}

// =============================================================================
// INTERNAL HELPERS
// =============================================================================

// sys_puts_print: frameless ASM in spectalk_asm.asm


// Help overlay state (state-based, non-blocking — main loop keeps running)
// Non-static: ASM main_puts checks this to suppress output during help
uint8_t overlay_mode;
uint8_t help_page;              // current page (0-based) — non-static for overlay access
uint8_t server_pass_pending;     // /pass supplied for the next connection
uint8_t config_dirty;           // 1 = unsaved config changes exist
uint8_t bookmark_sel;
// 0 = legacy CFG; bits 0..5 = slot, bit 6 = inferred UI, bit 7 = JOIN; 0x80 = OFF.
uint8_t bookmark_active_slot;
uint8_t bookmark_rows[5];

// NIVELES DE VALIDACIÓN JERÁRQUICA
#define LVL_TCP  1  // Conectado a Internet (Socket abierto)
#define LVL_IRC  2  // Conectado a Servidor (Registrado con NICK/USER)
#define LVL_CHAN 3  // Conectado a Canal (Ventana válida y activa)

uint8_t check_status(uint8_t level) __z88dk_fastcall
{
    // LVL_TCP  -> requiere STATE_TCP_CONNECTED
    // LVL_IRC+ -> requiere STATE_IRC_READY (que implícitamente incluye TCP)
    uint8_t min_state = (level == LVL_TCP) ? STATE_TCP_CONNECTED : STATE_IRC_READY;

    if (connection_state < min_state) {
        ERR_NOTCONN();
        return 0;
    }

    // Si solo pedíamos validación de conexión, terminamos aquí
    if (level <= LVL_IRC) return 1;

    // Nivel 3: Contexto de Canal (Necesario para KICK, ME, etc.)
    if (current_channel_idx == 0 || !(chan_flags & CH_FLAG_ACTIVE)) {
        ui_err(S_NOWIN); // "No window..."
        return 0;
    }

    return 1;
}


#define REQUIRE_CHAN() do { if (!IS_CHAN_PREFIX(irc_channel[0])) { ui_err(S_MUST_CHAN); return; } } while(0)

// ensure_args: frameless ASM in spectalk_asm.asm

// FIX-H6: redundant externs removed - already in spectalk.h with correct types

// puts_u8_nolz: frameless ASM in spectalk_asm.asm

// =============================================================================
// SEARCH COMMAND HELPER (Unifica lógica de list/who/search)
// Ahorra ~90 bytes al eliminar código duplicado
// =============================================================================
// =============================================================================
// COMMAND HANDLERS
// =============================================================================

// Split a manual host[:port] or host [port] before copying either field.
// HL returns the port (or the default), or NULL for a field that cannot fit.
static const char *split_server_port(char *host) __z88dk_fastcall ST_NAKED
{
    (void)host;
    __asm
    ld a,(hl)
    cp ':'
    jr z,server_field_bad
    cp ' '
    jr z,server_field_bad
    ld b,IRC_SERVER_SIZE
server_host_char:
    ld a,(hl)
    or a
    jr z,server_port_default
    cp '"'
    jr z,server_field_bad
    cp ' '
    jr z,server_port_field
    cp ':'
    jr z,server_port_field
    inc hl
    djnz server_host_char
server_field_bad:
    ld hl,0
    ret
server_port_field:
    ld (hl),0
    inc hl
    call _skip_spaces
    ld a,(hl)
    or a
    jr z,server_port_default
    ld d,h
    ld e,l
    ld b,IRC_PORT_SIZE
server_port_char:
    ld a,(hl)
    or a
    jr z,server_port_done
    sub '0'
    cp 10
    jr nc,server_field_bad
    inc hl
    djnz server_port_char
    jr server_field_bad
server_port_done:
    ex de,hl
    ret
server_port_default:
    ld hl,_S_DEFAULT_PORT
    ret
    __endasm;
}

static uint8_t cmd_connect(const char *args) __z88dk_fastcall
{ 
    const char *port;
    const char *err;
    uint8_t result;
    uint8_t use_ssl = 0;
    uint8_t use_saved_session = 0;

    if (connection_state < STATE_WIFI_OK) {
        ui_err("No WiFi. Use !init");
        return 0;
    }

    if (!args || !*args) {
        if (connection_state >= STATE_TCP_CONNECTED) {
            // No args + connected: show current server
            set_attr_sys();
            main_puts2("Already connected to ", irc_server);
            main_putc(':'); main_print(irc_port);
            return 0;
        }
        // No args + not connected: reconnect using config-preloaded server if available
        if (irc_server[0]) {
            use_saved_session = 1;
            goto do_connect;
        }
        ui_usage("server host [port]");
        return 0;
    }

    // Confirmation processes incoming notifications, which can overwrite args.
    st_copy_n(line_buffer + 1, args, sizeof(line_buffer) - 1);
    args = line_buffer + 1;
    port = split_server_port((char *)args);
    if (!port) { ui_err("Bad host/port"); return 0; }
    if (connection_state >= STATE_TCP_CONNECTED) {
        set_attr_err();
        main_puts("Already connected. ");
        if (!confirm_disconnect()) return 0;
        disconnect_with_feedback();
        draw_status_bar_real();
    }

    auth_profile = 0;
    if (st_stricmp(irc_server, args) || st_stricmp(irc_port, port)) {
        if (!server_pass_pending) irc_pass[0] = 0;
        auth_mode = AUTH_LEGACY;
        nickserv_nick[0] = nickserv_pass[0] = 0;
    }
    st_copy_n(irc_server, args, sizeof(irc_server));
    st_copy_n(irc_port, port, sizeof(irc_port));

do_connect:
    server_pass_pending = 0;

    if (!irc_nick[0]) {
        ui_sys("Set /nick first");
        return 0;
    }
    
    if (str_to_u16(irc_port) == 6697) use_ssl = 1;
    
    set_attr_priv();
    main_puts2("Connecting to ", irc_server); main_putc(':'); main_puts2(irc_port, "... ");
    
    net_disconnect();
    clock_init();  // self-guarded
    if (clock_setup_state) (void)wait_for_response(S_OK, 50);
    if (!use_saved_session) {
        search_pattern[0] = 0;
        autojoin_channels[0] = 0;
    }
    reset_rx_state(); rx_line[0] = '\0';
    result = 0;
    
    draw_status_bar(); cursor_visible = 0; redraw_input_full(); 

    net_prepare(use_ssl);

    // If the WiFi-idle SNTP path has not produced a clock yet, use raw UDP NTP
    // before opening the IRC TCP link. This also covers old AT firmwares that
    // lack CIPSNTPTIME.
    clock_sync_fallback();
    if (connection_state < STATE_WIFI_OK) {
        ui_err(S_FAIL);
        goto connect_cleanup;
    }

    result = net_connect(irc_server, irc_port, use_ssl);
    if (result != NET_CONNECT_OK) {
        if (result == NET_CONNECT_CANCELLED) err = S_CANCELLED;
        else if (result == NET_CONNECT_DNS_FAILED) err = "DNS failed";
        else if (result == NET_CONNECT_REFUSED) err = S_CONN_REFUSED;
        else if (result == NET_CONNECT_ERROR) err = "Connection error";
        else err = S_TIMEOUT;
        goto connect_fail_err;
    }

    set_attr_priv(); main_print(S_OK);

#ifndef SPECTALK_SPECTRANEXT
    result = net_start_stream();
    if (result == NET_STREAM_MODE_FAILED) {
        err = "CIPMODE FAIL";
        goto connect_fail_err;
    }
    if (result == NET_STREAM_PROMPT_FAILED) {
        // rx_line has captured data — scan for IRC ban numeric (465/466)
        char *p = (char *)rx_line;
        while (*p) {
            if (is_ban_numeric_at(p)) {
                err = "Banned"; goto connect_fail_err;
            }
            p++;
        }
        err = "No '>' prompt"; goto connect_fail_err;
    }
#endif
    
    connection_state = STATE_TCP_CONNECTED; closed_reported = 0;
    rx_pos = 0; rx_overflow = 0;
    
    if (irc_nick[0]) {
        char *line; 
        uint8_t loop_done = 0;
        uint16_t silence_frames = 0;
        uint16_t total_frames = 0;

        const char *abort_msg = 0;
        uint8_t abort_disc = 1;
        
        set_attr_priv(); main_puts("Registering... ");
        
        if (irc_pass[0]) irc_send_cmd1("PASS", irc_pass);
        irc_send_cmd1(S_NICK_CMD, irc_nick);
        net_send_string("USER "); net_send_string(irc_nick);
        net_send_string(" 0 * :"); net_send_line(irc_nick);

        while (!loop_done) {
            if (uart_tx_failed) { abort_msg = S_FAIL; goto join_fail; }
            net_frame_wait();
            if (in_inkey() == KEY_BREAK) {
                abort_msg = "Aborted.";
                goto join_fail;
            }
            
            if (try_read_line_nodrain()) {
                char *sp;
                uint16_t code;
                
                silence_frames = 0;
                line = rx_line;
                if (line[0] == '@') {
                    line = strchr(line, ' ');
                    if (line) line++; else goto registration_clear_rx;
                }
                
                // Buscar código numérico de forma eficiente
                sp = strchr(line, ' ');

                // PING (before numeric check so uncoloned "PING <digits>" is not misparsed)
                {
                    char *params = ping_params_start(line);
                    if (!params && sp) params = ping_params_start(sp + 1);

                    if (params) {
                        params = skip_spaces(params);
                        net_send_string(S_PONG); net_send_line(params);
                        goto registration_clear_rx;
                    }
                }

                if (sp && sp[1] >= '0' && sp[1] <= '9') {
                    code = str_to_u16(sp + 1);
                    switch (code) {
                        case 1: { // RPL_WELCOME: ":server 001 <nick> :text"
                            char *confirmed = split_at_space(sp + 1);
                            if (confirmed) split_at_space(confirmed);
                            set_attr_priv(); main_print("Connected!");
                            session_registered(confirmed);
                            loop_done = 1; rx_pos = 0; continue;
                        }
                        case 433: // Nick in use - try alternate
                            // OPT-P2-B: use shared helper
                            nick_try_alternate();
                            goto registration_clear_rx;
                        case 432: case 436: abort_msg = "Invalid nick"; abort_disc = 0; goto join_fail;
                        case 464: case 461: abort_msg = "Auth failed"; goto join_fail;
                        case 465: case 466: abort_msg = "Banned"; goto join_fail;
                    }
                }
                
                // CAP LS - format: ":server CAP * LS ..."
                if (line[0] == ':' && sp) {
                    // Check for LS after CAP
                    char *ls = cap_params_start(sp);
                    if (ls) {
                        ls = skip_spaces(ls);
                        if (*ls == '*') { ls++; ls = skip_spaces(ls); }
                        if (ls[0] == 'L' && ls[1] == 'S') {
                            net_send_line(S_CAP_END);
                            goto registration_clear_rx;
                        }
                    }
                }

                // ERROR : - siempre al inicio de línea
                // FIX P0-1: Verificar longitud antes de acceder a índices
                // FIX-H5: usar longitud restante desde 'line', no rx_last_len global
                // The command is exactly five bytes; line[5] is its token boundary.
                {
                uint16_t remaining = rx_last_len - (uint16_t)(line - rx_line);
                if (remaining >= 5 && line[0] == 'E' && line[1] == 'R' &&
                    line[2] == 'R' && line[3] == 'O' && line[4] == 'R' &&
                    (remaining == 5 || line[5] == ' ')) {
                    abort_msg = "Server error";
                    abort_disc = 1;
                    goto join_fail;
                }
                }

                // FIX P0-1: Verificar longitud antes de acceder a índices
                if (rx_last_len >= 3 && rx_line[0] == 'C' && rx_line[1] == 'L' && rx_line[2] == 'O') {  // CLOSED
                    abort_msg = "Connection lost";
                    goto join_fail;
                }

registration_clear_rx:
                rx_pos = 0;
            } else {
#ifdef SPECTALK_SPECTRANEXT
                if (net_take_closed()) {
                    abort_msg = "Connection lost";
                    goto join_fail;
                }
#endif
                silence_frames++;
                if (silence_frames > 1500) {
                    abort_msg = S_TIMEOUT;
                    goto join_fail;
                }
            }
registration_next:
            // Absolute timeout (~60s) prevents infinite hang if server
            // keeps sending data (throttle NOTICEs) without completing registration
            if (++total_frames > 3000) {
                abort_msg = S_TIMEOUT;
                goto join_fail;
            }
        }

join_fail:
        if (abort_msg) {
            // OPT L3: inlined cmd_connect_abort
            ui_err(abort_msg);
            if (abort_disc) net_disconnect();
            abort_msg = 0;
            reset_rx_state();
        }
    }
    goto connect_cleanup;

    connect_fail_err:
        ui_err(err);
    connect_fail:
        net_disconnect();

    connect_cleanup:
        draw_status_bar(); cursor_visible = 1; redraw_input_full();
        return connection_state == STATE_WIFI_OK;
}

// Wrapper around cmd_connect that offers a one-key retry on failure. Kept
// outside cmd_connect to avoid SDCC re-entry register spills (a goto back
// into cmd_connect's body cost ~115B; this wrapper is ~30B).
static void cmd_connect_retry(const char *args) __z88dk_fastcall
{
    while (cmd_connect(args) && prompt_yn("Retry (y/n)?")) args = NULL;
}

// overlay_exec() that marks rx_overflow when a partial line existed before
// the load. Same callee frame as overlay_exec: [ret][group][entry].
void overlay_exec_rx(uint8_t group, uint8_t entry) __z88dk_callee ST_NAKED
{
    (void)group; (void)entry;
    __asm
    ld hl,(_rx_pos)
    ld a,h
    or l
    jp z,_overlay_exec
    pop hl
    pop bc
    push hl
    push bc
    call _overlay_exec
    ld a,1
    ld (_rx_overflow),a
    ret
    __endasm;
}

static void enter_overlay_mode(uint8_t m) __z88dk_fastcall;

#define BOOKMARK_TOTAL 5
#define BOOKMARK_AUTOLOGIN 0x80
#define BOOKMARK_OCCUPIED 0x80
#define bookmark_save_config() cmd_save(NULL)
#ifdef SPECTALK_SPECTRANEXT
#define BOOKMARK_STORE_GROUP 3
#define BOOKMARK_APPLY_ENTRY 2
#define BOOKMARK_SAVE_ENTRY 3
#else
#define BOOKMARK_STORE_GROUP 2
#define BOOKMARK_APPLY_ENTRY 1
#define BOOKMARK_SAVE_ENTRY 2
#define BOOKMARK_DELETE_ENTRY 3
#endif

#define bookmark_render() overlay_exec_rx(7, 0)
#define bookmark_render_list() overlay_exec_rx(7, 2)

static void bookmark_render_rows(uint8_t prev_slot) __z88dk_fastcall
{
    overlay_slot[0] = prev_slot;
    overlay_exec_rx(7, 1);
}

// Single caller: expanded in place instead of a call frame.
#define bookmark_render_cursor(prev) (overlay_slot[0] = (prev), overlay_exec_rx(7, 4))

static void bookmark_load_current(void)
{
    uint8_t was_connected = (connection_state >= STATE_TCP_CONNECTED);

    if (!(bookmark_rows[bookmark_sel] & BOOKMARK_OCCUPIED)) return;
    if (was_connected) {
        overlay_exit_full();
        if (!confirm_disconnect()) return;
    }

    overlay_slot[0] = 0;
    overlay_exec(BOOKMARK_STORE_GROUP, BOOKMARK_APPLY_ENTRY);
    if (overlay_slot[0] != 1) return;

    if (!was_connected) overlay_exit_full();
    if (was_connected) {
        disconnect_with_feedback();
    }
    cmd_connect_retry(NULL);
}

static void bookmark_save_current(void)
{
    uint8_t slot = bookmark_sel + 1;

    if (connection_state < STATE_IRC_READY) search_pattern[0] = 0;
    snapshot_autojoin_channels();

    overlay_exec(BOOKMARK_STORE_GROUP, BOOKMARK_SAVE_ENTRY);
    if (overlay_slot[0]) {
        auth_profile = slot;
        bookmark_render_list();
        if ((bookmark_active_slot & BOOKMARK_SLOT_MASK) == slot) config_dirty = 1;
    }
}

static void bookmark_activate_current(void)
{
    uint8_t slot = bookmark_sel + 1;
    uint8_t active = bookmark_active_slot & BOOKMARK_SLOT_MASK;
    uint8_t prev_slot = active ? (uint8_t)(active - 1) : 0xFF;

    if (active == slot && (bookmark_active_slot & BOOKMARK_AUTOLOGIN)) {
        bookmark_active_slot = BOOKMARK_AUTOLOGIN;  // explicit OFF; preserve live session
        config_dirty = 1;
        bookmark_render_rows(0xFF);
        return;
    }

    overlay_slot[0] = (active == slot) ? 2 : 1;
    overlay_exec_rx(BOOKMARK_STORE_GROUP, BOOKMARK_APPLY_ENTRY);
    if (overlay_slot[0] == 1) {
        bookmark_render_rows(prev_slot);
    }
}

/* Called once before networking: apply the saved startup preference, never live. */
static void bookmark_startup(void)
{
    uint8_t slot = bookmark_active_slot & BOOKMARK_SLOT_MASK;
    if (!bookmark_active_slot || (bookmark_active_slot & BOOKMARK_INFERRED)) return;
    autoconnect = autojoin = 0;
    if (!slot) return;
    bookmark_sel = slot - 1;
    overlay_slot[0] = 3;
    overlay_exec_rx(BOOKMARK_STORE_GROUP, BOOKMARK_APPLY_ENTRY);
    if (!overlay_slot[0]) bookmark_active_slot = BOOKMARK_AUTOLOGIN;
}

void bookmark_selector_key(uint8_t c) __z88dk_fastcall
{
    if (c == KEY_UP || c == KEY_DOWN) {
        uint8_t prev_slot = bookmark_sel;
        if (c == KEY_UP) {
            bookmark_sel = bookmark_sel ? bookmark_sel - 1 : BOOKMARK_TOTAL - 1;
        } else if (++bookmark_sel >= BOOKMARK_TOTAL) {
            bookmark_sel = 0;
        }
        bookmark_render_cursor(prev_slot);
    } else if (c == KEY_ENTER) {
        bookmark_load_current();
    } else if ((c | 0x20) == 's') {
        bookmark_save_current();
    } else if ((c | 0x20) == 'a') {
        bookmark_activate_current();
    } else if ((c | 0x20) == 'd') {
        uint8_t active = bookmark_active_slot & BOOKMARK_SLOT_MASK;
#ifdef SPECTALK_SPECTRANEXT
        overlay_exec(7, 3);
#else
        overlay_exec(BOOKMARK_STORE_GROUP, BOOKMARK_DELETE_ENTRY);
#endif
        if (overlay_slot[0]) {
            if (auth_profile == bookmark_sel + 1) auth_profile = 0;
            if (active == bookmark_sel + 1) config_dirty = 1;
#ifndef SPECTALK_SPECTRANEXT
            bookmark_render_list();
#endif
        }
    } else if (c == KEY_BREAK) {
        if (config_dirty) bookmark_save_config();
        overlay_exit_full();
    }
}

static void cmd_bookmarks(const char *args) __z88dk_fastcall
{
    (void)args;
    bookmark_sel = 0;
    enter_overlay_mode(OVERLAY_BOOKMARKS);
    redraw_input_full();
    bookmark_render();
}


static void cmd_nick(const char *args) __z88dk_fastcall
{
    char *p;
    uint8_t n;

    if (!args || !*args) {
        set_attr_sys();
        main_puts("Current nick: ");
        main_print(irc_nick[0] ? (const char *)irc_nick : S_NOTSET);
        return;
    }

    /* args viene ya sin espacios iniciales desde parse_user_input */
    p = (char *)args;
    if (!*p) return;

    /* Truncar en primer espacio o al límite del nick (mismo comportamiento que antes) */
    n = 0;
    while (p[n] && p[n] != ' ' && n < (uint8_t)(sizeof(irc_nick) - 1)) n++;
    if (p[n]) p[n] = 0;

    if (connection_state >= STATE_TCP_CONNECTED) {
        // Conectado: Solo enviar comando, el handler actualizará la UI/Variable si es exitoso
        irc_send_cmd1(S_NICK_CMD, p);
    } else {
        // Desconectado: Actualizar inmediatamente
        st_copy_n(irc_nick, p, sizeof(irc_nick));

        notify2("Nick set to ", irc_nick, ATTR_MSG_SYS);
        draw_status_bar();
        config_dirty = 1;
    }
}

static void cmd_join(const char *args) __z88dk_fastcall
{
    char *lookup;
    int8_t idx;

    // Tomar SOLO el primer token y truncar en el primer espacio
    char *p = (char *)args;

    split_at_space(p);

    // Fast-path: si ya trae # o &, usar el puntero directo
    if (*p == '#' || *p == '&') {
        lookup = p;
    } else {
        search_pattern[0] = '#';
        st_copy_n(search_pattern + 1, p, SEARCH_PATTERN_SIZE - 1);
        lookup = search_pattern;
    }

    if (!channel_name_ok(lookup)) return;
    idx = find_channel(lookup);
    if (idx >= 0) {
        switch_or_notify((uint8_t)idx);
        return;
    }

    if (find_empty_channel_slot() == -1) { err_maxwin(); return; }

    send_channel_join(lookup);
    notify2("Joining ", lookup, ATTR_MSG_JOIN);
}

static void cmd_part(const char *args) __z88dk_fastcall
{
    // Nivel 2: Servidor (Se puede salir de un canal sin estar en él explícitamente usando args)
    if (!check_status(LVL_IRC)) return;

    char *chan_name = irc_channel;
    char *reason = NULL;
    char *input = (char *)args;
    int8_t idx = current_channel_idx;

    if (input && *input) {
        if (IS_CHAN_PREFIX(*input)) {
            chan_name = input;
            reason = split_at_space(input);
            idx = find_channel(chan_name);
        } else {
            reason = input;
        }
    }

    if (idx <= 0 || idx >= MAX_CHANNELS || !(channels[idx].flags & CH_FLAG_ACTIVE)) {
        set_attr_err();
        main_print(idx == 0 ? "Cannot part Status" : "Not in a channel");
        return;
    }

    /* OPT: evitar buffer local (saved_name[32]) y strncpy().
       Imprimimos el nombre ANTES de remove_channel(), mientras sigue siendo válido. */
    char *cname_ptr = channels[idx].name;

    // FIX: si es query/privado, NO enviar PART (evita 403 -> "Cannot join ... No such channel")
    if (!(channels[idx].flags & CH_FLAG_QUERY)) {
        // OPT: unificar envío (irc_send_cmd2 ignora p2 si es NULL/vacío)
        irc_send_cmd2(S_PART_CMD, cname_ptr, reason);
    }

    notif_cancel_current();
    notify2(S_YOU_LEFT, cname_ptr, ATTR_MSG_JOIN);

    // remove_channel() YA llama a draw_status_bar()
    remove_channel((uint8_t)idx);
}

/* First word of a service login on any network: IDENTIFY, AUTH or LOGIN. */
extern uint8_t auth_verb(const char *m) __z88dk_fastcall;

/* Private text, from /msg or a query window. A login is learned through
   the /login overlay, which sends it without echoing the password. */
static void send_private(const char *target, const char *msg) __z88dk_callee
{
    if (!IS_CHAN_PREFIX(target[0]) && auth_verb(msg)) {
        char *d = (char *)overlay_slot;
        st_copy_n(d, target, AUTH_SERVICE_SIZE + 1);
        d += st_strlen(d);
        *d++ = ' ';
        st_copy_n(d, msg, AUTH_COMMAND_SIZE + 1);
        overlay_exec_rx(6, 7);
        return;
    }
    irc_send_privmsg(target, msg);
}

static void cmd_msg(const char *args) __z88dk_fastcall
{
    // Nivel 2: Requiere estar registrado para enviar PRIVMSG
    if (!check_status(LVL_IRC)) return;

    char *p = (char *)args;
    if (!ensure_args(p, S_USAGE_MSG)) return;

    char *target = p;

    char *msg = split_at_space(p);
    if (!msg) { ui_usage(S_USAGE_MSG); return; }

    if (!IS_CHAN_PREFIX(target[0])) {
        int8_t idx = find_query(target);
        if (idx > 0 && (uint8_t)idx != current_channel_idx) {
            /* Banner reuses temp_input. Copy past the empty input's NUL so
               switch_to_channel() redraws a blank prompt, not the message. */
            char *copy = line_buffer + 1;
            st_copy_n(copy, msg, sizeof(line_buffer) - 1);
            switch_to_channel((uint8_t)idx);
            send_private(irc_channel, copy);
            return;
        }
    }

    send_private(target, msg);
}

// Return 1 when a different query was opened and needs announcing.
static uint8_t open_query(const char *nick) __z88dk_fastcall
{
    int8_t idx = add_query(nick);
    if (idx < 0) { err_maxwin(); return 0; }
    status_bar_dirty = 1;
    if ((uint8_t)idx == current_channel_idx) return 0;
    switch_to_channel((uint8_t)idx);
    return 1;
}

static void cmd_query(const char *args) __z88dk_fastcall
{
    // A query window named like a channel would make /join switch to it and never join.
    if (args && IS_CHAN_PREFIX(args[0])) args = NULL;
    if (!check_status(LVL_IRC) || !ensure_args(args, "query nick")) return;
    split_at_space((char *)args);
    if (open_query(args)) notify2("Query: ", irc_channel, ATTR_MSG_SYS);
}

void cmd_quit(const char *args) __z88dk_fastcall
{
    const char *msg;

    // Keep the reason outside the notification builders' temp_input scratch.
    msg = S_APPSHORT;
    if (args && *args) {
        st_copy_n(line_buffer + 1, args, sizeof(line_buffer) - 1);
        msg = line_buffer + 1;
    }
    if (!confirm_disconnect()) return;

    set_attr_sys();

    // FIX: Ocultar cursor inmediatamente al iniciar desconexión
    cursor_visible = 0;
    redraw_input_full();
    notif_cancel_current();

    main_puts2("Disconnecting from ", irc_server);
    main_print(S_DOTS3);

    irc_send_cmd2("QUIT", NULL, msg);

    net_disconnect();

    rx_pos = 0;
    rx_overflow = 0;

    // FIX: Restaurar cursor después de la desconexión completa
    cursor_visible = 1;
    redraw_input_full();
    ui_sys(S_DISCONN);
    draw_status_bar();
}



static void cmd_me(const char *args) __z88dk_fastcall
{
    
    // Nivel 3: Requiere estar DENTRO de un canal/query válido
    
    net_send_string(S_PRIVMSG);
    net_send_string(irc_channel);
    net_send_string(S_SP_COLON);
    net_send_byte(1);            // SOH
    net_send_string(S_ACTION);
    net_send_string(args);
    net_send_byte(1);            // SOH
    net_send_crlf();
    
    current_attr = ATTR_MSG_SELF;
    main_puts2(S_ASTERISK, irc_nick);
    main_putc(' '); main_print(args);
}

static void cmd_raw(const char *args) __z88dk_fastcall
{
    net_send_line(args);
}

static void cmd_whois(const char *args) __z88dk_fastcall
{
    char *p;

    /* args viene ya sin espacios iniciales desde parse_user_input */
    p = (char *)args;

    // PD2: split_at_space() truncates at first space (same as cmd_ignore/friend)
    split_at_space(p);

    irc_send_cmd1("WHOIS", p);
    
    // FIX UX: Feedback optimista
    set_attr_sys();
    
    // FUSIÓN SEGURA
    main_puts2("Querying ", p);
    
    main_print(S_DOTS3);
}


static void cmd_list(const char *args) __z88dk_fastcall
{
    if (!args || !*args) { ui_usage("list #channel"); main_print("(Full list disabled)"); return; }

    sys_puts_print("LIST: ", args);
    start_search_command(PEND_LIST, args);
}

static void cmd_who(const char *args) __z88dk_fastcall
{
    
    const char *target = (args && *args) ? args : (current_channel_idx ? irc_channel : NULL);
    if (!target || !target[0]) { ui_usage("who #channel or nick"); return; }

    sys_puts_print("WHO: ", target);
    start_search_command(PEND_WHO, target);
}

static void cmd_names(const char *args) __z88dk_fastcall
{

    if (args && *args) split_at_space((char *)args);
    const char *target = (args && *args) ? args : irc_channel;
    if (!target[0] || !IS_CHAN_PREFIX(target[0])) { ui_err(S_MUST_CHAN); return; }
    
    counting_new_users = 1;
    show_names_list = 1;
    names_was_manual = 1;
    names_count_acc = 0;
    names_friend_pos = 0;
    st_copy_n(names_target_channel, target, sizeof(names_target_channel));
    names_pending = 1;
    names_timeout_frames = 0;
    start_pagination();

    irc_send_cmd1("NAMES", target);
    set_attr_sys();
    main_print("Listing users...");
}

static void cmd_topic(const char *args) __z88dk_fastcall
{

    // Sin args: consultar topic del canal actual
    if (!args || !*args) {
        REQUIRE_CHAN();
        irc_send_cmd2(K_TOPIC, irc_channel, NULL);
        return;
    }

    // Si args empieza con prefijo de canal: comportamiento original (primer token = canal)
    if (IS_CHAN_PREFIX(args[0])) {
        char *mutable_target = (char *)(void *)args;
        // Nothing but spaces after the channel: "/topic #chan " must query, not clear.
        char *new_topic = split_at_space(mutable_target);
        if (new_topic && !*new_topic) new_topic = NULL;
        irc_send_cmd2(K_TOPIC, mutable_target, new_topic);
        return;
    }

    // Args sin prefijo de canal: usar canal actual como target, args entero como topic
    if (!IS_CHAN_PREFIX(irc_channel[0])) { ui_err(S_MUST_CHAN); return; }
    irc_send_cmd2(K_TOPIC, irc_channel, args);
}

static void cmd_mode(const char *args) __z88dk_fastcall
{

    if (!args || !*args || args[0] == '+' || args[0] == '-') {
        REQUIRE_CHAN();
        net_send_string(K_MODE_SP);
        net_send_string(irc_channel);
        if (args && *args) {
            net_send_byte(' ');
            net_send_string(args);
        }
        net_send_crlf();
        return;
    }

    net_send_string(K_MODE_SP);
    net_send_line(args);
}

static void cmd_search(const char *args) __z88dk_fastcall
{
    char *src;
    char *end;
    char *mutable_args;
    uint8_t is_chan;
    uint8_t len;

    // args proviene de cmd_copy/line_buffer que es RAM escriturable.
    mutable_args = (char *)args;

    if (mutable_args[0] == '#') {
        is_chan = 1;
        src = mutable_args + 1; // Saltamos '#'
        src = skip_spaces(src);
    } else {
        is_chan = 0;
        src = mutable_args;
    }

    if (!*src) { ui_err(S_EMPTY_PAT); return; }

    end = src;
    len = 0;
    while (*end && *end != ' ' && len < SEARCH_PATTERN_SIZE - 1) { end++; len++; }
    if (*end) *end = '\0';

    set_attr_sys();
    if (is_chan) {
        main_puts2("Searching: *", src); main_print("*");
        start_search_command(PEND_SEARCH_CHAN, src);
    } else {
        main_puts("Searching users: "); main_print(src);
        start_search_command(PEND_SEARCH_USER, src);
    }
}

static void cmd_kick(const char *args) __z88dk_fastcall
{
    char *nick;
    char *reason;

    if (chan_flags & CH_FLAG_QUERY) {
        ui_err("Not in a channel");
        return;
    }

    nick = (char *)args;

    reason = split_at_space(nick);

    net_send_string("KICK ");
    net_send_string(irc_channel);
    net_send_byte(' ');
    net_send_string(nick);
    if (reason && *reason) {
        net_send_string(S_SP_COLON);
        net_send_string(reason);
    }
    net_send_crlf();

    notify2("Kicking ", nick, ATTR_MSG_SYS);
}


// Sets overlay_mode and hides cursor. Shared by all sys_* overlay launchers.
static void enter_overlay_mode(uint8_t m) __z88dk_fastcall
{
    overlay_mode = m;
    cursor_visible = 0;
}

static void sys_about(const char *args) __z88dk_fastcall;

// overlay_header: frameless ASM in 40_text_numeric_screen.asm

static void sys_init(const char *args) __z88dk_fastcall
{
    (void)args;
    uint8_t result;
    
    set_attr_priv();
#ifdef SPECTALK_SPECTRANEXT
    main_puts(S_INIT_DOTS);
    main_putc(' ');
#else
    main_puts("Re-initializing ESP... ");
#endif
    
    /* Close the active stream and clear its session before probing the backend. */
    net_disconnect();
    connection_state = STATE_DISCONNECTED;

    result = net_init();
    
    if (result == 0) {
#ifdef SPECTALK_SPECTRANEXT
        ui_err(S_FAIL);
#else
        ui_err("FAILED: no ESP response");
#endif
    } else if (connection_state == STATE_WIFI_OK) {
        set_attr_priv();
        main_print("WiFi connected");
#ifdef SPECTALK_SPECTRANEXT
        clock_sync_fallback();  // Explicit retry bypasses the idle SNTP backoff.
#else
        clock_init();  // Sync clock after successful reinit
#endif
    } else {
        ui_err("no WiFi");
    }
    draw_status_bar();
}

#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
/* 1..4: selected theme waiting for RX. Bit 7: drawing; bit 0: changed. */
uint8_t pending_theme;
#endif

static void run_theme(uint8_t t) __z88dk_fastcall
{
    uint8_t changed;
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    uint16_t had_partial = rx_pos;
    search_pattern[1] = (char)t;
#endif
    changed = t != current_theme;
#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
    pending_theme = 0x80 | changed;
#endif
    if (changed) {
        current_theme = t;
        nick_color_mode = NICK_COLOR_AUTO;  // the new theme's nick colours
        apply_theme();
    }
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    search_pattern[0] = changed;
#endif
    overlay_exec(0, 2);
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    if (had_partial) rx_overflow = 1;
#endif
    if (changed) config_dirty = 1;
}

#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
/* While waiting, the main loop consumes IRC normally. Bit 7 holds UART
 * reads during both overlay loads; the Classic's configured CTS handles
 * arrivals until the ring is available again. */
static void service_theme(void) ST_NAKED
{
    __asm
    ld a,(_pending_theme)
    or a
    ret z
    ld b,a
    ; Below TCP_CONNECTED the IRC parser is stopped; stale ESP response
    ; bytes must not leave an offline theme request waiting forever.
    ld a,(_connection_state)
    cp 2
    jr c,theme_apply_ready
    call idle_rx_busy
    ret nz
theme_apply_ready:
    ld l,b                     ; idle_rx_busy preserves the requested theme
    call _run_theme
    xor a
    ld (_pending_theme),a
    ret
    __endasm;
}
#endif

static void cmd_theme(const char *args) __z88dk_fastcall
{
    if (!args || args[0] < '1' || args[0] > '4' || *skip_spaces((char *)(args + 1))) {
        ui_err("Usage: !theme 1|2|3|4");
        return;
    }
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
    run_theme((uint8_t)(args[0] - '0'));
#else
    pending_theme = (uint8_t)(args[0] - '0');
    service_theme();
#endif
}

extern uint8_t rx_loss_pending;
static uint8_t process_pending_line(void) ST_NAKED;

static void save_pending_keepalive(void)
{
    uint8_t budget = 32;
#ifdef SPECTALK_NEXT
    // MMU overlays preserve the queue. Only the partial rx_line is borrowed.
    if (!rx_pos && !rx_overflow) return;
    budget = 1;
#endif
    // No refills; bound TX-assisted reception too, if the server keeps sending.
    while (budget-- && process_pending_line()) { }
}

// The save overlay borrows rx_line; consume complete controls before lending it.
void cmd_save(const char *args) __z88dk_fastcall
{
    uint8_t discard;
    (void)args;
    if (auth_mode == AUTH_PENDING) { ui_err("Login pending"); return; }
    if (!overlay_mode && !deferred_wrap_active && connection_state >= STATE_TCP_CONNECTED)
        save_pending_keepalive();
    if (auth_mode == AUTH_PENDING) { ui_err("Login pending"); return; }
    discard = (rx_pos != 0) || rx_overflow;
    // search_pattern becomes the channel field of the learned-login bookmark
    // saved below, and it is shared scratch (switcher map, history draft, /join,
    // !theme). It is set here for a login just confirmed and for a live session,
    // from the bookmark selector too. Offline there is no list to give: that
    // bookmark stays as it was stored and only the configuration is saved.
    if (auth_mode >= AUTH_SAVE) {
        // Keep the pre-JOIN login snapshot available for an explicit disk retry.
        auth_mode = AUTH_SAVE_RETRY;
        config_dirty = 1;
        if (connection_state < STATE_IRC_READY ||
            !(autojoin_defer_flags & (AUTOJOIN_DONE | JOIN_SESSION_KNOWN))) {
            snapshot_saved_channels();
            goto bookmark;
        }
    } else if (connection_state < STATE_IRC_READY) goto config;
    snapshot_autojoin_channels();
bookmark:
    if (auth_mode >= AUTH_LEARNED) {
        uint8_t selected = bookmark_sel;
        if (auth_profile) {
            bookmark_sel = auth_profile - 1;
            overlay_slot[0] = 0;
            overlay_exec(BOOKMARK_STORE_GROUP, BOOKMARK_SAVE_ENTRY);
            bookmark_sel = selected;
            if (!overlay_slot[0]) goto done;
        }
    }
config:
    overlay_exec(3, 1);
    if (auth_mode == AUTH_SAVE_RETRY && !config_dirty) auth_mode = AUTH_LEARNED;
done:
    net_pump_rx();
    if (discard || rx_overflow) {
        rx_overflow = 1;
        rx_loss_pending = 1;
    }
}

// OPT-C14: cmd_clear eliminated — command table points directly to clear_main


// ============================================================
// COMMAND DISPATCHER
// ============================================================

// UserCmd ya está definido arriba (forward declaration para sys_help)

static void cmd_close_wrapper(const char *a) __z88dk_fastcall {
    uint8_t f;
    (void)a;
    if (current_channel_idx == 0) {
        ui_err("Can't close Server");
        return;
    }
    f = chan_flags;
    if (!(f & CH_FLAG_ACTIVE)) {
        ui_err("No window to close");
        return;
    }
    if (f & CH_FLAG_QUERY) {
        notify2("Closed ", irc_channel, ATTR_MSG_SYS);
        remove_channel(current_channel_idx);
    } else {
        cmd_part("");
    }
}


extern void channel_context_drain_wrap(void);
// ASM (10_core_helpers.asm): HL = &channels[L].flags. Called directly because
// SDCC hoists `ld de,_channels` above `call _l_mul32` here, defeating COPT-9.
extern uint8_t *l_channel_flags_ptr(uint8_t idx) __z88dk_fastcall;

static void inbox_key(uint8_t c) __z88dk_fastcall
{
    uint8_t idx = c - '0';
    if (c == KEY_BREAK) { overlay_exit_full(); return; }
    // 0-9 (MAX_CHANNELS is 10) close like BREAK, then switch; closed slots are ignored.
    if (idx < MAX_CHANNELS && (*l_channel_flags_ptr(idx) & CH_FLAG_ACTIVE)) {
        overlay_exit_full();
        switch_or_notify(idx);
        return;
    }
    if (c == KEY_ENTER) inbox_flags |= INBOX_DIRTY | INBOX_FULL;
    // The loader and header reuse RX memory: wait for a complete drained batch.
    if ((inbox_flags & INBOX_DIRTY) && !rx_pos && rb_head == rb_tail) {
        inbox_flags &= ~INBOX_DIRTY;
        overlay_exec(9, 0);
    }
}

static void cmd_inbox(const char *args) __z88dk_fastcall
{
    (void)args;
    if (deferred_wrap_active) channel_context_drain_wrap();
    enter_overlay_mode(OVERLAY_INBOX);
    inbox_key(KEY_ENTER);
}

// =============================================================================
// =============================================================================
// COMMAND TABLE - sequential name/alias pairs and packed actions
// =============================================================================

typedef void (*user_cmd_handler_t)(const char *args) __z88dk_fastcall;


// Recipe tags stay below $2000; every resident handler is linked above $5DC0.
// Kinds: 1 copy128, 2 IRC copy128, 3 copy16, 4 copy8, 5 nick,
// 6 modal, 7 no copy, 16..26 local-setting selector. Low byte: entry:group.
#define CMD_RECIPE(kind, group, entry) \
    ((user_cmd_handler_t)(((kind) << 8) | ((entry) << 4) | (group)))
#ifdef SPECTALK_SPECTRANEXT
#define CMD_SETTING(id) CMD_RECIPE(16 + (id), 2, 1)
#else
#define CMD_SETTING(id) CMD_RECIPE(16 + (id), 9, 3)
#endif

/* Preserve the existing catalog lifetime/fallback of these usage prompts. */
#define CMD_USAGE(text) (text)
static const char *const cmd_gate_usage[] = {
    CMD_USAGE("join #channel"),
    CMD_USAGE("me action"),
    CMD_USAGE("raw IRC_COMMAND"),
    CMD_USAGE("whois nick"),
    CMD_USAGE("search #pattern or nick"),
    CMD_USAGE("kick nick [reason]")
};
#undef CMD_USAGE

// HL retains the original args when tail-calling an ordinary fastcall handler.
static void user_cmd_dispatch(const char *args, uint32_t action) __z88dk_callee ST_NAKED
{
    (void)args; (void)action;
    __asm
    pop bc
    pop hl
    pop de
    ex (sp),hl                 ; high word = gate byte; keep args on the stack
    ld a,l
    pop hl
    push bc
    cp 28                      ; only the six usage indices can address the table
    ret nc
    or a
    jr z,ucmd_have_action
    push de
    push hl
    ld b,a
    and 28
    jr z,ucmd_gate_status
    rrca
    rrca
    dec a
    ld l,a
    ld h,0
    add hl,hl
    ld de,_cmd_gate_usage
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    pop hl
    push hl
    push bc
    push de
    push hl
    call _ensure_args           ; callee consumes args and usage
    pop bc
    ld a,l
    or a
    jr z,ucmd_gate_failed
ucmd_gate_status:
    ld a,b
    and 3
    jr z,ucmd_gate_ready
    ld l,a
    call _check_status
    ld a,l
    or a
    jr z,ucmd_gate_failed
ucmd_gate_ready:
    pop hl
    pop de
    jr ucmd_have_action
ucmd_gate_failed:
    pop hl
    pop de
    ret
ucmd_have_action:
    ld a,d
    cp 32
    jr c,ucmd_tagged
    push de
    ret
ucmd_tagged:
    cp 2
    jr nz,ucmd_checked
    push hl
    push de
    ld l,2
    call _check_status
    ld a,l
    pop de
    pop hl
    or a
    ret z
ucmd_checked:
    ld a,d
    cp 6
    jp z,ucmd_launch
    cp 7
    jr z,ucmd_launch
    push de
    ld b,d
    ld c,128
    ld de,_overlay_slot
    cp 16
    jr c,ucmd_ordinary
    sub 16
    ld (de),a
    inc de
    ld c,16
    jr ucmd_copy_test
ucmd_ordinary:
    cp 3
    jr nz,ucmd_not16
    ld c,16
ucmd_not16:
    cp 4
    jr nz,ucmd_not8
    ld c,8
ucmd_not8:
    cp 5
    jr nz,ucmd_copy_test
    ld c,18
ucmd_copy_test:
    ld a,h
    or l
    jr z,ucmd_empty
    ld a,(hl)
    or a
    jr z,ucmd_empty
    ld a,b
    cp 5
    jr nz,ucmd_copy
    push bc
    push de
    push hl
    call _split_at_space
    pop hl
    pop de
    pop bc
ucmd_copy:
    EXTERN _st_copy_n_reg
    ld a,c
    call _st_copy_n_reg
    jr ucmd_copied
ucmd_empty:
    xor a
    ld (de),a
ucmd_copied:
    pop de
ucmd_launch:
    ld a,e
    and 15
    ld c,a
    ld a,e
    rrca
    rrca
    rrca
    rrca
    and 15
    ld b,a
    ld a,d
    cp 6
    jr z,ucmd_modal
    push bc
    call _overlay_exec_rx               ; callee: removes BC
    ret
ucmd_modal:
    ld a,b
    ld (_overlay_mode),a
    xor a
    ld (_cursor_visible),a
    ld b,0
    push bc
    call _overlay_exec
    ret
    __endasm;
}

// SPCTLK10 parses the name, loads the font and clears the chat. The banner is
// another overlay, so the fixed rows are repainted from here.
static void cmd_font(const char *args) __z88dk_fastcall
{
    uint8_t was = font_alt;
    channel_context_drain_wrap();
    user_cmd_dispatch(args, (uint16_t)CMD_SETTING(10));
    if (was != font_alt) redraw_fixed_ui();
}

// Forward declaration needed because sys_help is referenced in USER_COMMANDS initializer.
static void sys_help(const char *args) __z88dk_fastcall;

#define SYS_CMDS_COUNT 26

// Each record has a name and optional alias, bit-7 terminated.
// Bit 5 of the primary name's last byte is 1 iff an alias follows (alias ends with bit 5 = 0).
// Every target keeps these tables in SPECTALK.DAT: tools/cmd_table.py reads
// them from this source, which no target compiles.
#ifdef CMD_TABLE_SOURCE
// Gate: bits 0..1 status; bits 2..4 one-based usage index. Usage is checked first.
/* Bits 0..1 select the connection check, bits 2..4 index cmd_gate_usage (1..6). */
#define CMD_GATED(handler, gate) (handler)
#define CE(c) ((char)(((c) & 0x5F) | 0x80))
#define CA(c) ((char)((c) | 0x80))

const char sys_cmd_pool[] = {
    'h','e','l',CA('p'), CE('h'),
    's','t','a','t','u',CA('s'), CE('s'),
    'i','n','i',CA('t'), CE('i'),
    'c','o','n','f','i',CA('g'), 'c','f',CE('g'),
    't','h','e','m',CE('e'),
    'a','b','o','u',CE('t'),
    'b','e','e',CE('p'),
    'n','o','t','i',CA('f'), 'n',CE('f'),
    'c','h','a','n','g','e','l','o',CE('g'),
    'a','u','t','o','a','w','a',CA('y'), 'a',CE('a'),
    't','r','a','f','f','i',CE('c'),
    't','i','m','e','s','t','a','m','p',CA('s'), 't',CE('s'),
    'c','l','e','a',CA('r'), 'c','l',CE('s'),
    's','a','v',CA('e'), 's',CE('v'),
    'a','u','t','o','c','o','n','n','e','c',CA('t'), 'a',CE('c'),
    'a','u','t','o','j','o','i',CE('n'),
    't',CE('z'),
    'f','r','i','e','n',CE('d'),
    'n','i','c','k','c','o','l','o',CA('r'), 'n',CE('c'),
    'd','i','v','i','d','e',CE('r'),
    'c','o','u','n','t','s','y','n',CA('c'), 'c',CE('s'),
    'c','l','i','c',CE('k'),
    'b','o','o','k','m','a','r','k',CA('s'), 'b',CE('m'),
    'i','n','b','o',CE('x'),
    'f','o','n',CE('t'),
    's','p','l','i',CA('t'), 's',CE('p'),
    0
};

const char irc_cmd_pool[] = {
    's','e','r','v','e',CA('r'), 'c','o','n','n','e','c',CE('t'),
    'n','i','c',CE('k'),
    'p','a','s',CE('s'),
    'i',CE('d'),
    'l','o','g','i',CE('n'),
    'j','o','i',CA('n'), CE('j'),
    'p','a','r',CA('t'), CE('p'),
    'm','s',CA('g'), CE('m'),
    'r','e','p','l',CE('y'),
    'n','o','t','i','c',CE('e'),
    'q','u','e','r',CA('y'), CE('q'),
    'c','l','o','s',CE('e'),
    'q','u','i',CE('t'),
    'm',CE('e'),
    'a','w','a',CE('y'),
    'r','a',CE('w'),
    'w','h','o','i',CA('s'), 'w',CE('i'),
    'w','h',CE('o'),
    'l','i','s',CA('t'), 'l',CE('s'),
    'n','a','m','e',CE('s'),
    't','o','p','i',CE('c'),
    's','e','a','r','c',CE('h'),
    'i','g','n','o','r',CE('e'),
    'k','i','c',CA('k'), CE('k'),
    'c','h','a','n','n','e','l',CA('s'), CE('w'),
    'm','o','d',CE('e'),
    0
};

#undef CE
#undef CA

const user_cmd_handler_t USER_COMMANDS[] = {
    sys_help,
    CMD_RECIPE(6, 3, OVERLAY_STATUS),
    sys_init,
    CMD_RECIPE(6, 4, OVERLAY_CONFIG),
    cmd_theme,
    sys_about,
    CMD_SETTING(0),
    CMD_SETTING(4),
    CMD_RECIPE(6, 2, OVERLAY_WHATSNEW),
    CMD_RECIPE(3, 6, 3),
    CMD_SETTING(3),
    CMD_SETTING(5),
    (void (*)(const char *))clear_main,
    cmd_save,
    CMD_SETTING(6),
    CMD_SETTING(7),
    CMD_RECIPE(4, 4, 3),
    CMD_RECIPE(5, 6, 4),
    CMD_SETTING(2),
    CMD_SETTING(8),
    CMD_SETTING(9),
    CMD_SETTING(1),
    cmd_bookmarks,
    cmd_inbox,
    cmd_font,
    split_toggle,
    cmd_connect_retry,
    cmd_nick,
    CMD_RECIPE(1, 6, 1),
    CMD_RECIPE(2, 6, 5),
    CMD_RECIPE(2, 6, 7),
    CMD_GATED(cmd_join, 0x06),
    cmd_part,
    cmd_msg,
    CMD_RECIPE(2, 6, 6),
    CMD_RECIPE(2, 5, 2),
    cmd_query,
    cmd_close_wrapper,
    CMD_GATED(cmd_quit, 0x01),
    CMD_GATED(cmd_me, 0x0B),
    CMD_RECIPE(2, 5, 3),
    CMD_GATED(cmd_raw, 0x0E),
    CMD_GATED(cmd_whois, 0x12),
    CMD_GATED(cmd_who, 0x02),
    CMD_GATED(cmd_list, 0x02),
    CMD_GATED(cmd_names, 0x02),
    CMD_GATED(cmd_topic, 0x02),
    CMD_GATED(cmd_search, 0x16),
    CMD_RECIPE(1, 6, 0),
    CMD_GATED(cmd_kick, 0x1B),
    CMD_RECIPE(7, 6, 2),
    CMD_GATED(cmd_mode, 0x02),
};
#elif !defined(CMD_SYS_DAT)
#error "tools/bpe_build.py did not place the command tables in SPECTALK.DAT"
#endif

// Two SPECTALK.DAT chains of CMD_PAGE-byte pages, fetched one at a time into
// cat_buf; each holds whole records (names, gate byte, action word), then 0x00
// (next page) or 0xFF (end of the chain).
static uint32_t user_cmd_find(const char *name, uint16_t system) __z88dk_callee ST_NAKED
{
    (void)name; (void)system;
    __asm
    pop bc
    pop de
    pop hl
    push bc
    ld a,l
    EXTERN cmd_page_fetch
    PUBLIC _cmd_dat_base, _cmd_dat_end, _cmd_dat_chunks  ; SPCTLK11 entry 4 (48K bank 13)
    defc _cmd_dat_base = CMD_SYS_DAT
    defc _cmd_dat_end = CMD_DAT_END
    defc _cmd_dat_chunks = CMD_DMC_CHUNKS
    ld hl,CMD_IRC_DAT
    or a
    jr z,ucf_first
    ld hl,CMD_SYS_DAT
ucf_first:
    push hl                     ; (SP) = DAT offset of the current page
ucf_page:
    pop hl
    push hl
    push de
#ifdef SPECTALK_CLASSIC48
    ld bc,CMD_FETCH_BC          ; 48K: divMMC port and page delta of bank 13
#endif
    call cmd_page_fetch         ; HL = cat_buf
    pop de
ucf_rec:
    ld a,(hl)
    or a
    jr z,ucf_next_page
    inc a
    jr z,ucf_missing
    call ucf_match              ; Z: the name matched; NZ: A = its last byte
    jr z,ucf_name
    bit 5,a
    jr z,ucf_skip               ; no alias: HL is at the gate
    call ucf_match
    jr z,ucf_found
ucf_skip:
    inc hl
    inc hl
    inc hl
    jr ucf_rec
ucf_name:
    dec hl
    bit 5,(hl)                  ; an alias follows the name
    inc hl
    jr z,ucf_found
ucf_alias:
    bit 7,(hl)
    inc hl
    jr z,ucf_alias
ucf_found:
    pop af                      ; page offset
    ld e,(hl)                   ; DE:HL = gate byte : action word
    ld d,0
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ret
ucf_next_page:
    pop hl
    ld bc,CMD_PAGE
    add hl,bc
    push hl
    ld bc,-CMD_DAT_END          ; a corrupt chain stops at the block end
    add hl,bc
    jr nc,ucf_page
ucf_missing:
    pop hl
    ld hl,0
    ld de,0
    ret
ucf_match:
    push bc
    push de
ucf_m_loop:
    ld a,(hl)
    inc hl
    ld c,a
    and 0x5f
    ld b,a
    ld a,(de)
    and 0xdf
    cp b
    jr nz,ucf_m_miss
    inc de
    bit 7,c
    jr z,ucf_m_loop
    ld a,(de)
    or a
    jr z,ucf_m_ret
    jr ucf_m_fail
ucf_m_miss:
    bit 7,c
    jr nz,ucf_m_fail
ucf_m_skip:
    ld a,(hl)
    inc hl
    ld c,a
    add a,a
    jr nc,ucf_m_skip
ucf_m_fail:
    ld a,c
    or a
ucf_m_ret:
    pop de
    pop bc
    ret
    __endasm;
}

#ifndef SPECTALK_NEXT
const char K_DAT[] = "SPECTALK.DAT";
#endif

// help_render_page — moved to overlay (SPECTALK.OVL entry 0)
static void help_render_page(void)
{
    overlay_exec_rx(0, 0);
}

// Shared by the switcher and the help pager (spectalk.c). Help starts from
// zero: an auto-close leaves the limit here and would close the next help at once.
static uint16_t sw_timeout;

static void sys_help(const char *args) __z88dk_fastcall
{
    (void)args;
    help_page = 0;
    sw_timeout = 0;
    enter_overlay_mode(OVERLAY_HELP);
    help_render_page();
}

static uint8_t process_pending_line(void) ST_NAKED
{
    __asm
    call _try_read_line_nodrain
    ld a,l
    or a
    ret z
    ld hl,0
    ld (_server_silence_frames),hl
    ld hl,_rx_line
    call _parse_irc_message
pending_line_wrap:
    ld a,(_deferred_wrap_active)
    or a
    jr z,pending_line_done
    call _deferred_wrap_step
    jr pending_line_wrap
pending_line_done:
    ld l,1
    ret
    __endasm;
}

// overlay_about_render — moved to overlay (SPECTALK.OVL entry 1)
static void sys_about(const char *args) __z88dk_fastcall
{
    (void)args;
    enter_overlay_mode(OVERLAY_TRANSITION);
    while (process_pending_line()) { }
#ifdef SPECTALK_NEXT
    next_uart_gap = 0;  // Queued ring gaps are consumed before direct RX takes over.
#endif
    enter_overlay_mode(OVERLAY_ABOUT);
#ifdef SPECTALK_SPECTRANEXT
    // Select before entering Page B; never nest ROM overlay mapping.
    overlay_exec((current_theme == 2 || current_theme == 4) ? 10 : 1, 0);
#else
    overlay_exec(1, 0);
#endif
}

void parse_user_input(char *line) __z88dk_fastcall
{
    char *args;
    char *cmd_str;
    uint8_t is_sys = 0;

    line = skip_spaces(line);
    if (!*line) return;

    cmd_str = line;

    if (cmd_str[0] == '!') {
        is_sys = 1;
        cmd_str++;
    } else if (cmd_str[0] == '/') {
        cmd_str++;
    } else {
        // FIX-M10: require IRC_READY, not just TCP_CONNECTED
        if (connection_state < STATE_IRC_READY) {
            ERR_NOTCONN();
            return;
        }

        // For regular messages, need to be in a channel/query window
        if (current_channel_idx == 0 || !irc_channel[0]) {
            ui_err(S_NOWIN);
            return;
        }

        send_private(irc_channel, line);
        return;
    }

    args = strchr(cmd_str, ' ');
    if (args) {
        *args++ = '\0';
        args = skip_spaces(args);
    }

    {
        uint8_t c0 = cmd_str[0];
    if ((uint8_t)(c0 - '0') <= 9 && cmd_str[1] == 0) {
        uint8_t idx = c0 - '0';

        if (idx < MAX_CHANNELS && (channels[idx].flags & CH_FLAG_ACTIVE)) {
            switch_or_notify(idx);
        } else {
            set_attr_err();
            main_puts("No window ");
            main_putc(c0);
            main_newline();
        }
        return;
    }}

    {
        uint32_t action = user_cmd_find(cmd_str, is_sys);
        if (action) {
            user_cmd_dispatch(args, action);
            return;
        }
    }

    set_attr_err();
    main_puts("Unknown command: ");
    main_putc(is_sys ? '!' : '/');
    main_print(cmd_str);
}
