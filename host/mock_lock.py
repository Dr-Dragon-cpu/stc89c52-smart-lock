"""mock_lock.py - Software simulator for STC89C52RC Smart Lock (SSOT v1.0).

Simulates:
- Dual-mode UART protocol: ASCII text & Binary [0xAA][0x55][LEN][CMD][PAYLOAD][CRC8]
- CRC-8/SMBus (poly=0x07, init=0x00)
- State machine: LOCKED(0), OPEN(1), LOCKOUT(2), ALARM(3)
- 3 failed password attempts -> 30 s lockout; 5 s auto-relock / door-reed relock
- ADC0832 CH0 battery voltage & CH1 GL5528 light tamper (>=120 alarm)
- AS608 fingerprint slots (0..9) enroll/delete/verify
- 16-slot circular audit log matching AT24C02 layout
"""
from __future__ import annotations

import collections
import time
from typing import Callable, Deque, Dict, List, Optional, Tuple

PROTO_SYNC0 = 0xAA
PROTO_SYNC1 = 0x55

CMD_GET_STATUS = 0x01
CMD_UNLOCK = 0x02
CMD_LOCK = 0x03
CMD_SET_PWD = 0x04
CMD_GET_LOG = 0x05
CMD_FP_ENROLL = 0x06
CMD_FP_DELETE = 0x07
CMD_CLR_ALARM = 0x08

RSP_OK = 0x00
RSP_ERR_PWD = 0x01
RSP_ERR_LOCKOUT = 0x02
RSP_ERR_FP = 0x03
RSP_ERR_ARG = 0x04
RSP_ERR_CRC = 0x05

STATE_LOCKED = 0
STATE_OPEN = 1
STATE_LOCKOUT = 2
STATE_ALARM = 3
STATE_NAMES = {
    STATE_LOCKED: "LOCKED",
    STATE_OPEN: "OPEN",
    STATE_LOCKOUT: "LOCKOUT",
    STATE_ALARM: "ALARM",
}

EVT_UNLOCK = 1
EVT_LOCK = 2
EVT_FAIL = 3
EVT_LOCKOUT = 4
EVT_TAMPER = 5
EVT_LOWBAT = 6
EVT_PWD_CHG = 7
EVT_FP_ADD = 8
EVT_FP_DEL = 9

EVENT_NAMES = {
    EVT_UNLOCK: "UNLOCK",
    EVT_LOCK: "LOCK",
    EVT_FAIL: "FAIL",
    EVT_LOCKOUT: "LOCKOUT",
    EVT_TAMPER: "TAMPER",
    EVT_LOWBAT: "LOWBAT",
    EVT_PWD_CHG: "PWD_CHG",
    EVT_FP_ADD: "FP_ADD",
    EVT_FP_DEL: "FP_DEL",
}

METHOD_KEYPAD = 1
METHOD_FP = 2
METHOD_BT = 3
METHOD_PC = 4
METHOD_INDOOR = 5
METHOD_SYS = 6

METHOD_NAMES = {
    METHOD_KEYPAD: "KEYPAD",
    METHOD_FP: "FP",
    METHOD_BT: "BT",
    METHOD_PC: "PC",
    METHOD_INDOOR: "INDOOR",
    METHOD_SYS: "SYS",
}


def crc8_smbus(data: bytes) -> int:
    crc = 0x00
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def pack_bin_frame(cmd: int, payload: bytes = b"") -> bytes:
    length = 1 + len(payload)
    body = bytes([length, cmd]) + payload
    return bytes([PROTO_SYNC0, PROTO_SYNC1]) + body + bytes([crc8_smbus(body)])


def unpack_bin_frame(frame: bytes) -> Tuple[bool, int, bytes]:
    """Return (crc_ok, cmd, payload)."""
    if len(frame) < 5 or frame[0] != PROTO_SYNC0 or frame[1] != PROTO_SYNC1:
        raise ValueError("Invalid binary header")
    length = frame[2]
    if len(frame) != 4 + length:
        raise ValueError("Frame length mismatch")
    body = frame[2 : 3 + length]
    crc_ok = crc8_smbus(body) == frame[3 + length]
    cmd = frame[3]
    payload = frame[4 : 3 + length]
    return crc_ok, cmd, payload


def adc0_to_batt_x100(adc0: int) -> int:
    adc0 = max(0, min(255, int(adc0)))
    return (adc0 * 200 + 25) // 51


