/* uart.h - UART + 74HC4052 mux (Ch1=BT 9600, Ch2=AS608 57600, Ch3=PC 9600) */
#ifndef UART_H
#define UART_H
#include "config.h"

void uart_init(void);
void uart_select_channel(u8 ch);
void uart_park_default(void);
void uart_rx_flush(void);
u8 uart_rx_ready(void);
u8 uart_rx_read(void);
void uart_putc(u8 c);
void uart_puts_c(const char CODE *s);

#if defined(__SDCC)
ISR(uart_isr, 4);
#endif

#endif
