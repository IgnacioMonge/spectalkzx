#!/usr/bin/env python3
"""Execute the real socket backend and IRC receive loop with scripted ROM I/O.

Host pointers replace the ROM's 16-bit DE field; the ring line reader is a
stand-in for the existing ASM reader. This does not test ROM or hardware timing.
"""

from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
transport = (ROOT / "src/net_spectranext.c").read_text()
transport = "\n".join(line for line in transport.splitlines()
                      if not line.startswith("#include"))
transport = transport.replace("(uint16_t)(uintptr_t)", "(uintptr_t)")
handlers = (ROOT / "src/irc_handlers.c").read_text()
receive_loop = handlers[handlers.index("void process_irc_data(void)"):]

header = r"""
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define SPECTALK_SPECTRANEXT
#define __z88dk_fastcall
#define __z88dk_callee
#include "include/spectalk_net.h"
#define RING_BUFFER_SIZE 2048u
#define RING_BUFFER_MASK 2047u
#define RX_LINE_SIZE 512u
#define RX_TICK_PARSE_BYTE_BUDGET 512u
#define STATE_DISCONNECTED 0
#define STATE_WIFI_OK 1
#define STATE_TCP_CONNECTED 2
#define OVERLAY_ABOUT 2
#define ROM_SOCKET 0x3E00
#define ROM_CLOSE 0x3E03
#define ROM_CONNECT 0x3E0F
#define ROM_SEND 0x3E12
#define ROM_RECV 0x3E15
#define ROM_POLLFD 0x3E24
#define ROM_SPECTRANEXT 0x3EF0
#define ROM_CARRY 1
#define ROM_ZERO 0x40
#define SOCK_STREAM 1
#define SPXN_OK 0
#define SPXN_EBADSTATE -2
#define SPXN_EROM -3
#define SPXN_EPROTO -4
#define SPXN_POLLHUP 2
#define SPXN_POLLIN 4
#define SPXN_POLLNVAL 128
#define SPXN_CONTROLLER_READY 2u
struct { uint8_t a; uint16_t bc; uintptr_t de; } spxn_regs;
uint8_t ring_buffer[RING_BUFFER_SIZE], connection_state, rx_overflow;
uint8_t deferred_wrap_active, closed_reported, pagination_active;
uint8_t pagination_timeout, disconnecting_in_progress;
uint16_t rb_head, rb_tail, rx_pos, rx_last_len, server_silence_frames;
char rx_line[RX_LINE_SIZE];
static const char *wire;
static size_t wire_pos, wire_len;
static unsigned poll_calls, recv_calls, send_calls, close_calls, waits;
static unsigned recv_limit, recv_fault, send_fault, poll_fault, hup, forced_poll;
static uint8_t ctrl_state = SPXN_CONTROLLER_READY, wifi_state = 1u;
static char events[1200][RX_LINE_SIZE];
static unsigned event_count, overlay_mode;
static uint8_t spxn_rom_hlcall(uint16_t operation);
static uint8_t spxn_rom_ixcall(uint16_t operation);
static uint8_t spxn_rom_detect(void) { return 1; }
static int spxn_resolve(const char *host, uint8_t *ip) {
    (void)host; memset(ip, 1, 4); return SPXN_OK;
}
static uint8_t st_strlen(const char *s) { return (uint8_t)strlen(s); }
static uint16_t str_to_u16(const char *s) { return (uint16_t)atoi(s); }
static void frame_wait(void) { ++waits; }
static void parse_irc_message(char *line);
static void force_disconnect(void);
static void ui_err(const char *message) { assert(!strcmp(message, "Connection closed by server")); }
static void draw_status_bar(void) {}
static uint8_t clock_poll_rx(void) { return 0; }
static uint8_t in_inkey(void) { return 0; }
static uint8_t try_read_line_nodrain(void);
/* Split view is not exercised: no pane request, and split_end is its no-op outside it. */
uint8_t pane_req;
static void split_end(void) {}
static void idle_poll(void) { assert(0); }
"""

