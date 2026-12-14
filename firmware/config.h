/*
 * config.h - Hardware pins, clocks, protocol, and memory config (SSOT v1.0)
 * Target: STC89C52RC / AT89C52 @ 11.0592 MHz, 8192 B Flash, 256 B IRAM, 0 B XRAM
 * Compatible with Keil C51 (Small) and SDCC 4.5 (mcs51).
 */
#ifndef CONFIG_H
#define CONFIG_H

#if defined(__SDCC)
#include <mcs51/8052.h>
#define CODE __code
#define DATA __data
#define IDATA __idata
#define BIT __bit
#define ISR(name, vector) void name(void) __interrupt(vector)
#define ISR_USING(name, vector, bank) void name(void) __interrupt(vector) __using(bank)
#define SBIT_DEF(name, addr) __sbit __at(addr) name
#define NOP() do { __asm nop __endasm; } while (0)
#elif defined(__C51__) || defined(__CX51__)
#include <REG52.H>
#include <intrins.h>
#define CODE code
#define DATA data
#define IDATA idata
#define BIT bit
#define ISR(name, vector) void name(void) interrupt vector
#define ISR_USING(name, vector, bank) void name(void) interrupt vector using bank
#define SBIT_DEF(name, addr) sbit name = addr
#define NOP() _nop_()
#else
#error "Use Keil C51 or SDCC mcs51"
#endif

typedef unsigned char u8;
typedef signed char i8;
typedef unsigned int u16;
typedef signed int i16;

/* Clock & Timers (11.0592 MHz, 1 machine cycle = 1.085069 us) */
#define FOSC_HZ             11059200UL
#define SERVO_PERIOD_TICKS  18432U   /* 20.000 ms (50 Hz) */
#define SERVO_TICKS_LOCK    461U     /* 0.50 ms -> 0 deg */
#define SERVO_TICKS_UNLOCK  1382U    /* 1.50 ms -> 90 deg */
#define SERVO_TICKS_180     2304U    /* 2.50 ms -> 180 deg */

#define TIMER1_9600         0xFAU    /* SMOD=1 -> 9600 bps, 0.00% err */
#define TIMER1_57600        0xFFU    /* SMOD=1 -> 57600 bps, 0.00% err */
#define TIMER2_RCAP_H       0xF8U    /* 1843 ticks = 2.000 ms */
#define TIMER2_RCAP_L       0xCDU
#define TICKS_PER_SEC       500U     /* 500 * 2 ms = 1 s */

/* 74HC4052 Channels */
#define UART_CH_IDLE        0U       /* S1=0, S0=0 */
#define UART_CH_BT          1U       /* S1=0, S0=1 (HC-05D, 9600 bps) */
#define UART_CH_FP          2U       /* S1=1, S0=0 (AS608, 57600 bps) */
#define UART_CH_PC          3U       /* S1=1, S0=1 (USB-TTL, 9600 bps) */

/* Lock & Thresholds */
#define LOCK_STATE_LOCKED   0U
#define LOCK_STATE_OPEN     1U
#define LOCK_STATE_LOCKOUT  2U
#define LOCK_STATE_ALARM    3U

#define PWD_LEN             6U
#define MAX_FAIL_CNT        3U
#define LOCKOUT_SEC         30U
#define AUTO_RELOCK_SEC     5U
#define ADC_LOWBAT_TH       110U     /* < 4.30 V */
#define ADC_TAMPER_HI       120U     /* GL5528 bright */
#define ADC_TAMPER_LO       90U      /* hysteresis clear */
#define FP_STEP_TIMEOUT_T2  200U     /* 200 * 2 ms = 400 ms */
#define FP_MAX_ID           9U       /* IDs 0..9 */

/* AT24C02 EEPROM Map (7-bit 0x50) */
#define EEPROM_ADDR_W       0xA0U
#define EEPROM_ADDR_R       0xA1U
#define EE_MAGIC0           0xA5U
#define EE_MAGIC1           0x5AU
#define EE_VERSION          0x01U
#define EE_HDR_ADDR         0x00U
#define EE_HDR_BAK_ADDR     0x20U    /* Hot backup copy of 20 B header */
#define EE_HDR_SIZE         20U      /* 0x00..0x13 (backup 0x20..0x33) */
#define EE_LOG_BASE         0x40U
#define EE_LOG_SLOTS        16U
#define EE_LOG_SIZE         8U

/* Audit Events & Methods */
#define EVT_UNLOCK          1U
#define EVT_LOCK            2U
#define EVT_FAIL            3U
#define EVT_LOCKOUT         4U
#define EVT_TAMPER          5U
#define EVT_LOWBAT          6U
#define EVT_PWD_CHG         7U
#define EVT_FP_ADD          8U
#define EVT_FP_DEL          9U