class MockSmartLock:
    """Deterministic state machine mirroring STC89C52RC firmware."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self.user_pwd = "123456"
        self.admin_pwd = "888888"
        self.lock_state = STATE_LOCKED
        self.fail_cnt = 0
        self.lockout_until = 0.0
        self.open_until = 0.0
        self.adc0 = 128  # ~5.02 V
        self.adc1 = 4    # dark cover closed
        self.tamper_en = True
        self.door_reed = False
        self.bt_online = False
        self.lowbat_flag = False
        self.tamper_flag = False
        self.fp_slots: Dict[int, bool] = {0: True, 1: True}
        self._logs: Deque[Tuple[int, int, int, int, int, int]] = collections.deque(maxlen=16)
        self._next_seq = 1
        self._door_opened_seen = False

    @property
    def batt_x100(self) -> int:
        return adc0_to_batt_x100(self.adc0)

    @property
    def lockout_sec(self) -> int:
        self.step()
        if self.lock_state != STATE_LOCKOUT:
            return 0
        rem = int(max(0.0, round(self.lockout_until - self._clock())))
        return min(30, rem)

    def flags_byte(self) -> int:
        f = 0
        if self.door_reed:
            f |= 0x01
        if self.bt_online:
            f |= 0x02
        if self.lowbat_flag:
            f |= 0x04
        if self.tamper_flag:
            f |= 0x08
        return f

    def _cur_method(self) -> int:
        return METHOD_BT if self.bt_online else METHOD_PC

    def _append_log(self, evt: int, method: int, param_id: int) -> None:
        v_x10 = self.batt_x100 // 10
        entry = (self._next_seq & 0xFF, evt, method, param_id & 0xFF, v_x10 & 0xFF, self.flags_byte())
        self._next_seq = (self._next_seq + 1) & 0xFF
        # Store newest at index 0 (appendleft) to match GET_LOG idx=0 newest
        self._logs.appendleft(entry)

    def get_logs(self) -> List[Tuple[int, int, int, int, int, int]]:
        return list(self._logs)

    def step(self) -> None:
        now = self._clock()
        if self.adc0 < 110:
            if not self.lowbat_flag:
                self.lowbat_flag = True
                self._append_log(EVT_LOWBAT, METHOD_SYS, self.adc0)
        elif self.adc0 > 115:
            self.lowbat_flag = False

        if self.tamper_en and self.adc1 >= 120:
            if not self.tamper_flag:
                self.tamper_flag = True
                if self.lock_state != STATE_LOCKOUT:
                    self.lock_state = STATE_ALARM
                self._append_log(EVT_TAMPER, METHOD_SYS, self.adc1)
        elif self.adc1 < 90:
            self.tamper_flag = False

        if self.lock_state == STATE_OPEN:
            if self.door_reed:
                self._door_opened_seen = True
                if now >= self.open_until:
                    self._enter_locked(METHOD_SYS)
            elif self._door_opened_seen or now >= self.open_until:
                self._enter_locked(METHOD_SYS)
        elif self.lock_state == STATE_LOCKOUT and now >= self.lockout_until:
            self.fail_cnt = 0
            self.lock_state = STATE_ALARM if self.tamper_flag else STATE_LOCKED

    def set_sensors(
        self,
        adc0: Optional[int] = None,
        adc1: Optional[int] = None,
        door_reed: Optional[bool] = None,
        bt_online: Optional[bool] = None,
    ) -> None:
        if adc0 is not None:
            self.adc0 = max(0, min(255, int(adc0)))
        if adc1 is not None:
            self.adc1 = max(0, min(255, int(adc1)))
        if door_reed is not None:
            self.door_reed = bool(door_reed)
        if bt_online is not None:
            self.bt_online = bool(bt_online)
        self.step()

    def simulate_fingerprint(self, fp_id: int) -> bool:
        self.step()
        if self.lock_state == STATE_LOCKOUT:
            return False
        if self.fp_slots.get(fp_id, False):
            self._enter_open(METHOD_FP, fp_id)
            return True
        return False

    def simulate_indoor_btn(self) -> None:
        self.step()
        self._enter_open(METHOD_INDOOR, 0)

    def _enter_open(self, method: int, param_id: int) -> None:
        self.lock_state = STATE_OPEN
        self.lockout_until = 0.0
        self.tamper_flag = False
        self.open_until = self._clock() + 5.0
        self._door_opened_seen = self.door_reed
        self.fail_cnt = 0
        self._append_log(EVT_UNLOCK, method, param_id)

    def _enter_locked(self, method: int) -> None:
        if self.lock_state == STATE_OPEN:
            self._append_log(EVT_LOCK, method, 0)
        self.lock_state = STATE_LOCKED
        self._door_opened_seen = False

    def _record_fail(self, method: int) -> int:
        if self.fail_cnt < 3:
            self.fail_cnt += 1
        self._append_log(EVT_FAIL, method, self.fail_cnt)
        if self.fail_cnt >= 3:
            self.lock_state = STATE_LOCKOUT
            self.lockout_until = self._clock() + 30.0
            self._append_log(EVT_LOCKOUT, method, 3)
            return RSP_ERR_LOCKOUT
        return RSP_ERR_PWD

    @staticmethod
    def _is_6digits(s: str) -> bool:
        return len(s) == 6 and s.isdigit()

    def _unlock(self, pwd: str, method: int) -> int:
        self.step()
        if not self._is_6digits(pwd):
            return RSP_ERR_ARG
        if self.lock_state == STATE_LOCKOUT:
            return RSP_ERR_LOCKOUT
        if pwd == self.user_pwd or pwd == self.admin_pwd:
            self._enter_open(method, 0)
            return RSP_OK
        return self._record_fail(method)

    def _set_pwd(self, old_pwd: str, new_pwd: str, method: int) -> int:
        self.step()
        if not self._is_6digits(old_pwd) or not self._is_6digits(new_pwd):
            return RSP_ERR_ARG
        if self.lock_state == STATE_LOCKOUT:
            return RSP_ERR_LOCKOUT
        if old_pwd != self.user_pwd and old_pwd != self.admin_pwd:
            return self._record_fail(method)
        self.user_pwd = new_pwd
        self._append_log(EVT_PWD_CHG, method, 0)
        return RSP_OK

    def _lock(self, method: int) -> int:
        self.step()
        if self.lock_state == STATE_LOCKOUT:
            return RSP_ERR_LOCKOUT
        if self.lock_state == STATE_ALARM:
            return RSP_ERR_ARG
        self._enter_locked(method)
        return RSP_OK

    def _clr_alarm(self) -> int:
        self.step()
        if self.lock_state == STATE_LOCKOUT:
            return RSP_ERR_LOCKOUT
        self.tamper_flag = False
        if self.lock_state == STATE_ALARM:
            self.lock_state = STATE_LOCKED
        return RSP_OK

    def handle_bytes(self, data: bytes) -> bytes:
        self.step()
        if len(data) >= 2 and data[0] == PROTO_SYNC0 and data[1] == PROTO_SYNC1:
            return self._handle_binary(data)
        text = data.decode("ascii", errors="replace").strip()
        if not text:
            return b""
        return self._handle_ascii(text).encode("ascii")

    def _handle_binary(self, frame: bytes) -> bytes:
        try:
            crc_ok, cmd, payload = unpack_bin_frame(frame)
        except ValueError:
            return pack_bin_frame(0x80, bytes([RSP_ERR_ARG]))
        if not crc_ok:
            return pack_bin_frame(cmd | 0x80, bytes([RSP_ERR_CRC]))

        method = self._cur_method()
        if cmd == CMD_GET_STATUS:
            if len(payload) != 0:
                pl = bytes([RSP_ERR_ARG])
            else:
                bx = self.batt_x100
                pl = bytes([
                    RSP_OK,
                    self.lock_state,
                    self.fail_cnt,
                    self.lockout_sec,
                    (bx >> 8) & 0xFF,
                    bx & 0xFF,
                    self.adc1,
                    self.flags_byte(),
                    len(self._logs),
                ])
        elif cmd == CMD_UNLOCK:
            if len(payload) != 6:
                st = RSP_ERR_ARG
            else:
                st = self._unlock(payload.decode("ascii", errors="replace"), method)
            pl = bytes([st, self.lock_state])
        elif cmd == CMD_LOCK:
            if len(payload) != 0:
                st = RSP_ERR_ARG
            else:
                st = self._lock(method)
            pl = bytes([st, self.lock_state])
        elif cmd == CMD_SET_PWD:
            if len(payload) != 12:
                st = RSP_ERR_ARG
            else:
                old_p = payload[:6].decode("ascii", errors="replace")
                new_p = payload[6:].decode("ascii", errors="replace")
                st = self._set_pwd(old_p, new_p, method)
            pl = bytes([st])
        elif cmd == CMD_GET_LOG:
            if len(payload) == 1 and 0 <= payload[0] < len(self._logs):
                seq, evt, meth, pid, vx10, flg = self._logs[payload[0]]
                pl = bytes([RSP_OK, seq, evt, meth, pid, vx10, flg])
            else:
                pl = bytes([RSP_ERR_ARG])
        elif cmd == CMD_FP_ENROLL:
            if len(payload) == 1 and 0 <= payload[0] <= 9:
                pid = payload[0]
                if self.lock_state == STATE_LOCKOUT:
                    pl = bytes([RSP_ERR_LOCKOUT, pid])
                elif self.lock_state != STATE_OPEN:
                    pl = bytes([RSP_ERR_PWD, pid])
                else:
                    self.fp_slots[pid] = True
                    self._append_log(EVT_FP_ADD, method, pid)
                    pl = bytes([RSP_OK, pid])
            else:
                pl = bytes([RSP_ERR_ARG, payload[0] if len(payload) == 1 else 0xFF])
        elif cmd == CMD_FP_DELETE:
            if len(payload) == 1 and 0 <= payload[0] <= 9:
                pid = payload[0]
                if self.lock_state == STATE_LOCKOUT:
                    pl = bytes([RSP_ERR_LOCKOUT, pid])
                elif self.lock_state != STATE_OPEN:
                    pl = bytes([RSP_ERR_PWD, pid])
                elif self.fp_slots.get(pid, False):
                    self.fp_slots[pid] = False
                    self._append_log(EVT_FP_DEL, method, pid)
                    pl = bytes([RSP_OK, pid])
                else:
                    pl = bytes([RSP_ERR_FP, pid])
            else:
                pl = bytes([RSP_ERR_ARG, payload[0] if len(payload) == 1 else 0xFF])
        elif cmd == CMD_CLR_ALARM:
            if len(payload) != 0:
                pl = bytes([RSP_ERR_ARG])
            else:
                pl = bytes([self._clr_alarm()])
        else:
            pl = bytes([RSP_ERR_ARG])

        return pack_bin_frame(cmd | 0x80, pl)

    def _handle_ascii(self, line: str) -> str:
        method = self._cur_method()
        if len(line) > 20:
            return "ERR:ARG\r\n"
        if line.startswith("UNLOCK:") and len(line) == 13:
            st = self._unlock(line[7:], method)
            return {
                RSP_OK: "OK:UNLOCK\r\n",
                RSP_ERR_LOCKOUT: "ERR:LOCKOUT\r\n",
                RSP_ERR_ARG: "ERR:ARG\r\n",
            }.get(st, "ERR:PWD\r\n")
        if line == "LOCK":
            st = self._lock(method)
            return {
                RSP_OK: "OK:LOCK\r\n",
                RSP_ERR_LOCKOUT: "ERR:LOCKOUT\r\n",
            }.get(st, "ERR:ARG\r\n")
        if line == "STATUS":
            v = min(self.batt_x100, 999) / 100.0
            b = 1 if self.bt_online else 0
            return f"ST:{STATE_NAMES[self.lock_state]},V={v:.2f},L={self.adc1},F={self.fail_cnt},B={b}\r\n"
        if line.startswith("SETPWD:") and len(line) == 20 and line[13] == ":":
            st = self._set_pwd(line[7:13], line[14:20], method)
            return {
                RSP_OK: "OK:PWD\r\n",
                RSP_ERR_PWD: "ERR:PWD\r\n",
                RSP_ERR_LOCKOUT: "ERR:LOCKOUT\r\n",
            }.get(st, "ERR:ARG\r\n")
        if (line.startswith("FP_ADD:") or line.startswith("FP_DEL:")) and len(line) == 8:
            ch = line[7]
            if not ch.isdigit():
                return "ERR:ARG\r\n"
            if self.lock_state == STATE_LOCKOUT:
                return "ERR:LOCKOUT\r\n"
            if self.lock_state != STATE_OPEN:
                return "ERR:PWD\r\n"
            pid = int(ch)
            if line.startswith("FP_ADD:"):
                self.fp_slots[pid] = True
                self._append_log(EVT_FP_ADD, method, pid)
                return "OK:FP_ADD\r\n"
            if self.fp_slots.get(pid, False):
                self.fp_slots[pid] = False
                self._append_log(EVT_FP_DEL, method, pid)
                return "OK:FP_DEL\r\n"
            return "ERR:FP\r\n"
        if line == "LOG":
            lines = [
                f"LOG:{seq},{evt},{meth},{pid},{vx10}\r\n"
                for seq, evt, meth, pid, vx10, _ in self._logs
            ]
            lines.append("END\r\n")
            return "".join(lines)
        if line == "CLR_ALARM":
            st = self._clr_alarm()
            return "ERR:LOCKOUT\r\n" if st == RSP_ERR_LOCKOUT else "OK:CLR\r\n"
        return "ERR:ARG\r\n"
