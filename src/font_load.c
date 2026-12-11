/* Shared by the startup config load and the !font command. */

#include <string.h>

#define FONT_SIZE 309  /* 103 glyphs (32..134) x 3 bytes, the startup font's layout */

/* Install a DAT font only after a complete read; otherwise keep the current one. */
static uint8_t font_load(uint16_t offset, uint8_t *scratch)
{
    uint16_t i;

    data_open();
#ifndef SPECTALK_NEXT
    if (!esx_handle) return 0;
#endif
    esx_result = 0;
    if (data_fseek_set(offset)) {
        esx_buf = (uint16_t)scratch;
        esx_count = FONT_SIZE;
        data_fread();
    }
    i = esx_result;
    data_close();
    if (i != FONT_SIZE) return 0;
    memcpy(font64_packed, scratch, FONT_SIZE);
    return 1;
}
