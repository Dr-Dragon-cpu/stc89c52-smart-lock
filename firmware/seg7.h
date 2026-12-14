/* seg7.h - Dual 74HC595 4-digit CC 7-segment display + 3 status LEDs */
#ifndef SEG7_H
#define SEG7_H
#include "config.h"

extern volatile u8 DATA seg7_buf[4];
extern volatile u8 DATA seg7_led_mask;

void seg7_init(void);
void seg7_set_char(u8 pos_dp, u8 ch);
void seg7_set_text4(const char CODE *s);
void seg7_set_leds(u8 mask);

#endif
