/* lock_core.c - Core state machine, keypad handler, sensor polling, EEPROM audit */
#include "lock_core.h"
#include "timer.h"
#include "keypad.h"
#include "lcd1602.h"
#include "seg7.h"
#include "adc0832.h"
#include "i2c_eeprom.h"
#include "as608.h"

#define UI_MODE_IDLE     0U
#define UI_MODE_OLD_PWD  1U
#define UI_MODE_NEW_PWD  2U

u8 IDATA g_ee_hdr[EE_HDR_SIZE];
u8 IDATA g_ee_slot[EE_LOG_SIZE];
u8 IDATA g_batt_d[3];
u8 IDATA g_adc1_d[3];
static u8 IDATA key_buf[PWD_LEN];

u8 DATA g_lock_state = LOCK_STATE_LOCKED;
u8 DATA g_lockout_sec = 0U;
u16 DATA g_batt_x100 = 500U;
u8 DATA g_adc1_val = 0U;

static u8 DATA key_len = 0U;
static u8 DATA ui_mode = UI_MODE_IDLE;
static u8 DATA seg_view = 0U;
static u8 DATA open_sec = 0U;
static u8 DATA adc0_val = 128U;
static u8 DATA next_seq = 1U;
static u8 DATA msg_hold_sec = 0U;
static u8 DATA msg_id = 0U;

static BIT lowbat_flag = 0;
static BIT tamper_flag = 0;
static BIT door_opened_seen = 0;
static BIT fp_wak_prev = 0;

static const char CODE * CODE MSG_TAB[10] = {
    "", "UNLOCKED", "LOCKOUT 30S", "WRONG PWD", "LOCKED OUT",
    "FP SCAN...", "FP FAIL", "NEED 6 DIG", "PWD SAVED", "TAMPER!"
};

static u8 is_6digits(const u8 IDATA *p)
{
    u8 i;
    for (i = 0U; i < PWD_LEN; i++) {
        if (p[i] < '0' || p[i] > '9') return 0U;
    }
    return 1U;
}

static u8 pwd_eq(const u8 IDATA *a, const u8 IDATA *b)
{
    u8 i;
    for (i = 0U; i < PWD_LEN; i++) {
        if (a[i] != b[i]) return 0U;
    }
    return 1U;
}

static u8 auth_pwd(const u8 IDATA *p)
{
    return (u8)(pwd_eq(p, &g_ee_hdr[4]) || pwd_eq(p, &g_ee_hdr[10]));
}

static u8 hdr_valid(void)
{
    return (u8)(g_ee_hdr[0] == EE_MAGIC0 && g_ee_hdr[1] == EE_MAGIC1 &&
                g_ee_hdr[2] == EE_VERSION &&
                crc8_idata(g_ee_hdr, EE_HDR_SIZE - 1U) == g_ee_hdr[EE_HDR_SIZE - 1U]);
}

static void save_header(void)
{
    g_ee_hdr[EE_HDR_SIZE - 1U] = crc8_idata(g_ee_hdr, EE_HDR_SIZE - 1U);
    ee_write_block(EE_HDR_ADDR, g_ee_hdr, EE_HDR_SIZE);
    ee_write_block(EE_HDR_BAK_ADDR, g_ee_hdr, EE_HDR_SIZE);
}

static void append_log(u8 evt, u8 method, u8 param_id)
{
    u8 IDATA *p = g_ee_slot;
    u8 head = g_ee_hdr[16] & 0x0FU;
    *p++ = next_seq++;
    *p++ = evt;
    *p++ = method;
    *p++ = param_id;
    *p++ = (u8)((g_batt_d[0] - '0') * 10U + (g_batt_d[1] - '0'));
    *p++ = lock_get_flags();
    *p++ = 0U;
    *p = crc8_idata(g_ee_slot, 7U);
    ee_write_block((u8)(EE_LOG_BASE + head * EE_LOG_SIZE), g_ee_slot, EE_LOG_SIZE);

    g_ee_hdr[16] = (u8)((head + 1U) & 0x0FU);
    if (g_ee_hdr[17] < EE_LOG_SLOTS) g_ee_hdr[17]++;
    save_header();
}

static void apply_new_pwd(const u8 IDATA *new6, u8 method)
{
    u8 i;
    for (i = 0U; i < PWD_LEN; i++) g_ee_hdr[4U + i] = new6[i];
    save_header();
    append_log(EVT_PWD_CHG, method, 0U);
}