#define METHOD_KEYPAD       1U
#define METHOD_FP           2U
#define METHOD_BT           3U
#define METHOD_PC           4U
#define METHOD_INDOOR       5U
#define METHOD_SYS          6U

/* Binary Protocol */
#define PROTO_SYNC0         0xAAU
#define PROTO_SYNC1         0x55U
#define PROTO_MAX_PAYLOAD   16U
#define CMD_GET_STATUS      0x01U
#define CMD_UNLOCK          0x02U
#define CMD_LOCK            0x03U
#define CMD_SET_PWD         0x04U
#define CMD_GET_LOG         0x05U
#define CMD_FP_ENROLL       0x06U
#define CMD_FP_DELETE       0x07U
#define CMD_CLR_ALARM       0x08U
#define RSP_OK              0x00U
#define RSP_ERR_PWD         0x01U
#define RSP_ERR_LOCKOUT     0x02U
#define RSP_ERR_FP          0x03U
#define RSP_ERR_ARG         0x04U
#define RSP_ERR_CRC         0x05U

/* Keypad */
#define KEY_NONE            0x00U

/* 74HC595 U_SR2 LED Masks */
#define LED_GREEN_MASK      0x10U    /* Q4: Unlocked */
#define LED_RED_MASK        0x20U    /* Q5: Alarm / Lockout */
#define LED_BLUE_MASK       0x40U    /* Q6: BT Online */

/* 32-Pin Hardware Allocation (P0, P1, P2, P3) */
/* P0.0-P0.3: LCD1602 D4-D7 (10k pull-up) */
SBIT_DEF(LCD_D4,     0x80);
SBIT_DEF(LCD_D5,     0x81);
SBIT_DEF(LCD_D6,     0x82);
SBIT_DEF(LCD_D7,     0x83);
SBIT_DEF(LCD_RS,     0x84);          /* P0.4 */
SBIT_DEF(LCD_E,      0x85);          /* P0.5 */
SBIT_DEF(I2C_SCL,    0x86);          /* P0.6 (4.7k pull-up) */
SBIT_DEF(I2C_SDA,    0x87);          /* P0.7 (4.7k pull-up) */

/* P1.0-P1.3: Matrix Rows, P1.4-P1.7: Matrix Cols */
SBIT_DEF(KEY_R0,     0x90);
SBIT_DEF(KEY_R1,     0x91);
SBIT_DEF(KEY_R2,     0x92);
SBIT_DEF(KEY_R3,     0x93);
SBIT_DEF(KEY_C0,     0x94);
SBIT_DEF(KEY_C1,     0x95);
SBIT_DEF(KEY_C2,     0x96);
SBIT_DEF(KEY_C3,     0x97);

/* P2.0-P2.2: Dual 74HC595 */
SBIT_DEF(SR_DS,      0xA0);          /* P2.0 */
SBIT_DEF(SR_SHCP,    0xA1);          /* P2.1 */
SBIT_DEF(SR_STCP,    0xA2);          /* P2.2 */
/* P2.3-P2.5: ADC0832 */
SBIT_DEF(ADC_CS,     0xA3);          /* P2.3 */
SBIT_DEF(ADC_CLK,    0xA4);          /* P2.4 */
SBIT_DEF(ADC_DIO,    0xA5);          /* P2.5 */
/* P2.6-P2.7: 74HC4052 Select */
SBIT_DEF(UART_S0,    0xA6);          /* P2.6 */
SBIT_DEF(UART_S1,    0xA7);          /* P2.7 */

/* P3.0-P3.7: UART, Interrupts, Servo, Buzzer, Status, Reed */
SBIT_DEF(UART_RXD,   0xB0);          /* P3.0 */
SBIT_DEF(UART_TXD,   0xB1);          /* P3.1 */
SBIT_DEF(FP_WAK,     0xB2);          /* P3.2 (high active) */
SBIT_DEF(BTN_INDOOR, 0xB3);          /* P3.3 / INT1 (falling edge) */
SBIT_DEF(SERVO_PWM,  0xB4);          /* P3.4 */
SBIT_DEF(BUZZER_CTL, 0xB5);          /* P3.5 (0=beep, 1=silent) */
SBIT_DEF(HC05_STATE, 0xB6);          /* P3.6 (high=BT connected) */
SBIT_DEF(DOOR_REED,  0xB7);          /* P3.7 (0=closed, 1=open) */

#endif
