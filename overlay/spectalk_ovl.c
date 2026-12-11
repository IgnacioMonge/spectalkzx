/*
 * spectalk_ovl.c — Help overlay (SPCTLK1.OVL)
 * Compiled separately; Classic executes it from ring_buffer and Spectranext
 * from cartridge Page B.
 * overlay_slot (512B, aliased to rx_line) available as scratch data buffer.
 *
 * Entry 0: help_render_ovl
 * Entry 1: banner_render_ovl
 *
 * Strings are plain text (not BPE) — stored in OVL on SD, not in TAP.
 * Supports arbitrary help text length via multi-segment reading (512B each).
 */

#include "overlay_api.h"
#include <string.h>
#include "../build/help_index.h"

extern void overlay_rx_release(void);
extern uint8_t pane_split;

#ifdef __SDCC
#define ST_NAKED __naked
#else
#define ST_NAKED
#endif

#ifdef SPECTALK_NEXT
#include "../include/memory_map.h"
#include "../build/next_banner_palette.h"
#include "../build/next_indicator.h"

__sfr __banked __at 0x243B ovl_nr_select;
__sfr __banked __at 0x253B ovl_nr_data;
__sfr __banked __at 0x123B ovl_l2_port;
__sfr __banked __at 0x303B ovl_sprite_slot;
__sfr __at 0x57 ovl_sprite_attr;
__sfr __at 0x5B ovl_sprite_pattern;

extern uint8_t next_ind_on;
extern void next_ind_hide(void);

static void ovl_nr(uint8_t reg, uint8_t value)
{
    ovl_nr_select = reg;
    ovl_nr_data = value;
}

static uint8_t ovl_nr_read(uint8_t reg)
{
    ovl_nr_select = reg;
    return ovl_nr_data;
}

/* Next-theme (theme 1) banner: Layer 2 640x256x4 over ULA rows 0..1 and the
 * line-16 separator. The NEX packer stores the pixels in banks
 * MM_NEXT_BANNER_BANK..+4 (tools/next_banner.py). A Copper list switches the
 * Layer 2 palette offset for the line-16 rainbow separator; it
 * writes only NextREG $70, so palette uploads need no raster sync. The status
 * indicator becomes a shaded sprite (tools/next_indicator.py) written by the
 * resident next_ind_draw. ABOUT saves and restores every register written
 * here, only uploads the second Layer 2 and sprite palettes, uses no sprite
 * pattern above 121 and rewrites only the Copper tail, so the banner and
 * indicator return when ABOUT closes. Native Next overlays run under the
 * mainline DI contract (next_overlay_begin), so no ISR can reselect NextREG
 * between select/data; __critical would pull SDCC runtime helpers the overlay
 * link does not provide. */
static const uint8_t next_l2_init[] = {
    0x12, MM_NEXT_BANNER_BANK,
    0x70, 0x20,                 /* 640x256x4, palette offset 0 */
    0x16, 0,
    0x71, 0,
    0x17, 0,
    0x1C, 1,                    /* reset only the Layer 2 clip index */
    0x18, NEXT_BANNER_CLIP_X1,
    0x18, NEXT_BANNER_CLIP_X2,
    0x18, NEXT_BANNER_CLIP_Y1,
    0x18, NEXT_BANNER_CLIP_Y2,
};

