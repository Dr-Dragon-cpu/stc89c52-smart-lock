/* protocol.c - Dual-mode ASCII & [0xAA][0x55][LEN][CMD][PAYLOAD][CRC8] parser */
#include "protocol.h"
#include "uart.h"
#include "timer.h"
#include "i2c_eeprom.h"
#include "lock_core.h"

#define RX_IDLE       0U
#define RX_BIN_SYNC2  1U
#define RX_BIN_LEN    2U
#define RX_BIN_BODY   3U
#define RX_ASCII      4U
#define RX_ASCII_OVF  5U

static u8 IDATA rx_pkt[21];
static u8 DATA rx_state = RX_IDLE;
static u8 DATA rx_idx = 0U;
static u8 DATA bin_len = 0U;
static u8 DATA last_rx_t2 = 0U;

static const char CODE * CODE ERR_STR[5] = {
    "OK", "ERR:PWD", "ERR:LOCKOUT", "ERR:FP", "ERR:ARG"
};

static const char CODE * CODE ST_STR[4] = {
    "LOCKED", "OPEN", "LOCKOUT", "ALARM"
};

static u8 cur_method(void)
{
    return HC05_STATE ? METHOD_BT : METHOD_PC;
}

static void uart_puts_ln(const char CODE *s)
{
    uart_puts_c(s);
    uart_puts_c("\r\n");
}

static void uart_put_u8_dec(u8 v)
{
    u8 d = 0U;
    while (v >= 100U) {
        v -= 100U;
        d++;
    }
    if (d) uart_putc((u8)('0' + d));
    if (d || v >= 10U) uart_putc((u8)('0' + (u8)(v / 10U)));
    uart_putc((u8)('0' + (u8)(v % 10U)));
}

static u8 pfx_eq(const char CODE *pfx)
{
    const u8 IDATA *s = rx_pkt;
    while (*pfx) {
        if (*s != (u8)(*pfx)) return 0U;
        s++;
        pfx++;
    }
    return 1U;
}

static void send_bin_rsp(u8 cmd, u8 plen)
{
    u8 len = (u8)(1U + plen);
    u8 crc = crc8_update(0x00U, len);
    u8 i;

    cmd |= 0x80U;
    crc = crc8_update(crc, cmd);
    uart_putc(PROTO_SYNC0);
    uart_putc(PROTO_SYNC1);
    uart_putc(len);
    uart_putc(cmd);
    for (i = 0U; i < plen; i++) {
        uart_putc(rx_pkt[i]);
        crc = crc8_update(crc, rx_pkt[i]);
    }
    uart_putc(crc);
}

static void handle_bin_frame(void)
{
    u8 cmd = rx_pkt[1];
    u8 plen = (u8)(bin_len - 1U);
    u8 m = cur_method();
    u8 rsp_len = 1U;
    u8 i;

    if (rx_pkt[1U + bin_len] != crc8_idata(rx_pkt, (u8)(1U + bin_len))) {
        rx_pkt[0] = RSP_ERR_CRC;
        send_bin_rsp(cmd, 1U);
        return;
    }

    rx_pkt[0] = RSP_ERR_ARG;
    switch (cmd) {
    case CMD_GET_STATUS:
        if (plen == 0U) {
            u8 IDATA *p = rx_pkt;
            *p++ = RSP_OK;
            *p++ = g_lock_state;
            *p++ = g_ee_hdr[3];
            *p++ = g_lockout_sec;
            *p++ = (u8)(g_batt_x100 >> 8);
            *p++ = (u8)(g_batt_x100 & 0xFFU);
            *p++ = g_adc1_val;
            *p++ = lock_get_flags();
            *p = g_ee_hdr[17];
            rsp_len = 9U;
        }
        break;
    case CMD_UNLOCK:
        if (plen == 6U) rx_pkt[0] = lock_cmd_unlock(&rx_pkt[2], m);
        rx_pkt[1] = g_lock_state;
        rsp_len = 2U;
        break;
    case CMD_LOCK:
        if (plen == 0U) rx_pkt[0] = lock_cmd_lock(m);
        rx_pkt[1] = g_lock_state;
        rsp_len = 2U;
        break;
    case CMD_SET_PWD:
        if (plen == 12U) rx_pkt[0] = lock_cmd_set_pwd(&rx_pkt[2], &rx_pkt[8], m);
        break;
    case CMD_GET_LOG:
        if (plen == 1U && lock_read_log_idx(rx_pkt[2])) {
            rx_pkt[0] = RSP_OK;
            for (i = 0U; i < 6U; i++) rx_pkt[1U + i] = g_ee_slot[i];
            rsp_len = 7U;
        }
        break;
    case CMD_FP_ENROLL:
    case CMD_FP_DELETE:
        i = (plen == 1U) ? rx_pkt[2] : 0xFFU;
        rx_pkt[0] = (cmd == CMD_FP_ENROLL) ? lock_cmd_fp_enroll(i, m)
                                           : lock_cmd_fp_delete(i, m);
        rx_pkt[1] = i;
        rsp_len = 2U;
        break;
    case CMD_CLR_ALARM:
        if (plen == 0U) rx_pkt[0] = lock_cmd_clr_alarm();
        break;
    default:
        break;
    }
    send_bin_rsp(cmd, rsp_len);
}

