/* keypad.c - 4x4 matrix keypad (P1.0-P1.3 rows, P1.4-P1.7 cols) */
#include "keypad.h"

static const u8 CODE KEY_MAP[4][4] = {
    {'1', '2', '3', 'A'},
    {'4', '5', '6', 'B'},
    {'7', '8', '9', 'C'},
    {'*', '0', '#', 'D'}
};

static u8 DATA last_raw = KEY_NONE;
static u8 DATA stable_key = KEY_NONE;

void keypad_init(void)
{
    P1 = 0xFFU;
    last_raw = KEY_NONE;
    stable_key = KEY_NONE;
}

static u8 scan_raw(void)
{
    u8 r;
    u8 c;
    u8 cols;
    u8 row_mask = 0xFEU;

    for (r = 0U; r < 4U; r++) {
        P1 = row_mask;
        row_mask = (u8)((row_mask << 1) | 0x01U);
        NOP();
        NOP();
        cols = (u8)((P1 >> 4) & 0x0FU);
        if (cols != 0x0FU) {
            for (c = 0U; c < 4U; c++) {
                if ((cols & 0x01U) == 0U) {
                    P1 = 0xFFU;
                    return KEY_MAP[r][c];
                }
                cols >>= 1;
            }
        }
    }
    P1 = 0xFFU;
    return KEY_NONE;
}

/* Call every 20 ms; returns key code once on rising press edge */
u8 keypad_poll_20ms(void)
{
    u8 raw = scan_raw();
    u8 evt = KEY_NONE;

    if (raw == last_raw) {
        if (raw != stable_key) {
            stable_key = raw;
            if (stable_key != KEY_NONE) {
                evt = stable_key;
            }
        }
    }
    last_raw = raw;
    return evt;
}
