/* as608.h - AS608 optical fingerprint driver (Ch2, 57600 bps, 400 ms timeout) */
#ifndef AS608_H
#define AS608_H
#include "config.h"

/* Returns 0..9 on match, 0xFF on failure/timeout */
u8 as608_verify(void);
u8 as608_enroll(u8 page_id);
u8 as608_delete(u8 page_id);

#endif
