/* protocol.h - Dual-mode UART protocol (ASCII text + 0xAA 0x55 binary frames) */
#ifndef PROTOCOL_H
#define PROTOCOL_H
#include "config.h"

void protocol_init(void);
void protocol_poll(void);

#endif
