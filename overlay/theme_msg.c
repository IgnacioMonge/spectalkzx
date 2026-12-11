#include "overlay_api.h"
extern void recolour_split_timestamps(void);
extern uint8_t pane_split;
#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
extern uint8_t pending_theme;
#endif
/* ================================================================
 * !theme status line (SP1 entry 2 on every target)
 * Classic reads the redraw flag from pending_theme and the ID from current_theme.
 * Next and Spectranext receive the flag and ID in search_pattern[0..1].
 * ================================================================ */

/* cmd_theme validates the one-based theme id before loading this entry. */
static const char *const theme_names[] = {
#ifdef SPECTALK_NEXT
    "Next",
#else
    "Default",
#endif
    "The Terminal", "The Commander", "Alto"
};

void theme_msg_ovl(void)
{
#if !defined(SPECTALK_NEXT) && !defined(SPECTALK_SPECTRANEXT)
    uint8_t changed = pending_theme & 1;
    uint8_t theme = current_theme;
#else
    uint8_t changed = search_pattern[0];
    uint8_t theme = (uint8_t)search_pattern[1];
#endif
    /* apply_theme already recoloured the text in both visible panes. */
    if (changed) {
        if (pane_split) recolour_split_timestamps();
        else clear_main();
    }
    sys_puts_print(changed ? "Theme set to " : "Already using ",
                   theme_names[theme - 1]);
    overlay_rx_release();
}
