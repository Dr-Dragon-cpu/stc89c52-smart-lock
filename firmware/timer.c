/* timer.c - Timer0 SG90 50Hz PWM (PT0=1), Timer2 2ms tick, INT1 indoor unlock */
#include "timer.h"
#include "seg7.h"

volatile BIT g_flag_2ms = 0;
volatile BIT g_flag_1s = 0;
volatile BIT g_indoor_req = 0;
volatile BIT g_buzzer_alarm = 0;
volatile u8 DATA g_tick_2ms = 0U;

static volatile u16 DATA servo_pulse = SERVO_TICKS_LOCK;
static volatile BIT servo_high = 0;
static volatile u16 DATA sec_subcnt = 0U;
static volatile u8 DATA alarm_phase = 0U;
static volatile u8 DATA beep_ticks = 0U;
static u8 DATA seg7_scan_idx = 0U;
static const u8 CODE SEG7_COL_MASK[4] = {0x01U, 0x02U, 0x04U, 0x08U};

void timer_init(void)
{
    SERVO_PWM = 0;
    BUZZER_CTL = 1;

    TMOD = 0x21U;
    servo_pulse = SERVO_TICKS_LOCK;
    servo_high = 0;
    TH0 = 0xFCU;
    TL0 = 0x00U;
    PT0 = 1;
    ET0 = 1;
    TR0 = 1;

    T2CON = 0x00U;
    RCAP2H = TIMER2_RCAP_H;
    RCAP2L = TIMER2_RCAP_L;
    TH2 = TIMER2_RCAP_H;
    TL2 = TIMER2_RCAP_L;
    PT2 = 0;
    ET2 = 1;
    TR2 = 1;

    IT1 = 1;
    EX1 = 1;
}

void timer_set_servo(u16 pulse_ticks)
{
    ET0 = 0;
    servo_pulse = pulse_ticks;
    ET0 = 1;
}

void timer_delay_2ms(u8 ticks)
{
    u8 start = g_tick_2ms;
    while ((u8)(g_tick_2ms - start) < ticks) {
    }
}

void timer_beep(u8 ticks_2ms)
{
    ET2 = 0;
    if (ticks_2ms > beep_ticks) {
        beep_ticks = ticks_2ms;
    }
    ET2 = 1;
}

ISR_USING(timer0_pwm_isr, 1, 1)
{
    u16 reload;
    TR0 = 0;
    if (servo_high) {
        SERVO_PWM = 0;
        servo_high = 0;
        reload = 65536U - (SERVO_PERIOD_TICKS - servo_pulse);
    } else {
        SERVO_PWM = 1;
        servo_high = 1;
        reload = 65536U - servo_pulse;
    }
    TH0 = (u8)(reload >> 8);
    TL0 = (u8)(reload & 0xFFU);
    TR0 = 1;
}

ISR(ext1_indoor_isr, 2)
{
    g_indoor_req = 1;
}

/* Strict leaf ISR: dual 74HC595 16-bit shift inlined with zero calls */
ISR_USING(timer2_tick_isr, 5, 2)
{
    u8 pass;
    u8 b;
    u8 i;

    TF2 = 0;
    g_tick_2ms++;
    g_flag_2ms = 1;

    b = (u8)(SEG7_COL_MASK[seg7_scan_idx] | seg7_led_mask);
    for (pass = 0U; pass < 2U; pass++) {
        for (i = 0U; i < 8U; i++) {
            SR_SHCP = 0;
            SR_DS = (b & 0x80U) ? 1 : 0;
            b <<= 1;
            SR_SHCP = 1;
        }
        b = seg7_buf[seg7_scan_idx];
    }
    SR_STCP = 0;
    NOP();
    SR_STCP = 1;
    NOP();
    SR_STCP = 0;
    seg7_scan_idx = (u8)((seg7_scan_idx + 1U) & 0x03U);

    if (g_buzzer_alarm) {
        alarm_phase++;
        if (alarm_phase >= 250U) {
            alarm_phase = 0U;
        }
        BUZZER_CTL = (alarm_phase < 100U) ? 0 : 1;
    } else if (beep_ticks > 0U) {
        beep_ticks--;
        BUZZER_CTL = 0;
    } else {
        BUZZER_CTL = 1;
    }

    sec_subcnt++;
    if (sec_subcnt >= TICKS_PER_SEC) {
        sec_subcnt = 0U;
        g_flag_1s = 1;
    }
}
