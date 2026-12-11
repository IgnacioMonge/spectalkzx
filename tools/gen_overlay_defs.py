#!/usr/bin/env python3
"""
Generate overlay_defs.asm from the resident binary's .map file.
Provides PUBLIC+DEFC symbols so the overlay C code (compiled separately)
can link against resident functions and variables.

Usage: python gen_overlay_defs.py SpecTalkZX.map > build/overlay_defs.asm
"""

import re
import sys

# --- Minimal ABI surface for overlay C code ---

REQUIRED_FUNCTIONS = [
    # ABI wrappers
    "_overlay_header",
    "_overlay_exec",
    # Rendering
    "_print_str64",
    "_ikkle_draw",
    "_print_char64",
    "_print_big_str",
    "_clear_line",
    "_clear_zone",
    "_clear_main",
    "_compute_screen_base",
    "ikkle_blit_de_hl",
    "_compute_attr_base",
    "_notif_center",
    "_input_cache_invalidate",
    # String/number utilities
    "_st_strlen",
    "_st_stricmp",
    "_st_copy_n",
    "_fast_u8_to_str",
    "_format_hhmm",
    # esxDOS
    "_esx_fopen",
    "_esx_fopen_update",
    "_inbox_read",
    "_inbox_reset",
    "_esx_fread",
    "_esx_fwrite",
    "_esx_fcreate",
    "_esx_fclose",
    "_esx_fseek_set",
    # Input / frame sync used by overlays
    "_frame_wait",
    "_draw_status_bar",
    "_pagination_cancel_line",
    "_refresh_other_channel_activity",
    "uartRead",
    # Screen output (for save status messages and cold local commands)
    "_main_putc",
    "_main_puts",
    "_main_newline",
    "_main_print",
    "_main_print_time_prefix",
    "_set_attr_sys",
    "_set_attr_priv",
    "_set_nick_color",
    "_sys_puts",
    "_sys_puts_print",
    "_notify",
    "_notify2",
    "_ui_err",
    "_ui_usage",
    "_send_identify",
    "_irc_send_cmd2",
    "_irc_send_privmsg",
    "_last_pm_nick",
    "_irc_is_away",
    "_away_message",
    "_S_AWAY_CMD",
    "_reset_rx_state",
    "_overlay_rx_release",
    "_skip_spaces",
    "_split_at_space",
    "_add_ignore",
    "stcn_loop",
    "_is_ignored",
    "_str_to_u16",
    "_u16_to_dec",
    "_puts_u8_nolz",
    "_switcher_rebuild_map",
    "_switcher_close",
    # SDCC runtime (called implicitly by compiled C)
    "___sdcc_enter_ix",
    "____sdcc_2_copy_src_mhl_dst_deix",
]

REQUIRED_VARIABLES = [
    # Pane state and renderer symbols exported to overlays (SPCTLK1 recolours timestamps).
    "_pane_split",
    "_pane_x0",
    "_pane_w",
    "_pane_win",
    "_pane_focus",
    "_pane_cur",
    "_pane_req",
    "_channel_count",
    "_nav_history",
    "_nav_hist_ptr",
    "_cur_chan_ptr",
    "_deferred_wrap_active",
    "_force_status_redraw",
    "_pane_restore",
    "_pane_reset",
    "_pane_show",
    "_split_layout",
    "_split_row3",
    "_deferred_wrap_step",
    # esxDOS state
    "_esx_handle",
    "_esx_buf",
    "_esx_count",
    "_esx_result",
    "_inbox",
    "_inbox_flags",
    "_inbox_sel",
    "_srvlog",
    # Overlay state
    "_overlay_mode",
    "_help_page",
    "_config_dirty",
    "_notif_enabled",
    "_status_bar_dirty",
    "_bookmark_sel",
    "_bookmark_active_slot",
    "_bookmark_rows",
    # Buffers
    "_ring_buffer",
    "_overlay_slot",
    "_rx_last_len",
    "_rx_overflow",
    # Theme / print cursor
    "_theme_attrs",
    "_theme_raw",
    "_font64_packed",
    "_draw_alto_stripes",
    "_g_ps64_y",
    "_g_ps64_col",
    "_print_str64_char",
    "_ikkle_packed",
    # Connection state + channels (for status overlay)
    "_connection_state",
    "_channels",
    "_network_name",
    "_ping_latency",
    "_uptime_minutes",
    # Shared strings
    "_S_APPDESC",
    "_S_APPNAME",
    "_S_AUTOAWAY",
    "_S_SERVER",
    "_S_NICKSERV",
    "_SB_OFF",
    "_SB_ON",
    "_K_NICK",
    "_K_SERVER",
    "_K_PASS",
    "_K_NKPASS",
    "_K_AUTOAWAY",
    "_K_CFG_PRI",
    "_K_CFG_ALT",
    "_K_TZ",
    "_S_ANYKEY",
    # Config variables (read-only from overlay)
    "_irc_nick",
    "_irc_server",
    "_irc_port",
    "_irc_pass",
    "_server_pass_pending",
    "_nickserv_pass",
    "_nickserv_nick",
    "_autojoin_defer_flags",
    "_auth_mode",
    "_auth_profile",
    "_auth_backup",
    "_has_esxdos",
    "_K_AUTHCMD",
    "_K_BOOKMARK",
    "_K_NICKSERV",
    "_current_theme",
    "_current_channel_idx",
    "_beep_enabled",
    "_keyclick_enabled",
    "_nick_color_mode",
    "_show_traffic",
    "_show_channel_separators",
    "_count_sync_enabled",
    "_count_sync_idle_frames",
    "_count_sync_quits",
    "_font_alt",
    "_channel_context_next_row",
    "_channel_context_pending",
    "_show_timestamps",
    "_autoconnect",
    "_autojoin",
    "_autoaway_minutes",
    "_autoaway_counter",
    "_autoaway_active",
    "_sntp_tz",
    "_sntp_tz_last",
    "_sntp_init_sent",
    "_sntp_waiting",
    "_sntp_queried",
    "_time_hour",
    "_time_minute",
    "_time_second",
    "_last_ts_hour",
    "_last_ts_minute",
    "_last_frames_lo",
    "_tick_accum",
    "_search_pattern",
    "_sw_sel",
    "_sw_first",
    "_sw_count",
    "_sw_dirty",
    "_autojoin_channels",
    "_friend_nicks",
    "_friend_count",
    "_ignore_list",
    "_ignore_count",
]

