/* lock_core.h - Smart lock state machine, keypad UI, sensors, EEPROM logs */
#ifndef LOCK_CORE_H
#define LOCK_CORE_H
#include "config.h"

extern u8 IDATA g_ee_hdr[EE_HDR_SIZE];
extern u8 IDATA g_ee_slot[EE_LOG_SIZE];
extern u8 IDATA g_batt_d[3];
extern u8 IDATA g_adc1_d[3];
extern u8 DATA g_lock_state;
extern u8 DATA g_lockout_sec;
extern u16 DATA g_batt_x100;
extern u8 DATA g_adc1_val;

void lock_init(void);
void lock_tick_20ms(void);
void lock_tick_1s(void);
void lock_handle_indoor_btn(void);

u8 lock_cmd_unlock(const u8 IDATA *pwd6, u8 method);
u8 lock_cmd_lock(u8 method);
u8 lock_cmd_set_pwd(const u8 IDATA *old6, const u8 IDATA *new6, u8 method);
u8 lock_cmd_fp_enroll(u8 id, u8 method);
u8 lock_cmd_fp_delete(u8 id, u8 method);
u8 lock_cmd_clr_alarm(void);
u8 lock_get_flags(void);
u8 lock_read_log_idx(u8 idx);

#endif