static void fmt_3d(u16 v, u8 IDATA *out)
{
    u8 d = '0';
    u8 r;
    v = (v > 999U) ? 999U : v;
    while (v >= 100U) {
        v -= 100U;
        d++;
    }
    r = (u8)v;
    *out++ = d;
    *out++ = (u8)('0' + (u8)(r / 10U));
    *out = (u8)('0' + (u8)(r % 10U));
}

static void update_outputs(void)
{
    u8 leds = 0U;
    if (g_lock_state == LOCK_STATE_OPEN) {
        timer_set_servo(SERVO_TICKS_UNLOCK);
        leds |= LED_GREEN_MASK;
    } else {
        timer_set_servo(SERVO_TICKS_LOCK);
    }
    if (g_lock_state == LOCK_STATE_LOCKOUT || g_lock_state == LOCK_STATE_ALARM) {
        leds |= LED_RED_MASK;
        g_buzzer_alarm = 1;
    } else {
        g_buzzer_alarm = 0;
    }
    if (HC05_STATE) leds |= LED_BLUE_MASK;
    seg7_set_leds(leds);
}

static void seg7_put_dec2(u8 pos, u8 v)
{
    seg7_set_char(pos, (u8)('0' + (u8)(v / 10U)));
    seg7_set_char((u8)(pos + 1U), (u8)('0' + (u8)(v % 10U)));
}

static void sync_ui(void)
{
    u8 i;
    if (ui_mode != UI_MODE_IDLE || key_len > 0U) {
        seg7_set_char(0U, (ui_mode == UI_MODE_IDLE) ? 'P' : 'A');
        seg7_buf[1] = 0x40U;
        seg7_buf[2] = 0x40U;
        seg7_set_char(3U, (u8)('0' + key_len));
    } else if (seg_view == 1U || seg_view == 2U) {
        const u8 IDATA *d = g_adc1_d;
        u8 c0 = 'L';
        u8 p1 = 1U;
        if (seg_view == 1U) {
            d = g_batt_d;
            c0 = 'U';
            p1 = 0x81U;
        }
        seg7_set_char(0U, c0);
        seg7_set_char(p1, d[0]);
        seg7_set_char(2U, d[1]);
        seg7_set_char(3U, d[2]);
    } else if (seg_view == 3U) {
        seg7_set_char(0U, 'F');
        seg7_set_char(1U, (u8)('0' + g_ee_hdr[3]));
        seg7_put_dec2(2U, g_ee_hdr[17]);
    } else if (g_lock_state == LOCK_STATE_OPEN) {
        seg7_set_text4("OPEn");
        seg7_set_char(3U, (u8)('0' + open_sec));
    } else if (g_lock_state == LOCK_STATE_LOCKOUT) {
        seg7_set_char(0U, 'L');
        seg7_buf[1] = 0x40U;
        seg7_put_dec2(2U, g_lockout_sec);
    } else {
        seg7_set_text4((g_lock_state == LOCK_STATE_ALARM) ? "ALrn" : "SAFE");
    }

    lcd_set_cursor(0U, 0U);
    if (g_lock_state == LOCK_STATE_OPEN) {
        lcd_puts_c("OPEN "); lcd_putc((u8)('0' + open_sec));
        lcd_putc('s'); lcd_putc(' ');
    } else if (g_lock_state == LOCK_STATE_LOCKOUT) {
        lcd_puts_c("LOCK"); lcd_put_dec2(g_lockout_sec);
        lcd_putc('s'); lcd_putc(' ');
    } else {
        lcd_puts_c((g_lock_state == LOCK_STATE_ALARM) ? "ALARM!  " : "LOCKED  ");
    }
    lcd_puts_c("V:");
    lcd_putc(g_batt_d[0]); lcd_putc('.'); lcd_putc(g_batt_d[1]); lcd_putc(g_batt_d[2]);
    lcd_putc('V'); lcd_putc(lowbat_flag ? '!' : ' ');

    if (msg_hold_sec > 0U && msg_id > 0U) {
        lcd_put_line_c(1U, MSG_TAB[msg_id]);
        return;
    }

    lcd_set_cursor(1U, 0U);
    if (ui_mode != UI_MODE_IDLE || key_len > 0U) {
        const char CODE *prompt = "PWD:";
        if (ui_mode == UI_MODE_OLD_PWD) prompt = "OLD:";
        else if (ui_mode == UI_MODE_NEW_PWD) prompt = "NEW:";
        lcd_puts_c(prompt);
        for (i = 0U; i < 12U; i++) {
            lcd_putc((i >= PWD_LEN) ? ' ' : ((i < key_len) ? '*' : '_'));
        }
        return;
    }

    lcd_puts_c("L:");
    for (i = 0U; i < 3U; i++) lcd_putc(g_adc1_d[i]);
    lcd_puts_c(" F:"); lcd_putc((u8)('0' + g_ee_hdr[3]));
    lcd_puts_c(" BT:"); lcd_putc(HC05_STATE ? '1' : '0');
    lcd_putc(' '); lcd_putc(DOOR_REED ? 'O' : 'C');
}

