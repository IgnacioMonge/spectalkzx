/* Spectranext direct socket backend. No UART or ESP-AT layer. */

#include "../include/spectalk.h"
#include "spxn_rom.h"

#define NET_RECV_CHUNK 512u
#define NET_SEND_ZERO_BUDGET 50u
static uint8_t net_fd;
enum { NET_CLOSED, NET_OPEN, NET_DRAINING, NET_RX_ENDED, NET_CLOSED_REPORTED };
static uint8_t net_state;

static void net_mark_closed(void)
{
    if (net_state == NET_OPEN) net_state = NET_DRAINING;
}

static void net_end_rx(void)
{
    net_mark_closed();
    if (net_state == NET_DRAINING) net_state = NET_RX_ENDED;
}

uint8_t net_take_closed(void)
{
    /* Keep closure outside the stream: a partial IRC line is never executable. */
    if (net_state != NET_RX_ENDED || rb_head != rb_tail || deferred_wrap_active) return 0;
    rx_pos = 0;
    rx_overflow = 0;
    net_state = NET_CLOSED_REPORTED;
    return 1;
}

#define net_rom_failed(flags) ((flags) & ROM_CARRY)

static void net_send_block(const void *data, uint16_t length)
{
    const uint8_t *next = (const uint8_t *)data;
    uint8_t zero_budget = NET_SEND_ZERO_BUDGET;
    uint16_t sent;

    if (connection_state < STATE_TCP_CONNECTED || net_state != NET_OPEN || !length) return;
    while (length) {
        spxn_regs.a = net_fd;
        spxn_regs.de = (uint16_t)(uintptr_t)next;
        spxn_regs.bc = length;
        if (net_rom_failed(spxn_rom_hlcall(ROM_SEND)) ||
            spxn_regs.bc > length) {
            net_mark_closed();
            return;
        }
        sent = spxn_regs.bc;
        if (!sent) {
            if (!--zero_budget) { net_mark_closed(); return; }
            frame_wait();
            continue;
        }
        next += sent;
        length -= sent;
    }
}

void net_send_byte(uint8_t value) __z88dk_fastcall
{
    net_send_block(&value, 1);
}

void net_send_string(const char *text) __z88dk_fastcall
{
    net_send_block(text, st_strlen(text));
}

void net_send_crlf(void)
{
    static const char crlf[] = "\r\n";
    net_send_block(crlf, 2);
}

void net_send_line(const char *text) __z88dk_fastcall
{
    net_send_string(text);
    net_send_crlf();
}

uint8_t net_init(void)
{
    uint8_t ip4host[4];
    uint8_t has_ip;

    connection_state = STATE_DISCONNECTED;
    if (spxn_rom_detect() != 1) return 0;
    ip4host[0] = ip4host[1] = ip4host[2] = ip4host[3] = 0;
    spxn_regs.a = 0;
    spxn_regs.de = (uint16_t)(uintptr_t)ip4host;
    if (net_rom_failed(spxn_rom_ixcall(ROM_SPECTRANEXT))) return 0;
    if ((uint8_t)(spxn_regs.bc >> 8) != SPXN_CONTROLLER_READY) return 0;

    has_ip = ip4host[0] | ip4host[1] | ip4host[2] | ip4host[3];
    if ((uint8_t)spxn_regs.bc && has_ip) connection_state = STATE_WIFI_OK;
    return 1;
}

uint8_t net_connect(const char *host, const char *port,
                    uint8_t secure) __z88dk_callee
{
    uint8_t ip4be[4];
    uint16_t number;

    if (secure) return NET_CONNECT_ERROR; /* Cart TLS is fixed to port 443. */
    number = str_to_u16(port);
    if (!number || number == 22u || number == 443u) return NET_CONNECT_ERROR;
    if (spxn_resolve(host, ip4be) != SPXN_OK) return NET_CONNECT_DNS_FAILED;

    spxn_regs.bc = SOCK_STREAM;
    /* GETHOSTBYNAME leaves the stack buffer in DE; D=0xFF would make the
       firmware read E as a TLS/SSH/GRE backend selector (SpectraNext 4ee52cd). */
    spxn_regs.de = 0;
    if (net_rom_failed(spxn_rom_hlcall(ROM_SOCKET))) return NET_CONNECT_ERROR;
    net_fd = spxn_regs.a;
    spxn_regs.a = net_fd;
    spxn_regs.de = (uint16_t)(uintptr_t)ip4be;
    spxn_regs.bc = number;
    if (net_rom_failed(spxn_rom_hlcall(ROM_CONNECT))) {
        spxn_regs.a = net_fd;
        (void)spxn_rom_hlcall(ROM_CLOSE);
        return NET_CONNECT_REFUSED;
    }
    net_state = NET_OPEN;
    return NET_CONNECT_OK;
}

