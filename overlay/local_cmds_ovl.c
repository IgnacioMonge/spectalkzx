/*
 * local_cmds_ovl.c -- Cold local management commands for SPCTLK7.OVL.
 */

#include "overlay_api.h"
#include <string.h>

extern uint8_t remove_ignore(const char *nick) __z88dk_fastcall;

void ignore_cmd_ovl(void)
{
    char *p = (char *)overlay_slot;
    uint8_t i;

    if (!*p) {
        set_attr_sys();
        if (ignore_count == 0) {
            main_print("Ignore list is empty");
        } else {
            main_puts("Ignored (");
            main_putc('0' + ignore_count);
            main_puts("): ");
            for (i = 0; i < ignore_count; i++) {
                if (i > 0) {
                    main_putc(',');
                    main_putc(' ');
                }
                main_puts(ignore_list[i]);
            }
            main_newline();
        }
        goto done;
    }

    if (p[0] == '-') {
        p++;
        p = skip_spaces(p);
        if (!*p) {
            ui_usage("ignore -nick to unignore");
            goto done;
        }

        split_at_space(p);

        if (remove_ignore(p)) {
            notify2("Unignored: ", p, ATTR_MSG_SYS);
            config_dirty = 1;
        } else {
            notify2("Not in ignore list: ", p, ATTR_MSG_SYS);
        }
        goto done;
    }

    split_at_space(p);

    if (add_ignore(p)) {
        notify2("Now ignoring: ", p, ATTR_MSG_SYS);
        config_dirty = 1;
    } else if (is_ignored(p)) {
        notify2("Already ignoring: ", p, ATTR_MSG_SYS);
    } else {
        ui_err("Ignore list full");
    }

done:
    overlay_rx_release();
}

void pass_cmd_ovl(void)
{
    const char *args = (const char *)overlay_slot;
    const char *msg;

    if (!*args) {
        sys_puts_print("Server password: ", irc_pass[0] ? "(set)" : "(not set)");
        goto done;
    }

    if (st_stricmp(args, "clear") == 0 || st_stricmp(args, "none") == 0) {
        server_pass_pending = 0;
        irc_pass[0] = '\0';
        msg = "Password cleared";
    } else {
        st_copy_n(irc_pass, args, IRC_PASS_SIZE);
        server_pass_pending = 1;
        msg = "Password set";
    }

    notify(msg, ATTR_MSG_SYS);
    config_dirty = 1;

done:
    overlay_rx_release();
}

void autoaway_cmd_ovl(void)
{
    const char *args = (const char *)overlay_slot;
    const char *prefix;

    if (!*args) {
        prefix = ": ";
        goto show;
    }

    if (*args == '0' || st_stricmp(args, "off") == 0) {
        autoaway_minutes = 0;
        autoaway_counter = 0;
        autoaway_active = 0;
        sys_puts_print(S_AUTOAWAY, " disabled");
        config_dirty = 1;
        goto done;
    }

    {
        uint16_t raw = str_to_u16(args);
        if (raw < 1 || raw > 60) {
            ui_err("Range: 1-60 minutes (0=off)");
            goto done;
        }
        autoaway_minutes = (uint8_t)raw;
    }

    autoaway_counter = 0;
    config_dirty = 1;
    prefix = " set to ";
show:
    set_attr_sys();
    main_puts(S_AUTOAWAY);
    main_puts(prefix);
    if (autoaway_minutes) {
        puts_u8_nolz(autoaway_minutes);
        main_print(" min");
    } else {
        main_print(SB_OFF);
    }

done:
    overlay_rx_release();
}

