#ifndef SPECTALK_INBOX_H
#define SPECTALK_INBOX_H

#define INBOX_ROWS 13
#define INBOX_COLS 64
#define INBOX_LINE_SIZE 65
#define INBOX_BYTES (INBOX_ROWS * INBOX_LINE_SIZE)
#define INBOX_NEW 1
#define INBOX_ERROR 2
#define INBOX_DIRTY 4
#define INBOX_FULL 8
#if defined(SPECTALK_NEXT) || defined(SPECTALK_SPECTRANEXT)
#define INBOX_RAM 1
#endif

typedef struct {
    uint8_t head, rows, unread;
    uint8_t added, shown, colour;
} InboxState;

extern InboxState inbox;
/* Server log: same 13 x 65-byte geometry in its own buffer, linked right
 * after inbox so one reset clears both. inbox_sel picks the buffer and state
 * for seek, read, write and capture: 0 = Inbox, MM_SRVLOG_SEL = server log. */
extern InboxState srvlog;
extern uint8_t inbox_sel;
extern uint8_t srvlog_route(void);
extern void srvlog_replay(void);
extern uint8_t inbox_flags;
extern void inbox_init(void);
extern void inbox_reset(void);
extern void inbox_capture(const char *channel) __z88dk_fastcall;
extern uint8_t inbox_read(void *dst, uint16_t n) __z88dk_callee;
extern uint8_t inbox_write(const void *src, uint16_t n) __z88dk_callee;
extern uint8_t inbox_seek(uint16_t offset) __z88dk_fastcall;
extern uint16_t inbox_offset(uint8_t row) __z88dk_fastcall;
extern void inbox_draw(void);
#ifdef INBOX_RAM
extern uint8_t inbox_ram_init(void);
#define inbox_open(writing) 1
#define inbox_close() 1
#else
extern uint8_t ovl_bank_ok, dmc_bank_ok;
extern void dmc_bank_init(void);
extern uint8_t inbox_open(uint8_t writing) __z88dk_fastcall;
extern uint8_t inbox_close(void);
#endif
#endif