static void set_notice(u8 id, u8 sec)
{
    msg_id = id;
    msg_hold_sec = sec;
}

static void enter_open(u8 method, u8 param_id)
{
    g_lock_state = LOCK_STATE_OPEN;
    g_lockout_sec = 0U;
    tamper_flag = 0;
    open_sec = AUTO_RELOCK_SEC;
    door_opened_seen = DOOR_REED ? 1 : 0;
    g_ee_hdr[3] = 0U;
    save_header();
    append_log(EVT_UNLOCK, method, param_id);
    update_outputs();
    timer_beep(40U);
    set_notice(1U, 2U);
}

static void enter_locked(u8 method)
{
    if (g_lock_state == LOCK_STATE_OPEN) append_log(EVT_LOCK, method, 0U);
    g_lock_state = LOCK_STATE_LOCKED;
    open_sec = 0U;
    door_opened_seen = 0;
    update_outputs();
    timer_beep(20U);
}

static void record_fail(u8 method)
{
    if (g_ee_hdr[3] < MAX_FAIL_CNT) g_ee_hdr[3]++;
    append_log(EVT_FAIL, method, g_ee_hdr[3]);
    if (g_ee_hdr[3] >= MAX_FAIL_CNT) {
        g_lock_state = LOCK_STATE_LOCKOUT;
        g_lockout_sec = LOCKOUT_SEC;
        ui_mode = UI_MODE_IDLE;
        key_len = 0U;
        append_log(EVT_LOCKOUT, method, MAX_FAIL_CNT);
        update_outputs();
        set_notice(2U, 2U);
    } else {
        timer_beep(80U);
        set_notice(3U, 2U);
    }
}

void lock_init(void)
{
    u8 i;
    ee_read_block(EE_HDR_ADDR, g_ee_hdr, EE_HDR_SIZE);
    if (!hdr_valid()) {
        ee_read_block(EE_HDR_BAK_ADDR, g_ee_hdr, EE_HDR_SIZE);
        if (hdr_valid()) ee_write_block(EE_HDR_ADDR, g_ee_hdr, EE_HDR_SIZE);
    }
    if (!hdr_valid()) {
        g_ee_hdr[0] = EE_MAGIC0;
        g_ee_hdr[1] = EE_MAGIC1;
        g_ee_hdr[2] = EE_VERSION;
        g_ee_hdr[3] = 0U;
        for (i = 0U; i < PWD_LEN; i++) {
            g_ee_hdr[4U + i] = (u8)('1' + i);
            g_ee_hdr[10U + i] = '8';
        }
        g_ee_hdr[16] = 0U;
        g_ee_hdr[17] = 0U;
        g_ee_hdr[18] = 1U;
        save_header();
        next_seq = 1U;
    } else {
        if (g_ee_hdr[3] >= MAX_FAIL_CNT) {
            g_lock_state = LOCK_STATE_LOCKOUT;
            g_lockout_sec = LOCKOUT_SEC;
        }
        if (g_ee_hdr[17] > 0U && lock_read_log_idx(0U)) {
            next_seq = (u8)(g_ee_slot[0] + 1U);
        }
    }

    lock_tick_1s();
    fp_wak_prev = FP_WAK;
}

