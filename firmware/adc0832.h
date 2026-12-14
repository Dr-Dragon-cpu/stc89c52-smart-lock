/* adc0832.h - ADC0832 dual-channel driver on P2.3-P2.5 */
#ifndef ADC0832_H
#define ADC0832_H
#include "config.h"

void adc_init(void);
u8 adc_read_avg(u8 ch);
u16 adc_to_batt_x100(u8 adc0);

#endif