static void next_banner_l2(uint8_t on)
{
    uint8_t i, j;
    uint8_t saved;
    const uint8_t *p;

    ovl_nr(0x62, 0);                    /* stop the Copper */
    ovl_l2_port = 0;                    /* hidden; no CPU write mapping */
    /* ULA paper 1: transparent for the Next-theme input glass (the Copper
     * paints fallback colour $4A behind it), default blue otherwise. */
    saved = ovl_nr_read(0x43);
    ovl_nr(0x43, saved & 0x0B);         /* write first ULA palette */
    ovl_nr(0x40, 17);
    ovl_nr(0x41, on ? 0xE3 : 0x02);
    ovl_nr(0x43, saved);
    if (!on) {
        next_ind_hide();
        return;
    }
    p = next_l2_init;
    for (i = 0; i < sizeof(next_l2_init) / 2; i++) {
        ovl_nr_select = *p++;
        ovl_nr_data = *p++;
    }
    saved = ovl_nr_read(0x43);
    ovl_nr(0x43, (saved & 0x0B) | 0x10); /* write first Layer 2 palette */
    ovl_nr(0x40, 0);
    ovl_nr_select = 0x44;               /* 9-bit pairs, index auto-increments */
    for (i = 0; i < sizeof(next_banner_palette); i++)
        ovl_nr_data = next_banner_palette[i];
    ovl_nr(0x43, (saved & 0x0B) | 0x20); /* write first sprite palette */
    p = next_ind_palette;
    for (i = NEXT_IND_PAL_FIRST; i != NEXT_IND_PAL_FIRST + NEXT_IND_PAL_COUNT * NEXT_IND_PAL_STRIDE;
         i += NEXT_IND_PAL_STRIDE) {
        ovl_nr(0x40, i);                /* offset = status ink */
        ovl_nr_select = 0x44;
        for (j = 0; j < 32; j++) ovl_nr_data = *p++;
    }
    ovl_nr(0x43, saved & 0xF3);         /* restore selection; first L2 and sprite palettes */
    ovl_sprite_slot = NEXT_IND_PATTERN_SLOT;
    p = next_ind_patterns;
    for (i = 0; i < NEXT_IND_SHAPE_COUNT; i++) {
        for (j = 0; j < 128; j++)
            ovl_sprite_pattern = (j & 0x44) ? 0 : *p++;
    }
    ovl_sprite_slot = 0;                /* hide sprites the NEX loader may leave */
    i = 0;
    do {
        ovl_sprite_attr = 0;
        ovl_sprite_attr = 0;
    } while (--i);
    ovl_nr(0x4B, 0);                    /* 4-bit sprite index 0 is transparent */
    ovl_nr(0x15, (ovl_nr_read(0x15) & 0xE3) | 1); /* S L U, sprites visible */
    ovl_nr(0x61, 0);
    ovl_nr_select = 0x60;               /* Copper bytes from index 0 */
    for (i = 0; i < sizeof(next_copper); i++)
        ovl_nr_data = next_copper[i];
    ovl_nr(0x62, 0xC0);                 /* run, restarting every frame */
    ovl_l2_port = 0x02;                 /* visible */
    next_ind_on = 1;                    /* the status redraw writes the sprite */
}
#endif

static uint8_t *ovl_p;
static uint8_t *ovl_s;
static uint8_t cur_seg;     /* currently loaded segment */
static uint16_t help_extent;

#define SEGMENT_SIZE 512
#define MAX_SEGS     4      /* up to 2048B of help text */

static const char s_hnot[] = "ANY KEY: NEXT / BREAK: EXIT";

/* Read help text segment N from SPECTALK.DAT into overlay_slot.
 * Keep the usable fresh extent, or zero on EOF/error. */
static void help_load_segment(uint8_t segment)
{
    data_open();
#ifndef SPECTALK_NEXT
    if (!esx_handle) goto help_io_fail;
#endif

    /* Seek directly to the requested 512B help segment. overlay_slot is only
     * 512B, so never use dummy F_READ skips when the help block sits deep in
     * SPECTALK.DAT. */
    esx_buf   = (uint16_t)overlay_slot;
    if (!data_fseek_set((uint16_t)(BPE_HELP_OFFSET + ((uint16_t)segment << 9)))) {
        data_close();
        goto help_io_fail;
    }

    esx_count = 512;
    data_fread();
    help_extent = esx_result;
    data_close();
    input_cache_invalidate();
    if (!help_extent) { overlay_slot[0] = 0; return; }  /* EOF — empty segment */
    if (help_extent >= SEGMENT_SIZE) help_extent = SEGMENT_SIZE - 1;
    overlay_slot[help_extent] = 0;
    cur_seg = segment;
    return;

help_io_fail:
    input_cache_invalidate();
    overlay_slot[0] = 0;
    overlay_mode = 0;
    help_extent = 0;
}

/* skip_partial removed: bpe_build.py pads help text with NUL bytes so that
 * 512-byte segment boundaries always fall on complete line endings.
 * No partial lines exist at segment starts. */

/* Try to load next segment when current one is exhausted.
 * Returns 1 if more data available, 0 if EOF. */
static uint8_t load_next_seg(void)
{
    if (cur_seg + 1 >= MAX_SEGS) return 0;
    help_load_segment(cur_seg + 1);
    if (!overlay_slot[0]) return 0;         /* EOF */
    ovl_p = overlay_slot;
    return 1;
}

