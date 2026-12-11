/* Classic initialization owns the RX line while SP8 occupies the ring. */
#include "overlay_api.h"
extern uint8_t in_inkey(void);
extern void frame_wait(void);
extern uint16_t rx_pos, rx_last_len;
extern char rx_line[];
extern uint8_t uart_tx_failed, closed_reported;
extern void ay_uart_init(void);
extern void classic_esp_flush(void);
extern uint8_t classic_esp_frame(uint8_t capture) __z88dk_fastcall;
extern uint8_t classic_esp_rollback(uint8_t ready) __z88dk_fastcall;
extern const char S_AT_CMD[], S_AT_CIPMODE0[], S_AT_CIPCLOSE[];
extern const char S_AT_CIPSERVER0[], S_AT_CIPMUX0[];
#define KEY_BREAK 3
static uint8_t esp_line_ready;
#define flush_all_rx_buffers() classic_esp_flush()
/* 1 holds a complete line, 2 holds bytes not yet consumed when BREAK won. */
static void esp_reset_consumer(void)
{
    if (esp_line_ready != 2) rx_pos = 0;
}
static void wait_drain(uint8_t frames) __z88dk_fastcall
{
    while (frames--) classic_esp_frame(0);
}
/* The private reader returns nonempty, NUL-terminated lines. Nonzero
 * prefix comparisons below imply their lengths, including short replies. */
static void classic_esp_wait_ok(void)
{
    uint8_t frames;
    esp_reset_consumer();
    for (frames = 0; frames < 30; frames++) {
        if (uart_tx_failed) return;
        if (esp_line_ready == 1) classic_esp_frame(2);
        else esp_line_ready = classic_esp_frame(1);
        if (in_inkey() == KEY_BREAK) {
            esp_line_ready = classic_esp_rollback(esp_line_ready);
            if (!esp_line_ready) esp_line_ready = 2;
            return;
        }
        if (esp_line_ready) {
            esp_line_ready = 0;
            {
                uint16_t head = *(uint16_t *)rx_line;
                if (head == 0x5245 || head == 0x4146 || head == 0x4B4F) return;
            }
            rx_pos = 0;
        }
    }
}

// Helper para comandos AT simples durante inicialización
// Envía comando y espera OK o timeout corto
static void esp_hard_cmd(const char *cmd) __z88dk_fastcall {
    uart_send_line(cmd);
    classic_esp_wait_ok();
    esp_reset_consumer();
}

// Session-only: the ZX-Uno-style UART holds one byte and raises RTS to the
// ESP CTS input; without ESP CTS flow control no multi-byte reply survives.
static const char S_AT_UART_CTS[] = "AT+UART_CUR=115200,8,1,0,2";


void classic_esp_init_ovl(void)
{
    uint8_t i;
    uint16_t frames;

    esp_line_ready = 0;
    if (uart_tx_failed) goto esp_init_fail;
    ay_uart_init();

    // waitr a que la UART se estabilice
    for (i = 0; i < 10; i++) frame_wait();
    flush_all_rx_buffers();

    // 1. Intentar salir del modo transparente (+++)
    wait_drain(55);  // 1.1s silencio
    uart_send_string("+++");
    wait_drain(55);  // 1.1s silencio
    flush_all_rx_buffers();

    // 2. Initialization commands (sequential — mixed extern/literal array
    //    causes garbage pointers on z88dk/SDCC, see audit C01)
    esp_hard_cmd(S_AT_CIPMODE0);
    esp_hard_cmd(S_AT_CIPCLOSE);
    esp_hard_cmd("ATE0");
    esp_hard_cmd(S_AT_CIPSERVER0);
    esp_hard_cmd(S_AT_CIPMUX0);

    // 3. Test final AT - OPT M7
    uart_send_line(S_AT_CMD);

    esp_reset_consumer();

    // Timeout ~3 segundos
    for (frames = 0; frames < 150; frames++) {
        if (uart_tx_failed) goto esp_init_fail;
        i = esp_line_ready == 1 ? 2 : 1;
        esp_line_ready = 0;
        if (classic_esp_frame(i)) {
            if (rx_line[0] == 'O' && rx_line[1] == 'K') {
                // ESP responds — check if WiFi has an IP
                uart_send_line("AT+CIFSR");
                rx_pos = 0;
                {
                    uint8_t has_ip = 0;
                    uint8_t w;
                    for (w = 0; w < 100; w++) {
                        if (classic_esp_frame(1)) {
                            if (rx_line[0] == '+' && st_stristr(rx_line, "STAIP")) {
                                if (!st_stristr(rx_line, "0.0.0.0")) has_ip = 1;
                            }
                            if (rx_line[0] == 'O' && rx_line[1] == 'K') break;
                            rx_pos = 0;
                        }
                    }
                    closed_reported = 0;
                    if (has_ip) {
                        // Verify actual AP association (ESP may cache stale IP)
                        uart_send_line("AT+CWJAP?");
                        rx_pos = 0;
                        has_ip = 0;  // Reset - must confirm AP
                        {
                            uint8_t w2;
                            for (w2 = 0; w2 < 100; w2++) {
                                if (classic_esp_frame(1)) {
                                    {
                                        // +CWJAP:"ssid"... means connected
                                        if (rx_line[0] == '+' && rx_line[1] == 'C' &&
                                            rx_line[2] == 'W' && rx_line[3] == 'J') {
                                            has_ip = 1;
                                        }
                                    }
                                    {
                                        // "No AP" means not connected
                                        if (rx_line[0] == 'N' && rx_line[1] == 'o') {
                                            has_ip = 0;
                                        }
                                        if (rx_line[0] == 'O' && rx_line[1] == 'K') break;
                                    }
                                    rx_pos = 0;
                                }
                            }
                        }
                        if (has_ip) {
                            connection_state = STATE_WIFI_OK;
                        } else {
                            connection_state = STATE_DISCONNECTED;
                        }
                    } else {
                        connection_state = STATE_DISCONNECTED;
                    }
                }
                overlay_slot[0] = 1;
                return;  // ESP response and WiFi status are separate results.
            }
            rx_pos = 0;
        }
    }

    // No OK: ESP CTS flow control may be off, which garbles every reply on
    // this UART. Enable it for this session so the next attempt can pass;
    // a working ESP never gets here, and flash UART_DEF is untouched.
    esp_hard_cmd(S_AT_UART_CTS);

esp_init_fail:
    connection_state = STATE_DISCONNECTED;
    overlay_slot[0] = 0;
}
