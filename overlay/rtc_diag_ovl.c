/* Next-only diagnostic in an embedded page: no SD overlay loads or RX scratch. */
#include "../build/rtc_diag_host.h"

extern uint8_t rtc_diag_wall;
extern uint16_t rtc_diag_faults;
extern char rx_line[];
extern void uart_send_string(const char *s) __z88dk_fastcall;
extern void draw_clock(void);

/* Initialized data stays in this dedicated Next page between invocations. */
static struct {
    uint8_t version;
    uint8_t active;
    uint16_t lines, sum1, sum2, calls;
    uint16_t date, packed;
    uint8_t second;
    char token[8];
} rd = {1, 0, 0, 0, 0, 0, 0, 0, 255, {0}};

void rtc_diag_setup(void)
{
    st_copy_n(irc_server, RTC_DIAG_HOST, 32);
    st_copy_n(irc_port, "16667", 6);
    st_copy_n(irc_nick, "RTCTest", 18);
    st_copy_n(autojoin_channels, "#rtctest", 64);
    irc_pass[0] = nickserv_pass[0] = nickserv_nick[0] = 0;
    auth_mode = auth_profile = autojoin_defer_flags = 0;
    autoconnect = autojoin = 1;
    autoaway_minutes = count_sync_enabled = beep_enabled = keyclick_enabled = 0;
    friend_count = ignore_count = 0;
    sntp_tz = 127;
    main_puts("RTC TEST: " RTC_DIAG_HOST ":16667");
    main_newline();
}

static uint8_t rtc_diag_read(void) __naked
{
    __asm
    EXTERN _next_rtc_getdate
    push ix
    push iy
    ld iy, 0x5c3a
    ld h, 255
    call _next_rtc_getdate
    di
    ld a, h
    ld (_rd + 14), a
    ld (_rd + 10), bc
    ld (_rd + 12), de
    ld hl, 0
    jr c, rd_read_done
    inc l
rd_read_done:
    pop iy
    pop ix
    ret
    __endasm;
}

static void rd_number(uint16_t value)
{
    char text[7];
    char *end = u16_to_dec(text, value);
    *end++ = ' ';
    *end = 0;
    uart_send_string(text);
}

static uint8_t rd_prefix(const char *text, const char *prefix)
{
    while (*prefix) if (*text++ != *prefix++) return 0;
    return 1;
}

void rtc_diag_line(void)
{
    char *p = rx_line;
    uint8_t valid = 0, hour = 255, minute = 255, second = 255;
    uint8_t quantum = 0;
    if (rd_prefix(p, ":rtc!u@lab PRIVMSG #rtctest :")) {
        if (rd.active) {
            do {
                rd.sum1 += (uint8_t)*p;
                rd.sum2 += rd.sum1;
            } while (*p++);
            ++rd.lines;
        }
        return;
    }
    if (!rd_prefix(p, "PING :RD1 ") || st_strlen(p) != 17) return;
    if (p[10] != 'R' && p[10] != 'B' && p[10] != 'Q' && p[10] != 'E') return;
    for (p = rx_line + 11; *p; ++p) if (*p < '0' || *p > '9') return;
    st_copy_n(rd.token, rx_line + 10, 8);
    if (rd.token[0] == 'R') {
        rd.lines = rd.sum1 = rd.sum2 = rd.calls = rtc_diag_faults = 0;
        rtc_diag_wall = 0;
        rd.active = 1;
    }
    if (!rd.active) return;
    if (rd.token[0] == 'Q') {
        ++rd.calls;
        valid = rtc_diag_read();
        input_cache_invalidate();
        hour = rd.packed >> 11;
        minute = (rd.packed >> 5) & 63;
        quantum = rd.second == 255 ? 2 : 1;
        second = quantum == 2 ? (rd.packed & 31) * 2 : rd.second;
        valid = valid && hour < 24 && minute < 60 && second < 60 &&
                (rd.date & 31) && ((rd.date >> 5) & 15) >= 1 &&
                ((rd.date >> 5) & 15) <= 12 &&
                (rd.date >> 9) >= 44 && (rd.date >> 9) <= 55;
        if (valid) {
            rtc_diag_wall = 1;
            if (hour != time_hour || minute != time_minute) {
                time_hour = hour;
                time_minute = minute;
                draw_clock();
            }
        }
    }
    uart_send_string("NOTICE rtclab :RD1 ");
    uart_send_string(rd.token);
    uart_send_string(" ");
    rd_number(valid);
    rd_number(hour);
    rd_number(minute);
    rd_number(second);
    rd_number(quantum);
    rd_number(time_hour);
    rd_number(time_minute);
    rd_number(rd.lines);
    rd_number(rd.sum1);
    rd_number(rd.sum2);
    rd_number(rtc_diag_faults);
    rd_number(rd.calls);
    uart_send_string("\r\n");
    if (rd.token[0] == 'E') {
        rd.active = rtc_diag_wall = 0;
    }
}
