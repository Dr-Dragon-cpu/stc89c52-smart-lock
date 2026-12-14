/* main.c - STC89C52RC Smart Lock Entry (8 KB Flash, 0 B XRAM) */
#include "config.h"
#include "timer.h"
#include "seg7.h"
#include "keypad.h"
#include "lcd1602.h"
#include "adc0832.h"
#include "i2c_eeprom.h"
#include "uart.h"
#include "protocol.h"
#include "lock_core.h"

void main(void)
{
    u8 tick20 = 0U;
    u8 indoor_cd = 0U;

    /* Power-on safety: servo off, buzzer silent */
    SERVO_PWM = 0;
    BUZZER_CTL = 1;

    seg7_init();
    keypad_init();
    adc_init();
    ee_init();
    timer_init();
    uart_init();
    EA = 1;

    lcd_init();
    lcd_scroll_welcome();
    lock_init();
    protocol_init();

    while (1) {
        uart_park_default();
        protocol_poll();

        if (g_indoor_req) {
            g_indoor_req = 0;
            if (indoor_cd == 0U) {
                indoor_cd = 25U; /* 500 ms debounce */
                lock_handle_indoor_btn();
            }
        }

        if (g_flag_2ms) {
            g_flag_2ms = 0;
            tick20++;
            if (tick20 >= 10U) {
                tick20 = 0U;
                if (indoor_cd > 0U) {
                    indoor_cd--;
                }
                lock_tick_20ms();
            }
        }

        if (g_flag_1s) {
            g_flag_1s = 0;
            lock_tick_1s();
        }
    }
}
