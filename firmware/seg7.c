/* seg7.c - Dual 74HC595 display buffer & LED mask (shifted by timer2_tick_isr) */
#include "seg7.h"

volatile u8 DATA seg7_buf[4] = {0x40U, 0x40U, 0x40U, 0x40U};
volatile u8 DATA seg7_led_mask = 0U;

static const u8 CODE DIGIT_TAB[10] = {
    0x3FU, 0x06U, 0x5BU, 0x4FU, 0x66U, 0x6DU, 0x7DU, 0x07U, 0x7FU, 0x6FU
};

static const u8 CODE CHAR_TAB[][2] = {
    {'-', 0x40U}, {'A', 0x77U}, {'E', 0x79U}, {'F', 0x71U},
    {'L', 0x38U}, {'n', 0x54U}, {'O', 0x3FU}, {'P', 0x73U},
    {'r', 0x50U}, {'S', 0x6DU}, {'U', 0x3EU}
};

static u8 encode_char(u8 ch)
{
    u8 i;
    if (ch >= '0' && ch <= '9') {
        return DIGIT_TAB[ch - '0'];
    }
    for (i = 0U; i < (u8)(sizeof(CHAR_TAB) / sizeof(CHAR_TAB[0])); i++) {
        if (CHAR_TAB[i][0] == ch) {
            return CHAR_TAB[i][1];
        }
    }
    return 0x00U;
}

void seg7_init(void)
{
    SR_DS = 0;
    SR_SHCP = 0;
    SR_STCP = 0;
    seg7_set_text4("----");
    seg7_set_leds(0U);
}

/* pos_dp: bits 0..1 = digit pos (0..3), bit 7 (0x80) = decimal point */
void seg7_set_char(u8 pos_dp, u8 ch)
{
    u8 pat = encode_char(ch);
    if (pos_dp & 0x80U) {
        pat |= 0x80U;
    }
    seg7_buf[pos_dp & 0x03U] = pat;
}

void seg7_set_text4(const char CODE *s)
{
    u8 i;
    for (i = 0U; i < 4U; i++) {
        seg7_buf[i] = encode_char((u8)s[i]);
    }
}

void seg7_set_leds(u8 mask)
{
    seg7_led_mask = (u8)(mask & 0x70U);
}
