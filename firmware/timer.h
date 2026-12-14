/* timer.h - Timer0 SG90 PWM, Timer1 UART baud, Timer2 2ms system tick & INT1 */
#ifndef TIMER_H
#define TIMER_H
#include "config.h"

extern volatile BIT g_flag_2ms;
extern volatile BIT g_flag_1s;
extern volatile BIT g_indoor_req;
extern volatile BIT g_buzzer_alarm;
extern volatile u8 DATA g_tick_2ms;

void timer_init(void);
void timer_set_servo(u16 pulse_ticks);
void timer_delay_2ms(u8 ticks);
void timer_beep(u8 ticks_2ms);

#if defined(__SDCC)
ISR_USING(timer0_pwm_isr, 1, 1);
ISR(ext1_indoor_isr, 2);
ISR_USING(timer2_tick_isr, 5, 2);
#endif

#endif