static void handle_ascii_line(void)
{
    u8 m = cur_method();
    u8 r = RSP_ERR_ARG;
    u8 i;

    if (rx_idx == 0U) return;

    if (rx_idx == 13U && pfx_eq("UNLOCK:")) {
        r = lock_cmd_unlock(&rx_pkt[7], m);
        if (r == RSP_OK) { uart_puts_ln("OK:UNLOCK"); return; }
    } else if (rx_idx == 4U && pfx_eq("LOCK")) {
        r = lock_cmd_lock(m);
        if (r == RSP_OK) { uart_puts_ln("OK:LOCK"); return; }
    } else if (rx_idx == 6U && pfx_eq("STATUS")) {
        uart_puts_c("ST:");
        uart_puts_c(ST_STR[g_lock_state & 0x03U]);
        uart_puts_c(",V=");
        uart_putc(g_batt_d[0]); uart_putc('.'); uart_putc(g_batt_d[1]); uart_putc(g_batt_d[2]);
        uart_puts_c(",L="); uart_put_u8_dec(g_adc1_val);
        uart_puts_c(",F="); uart_putc((u8)('0' + g_ee_hdr[3]));
        uart_puts_c(",B="); uart_putc(HC05_STATE ? '1' : '0');
        uart_puts_c("\r\n");
        return;
    } else if (rx_idx == 20U && pfx_eq("SETPWD:") && rx_pkt[13] == ':') {
        r = lock_cmd_set_pwd(&rx_pkt[7], &rx_pkt[14], m);
        if (r == RSP_OK) { uart_puts_ln("OK:PWD"); return; }
    } else if (rx_idx == 8U && (pfx_eq("FP_ADD:") || pfx_eq("FP_DEL:"))) {
        u8 ch = rx_pkt[7];
        if (ch >= '0' && ch <= '9') {
            if (rx_pkt[3] == 'A') {
                r = lock_cmd_fp_enroll((u8)(ch - '0'), m);
                if (r == RSP_OK) { uart_puts_ln("OK:FP_ADD"); return; }
            } else {
                r = lock_cmd_fp_delete((u8)(ch - '0'), m);
                if (r == RSP_OK) { uart_puts_ln("OK:FP_DEL"); return; }
            }
        }
    } else if (rx_idx == 3U && pfx_eq("LOG")) {
        u8 cnt = g_ee_hdr[17];
        for (r = 0U; r < cnt; r++) {
            if (lock_read_log_idx(r)) {
                uart_puts_c("LOG:");
                for (i = 0U; i < 5U; i++) {
                    uart_put_u8_dec(g_ee_slot[i]);
                    if (i < 4U) uart_putc(',');
                }
                uart_puts_c("\r\n");
            }
        }
        uart_puts_ln("END");
        return;
    } else if (rx_idx == 9U && pfx_eq("CLR_ALARM")) {
        r = lock_cmd_clr_alarm();
        if (r == RSP_OK) { uart_puts_ln("OK:CLR"); return; }
    }

    uart_puts_ln(ERR_STR[r]);
}

void protocol_init(void)
{
    rx_state = RX_IDLE;
    rx_idx = 0U;
    bin_len = 0U;
}

void protocol_poll(void)
{
    u8 b;

    if (rx_state != RX_IDLE && (u8)(g_tick_2ms - last_rx_t2) > 150U) {
        rx_state = RX_IDLE;
        rx_idx = 0U;
    }

    while (uart_rx_ready()) {
        b = uart_rx_read();
        last_rx_t2 = g_tick_2ms;

        if (rx_state == RX_IDLE) {
            if (b == PROTO_SYNC0) rx_state = RX_BIN_SYNC2;
            else if (b != '\r' && b != '\n') {
                rx_pkt[0] = b;
                rx_idx = 1U;
                rx_state = RX_ASCII;
            }
        } else if (rx_state == RX_BIN_SYNC2) {
            if (b == PROTO_SYNC1) rx_state = RX_BIN_LEN;
            else if (b != PROTO_SYNC0) rx_state = RX_IDLE;
        } else if (rx_state == RX_BIN_LEN) {
            if (b >= 1U && b <= (1U + PROTO_MAX_PAYLOAD)) {
                bin_len = b;
                rx_pkt[0] = b;
                rx_idx = 1U;
                rx_state = RX_BIN_BODY;
            } else {
                rx_state = RX_IDLE;
            }
        } else if (rx_state == RX_BIN_BODY) {
            rx_pkt[rx_idx++] = b;
            if (rx_idx >= (u8)(2U + bin_len)) {
                handle_bin_frame();
                rx_state = RX_IDLE;
                rx_idx = 0U;
            }
        } else if (rx_state == RX_ASCII) {
            if (b == '\r' || b == '\n') {
                rx_pkt[rx_idx] = '\0';
                handle_ascii_line();
                rx_state = RX_IDLE;
                rx_idx = 0U;
            } else if (rx_idx < 20U) {
                rx_pkt[rx_idx++] = b;
            } else {
                rx_state = RX_ASCII_OVF;
            }
        } else {
            if (b == '\r' || b == '\n') {
                uart_puts_ln(ERR_STR[RSP_ERR_ARG]);
                rx_state = RX_IDLE;
                rx_idx = 0U;
            }
        }
    }
}
