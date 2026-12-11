/* Cold local settings, in SPCTLK3 on cartridge and SPCTLK10 on other targets. */

#include "overlay_api.h"
#include "../src/font_load.c"

static const char * const opt_names[3] = { "off", "on", "smart" };
static const char * const opt_out[3] = { SB_OFF, SB_ON, "smart" };

static uint8_t opt_parse(const char *args, uint8_t max) __z88dk_callee
{
    uint8_t v;
    for (v = 0; v <= max; v++) {
        if (args[0] == (char)('0' + v) || st_stricmp(args, opt_names[v]) == 0) return v;
    }
    return 0xFF;
}

static uint8_t set_or_toggle_flag_ovl(uint8_t *flag, const char *label, const char *args) __z88dk_callee
{
    if (*args) {
        uint8_t v = opt_parse(args, 1);
        if (v > 1) { ui_usage("on|off"); return 0; }
        *flag = v;
    } else {
        *flag = !*flag;
    }
    sys_puts_print(label, opt_out[*flag]);
    config_dirty = 1;
    return 1;
}

typedef struct {
    uint8_t *ptr;
    const char *label;
} FlagDef;

void local_setting_cmd_ovl(void)
{
    uint8_t id = overlay_slot[0];
    const char *args = (const char *)overlay_slot + 1;

    static const FlagDef flags[] = {
        { &beep_enabled, "Beep: " },
        { &keyclick_enabled, "Click: " },
        { &nick_color_mode, "Nick color: " },
        { &show_traffic, "Show traffic: " },
        { &notif_enabled, "Notifications: " },
        { 0, 0 },
        { &autoconnect, "Autoconnect: " },
        { &autojoin, "Autojoin: " },
        { &show_channel_separators, "Divider: " },
        { &count_sync_enabled, "Count sync: " }
    };

    if (id == 5) {
        if (*args) {
            uint8_t v = opt_parse(args, 2);
            if (v > 2) { ui_usage("off|on|smart"); goto done; }
            show_timestamps = v;
        } else {
            if (++show_timestamps > 2) show_timestamps = 0;
        }
        if (show_timestamps == 2) {
            last_ts_hour = 0xFF;
            last_ts_minute = 0xFF;
        }
        sys_puts_print("Timestamps: ", opt_out[show_timestamps]);
        config_dirty = 1;
    } else if (id == 10) {
        uint8_t alt = !st_stricmp(args, FONT_NAME_ALT);
        if (!alt && st_stricmp(args, FONT_NAME_DEF)) {
            ui_usage("!font " FONT_NAME_DEF "|" FONT_NAME_ALT);
            goto done;
        }
        if (alt != font_alt) {
            /* overlay_slot holds args, already parsed; the resident cmd_font()
             * repaints the fixed rows when font_alt changes. */
            uint8_t loaded = font_load(alt ? FONT_ALT_OFFSET : 0, overlay_slot);
            input_cache_invalidate();
            if (!loaded) { ui_err("Cannot read font"); goto done; }
            font_alt = alt;
            config_dirty = 1;
            clear_main();
        }
        sys_puts_print("Font: ", alt ? FONT_NAME_ALT : FONT_NAME_DEF);
    } else if (id <= 9) {
        if (!set_or_toggle_flag_ovl(flags[id].ptr, flags[id].label, args)) goto done;
        if ((uint8_t)(id - 6) < 2) bookmark_active_slot = 0;
        if (id == 6 && !autoconnect) {
            autojoin = 0;
            autojoin_channels[0] = 0;
            search_pattern[0] = 0;
        } else if (id == 7) {
            if (autojoin) {
                autoconnect = 1;
            }
        } else if (id == 8 && !show_channel_separators) {
            channel_context_next_row = 0;
            channel_context_pending = 0;
        } else if (id == 9 && !count_sync_enabled) {
            count_sync_idle_frames = 0;
            count_sync_quits = 0;
        }
    }

done:
    overlay_rx_release();
}

