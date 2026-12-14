/* i2c_eeprom.h - Software I2C & AT24C02 EEPROM + CRC-8/SMBus helper */
#ifndef I2C_EEPROM_H
#define I2C_EEPROM_H
#include "config.h"

u8 crc8_update(u8 crc, u8 byte);
u8 crc8_idata(const u8 IDATA *buf, u8 len);
void ee_init(void);
void ee_read_block(u8 addr, u8 IDATA *buf, u8 len);
void ee_write_block(u8 addr, const u8 IDATA *buf, u8 len);

#endif