static uint8_t *help_line_end(uint8_t *p) __z88dk_fastcall
{
    while (*p && *p != 10 && *p != 13) p++;
    return p;
}

void help_render_ovl(void)
{
    uint8_t r, n, c, seg, total_lines, target_line;
    uint8_t total_pages = HELP_PAGE_COUNT;
    uint16_t offset, probe_extent = 511;

    if (!HELP_PAGE_COUNT) goto help_empty;
    if (help_page >= HELP_PAGE_COUNT) help_page = 0;
    offset = help_page_offsets[help_page];
    if (offset >= HELP_TEXT_SIZE) goto help_recover;
    seg = offset >> 9;
    /* A final-extent probe also catches truncation beyond the requested page. */
    help_load_segment(HELP_LAST_SEGMENT);
    if (help_extent != HELP_LAST_EXTENT) {
        probe_extent = help_extent;
        goto help_slow;
    }
    if (seg != HELP_LAST_SEGMENT) {
        help_load_segment(seg);
        if (help_extent != 511) goto help_slow;
    }
    offset &= SEGMENT_SIZE - 1;
    ovl_p = overlay_slot + offset;
    /* A corrupt index must not start inside a line or in NUL padding. */
    if (!*ovl_p || (offset && ovl_p[-1] != 10)) goto help_recover;
    goto help_ready;

help_slow:
    r = n = total_lines = 0;
    target_line = help_page * LINES_PER_PAGE;
    ovl_s = overlay_slot;
    for (seg = 0; seg < MAX_SEGS; seg++) {
        help_load_segment(seg);
        /* Keep a transient short probe visible to the original count recovery. */
        if (seg == HELP_LAST_SEGMENT) overlay_slot[probe_extent] = 0;
        if (!overlay_slot[0]) break;
        c = total_lines;
        { uint8_t *p = overlay_slot;
          while (*p) {
              if (total_lines == target_line) {
                  r = seg;
                  ovl_s = p;
                  n = total_lines - c;
              }
              p = help_line_end(p);
              if (*p) {
                  total_lines++;
                  if (*p == 13) p++;
                  if (*p == 10) p++;
              }
          }
        }
    }
    if (!total_lines) goto help_empty;
    total_pages = 0;
    while (total_lines) {
        total_pages++;
        total_lines = total_lines > LINES_PER_PAGE ? total_lines - LINES_PER_PAGE : 0;
    }
    if (help_page >= total_pages) {
        help_page = 0;
        r = n = 0;
        ovl_s = overlay_slot;
    }
    help_load_segment(r);
    if (ovl_s < overlay_slot + help_extent) {
        ovl_p = ovl_s;
    } else {
        ovl_p = overlay_slot;
        while (n--) {
            if (!*ovl_p && !load_next_seg()) goto help_recover;
            ovl_p = help_line_end(ovl_p);
            if (*ovl_p == 13) ovl_p++;
            if (*ovl_p == 10) ovl_p++;
        }
    }
    goto help_ready;

help_recover:
    help_page = 0;
    help_load_segment(0);
    ovl_p = overlay_slot;
help_ready:

    /* Header: "Help 2/4" */
    { char title[12];
      char *t = title;
      *t++ = 'H'; *t++ = 'e'; *t++ = 'l'; *t++ = 'p'; *t++ = ' ';
      *t++ = '1' + help_page;
      *t++ = '/';
      *t++ = '0' + total_pages;
      *t = 0;
      r = overlay_header(title);
    }

    /* Phase 2: Render lines */
    for (n = LINES_PER_PAGE; n; n--, r++) {
        /* If segment exhausted mid-page, load next */
        if (!*ovl_p) {
            if (!load_next_seg()) break;
        }

        ovl_s = ovl_p;
        while ((c = *ovl_p) != 0 && c != 10 && c != 13 && c != 9)
            ovl_p++;

        *ovl_p = 0;
        if (c == 9) {
            print_str64(r, 2, (const char *)ovl_s, theme_attrs[TATTR_MSG_NICK]);
            *ovl_p = 9;
            ovl_s = ++ovl_p;
            while ((c = *ovl_p) != 0 && c != 10 && c != 13) ovl_p++;
            *ovl_p = 0;
            print_str64(r, 18, (const char *)ovl_s, theme_attrs[TATTR_MSG_CHAN]);
        } else {
            print_str64(r, 2, (const char *)ovl_s, theme_attrs[TATTR_MSG_CHAN]);
        }
        *ovl_p = c;
        if (*ovl_p == 13) ovl_p++;
        if (*ovl_p == 10) ovl_p++;
    }

    if (help_page == 0) notif_center(s_hnot, theme_attrs[TATTR_MSG_SYS]);
    overlay_rx_release();
    return;

help_empty:
    overlay_mode = 0;
}