static void trigger_fp_verify(void)
{
    u8 fp_id;
    if (g_lock_state == LOCK_STATE_LOCKOUT) {
        set_notice(4U, 2U);
    } else {
        lcd_put_line_c(1U, MSG_TAB[5]);
        fp_id = as608_verify();
        if (fp_id <= FP_MAX_ID) {
            enter_open(METHOD_FP, fp_id);
        } else {
            timer_beep(60U);
            set_notice(6U, 2U);
        }
    }
    sync_ui();
}

static void process_key(u8 k)
{
    timer_beep(15U);

    if (k == 'D') {
        seg_view = (u8)((seg_view + 1U) & 0x03U);
    } else if (k == 'C') {
        key_len = 0U;
        ui_mode = UI_MODE_IDLE;
        if (g_lock_state == LOCK_STATE_OPEN) {
            enter_locked(METHOD_KEYPAD);
        }
    } else if (k == 'B') {
        key_len = 0U;
        ui_mode = UI_MODE_IDLE;
        trigger_fp_verify();
        return;
    } else if (k == 'A') {
        if (g_lock_state == LOCK_STATE_LOCKOUT) set_notice(4U, 2U);
        else { ui_mode = UI_MODE_OLD_PWD; key_len = 0U; }
    } else if (k == '*') {
        if (key_len > 0U) key_len--;
        else ui_mode = UI_MODE_IDLE;
    } else if (k == '#') {
        if (g_lock_state == LOCK_STATE_LOCKOUT) {
            key_len = 0U;
            ui_mode = UI_MODE_IDLE;
            set_notice(4U, 2U);
        } else if (key_len != PWD_LEN) {
            set_notice(7U, 1U);
        } else {
            key_len = 0U;
            if (ui_mode == UI_MODE_OLD_PWD) {
                if (auth_pwd(key_buf)) ui_mode = UI_MODE_NEW_PWD;
                else { ui_mode = UI_MODE_IDLE; record_fail(METHOD_KEYPAD); }
            } else if (ui_mode == UI_MODE_NEW_PWD) {
                ui_mode = UI_MODE_IDLE;
                apply_new_pwd(key_buf, METHOD_KEYPAD);
                timer_beep(40U);
                set_notice(8U, 2U);
            } else if (auth_pwd(key_buf)) {
                enter_open(METHOD_KEYPAD, 0U);
            } else {
                record_fail(METHOD_KEYPAD);
            }
        }
    } else if (k >= '0' && k <= '9') {
        if (g_lock_state == LOCK_STATE_LOCKOUT) set_notice(4U, 1U);
        else if (key_len < PWD_LEN) key_buf[key_len++] = k;
    }
    sync_ui();
}

void lock_tick_20ms(void)
{
    u8 k = keypad_poll_20ms();
    BIT fp_now = FP_WAK;

    if (k != KEY_NONE) process_key(k);
    if (fp_now && !fp_wak_prev) trigger_fp_verify();
    fp_wak_prev = fp_now;

    if (g_lock_state == LOCK_STATE_OPEN) {
        if (DOOR_REED) door_opened_seen = 1;
        else if (door_opened_seen) { enter_locked(METHOD_SYS); sync_ui(); }
    }
    update_outputs();
}

void lock_tick_1s(void)
{
    adc0_val = adc_read_avg(0U);
    g_batt_x100 = adc_to_batt_x100(adc0_val);
    fmt_3d(g_batt_x100, g_batt_d);
    g_adc1_val = adc_read_avg(1U);
    fmt_3d(g_adc1_val, g_adc1_d);

    if (adc0_val < ADC_LOWBAT_TH) {
        if (!lowbat_flag) {
            lowbat_flag = 1;
            append_log(EVT_LOWBAT, METHOD_SYS, adc0_val);
        }
    } else if (adc0_val > (ADC_LOWBAT_TH + 5U)) {
        lowbat_flag = 0;
    }

    if (g_ee_hdr[18] && g_adc1_val >= ADC_TAMPER_HI) {
        if (!tamper_flag) {
            tamper_flag = 1;
            if (g_lock_state != LOCK_STATE_LOCKOUT) g_lock_state = LOCK_STATE_ALARM;
            append_log(EVT_TAMPER, METHOD_SYS, g_adc1_val);
            update_outputs();
            set_notice(9U, 2U);
        }
    } else if (g_adc1_val < ADC_TAMPER_LO) {
        tamper_flag = 0;
    }

    if (g_lock_state == LOCK_STATE_OPEN) {
        if (open_sec > 0U) open_sec--;
        if (open_sec == 0U) enter_locked(METHOD_SYS);
    } else if (g_lock_state == LOCK_STATE_LOCKOUT) {
        if (g_lockout_sec > 0U) g_lockout_sec--;
        if (g_lockout_sec == 0U) {
            g_ee_hdr[3] = 0U;
            save_header();
            g_lock_state = tamper_flag ? LOCK_STATE_ALARM : LOCK_STATE_LOCKED;
            update_outputs();
        }
    }

    if (msg_hold_sec > 0U) msg_hold_sec--;
    sync_ui();
}

