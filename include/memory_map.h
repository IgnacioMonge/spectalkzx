/*
 * memory_map.h - fixed addresses, banks and pages of every target.
 * Mirrors include/memory_map.inc (tools/test_memory_map.py checks both);
 * see docs/memory_map.md. Hexadecimal values stay 0x-prefixed so they
 * expand unchanged inside __asm blocks.
 */
#ifndef MEMORY_MAP_H
#define MEMORY_MAP_H

/* Common main RAM */
#define MM_RING_BASE        0xF500
#define MM_RING_SIZE        0x0800
#define MM_IGNORE_BASE      0xFD00
#define MM_USER_MODE        0xFD50
#define MM_LINE_BUFFER      0x5CB6
#define MM_CLASSIC_ROW_CACHE 0x5DB6
#define MM_TEMP_INPUT       0x5D36
#define MM_OVL_BOUNCE       0x5B80
#define MM_SPCTLK9_BASE     0x4000
#define MM_INBOX_SIZE       845
#define MM_SRVLOG_SEL       4

/* Classic 128K */
#define MM_128_PORT_NORMAL  0x10
#define MM_128_PORT_OVL     0x14
#define MM_128_PORT_DATA    0x16
#define MM_128_PORT_DAT0    0x11
#define MM_128_PORT_DAT1    0x13
#define MM_128_PORT_DAT2    0x17
#define MM_128_SLOT_HI      0xC0
#define MM_128_INBOX_HI     0xC0
#define MM_128_SRVLOG_HI    0xC4
#define MM_128_EARTH_HI     0xD0

/* Classic 48K divMMC */
#define MM_DMC_PORT_ESX      0x83
#define MM_DMC_PORT_WIRE_STD 0x85
#define MM_DMC_PORT_ALIAS7   0x87
#define MM_DMC_PORT_OVL11    0x8A
#define MM_DMC_PORT_OVL_A   0x8B
#define MM_DMC_PORT_OVL_B   0x8E
#define MM_DMC_PORT_DATA    0x8F
#define MM_DMC_PORT_EARTH   0x8C
#define MM_DMC_PORT_DAT     0x90
#define MM_DMC_PORT_WIRE    0x9B
#define MM_DMC_WINDOW_HI    0x20
#define MM_DMC_INBOX_HI     0x38
#define MM_DMC_PORT_SRVLOG  0x8B
#define MM_DMC_EARTH_HI     0x20
#define MM_DMC_SIG_ADDR     0x3DE0
#define MM_DMC_SIG0         0x4249
#define MM_DMC_SIG1         0x5A58
#define MM_DMC_RESERVED     0x3DF0
#define MM_DMC_NMI_BANK     0x3DF9
#define MM_SYSVAR_A         0x5C0B
#define MM_SYSVAR_A_SIZE    47
#define MM_SYSVAR_B         0x5C7B
#define MM_SYSVAR_B_SIZE    53
#define MM_DMC_PORT_CAT     0x8E
#define MM_DMC_CAT_HI       0x38
#define MM_DMC_CAT_DAT      0x0200
#define MM_DMC_CAT_SIZE     0x05B8
#define MM_DMC_PORT_CMD     0x8D
#define MM_DMC_CMD_HI       0x38

/* Native Next */
#define MM_NEXT_MMU0_REG    0x50
#define MM_NEXT_MMU1_REG    0x51
#define MM_NEXT_MMU2_REG    0x52
#define MM_NEXT_OVL_PAGE    16
#define MM_NEXT_OVL_PAGE_HI 82
#define MM_NEXT_DAT_PAGE    24
#define MM_NEXT_EARTH_PAGE  28
#define MM_NEXT_EARTH_TABLE_PAGE 30
#define MM_NEXT_WIRE_PAGE   53
#define MM_NEXT_WIRE_TABLE  800
#define MM_NEXT_WIRE_BUFFER 0x5900
#define MM_NEXT_BANNER_BANK 30
#define MM_NEXT_EARTH_BUFFER_PAGE 75
#define MM_NEXT_STARFIELD_BANK 38
#define MM_NEXT_INBOX_PAGE  84
#define MM_NEXT_SRVLOG_HI   0x28

/* Spectranext */
#define MM_SPXN_PAGE_B      0x2000
#define MM_SPXN_PAGE_SIZE   0x1000
#define MM_SPXN_INBOX_BUF   0x2C00
#define MM_SPXN_SRVLOG_BUF  0x2000
#define MM_SPXN_CAT_DAT     0x0200
#define MM_SPXN_CAT_SIZE    0x0800
#define MM_SPXN_CAT_HI      0x22

#endif
