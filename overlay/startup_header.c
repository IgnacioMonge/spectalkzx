#include "overlay_api.h"
extern const char S_APPNAME[];
static const char startup_copyright[] = "(C) 2026 M. Ignacio Monge Garcia";

void startup_header_ovl(void)
{
    set_attr_sys();
    main_print(S_APPNAME);
#ifdef SPECTALK_CLASSIC128
    if (ovl_bank_ok) { main_puts(S_APPDESC); main_print(S_128K); }
    else
#endif
    main_print(S_APPDESC);
    main_print(startup_copyright);
    main_hline();
}
