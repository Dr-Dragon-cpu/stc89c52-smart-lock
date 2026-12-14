/* lcd1602.h - 4-bit write-only LCD1602 on P0.0-P0.5 */
#ifndef LCD1602_H
#define LCD1602_H
#include "config.h"

void lcd_init(void);
void lcd_clear(void);
void lcd_set_cursor(u8 row, u8 col);
void lcd_putc(u8 ch);
void lcd_puts_c(const char CODE *s);
void lcd_put_dec2(u8 v);
void lcd_put_line_c(u8 row, const char CODE *s);
void lcd_scroll_welcome(void);

#endif