void friend_cmd_ovl(void)
{
    char *args = (char *)overlay_slot;
    uint8_t i;
    char *fn;
    char *free_fn = 0;
    const char *prefix;

    if (!*args) {
        set_attr_sys();
        main_puts("Friends:");
        for (i = MAX_FRIENDS, fn = friend_nicks[0]; i != 0; i--, fn += IRC_NICK_SIZE) {
            if (*fn) { main_putc(' '); main_puts(fn); }
        }
        main_newline();
        goto done;
    }

    for (i = MAX_FRIENDS, fn = friend_nicks[0]; i != 0; i--, fn += IRC_NICK_SIZE) {
        if (*fn) {
            if (st_stricmp(fn, args) == 0) {
                *fn = '\0';
                friend_count--;
                prefix = "- ";
                goto changed;
            }
        } else if (!free_fn) {
            free_fn = fn;
        }
    }

    if (free_fn) {
        st_copy_n(free_fn, args, IRC_NICK_SIZE);
        friend_count++;
        prefix = "+ ";
        goto changed;
    }

    ui_err("Max 5 friends");
    goto done;

changed:
    set_attr_sys();
    main_puts(prefix);
    main_print(args);
    config_dirty = 1;

done:
    overlay_rx_release();
}

/* /id remains the legacy IDENTIFY shortcut; /login teaches a complete payload. */
void id_cmd_ovl(void)
{
    const char *args = (const char *)overlay_slot;
    const char *pass = nickserv_pass;
    uint8_t mode = auth_mode;

    if (*args) {
        /* The typed text is sent whole as a plain IDENTIFY. It replaces the
           stored login only when it fits: a cut copy would fail every later
           automatic identify. Otherwise the stored login stays as it was. */
        pass = args;
        auth_mode = AUTH_LEGACY;
        if (st_strlen(args) < AUTH_COMMAND_SIZE) {
            st_copy_n(nickserv_pass, args, AUTH_COMMAND_SIZE);
            mode = AUTH_LEGACY;
        }
    }
    if (!*pass || auth_mode == AUTH_PENDING) {
        ui_err("No confirmed password");
    } else {
        send_identify(pass);
        notify2("Identifying with ", nickserv_nick[0] ? (const char *)nickserv_nick : S_NICKSERV, ATTR_MSG_SYS);
    }
    if (*args && mode == AUTH_PENDING) {
        /* Too long to keep while a /login waited: the pending login is
           dropped and the one it replaced comes back, auth_mode included. */
        memcpy(nickserv_pass, auth_backup, AUTH_LOGIN_SIZE);
    } else {
        auth_mode = mode;
    }
    overlay_rx_release();
}

void reply_cmd_ovl(void)
{
    if (!last_pm_nick[0]) ui_err("No recent PM");
    else if (!overlay_slot[0]) ui_usage("reply message");
    else irc_send_privmsg(last_pm_nick, (const char *)overlay_slot);
    overlay_rx_release();
}

/* ================================================================
 * ENTRY 2 — /channels listing
 * ================================================================ */

void windows_render_ovl(void)
{
    uint8_t i, n = 0;
    uint8_t *ch = channels;

    set_attr_sys();
    main_puts("Open windows:");

    for (i = 0; i < MAX_CHANNELS; i++, ch += CH_SIZE) {
        uint8_t f = ch[CH_FLAGS_OFF];

        if (f & CH_FLAG_ACTIVE) {
            main_putc(' ');
            if (i == current_channel_idx) main_putc('*');

            main_putc((char)('0' + i));
            main_putc(':');

            if (f & CH_FLAG_MENTION) {
                set_attr_priv();
                main_putc('!');
            }
            // Slot 0 carries the query flag but is the Server window.
            if (i && (f & CH_FLAG_QUERY)) main_putc('@');
            if (f & CH_FLAG_UNREAD) main_putc('+');

            main_puts(i ? (const char *)ch : S_SERVER);

            if (f & CH_FLAG_MENTION) set_attr_sys();
            n++;
        }
    }

    if (n == 0) main_puts(" (none)");
    main_newline();
    overlay_rx_release();
}

