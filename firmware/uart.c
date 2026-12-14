/* uart.c - 8051 UART0 + Timer1 baud generator + 74HC4052 channel mux */
#include "uart.h"

#define UART_RX_BUF_LEN 24U

static volatile u8 IDATA rx_buf[UART_RX_BUF_LEN];
static volatile u8 DATA rx_head = 0U;
static volatile u8 DATA rx_tail = 0U;
static volatile BIT tx_busy = 0;
static u8 DATA cur_channel = UART_CH_PC;

void uart_init(void)
{
    PCON |= 0x80U;
    SCON = 0x50U;
    TR1 = 0;
    TH1 = TIMER1_9600;
    TL1 = TIMER1_9600;
    TR1 = 1;
    PS = 1;
    ES = 1;
    uart_select_channel(UART_CH_PC);
}

void uart_select_channel(u8 ch)
{
    u8 d;
    while (tx_busy) {
    }
    ES = 0;
    TR1 = 0;
    UART_S0 = (ch & 0x01U) ? 1 : 0;
    UART_S1 = (ch & 0x02U) ? 1 : 0;
    TH1 = (ch == UART_CH_FP) ? TIMER1_57600 : TIMER1_9600;
    TL1 = TH1;
    cur_channel = ch;
    for (d = 0U; d < 20U; d++) {
        NOP();
    }
    RI = 0;
    TI = 0;
    rx_head = 0U;
    rx_tail = 0U;
    TR1 = 1;
    ES = 1;
}

void uart_park_default(void)
{
    u8 target = HC05_STATE ? UART_CH_BT : UART_CH_PC;
    if (cur_channel != target) {
        uart_select_channel(target);
    }
}

void uart_rx_flush(void)
{
    ES = 0;
    rx_head = 0U;
    rx_tail = 0U;
    ES = 1;
}

u8 uart_rx_ready(void)
{
    return (u8)(rx_head != rx_tail);
}

u8 uart_rx_read(void)
{
    u8 b;
    ES = 0;
    b = rx_buf[rx_tail];
    rx_tail++;
    if (rx_tail >= UART_RX_BUF_LEN) {
        rx_tail = 0U;
    }
    ES = 1;
    return b;
}

void uart_putc(u8 c)
{
    while (tx_busy) {
    }
    tx_busy = 1;
    SBUF = c;
}

void uart_puts_c(const char CODE *s)
{
    while (*s) {
        uart_putc((u8)(*s));
        s++;
    }
}

ISR(uart_isr, 4)
{
    if (RI) {
        u8 next = (u8)(rx_head + 1U);
        u8 b = SBUF;
        RI = 0;
        if (next >= UART_RX_BUF_LEN) {
            next = 0U;
        }
        if (next != rx_tail) {
            rx_buf[rx_head] = b;
            rx_head = next;
        }
    }
    if (TI) {
        TI = 0;
        tx_busy = 0;
    }
}
