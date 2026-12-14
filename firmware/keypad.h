/* keypad.h - 4x4 matrix keypad on P1 with 20 ms debounce */
#ifndef KEYPAD_H
#define KEYPAD_H
#include "config.h"

void keypad_init(void);
u8 keypad_poll_20ms(void);

#endif
