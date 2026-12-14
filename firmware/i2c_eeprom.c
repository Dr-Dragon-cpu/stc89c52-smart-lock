/* i2c_eeprom.c - Software I2C on P0.6(SCL)/P0.7(SDA) for AT24C02 (0x50) */
#include "i2c_eeprom.h"

#define i2c_delay() do { NOP(); NOP(); } while (0)

u8 crc8_update(u8 crc, u8 byte)
{
    u8 b;
    crc ^= byte;
    for (b = 0U; b < 8U; b++) {
        crc = (crc & 0x80U) ? (u8)((crc << 1) ^ 0x07U) : (u8)(crc << 1);
    }
    return crc;
}

u8 crc8_idata(const u8 IDATA *buf, u8 len)
{
    u8 crc = 0x00U;
    while (len--) {
        crc = crc8_update(crc, *buf++);
    }
    return crc;
}

static void i2c_start(void)
{
    I2C_SDA = 1;
    I2C_SCL = 1;
    i2c_delay();
    I2C_SDA = 0;
    i2c_delay();
    I2C_SCL = 0;
}

static void i2c_stop(void)
{
    I2C_SDA = 0;
    I2C_SCL = 1;
    i2c_delay();
    I2C_SDA = 1;
    i2c_delay();
}

static u8 i2c_tx_byte(u8 b)
{
    u8 i;
    u8 ack;
    for (i = 0U; i < 8U; i++) {
        I2C_SDA = (b & 0x80U) ? 1 : 0;
        b <<= 1;
        i2c_delay();
        I2C_SCL = 1;
        i2c_delay();
        I2C_SCL = 0;
    }
    I2C_SDA = 1;
    i2c_delay();
    I2C_SCL = 1;
    i2c_delay();
    ack = I2C_SDA ? 0U : 1U;
    I2C_SCL = 0;
    return ack;
}

static u8 i2c_rx_byte(u8 send_ack)
{
    u8 i;
    u8 val = 0U;
    I2C_SDA = 1;
    for (i = 0U; i < 8U; i++) {
        i2c_delay();
        I2C_SCL = 1;
        i2c_delay();
        val <<= 1;
        if (I2C_SDA) val |= 1U;
        I2C_SCL = 0;
    }
    I2C_SDA = send_ack ? 0 : 1;
    i2c_delay();
    I2C_SCL = 1;
    i2c_delay();
    I2C_SCL = 0;
    I2C_SDA = 1;
    return val;
}

void ee_init(void)
{
    I2C_SCL = 1;
    I2C_SDA = 1;
}

void ee_read_block(u8 addr, u8 IDATA *buf, u8 len)
{
    i2c_start();
    i2c_tx_byte(EEPROM_ADDR_W);
    i2c_tx_byte(addr);
    i2c_start();
    i2c_tx_byte(EEPROM_ADDR_R);
    while (len--) {
        *buf++ = i2c_rx_byte((u8)(len > 0U));
    }
    i2c_stop();
}

/* AT24C02 8-byte page write */
void ee_write_block(u8 addr, const u8 IDATA *buf, u8 len)
{
    u8 chunk;
    u8 tries;
    while (len > 0U) {
        chunk = (u8)(8U - (addr & 0x07U));
        if (chunk > len) chunk = len;

        i2c_start();
        i2c_tx_byte(EEPROM_ADDR_W);
        i2c_tx_byte(addr);
        addr = (u8)(addr + chunk);
        len = (u8)(len - chunk);
        while (chunk--) {
            i2c_tx_byte(*buf++);
        }
        i2c_stop();

        for (tries = 0U; tries < 250U; tries++) {
            i2c_delay();
            i2c_start();
            if (i2c_tx_byte(EEPROM_ADDR_W)) {
                i2c_stop();
                break;
            }
            i2c_stop();
        }
    }
}