void net_close(void)
{
    if (net_state) {
        spxn_regs.a = net_fd;
        (void)spxn_rom_hlcall(ROM_CLOSE);
    }
    net_state = NET_CLOSED;
}

static int16_t net_poll(void)
{
    uint8_t flags;
    uint8_t ready;

    if (!net_state) return SPXN_EBADSTATE;
    if (net_state >= NET_RX_ENDED) return 0;
    spxn_regs.a = net_fd;
    flags = spxn_rom_hlcall(ROM_POLLFD);
    if (net_rom_failed(flags)) { net_end_rx(); return SPXN_EROM; }
    ready = flags & ROM_ZERO ? 0 : (uint8_t)spxn_regs.bc;
    if (ready & (SPXN_POLLHUP | SPXN_POLLNVAL)) net_mark_closed();
    if (!(ready & SPXN_POLLIN) && net_state == NET_DRAINING) net_state = NET_RX_ENDED;
    return ready;
}

static int16_t net_recv(void *buffer, uint16_t maximum)
{
    /* Both callers hold a fresh POLLIN result; never call RECV without it.
       Only OPEN/DRAINING descriptors may reach the ROM. */
    if ((uint8_t)(net_state - NET_OPEN) > (uint8_t)(NET_DRAINING - NET_OPEN)) return SPXN_EBADSTATE;
    spxn_regs.a = net_fd;
    spxn_regs.de = (uint16_t)(uintptr_t)buffer;
    spxn_regs.bc = maximum;
    if (net_rom_failed(spxn_rom_hlcall(ROM_RECV))) { net_end_rx(); return SPXN_EROM; }
    if (spxn_regs.bc > maximum) { net_end_rx(); return SPXN_EPROTO; }
    if (!spxn_regs.bc) net_end_rx();
    return (int16_t)spxn_regs.bc;
}

void net_pump_rx(void)
{
    int16_t flags;
    uint16_t free;
    uint16_t contiguous;
    int16_t received;

    if (connection_state < STATE_TCP_CONNECTED || overlay_mode == OVERLAY_ABOUT) return;
    flags = net_poll();
    if (flags < 0 || !(flags & SPXN_POLLIN)) return;

    free = (uint16_t)(rb_tail - rb_head - 1u) & RING_BUFFER_MASK;
    if (!free) return; /* Backpressure: no socket byte was consumed or lost. */
    contiguous = RING_BUFFER_SIZE - rb_head;
    if (contiguous > free) contiguous = free;
    if (contiguous > NET_RECV_CHUNK) contiguous = NET_RECV_CHUNK;
    received = net_recv(ring_buffer + rb_head, contiguous);
    if (received > 0)
        rb_head = (rb_head + (uint16_t)received) & RING_BUFFER_MASK;
}

void net_frame_wait(void)
{
    frame_wait();
    net_pump_rx();
}

void spectranext_about_pump(void)
{
    uint8_t budget = 4;

    while (budget--) {
        uint8_t byte;
        int16_t flags = net_poll();
        int16_t received;

        if (flags < 0 || !(flags & SPXN_POLLIN)) break;
        received = net_recv(&byte, 1);
        if (received != 1) break;
        if (byte == '\r') continue;
        if (byte == '\n') {
            if (rx_overflow) {
                rx_overflow = 0;
            } else if (rx_pos) {
                rx_line[rx_pos] = 0;
                rx_last_len = rx_pos;
                server_silence_frames = 0;
                parse_irc_message(rx_line);
            }
            rx_pos = 0;
            return;
        } else if (rx_pos < RX_LINE_SIZE - 2u) {
            rx_line[rx_pos++] = (char)byte;
        } else {
            rx_overflow = 1;
        }
    }
    if (net_take_closed()) {
        closed_reported = 1;
        net_disconnect();
        ui_err("Connection closed by server");
        draw_status_bar();
    }
}