/* ================================================================
 * ENTRY 1 — Draw banner (moved from SPCTLK2 to free space for globe)
 * Called from apply_theme() and init_screen() via overlay_exec(0,1)
 * ================================================================ */

#ifndef SPECTALK_NEXT
#include "../build/ula_banner.h"

extern void ula_banner_draw(const uint8_t *bits) __z88dk_fastcall;
extern void ula_banner_shift_caption(void);
extern void draw_badge(void);

static void ula_banner(void)
{
    ula_banner_draw(ula_banner_bits);
    ikkle_draw(0, 28, S_APPDESC, 0x07);
    /* ikkle_draw writes scanlines 2..5; the caption sits on the x-height top,
     * y=4..7, so move its 13 bytes (columns 28..53) down two scanlines. */
    ula_banner_shift_caption();
    ikkle_draw(1, 28, "VERSION " VERSION, 0x45);
#ifdef SPECTALK_CLASSIC128
    if (ovl_bank_ok) ikkle_draw(1, 28 + sizeof("VERSION " VERSION) - 1, S_128K, 0x45);
#endif
}
#endif

void banner_render_ovl(void)
{
#ifdef SPECTALK_SPECTRANEXT
    uint8_t *t = theme_raw + (current_theme - 1) * 25;
#elif !defined(SPECTALK_NEXT)
    uint8_t *t = theme_raw;
#endif
    uint8_t banner_attr = theme_attrs[0];
    uint8_t bp = (banner_attr >> 3) & 0x07;

#ifdef SPECTALK_NEXT
    /* Next theme (1): the Layer 2 lockup covers rows 0..1, also during ABOUT
     * through its Copper split. Other themes keep the ULA banner below, so
     * the Layer 2 window is hidden for them. */
    next_banner_l2(current_theme == 1);
    if (current_theme == 1) {
        clear_line(0, banner_attr | 0x40);
        clear_line(1, banner_attr & 0xBF);
    } else
#endif
    if (current_theme == THEME_ALTO) {
        clear_line(0, banner_attr);
        clear_line(1, banner_attr);
        draw_alto_stripes();
        print_big_str(0, (64 - (sizeof("SPECTALKZX " VERSION) - 1)) / 2,
                      "SPECTALKZX " VERSION, banner_attr);
    } else {
        clear_line(0, banner_attr | 0x40);
        clear_line(1, banner_attr & 0xBF);
#ifndef SPECTALK_NEXT
        if (current_theme == 1) {
            ula_banner();
        } else
#endif
        {
            print_big_str(0, 0, "SPECTALKZX " VERSION " - ", banner_attr);
            print_big_str(0, 19, S_APPDESC, banner_attr);
#ifdef SPECTALK_CLASSIC128
            /* columns 45..51; the badge starts at column 56 (cell 28) */
            if (ovl_bank_ok) print_big_str(0, 45, S_128K, banner_attr);
#endif
        }

#ifndef SPECTALK_NEXT
        /* Next themes 2..4 have no badge (t[21] = 0x40); theme 1 is Layer 2. */
        if (t[21] != 0x40) {
            uint8_t i;
            uint8_t *attrs = (uint8_t *)0x581C;
            /* BridgeZX badge: black paper, one BRIGHT ink per cell, both rows. */
            for (i = 0; i < 4; i++)
                attrs[i] = attrs[32 + i] = (t[21 + i] & 0x07) | 0x40;
            draw_badge();
        } else
#endif
        {
            print_big_str(0, bp ? 58 : 61, bp ? "_ [] X" : "<<<", banner_attr);
        }
    }
    { uint8_t i; uint8_t *p = (uint8_t *)(current_theme == THEME_ALTO ? 0x4720 : 0x4040); for (i = 0; i < 32; i++) *p++ = 0xFF; }
#ifndef SPECTALK_NEXT
    if (current_theme == 1) *(uint16_t *)0x4041 = BANNER_RULE_NOTCH;
#endif
    overlay_rx_release();
}