void lock_handle_indoor_btn(void)
{
    enter_open(METHOD_INDOOR, 0U);
    sync_ui();
}

static u8 fail_and_sync(u8 method)
{
    record_fail(method);
    sync_ui();
    return (g_lock_state == LOCK_STATE_LOCKOUT) ? RSP_ERR_LOCKOUT : RSP_ERR_PWD;
}

u8 lock_cmd_unlock(const u8 IDATA *pwd6, u8 method)
{
    if (!is_6digits(pwd6)) return RSP_ERR_ARG;
    if (g_lock_state == LOCK_STATE_LOCKOUT) return RSP_ERR_LOCKOUT;
    if (auth_pwd(pwd6)) {
        enter_open(method, 0U);
        sync_ui();
        return RSP_OK;
    }
    return fail_and_sync(method);
}

u8 lock_cmd_lock(u8 method)
{
    if (g_lock_state == LOCK_STATE_LOCKOUT) return RSP_ERR_LOCKOUT;
    if (g_lock_state == LOCK_STATE_ALARM) return RSP_ERR_ARG;
    enter_locked(method);
    sync_ui();
    return RSP_OK;
}

u8 lock_cmd_set_pwd(const u8 IDATA *old6, const u8 IDATA *new6, u8 method)
{
    if (!is_6digits(old6) || !is_6digits(new6)) return RSP_ERR_ARG;
    if (g_lock_state == LOCK_STATE_LOCKOUT) return RSP_ERR_LOCKOUT;
    if (!auth_pwd(old6)) return fail_and_sync(method);
    apply_new_pwd(new6, method);
    sync_ui();
    return RSP_OK;
}

static u8 fp_cmd(u8 id, u8 method, u8 is_add)
{
    u8 ok;
    if (id > FP_MAX_ID) return RSP_ERR_ARG;
    if (g_lock_state == LOCK_STATE_LOCKOUT) return RSP_ERR_LOCKOUT;
    if (g_lock_state != LOCK_STATE_OPEN) return RSP_ERR_PWD;
    ok = is_add ? as608_enroll(id) : as608_delete(id);
    if (ok) {
        append_log(is_add ? EVT_FP_ADD : EVT_FP_DEL, method, id);
        return RSP_OK;
    }
    return RSP_ERR_FP;
}

u8 lock_cmd_fp_enroll(u8 id, u8 method)
{
    return fp_cmd(id, method, 1U);
}

u8 lock_cmd_fp_delete(u8 id, u8 method)
{
    return fp_cmd(id, method, 0U);
}

u8 lock_cmd_clr_alarm(void)
{
    if (g_lock_state == LOCK_STATE_LOCKOUT) return RSP_ERR_LOCKOUT;
    tamper_flag = 0;
    if (g_lock_state == LOCK_STATE_ALARM) {
        g_lock_state = LOCK_STATE_LOCKED;
    }
    update_outputs();
    sync_ui();
    return RSP_OK;
}

u8 lock_get_flags(void)
{
    u8 f = 0U;
    if (DOOR_REED) f |= 0x01U;
    if (HC05_STATE) f |= 0x02U;
    if (lowbat_flag) f |= 0x04U;
    if (tamper_flag) f |= 0x08U;
    return f;
}

u8 lock_read_log_idx(u8 idx)
{
    u8 pos;
    if (idx >= g_ee_hdr[17]) return 0U;
    pos = (u8)((g_ee_hdr[16] + EE_LOG_SLOTS - 1U - idx) & 0x0FU);
    ee_read_block((u8)(EE_LOG_BASE + pos * EE_LOG_SIZE), g_ee_slot, EE_LOG_SIZE);
    if (crc8_idata(g_ee_slot, 7U) != g_ee_slot[7]) return 0U;
    return 1U;
}