OPTIONAL_TARGET_SYMBOLS = [
    # Command-table DAT block that SPCTLK8 entry 5 copies to bank 13 (Classic).
    "_cmd_dat_base",
    "_cmd_dat_chunks",
    # Resident helpers that src/spectalk_copt.rul substitutes into overlay code.
    "_a_sext_mul32",
    "_channel_flags_ptr",
    "_channel_name_ptr",
    "_check_status",
    "_check_status_irc",
    "_err_print",
    "_err_puts",
    "_hl_mul32",
    "_irc_param",
    "_irc_param_1",
    "_irc_param_2",
    "_join_puts",
    "_l_channel_flags_ptr",
    "_l_mul32",
    "_ld_hl_ix4",
    "_ld_hl_ix6",
    "_ld_hl_ixm2",
    "_leave_ix",
    "_main_putc_space",
    "_net_privmsg",
    "_net_send_string",
    "_net_sp_colon",
    "_priv_print",
    "_priv_puts",
    "_puts_colon_sp",
    "_redraw_input_full",
    # Split helpers that stay resident for the controls in SPCTLK10 (Spectranext).
    "_pane_select_current",
    "split_next",
    "split_slot_ptr",
    "_restore_input",
    "_rx_pos_reset",
    "_set_attr_err",
    "_set_attr_join",
    "_set_attr_nick",
    "_set_sbd",
    "_set_config_dirty",
    "_cmp_rx_last_len_de",
    "_tst_pkt_txt",
    "_dws_pkt_txt",
    "_tst_ixm1",
    "_tst_ixm2",
    "_tst_pag_act",
    "_tst_ovl_mode",
    "_st_copy_n_cleanup",
    "_st_hl_ix4",
    "_st_hl_ixm2",
    "_st_stristr",
    "_sys_print",
    "_ovl_bank_ok",
    "_dmc_bank_ok",
    "_dmc_wire_init",
    "_S_128K",
    "_pending_theme",
    "ovl_bank_fetch",
    "ovl_bank_store",
    "ovl_bank_slot",
    "_dmc_extended",
    "dmc_claim_range",
    "dmc_extended_init",
    "dmc_partial_map",
    "dmc_copy",
    "pre_spin",
    "pre_dots",
    "_dat_ram",
    "_dat_len",
    "_ovl_keep",
    "_classic_rtc_mask",
    "_rtc_seconds",
    "_rtc_diag_wall",
    "_rtc_diag_faults",
    "_draw_clock",
    "_uart_send_string",
    "_rx_line",
    "_inbox_open",
    "_inbox_close",
    "_inbox_ram_init",
    "_srvlog_page",
    "_cat_page",
    "_inbox_target",
    "_inbox_write",
    "_inbox_error",
    "_pkt_txt",
    "_pkt_usr",
    "_is_ctcp_action_tail",
    "_spxn_rom_error",
    # Resident adapter entries of overlay/xfs_write_ovl.asm (SPCTLK4).
    "_spxn_rom_error_clear",
    "_spxn_rom_error_set",
    "xfs_mkdir_selected",
    "xfs_open_selected",
    "xfs_opendir_selected",
    "xfs_select_slot0",
    # ... and of overlay/xfs_unlink_ovl.asm (SPCTLK4, SPCTLK8).
    "xfs_prime_mount",
    "_uart_tx_failed",
    "_next_uart_status",
    "_next_uart_gap",
    "_dat_open",
    "_dat_fread",
    "_dat_fseek_set",
    "_next_rtc_drvapi",
    "_next_rtc_getdate",
    "_spxn_resolve",
    "_spxn_rom_hlcall",
    "_spxn_rom_ixcall",
    "_spxn_rom_detect",
    "_spxn_regs",
    "_esx_funlink",
    "_esx_frename",
    "_esx_freplace",
    "_esx_commit",
    "_spxn_overlay_page",
    "_spxn_page_ready",
    "_spxn_overlay_len",
    "_next_ind_on",
    "_next_ind_hide",
    "____sdcc_4_push_hlix",
    "_classic_clock_init",
    "_main_hline",
    "_ui_sys",
    "_main_puts2",
    "_current_attr",
    "_notif_clear",
    "_in_inkey",
    "_uart_drain_to_buffer",
    "_draw_status_bar_real",
    "_flush_all_rx_buffers",
    "_cancel_search_state",
    "_rb_head",
    "_rb_tail",
    "_rx_pos",
    "_buffer_pressure",
    "_search_data_lost",
    "_main_line",
    "_main_col",
    "_post_cancel_quiet",
    "_pagination_lines",
    "_pagination_active",
    "_S_CANCELLED",
    "_ay_uart_init",
    "_next_uart_flow_supported",
    "_next_uart_flow_enable",
    "_next_uart_flow_disable",
    "_uart_send_line",
    "_frame_wait_drain",
    "_try_read_line_nodrain",
    "_wait_drain",
    "_closed_reported",
    "_S_OK",
    "_S_AT_CMD",
    "_S_AT_CIPMODE0",
    "_S_AT_CIPCLOSE",
    "_S_AT_CIPSERVER0",
    "_S_AT_CIPMUX0",
]