harness = r"""
static void record(const char *value) {
    assert(event_count < sizeof(events) / sizeof(events[0]));
    assert(strlen(value) < RX_LINE_SIZE);
    strcpy(events[event_count++], value);
}
static void parse_irc_message(char *line) { record(line); }
static void force_disconnect(void) {
    /* Existing teardown closes ABOUT before its socket and resets RX state. */
    overlay_mode = 0;
    record("<CLOSE>");
    net_close();
    rb_head = rb_tail = rx_pos = 0;
    rx_overflow = 0;
    connection_state = STATE_WIFI_OK;
}
static uint8_t spxn_rom_hlcall(uint16_t operation) {
    switch (operation) {
    case ROM_POLLFD:
        ++poll_calls;
        if (poll_fault) return ROM_CARRY;
        spxn_regs.bc = forced_poll ? forced_poll :
            (wire_pos < wire_len ? SPXN_POLLIN : 0) | (hup ? SPXN_POLLHUP : 0);
        return spxn_regs.bc ? 0 : ROM_ZERO;
    case ROM_RECV: {
        ++recv_calls;
        if (recv_fault == 1) return ROM_CARRY;
        if (recv_fault == 2) { spxn_regs.bc = 0; return 0; }
        if (recv_fault == 3) { ++spxn_regs.bc; return 0; }
        unsigned n = spxn_regs.bc;
        if (n > wire_len - wire_pos) n = (unsigned)(wire_len - wire_pos);
        if (recv_limit && n > recv_limit) n = recv_limit;
        memcpy((void *)spxn_regs.de, wire + wire_pos, n);
        wire_pos += n;
        spxn_regs.bc = n;
        return 0;
    }
    case ROM_SEND:
        ++send_calls;
        if (send_fault == 1) return ROM_CARRY;
        if (send_fault == 2) spxn_regs.bc = 0;
        if (send_fault == 3) ++spxn_regs.bc;
        return 0;
    case ROM_CLOSE: ++close_calls; return 0;
    case ROM_SOCKET: assert(!spxn_regs.de); spxn_regs.a = 7; return 0;
    case ROM_CONNECT: return 0;
    default: assert(0); return ROM_CARRY;
    }
}
static uint8_t spxn_rom_ixcall(uint16_t operation) {
    assert(operation == ROM_SPECTRANEXT);
    spxn_regs.bc = ((uint16_t)ctrl_state << 8) | wifi_state;
    memset((void *)spxn_regs.de, 1, 4);
    return 0;
}
static void queue(const char *value) {
    while (*value) {
        assert(((rb_head + 1u) & RING_BUFFER_MASK) != rb_tail);
        ring_buffer[rb_head] = (uint8_t)*value++;
        rb_head = (rb_head + 1u) & RING_BUFFER_MASK;
    }
}
static uint8_t try_read_line_nodrain(void) {
    while (rb_tail != rb_head) {
        uint8_t byte = ring_buffer[rb_tail];
        rb_tail = (rb_tail + 1u) & RING_BUFFER_MASK;
        if (byte == '\r') continue;
        if (byte == '\n') {
            rx_line[rx_pos] = 0;
            if (rx_overflow) { rx_overflow = 0; rx_pos = 0; continue; }
            if (!rx_pos) continue;
            rx_last_len = rx_pos;
            rx_pos = 0;
            return 1;
        }
        if (rx_pos < RX_LINE_SIZE - 2u) rx_line[rx_pos++] = byte;
        else rx_overflow = 1;
    }
    return 0;
}
static void reset(const char *incoming) {
    memset(ring_buffer, 0, sizeof(ring_buffer));
    rb_head = rb_tail = rx_pos = rx_last_len = 0;
    rx_overflow = deferred_wrap_active = closed_reported = pagination_active = 0;
    disconnecting_in_progress = 0;
    wire = incoming; wire_pos = 0; wire_len = strlen(wire);
    poll_calls = recv_calls = send_calls = close_calls = waits = event_count = 0;
    recv_limit = recv_fault = send_fault = poll_fault = hup = forced_poll = 0;
    overlay_mode = 0;
    connection_state = STATE_TCP_CONNECTED;
    net_state = NET_OPEN; net_fd = 7;
}
static void run_session(void) {
    for (unsigned i = 0; i < 3000 && connection_state >= STATE_TCP_CONNECTED; ++i)
        process_irc_data();
    assert(connection_state == STATE_WIFI_OK && close_calls == 1);
    assert(event_count && !strcmp(events[event_count - 1], "<CLOSE>"));
    unsigned old_poll = poll_calls, old_recv = recv_calls, old_send = send_calls;
    for (unsigned i = 0; i < 3; ++i) {
        process_irc_data(); net_pump_rx(); net_send_line("ignored");
        assert(!net_take_closed());
    }
    assert(poll_calls == old_poll && recv_calls == old_recv && send_calls == old_send);
    assert(close_calls == 1);
}
static void expected(unsigned index, const char *value) {
    assert(index < event_count);
    if (strcmp(events[index], value)) {
        fprintf(stderr, "event %u: got [%s], expected [%s]\n", index, events[index], value);
        abort();
    }
}
int main(void) {
    reset(""); strcpy(rx_line, "PING :incomplete"); rx_pos = strlen(rx_line); hup = 1;
    run_session(); assert(event_count == 1 && !rx_pos && !rx_overflow);

    reset(""); strcpy(rx_line, "PING :pre"); rx_pos = strlen(rx_line);
    queue("fix\r\nSECOND\nINCOMPLETE"); hup = 1; run_session();
    assert(event_count == 3); expected(0, "PING :prefix"); expected(1, "SECOND");

    reset("discarded\nVALID\nTAIL"); hup = 1; rx_overflow = 1;
    run_session(); assert(event_count == 2); expected(0, "VALID");

    char incoming[5000], line[32];
    incoming[0] = 0;
    for (unsigned i = 0; i < 240; ++i) {
        snprintf(line, sizeof(line), "LINE %03u\r\n", i); strcat(incoming, line);
    }
    strcat(incoming, "PING :truncated");
    const unsigned offsets[] = {0, 1, 2040, 2047};
    for (unsigned o = 0; o < sizeof(offsets) / sizeof(offsets[0]); ++o) {
        reset(incoming); rb_head = rb_tail = offsets[o]; queue("QUEUED\n");
        recv_limit = o ? 23 : 0; hup = 1; run_session();
        assert(wire_pos == wire_len && event_count == 242); expected(0, "QUEUED");
        for (unsigned i = 0; i < 240; ++i) {
            snprintf(line, sizeof(line), "LINE %03u", i); expected(i + 1, line);
        }
    }

    reset("TAIL\nTRUNCATED"); hup = 1;
    for (unsigned i = 0; i < 1023; ++i) queue("Q\n");
    queue("Q"); net_pump_rx();
    assert(!recv_calls && !wire_pos && rb_head == 2047 && rb_tail == 0);
    assert(!net_take_closed()); run_session();
    assert(event_count == 1025);
    for (unsigned i = 0; i < 1023; ++i) expected(i, "Q");
    expected(1023, "QTAIL");

    for (unsigned fault = 1; fault <= 3; ++fault) {
        reset("unread"); queue("VALID\nBAD"); recv_fault = fault;
        forced_poll = SPXN_POLLIN | SPXN_POLLHUP; run_session();
        assert(event_count == 2 && recv_calls == 1); expected(0, "VALID");
    }
    for (unsigned fault = 0; fault < 2; ++fault) {
        reset(""); queue("VALID\nBAD"); poll_fault = fault;
        forced_poll = SPXN_POLLNVAL; run_session();
        assert(event_count == 2 && !recv_calls); expected(0, "VALID");
    }
    for (unsigned fault = 1; fault <= 3; ++fault) {
        reset("AFTER_TX\nBAD"); queue("BEFORE_TX\n"); send_fault = fault;
        net_send_line("PING");
        unsigned failed_sends = send_calls;
        assert(failed_sends == (fault == 2 ? NET_SEND_ZERO_BUDGET : 1));
        net_send_byte('x'); net_send_line("ignored");
        assert(send_calls == failed_sends); run_session();
        assert(event_count == 3 && wire_pos == wire_len);
        expected(0, "BEFORE_TX"); expected(1, "AFTER_TX");
        assert(waits == (fault == 2 ? NET_SEND_ZERO_BUDGET - 1 : 0));
    }

    reset("PING :about\nTRUNCATED"); hup = 1; overlay_mode = 2;
    for (unsigned i = 0; i < 100 && connection_state >= STATE_TCP_CONNECTED; ++i)
        spectranext_about_pump();
    assert(event_count == 2 && close_calls == 1 && !overlay_mode);
    expected(0, "PING :about"); expected(1, "<CLOSE>");
    spectranext_about_pump(); assert(event_count == 2 && close_calls == 1);

    reset("PING :about-to-session\nTRUNCATED"); hup = 1; overlay_mode = 2;
    spectranext_about_pump(); assert(rx_pos == 4 && !event_count);
    overlay_mode = 0; run_session();
    assert(event_count == 2); expected(0, "PING :about-to-session");

    reset("PING :after-about-tx\nTRUNCATED"); hup = 1; overlay_mode = 2;
    send_fault = 1; net_send_line("PING");
    for (unsigned i = 0; i < 100 && connection_state >= STATE_TCP_CONNECTED; ++i)
        spectranext_about_pump();
    assert(event_count == 2 && close_calls == 1 && send_calls == 1);
    expected(0, "PING :after-about-tx"); expected(1, "<CLOSE>");

    for (unsigned fault = 1; fault <= 3; ++fault) {
        reset("unread"); overlay_mode = 2; recv_fault = fault;
        forced_poll = SPXN_POLLIN | SPXN_POLLHUP;
        spectranext_about_pump();
        assert(event_count == 1 && close_calls == 1); expected(0, "<CLOSE>");
    }
    reset(""); overlay_mode = 2; poll_fault = 1;
    spectranext_about_pump(); assert(event_count == 1 && close_calls == 1);

    reset(""); hup = 1; rx_overflow = 1; rx_pos = 17;
    net_pump_rx(); assert(net_state == NET_RX_ENDED);
    /* Modal scratch/release cannot erase an out-of-band close. */
    memset(ring_buffer, 0xA5, sizeof(ring_buffer)); rb_tail = rb_head;
    rx_pos = 0; overlay_mode = 3; run_session(); assert(event_count == 1);

    reset(""); hup = 1; deferred_wrap_active = 1;
    net_pump_rx(); assert(!net_take_closed());
    deferred_wrap_active = 0; run_session(); assert(event_count == 1);

    /* RECV without an OPEN/DRAINING descriptor never reaches the ROM. */
    const uint8_t unreadable[] = {NET_CLOSED, NET_RX_ENDED, NET_CLOSED_REPORTED};
    for (unsigned i = 0; i < sizeof(unreadable); ++i) {
        uint8_t byte = 0xA5;
        reset("X"); net_state = unreadable[i];
        assert(net_recv(&byte, 1) == SPXN_EBADSTATE);
        assert(!recv_calls && !wire_pos && byte == 0xA5 && net_state == unreadable[i]);
    }
    const uint8_t readable[] = {NET_OPEN, NET_DRAINING};
    for (unsigned i = 0; i < sizeof(readable); ++i) {
        uint8_t byte = 0;
        reset("X"); net_state = readable[i];
        assert(net_recv(&byte, 1) == 1 && recv_calls == 1 && byte == 'X');
    }

    reset(""); hup = 1; net_pump_rx(); assert(net_state == NET_RX_ENDED);
    net_close(); assert(!net_take_closed());
    spxn_regs.de = 0xFFAA; /* stale GETHOSTBYNAME buffer with D=0xFF */
    assert(net_connect("server", "6667", 0) == NET_CONNECT_OK);
    assert(net_state == NET_OPEN);

    ctrl_state = 1u; wifi_state = 1u;
    assert(net_init() == 0 && connection_state == STATE_DISCONNECTED);
    ctrl_state = SPXN_CONTROLLER_READY; wifi_state = 0u;
    assert(net_init() == 1 && connection_state == STATE_DISCONNECTED);
    ctrl_state = SPXN_CONTROLLER_READY; wifi_state = 1u;
    assert(net_init() == 1 && connection_state == STATE_WIFI_OK);

    puts("Spectranext transport: queued ordering, partial EOF, HUP+POLLIN, wrap/full, RX/TX faults, ABOUT/modal, RECV state guard, SOCKET DE clear, net_init READY/WiFi and reconnect PASS");
    return 0;
}
"""

with tempfile.TemporaryDirectory(prefix="spectalk-transport-") as directory:
    binary = str(Path(directory) / "transport")
    subprocess.run(
        ["cc", "-std=c99", "-Wall", "-Wextra", "-Werror", "-I", str(ROOT),
         "-x", "c", "-", "-o", binary],
        input=header + transport + receive_loop + harness, text=True, check=True,
    )
    subprocess.run([binary], check=True)
