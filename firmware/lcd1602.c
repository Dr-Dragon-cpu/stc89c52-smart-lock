/* lcd1602.c - 4-bit LCD1602 driver (preserves P0.6/P0.7 I2C pins) */
#include "lcd1602.h"
#include "timer.h"

static void lcd_delay_us(u8 n)
{
    while (n--) {
        NOP();
    }
}

static void lcd_write_nibble(u8 nib)
{
    LCD_D4 = (nib & 0x01U) ? 1 : 0;
    LCD_D5 = (nib & 0x02U) ? 1 : 0;
    LCD_D6 = (nib & 0x04U) ? 1 : 0;
    LCD_D7 = (nib & 0x08U) ? 1 : 0;
    LCD_E = 1;
    lcd_delay_us(4U);
    LCD_E = 0;
    lcd_delay_us(4U);
}

static void lcd_send(u8 val, u8 rs)
{
    LCD_RS = rs ? 1 : 0;
    lcd_write_nibble((u8)(val >> 4));
    lcd_write_nibble((u8)(val & 0x0FU));
    lcd_delay_us(40U);
}

void lcd_init(void)
{
    LCD_E = 0;
    LCD_RS = 0;
    timer_delay_2ms(10U);

    lcd_write_nibble(0x03U);
    timer_delay_2ms(4U);
    lcd_write_nibble(0x03U);
    timer_delay_2ms(2U);
    lcd_write_nibble(0x03U);
    timer_delay_2ms(2U);
    lcd_write_nibble(0x02U);
    timer_delay_2ms(2U);

    lcd_send(0x28U, 0U);
    lcd_send(0x0CU, 0U);
    lcd_send(0x06U, 0U);
    lcd_clear();
}

void lcd_clear(void)
{
    lcd_send(0x01U, 0U);
    timer_delay_2ms(2U);
}

void lcd_set_cursor(u8 row, u8 col)
{
    lcd_send((u8)((row == 0U ? 0x80U : 0xC0U) + col), 0U);
}

void lcd_putc(u8 ch)
{
    lcd_send(ch, 1U);
}

void lcd_puts_c(const char CODE *s)
{
    while (*s) {
        lcd_send((u8)(*s), 1U);
        s++;
    }
}

void lcd_put_dec2(u8 v)
{
    lcd_putc((u8)('0' + (u8)(v / 10U)));
    lcd_putc((u8)('0' + (u8)(v % 10U)));
}

void lcd_put_line_c(u8 row, const char CODE *s)
{
    u8 i;
    lcd_set_cursor(row, 0U);
    for (i = 0U; i < 16U; i++) {
        if (*s) {
            lcd_send((u8)(*s), 1U);
            s++;
        } else {
            lcd_send(' ', 1U);
        }
    }
}

/* Hardware display-shift right-to-left welcome banner on row 0 */
void lcd_scroll_welcome(void)
{
    u8 i;
    lcd_set_cursor(0U, 16U);
    lcd_puts_c("SMART LOCK V1.0");
    for (i = 0U; i < 16U; i++) {
        lcd_send(0x18U, 0U); /* Shift display left */
        timer_delay_2ms(35U);
    }
    timer_delay_2ms(150U);
    lcd_clear();
}
