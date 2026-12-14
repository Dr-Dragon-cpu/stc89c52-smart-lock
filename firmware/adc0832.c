/* adc0832.c - ADC0832 bit-bang driver (CH0=battery, CH1=GL5528 tamper) */
#include "adc0832.h"

static void adc_clk_pulse(void)
{
    ADC_CLK = 0;
    NOP();
    NOP();
    ADC_CLK = 1;
    NOP();
    NOP();
}

void adc_init(void)
{
    ADC_CS = 1;
    ADC_CLK = 0;
    ADC_DIO = 1;
}

static u8 adc_read_once(u8 ch)
{
    u8 i;
    u8 val = 0U;

    ET2 = 0;
    ADC_CS = 1;
    ADC_CLK = 0;
    ADC_DIO = 1;
    ADC_CS = 0;

    ADC_DIO = 1; adc_clk_pulse();                 /* Start */
    ADC_DIO = 1; adc_clk_pulse();                 /* Single-ended */
    ADC_DIO = (ch & 0x01U) ? 1 : 0;
    adc_clk_pulse();                              /* Channel select (3rd rising edge) */

    ADC_CLK = 0;                                  /* 3rd falling edge */
    NOP();
    NOP();
    ADC_DIO = 1;                                  /* Release DIO for DO after 3rd falling edge */

    for (i = 0U; i < 8U; i++) {
        ADC_CLK = 1;
        NOP();
        NOP();
        ADC_CLK = 0;                              /* 4th..11th falling edges */
        NOP();
        NOP();
        val <<= 1;
        if (ADC_DIO) {
            val |= 1U;
        }
    }

    ADC_CS = 1;
    ADC_DIO = 1;
    ET2 = 1;
    return val;
}

u8 adc_read_avg(u8 ch)
{
    u8 i;
    u16 sum = 0U;
    for (i = 0U; i < 4U; i++) {
        sum += adc_read_once(ch);
    }
    return (u8)((sum + 2U) >> 2);
}

/* SSOT §3.4: batt_x100 = ((uint16_t)adc0 * 200U + 25U) / 51U */
u16 adc_to_batt_x100(u8 adc0)
{
    return (u16)(((u16)adc0 * 200U + 25U) / 51U);
}