/* ENTRY 7: validate /login and send_private() login candidates. */
void login_cmd_ovl(void)
{
    char *target = (char *)overlay_slot;
    char *text = split_at_space(target);
    char *p;
    uint8_t n;
    /* A new attempt replaces a pending one, e.g. after a mistyped password. */
    if (!text || !*target || !*text ||
        strchr("#&$*+@%~", target[0])) goto bad;

    /* One scan also avoids SDCC's stale-HL fold of consecutive strchr calls. */
    for (p = target, n = 0; *p; p++)
        if (++n >= AUTH_SERVICE_SIZE || *p == ',' || *p == ':' || *p == '|') goto bad;
    for (p = text, n = 0; *p; p++)
        if (++n >= AUTH_COMMAND_SIZE || *p == '|') goto bad;

    /* The first attempt keeps the login it replaces for a disconnect, or an
       /id too long to store, to bring back; later ones keep that copy. */
    if (auth_mode != AUTH_PENDING) memcpy(auth_backup, nickserv_pass, AUTH_LOGIN_SIZE);
    st_copy_n(nickserv_nick, target, AUTH_SERVICE_SIZE);
    st_copy_n(nickserv_pass, text, AUTH_COMMAND_SIZE);
    auth_mode = AUTH_PENDING;
    autojoin_defer_flags |= AUTOJOIN_IDENT_SENT;
    if (autojoin) autojoin_defer_flags |= AUTOJOIN_IDENT_WAIT;
#ifdef SPECTALK_SPECTRANEXT
    {
        char cmd[8];
        st_copy_n(cmd, "PRIVMSG", sizeof(cmd));
        irc_send_cmd2(cmd, nickserv_nick, nickserv_pass);
    }
#else
    irc_send_cmd2("PRIVMSG", nickserv_nick, nickserv_pass);
#endif
    notify("Waiting for login confirmation", ATTR_MSG_SYS);
    goto done;
bad:
    ui_usage("login service command [arguments]");
done:
    overlay_rx_release();
}

#ifdef SPECTALK_NEXT
#define MAIN_END 19
#define KEY_BREAK 3
#define BUFFER_PRESSURE_THRESHOLD (RING_BUFFER_SIZE * 3 / 4)
#define BUFFER_CRITICAL_MARGIN 128
#define POST_CANCEL_QUIET_FRAMES 100
#define HELP_TIMEOUT_FRAMES 4500

/* ENTRY 8: native Next pagination pause offloaded from resident code. */
void pagination_pause_ovl(void)
{
    uint8_t key;
    uint16_t backlog;
    uint8_t prev_pressure;
    uint8_t ui_throttle = 1;
    uint16_t idle = 0;

    notif_center("- MORE: ANY KEY | BREAK: CANCEL -", ATTR_MSG_SYS);

    while (in_inkey() != 0) { frame_wait(); uart_drain_to_buffer(); }
    while ((key = in_inkey()) == 0) {
        frame_wait();
        /* Unattended, the prompt answers no PING: end it as BREAK does. */
        if (++idle >= HELP_TIMEOUT_FRAMES) { key = KEY_BREAK; break; }
        uart_drain_to_buffer();

        prev_pressure = buffer_pressure;
        backlog = (rb_head - rb_tail) & RING_BUFFER_MASK;
        buffer_pressure = (backlog > BUFFER_PRESSURE_THRESHOLD) ? 1 : 0;

        if (backlog > (RING_BUFFER_SIZE - BUFFER_CRITICAL_MARGIN)) {
            search_data_lost = 1;
            rb_tail = rb_head;
            rx_pos = 0;
            rx_overflow = 1;
            buffer_pressure = 0;
        }

        if (buffer_pressure != prev_pressure) {
            if (buffer_pressure == 0 || --ui_throttle == 0) {
                ui_throttle = 8;
                draw_status_bar_real();
            }
        } else {
            ui_throttle = 1;
        }
    }
    while (in_inkey() != 0) { frame_wait(); uart_drain_to_buffer(); }

    if (buffer_pressure) {
        buffer_pressure = 0;
        draw_status_bar_real();
    }

    /* Lines dropped unread may have held a server PING: answer it unasked
       (the sender does nothing offline). */
    if (key == KEY_BREAK || search_data_lost) irc_send_cmd2("PONG", irc_server, 0);

    if (key == KEY_BREAK) {
        notif_clear();
        pagination_cancel_line(search_data_lost ? "Cancelled (incomplete)" : S_CANCELLED);
        main_line = MAIN_END;
        main_col = 64;
        flush_all_rx_buffers();
        cancel_search_state();
        post_cancel_quiet = POST_CANCEL_QUIET_FRAMES;
        return;
    }

    notif_clear();
    clear_main();
    pagination_lines = 0;
}
#endif
