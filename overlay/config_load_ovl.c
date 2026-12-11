#include "overlay_api.h"
#define TZ_RTC 127
#include "../src/config_apply.c"
#include "../src/config_load.c"

#ifdef SPECTALK_NEXT
void next_startup_msg_ovl(void)
{
    uint8_t cfg_ok = overlay_slot[0];
    uint8_t can_autoconnect;

    set_attr_priv();
    main_puts("Checking connection...");

    if (connection_state < STATE_WIFI_OK) {
        main_putc(' '); set_attr_err(); main_puts("NO WIFI"); main_newline();
        ui_sys("Connect to WiFi first or try !init");
    } else {
        main_newline();
        classic_clock_init();
    }

    set_attr_sys();
    main_hline();
    main_print("Type !help, !about or !changelog for more info");

    can_autoconnect = autoconnect && cfg_ok && irc_server[0]
                      && irc_nick[0]
                      && connection_state >= STATE_WIFI_OK;

    if (cfg_ok) {
        main_puts("Config loaded.");
        if (irc_server[0]) {
            if (can_autoconnect) {
                main_puts(" Autoconnecting");
                main_puts2(" as ", irc_nick);
                main_putc(' '); main_puts("...");
            } else if (!autoconnect) {
                main_puts(" /server to connect");
                if (irc_nick[0]) { main_puts2(" as ", irc_nick); }
            }
        }
        main_newline();
    } else {
        main_print("Tip: /nick Name then /server host");
    }
    main_newline();

    current_attr = theme_attrs[TATTR_MAIN_BG];
    overlay_slot[0] = can_autoconnect;
}
#endif
