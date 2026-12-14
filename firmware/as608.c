/* as608.c - AS608 packet subset (GenImg/Img2Tz/Search/RegModel/Store/DeleteChar) */
#include "as608.h"
#include "uart.h"
#include "timer.h"

static u8 IDATA as_rx[3];
static u16 DATA as_sum;

static const u8 CODE AS_PKT_LEN[13] = {
    0U, 3U, 4U, 0U, 8U, 3U, 6U, 0U, 0U, 0U, 0U, 0U, 7U
};

static void as_put(u8 b)
{
    uart_putc(b);
    as_sum += b;
}

static u8 as608_step(u8 cmd, u8 arg1)
{
    u8 start;
    u8 cnt = 0U;
    u8 len_l = 0U;
    u8 rx_hi = 0U;
    u8 b;

    uart_rx_flush();
    uart_putc(0xEFU); uart_putc(0x01U);
    for (b = 0U; b < 4U; b++) uart_putc(0xFFU);
    as_sum = 0U;
    as_put(0x01U);
    as_put(0x00U);
    as_put(AS_PKT_LEN[cmd]);
    as_put(cmd);

    if (cmd == 0x02U) {
        as_put(arg1);
    } else if (cmd == 0x04U) {
        as_put(0x01U); as_put(0x00U); as_put(0x00U); as_put(0x00U); as_put(0x0AU);
    } else if (cmd == 0x06U) {
        as_put(0x01U); as_put(0x00U); as_put(arg1);
    } else if (cmd == 0x0CU) {
        as_put(0x00U); as_put(arg1); as_put(0x00U); as_put(0x01U);
    }
    uart_putc((u8)(as_sum >> 8));
    uart_putc((u8)(as_sum & 0xFFU));

    as_rx[0] = 0xFFU;
    start = g_tick_2ms;
    while ((u8)(g_tick_2ms - start) < (u8)FP_STEP_TIMEOUT_T2) {
        if (!uart_rx_ready()) continue;
        b = uart_rx_read();
        if (cnt == 0U) {
            if (b == 0xEFU) cnt = 1U;
        } else if (cnt == 1U) {
            cnt = (b == 0x01U) ? 2U : (b == 0xEFU ? 1U : 0U);
        } else {
            if (cnt == 6U) {
                if (b != 0x07U) return 0U;
                as_sum = b;
            } else if (cnt == 7U) {
                if (b != 0x00U) return 0U;
            } else if (cnt == 8U) {
                if (b < 3U || b > 12U) return 0U;
                len_l = b;
                as_sum += b;
            } else if (cnt >= 9U) {
                if (cnt < (u8)(7U + len_l)) {
                    as_sum += b;
                    if ((u8)(cnt - 9U) < 3U) as_rx[cnt - 9U] = b;
                } else if (cnt == (u8)(7U + len_l)) {
                    rx_hi = b;
                } else {
                    if (rx_hi != (u8)(as_sum >> 8) || b != (u8)(as_sum & 0xFFU)) {
                        as_rx[0] = 0xFFU;
                        return 0U;
                    }
                    return (u8)(as_rx[0] == 0x00U && (cmd != 0x04U || len_l >= 7U));
                }
            }
            cnt++;
        }
    }
    as_rx[0] = 0xFFU;
    return 0U;
}

static u8 as_capture(u8 buf_id)
{
    u8 retry;
    for (retry = 0U; retry <= 3U; retry++) {
        if (as608_step(0x01U, 0U)) {
            return as608_step(0x02U, buf_id);
        }
        if (as_rx[0] != 0x02U) {
            return 0U;
        }
        timer_delay_2ms(25U);
    }
    return 0U;
}

u8 as608_verify(void)
{
    u8 id = 0xFFU;
    uart_select_channel(UART_CH_FP);
    if (as_capture(1U) && as608_step(0x04U, 0U)) {
        id = as_rx[2];
    }
    uart_park_default();
    return id;
}

u8 as608_enroll(u8 page_id)
{
    u8 ok = 0U;
    if (page_id > FP_MAX_ID) return 0U;
    uart_select_channel(UART_CH_FP);
    if (as_capture(1U) && as_capture(2U) &&
        as608_step(0x05U, 0U) && as608_step(0x06U, page_id)) {
        ok = 1U;
    }
    uart_park_default();
    return ok;
}

u8 as608_delete(u8 page_id)
{
    u8 ok = 0U;
    if (page_id > FP_MAX_ID) return 0U;
    uart_select_channel(UART_CH_FP);
    ok = as608_step(0x0CU, page_id);
    uart_park_default();
    return ok;
}
