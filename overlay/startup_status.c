#include "overlay_api.h"
void startup_status_ovl(void)
{
    uint8_t startup_flags = overlay_slot[0];
    set_attr_sys();
    main_hline();
    main_print("Type !help, !about or !changelog for more info");

    // Autoconnect only if ALL conditions are met
    if (startup_flags) {
        main_puts("Config loaded.");
        if (irc_server[0]) {
            if (startup_flags == 2) {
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

}