# Raw strings the !about title draws, with the constant that follows each in
# src/spectalk.c. Length = gap to that neighbour, so a reorder fails here.
TITLE_STRINGS = (
    ("_S_APPNAME", ("_S_APPSHORT",)),
    ("_S_APPDESC", ("_S_128K", "_S_COPYRIGHT", "_SB_COPYRIGHT", "_S_PRIVMSG", "_S_MAXWIN")),
    ("_S_128K", ("_S_COPYRIGHT", "_SB_COPYRIGHT", "_S_PRIVMSG")),
)


ADDRESSES = set()  # values of linked (addr) symbols; constants never end a string


def parse_map(map_path):
    """Extract symbol addresses from .map file."""
    symbols = {}
    with open(map_path, "r", errors="replace") as f:
        for line in f:
            m = re.match(r"(\w+)\s+=\s+\$([0-9A-Fa-f]+)\s+;( addr,)?", line)
            if m:
                symbols[m.group(1)] = int(m.group(2), 16)
                if m.group(3):
                    ADDRESSES.add(symbols[m.group(1)])
    return symbols


def main():
    if len(sys.argv) < 2:
        print("Usage: gen_overlay_defs.py <map_file>", file=sys.stderr)
        sys.exit(1)

    symbols = parse_map(sys.argv[1])

    print(";; AUTO-GENERATED by gen_overlay_defs.py -- DO NOT EDIT")
    print(";; Resident binary symbols for overlay linking (PUBLIC + DEFC)")
    print()

    missing = []
    required = REQUIRED_FUNCTIONS + REQUIRED_VARIABLES
    if "ovl_bank_len" in symbols:
        required = [name for name in required if name not in ("_K_CFG_PRI", "_K_CFG_ALT")]
        required.append("fast_fill_32")
    if "_spxn_overlay_page" in symbols:
        # asm/spxn_xfs_resident.asm leaves out the XFS entries nothing calls
        # and the write entry that SPCTLK4 links itself.
        required = [name for name in required
                    if name not in ("_cfg_apply", "uartRead", "_esx_fopen_update",
                                    "_esx_fcreate", "_esx_fwrite")]
        required.append("_inbox_position")
    else:
        required += ["_inbox_offset", "_inbox_seek"]
    if "_next_overlay_active" in symbols:
        required = [name for name in required
                    if name not in ("_esx_fopen_update", "_esx_fseek_set")]
    for name in required:
        if name in symbols:
            print(f"PUBLIC {name}")
            print(f"DEFC {name} = ${symbols[name]:04X}")
        else:
            missing.append(name)
            print(f";; WARNING: {name} not found in .map!")

    for name in OPTIONAL_TARGET_SYMBOLS:
        if name in symbols:
            print(f"PUBLIC {name}")
            print(f"DEFC {name} = ${symbols[name]:04X}")

    if "ovl_bank_len" in symbols:
        # Startup-only atlas id 8's second byte in ovl_bank_len retains the wire cache ready marker.
        print("PUBLIC _wire_bank_ready")
        print(f"DEFC _wire_bank_ready = ${symbols['ovl_bank_len'] + 8 * 2 + 1:04X}")

    for name, neighbours in TITLE_STRINGS:
        if name not in symbols:
            continue
        start = symbols[name]
        end = min(a for a in ADDRESSES if a > start)
        if not any(symbols.get(n) == end for n in neighbours):
            missing.append(f"{name}_LEN (next symbol is not {'/'.join(neighbours)})")
            continue
        print(f"PUBLIC {name[1:]}_LEN")
        print(f"DEFC {name[1:]}_LEN = {end - start - 1}")

    if missing:
        print(f"\n;; MISSING SYMBOLS: {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
