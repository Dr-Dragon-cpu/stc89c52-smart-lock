# -*- coding: utf-8 -*-
"""
test_protocol.py — 智能门锁双模串口协议参考实现与单元测试

严格对齐《00_总体设计规格书》§5.2：
  * ASCII 文本协议（Ch1 蓝牙 / Ch3 PC，9600 bps）：
      UNLOCK:<6位> / LOCK / STATUS / SETPWD:<old6>:<new6> /
      FP_ADD:<0-9> / FP_DEL:<0-9> / LOG / CLR_ALARM
  * 二进制审计帧（PC 专用，首字节 0xAA 与可打印 ASCII 互斥）：
      [0xAA][0x55][LEN][CMD][PAYLOAD...][CRC8]
      LEN = 1 + len(PAYLOAD)，最大 PAYLOAD 16 B
      CRC8（poly 0x07, init 0x00）覆盖 [LEN, CMD, PAYLOAD...]
      应答命令字 = CMD | 0x80，Payload 首字节为 status
      0x00 OK, 0x01 ERR_PWD, 0x02 ERR_LOCKOUT, 0x03 ERR_FP,
      0x04 ERR_ARG, 0x05 ERR_CRC

本文件是固件 protocol.c 的“参考模型”，测试即规格的可执行断言。
运行： python -m unittest discover -s firmware/tests -v
"""
import unittest

# ---------------------------------------------------------------------------
# 常量（与 config.h / SSOT 一致）
# ---------------------------------------------------------------------------
SYNC0 = 0xAA
SYNC1 = 0x55
MAX_PAYLOAD = 16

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

VALID_CMDS = {
    CMD_GET_STATUS, CMD_UNLOCK, CMD_LOCK, CMD_SET_PWD,
    CMD_GET_LOG, CMD_FP_ENROLL, CMD_FP_DELETE, CMD_CLR_ALARM,
}

LOCK_STATE = {"LOCKED": 0, "OPEN": 1, "LOCKOUT": 2, "ALARM": 3}


# ---------------------------------------------------------------------------
# CRC-8 / SMBus：poly 0x07, init 0x00, MSB-first, 无反/无 xorout
# ---------------------------------------------------------------------------
def crc8(data):
    crc = 0x00
    for b in data:
        crc ^= b & 0xFF
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


# ---------------------------------------------------------------------------
# ASCII 协议解析
# ---------------------------------------------------------------------------
class AsciiProtocolError(Exception):
    """解析失败，携带应答串（默认 ERR:ARG）。"""

    def __init__(self, reply="ERR:ARG", msg=""):
        self.reply = reply
        super().__init__(msg or reply)


class ParsedCommand:
    def __init__(self, command, args):
        self.command = command
        self.args = args

    def __eq__(self, other):
        return (isinstance(other, ParsedCommand)
                and self.command == other.command
                and self.args == other.args)

    def __repr__(self):
        return "ParsedCommand(%r, %r)" % (self.command, self.args)


def _is_pwd6(tok):
    return len(tok) == 6 and tok.isdigit() and tok.isascii()


def _is_fp_id(tok):
    return len(tok) == 1 and tok.isdigit() and tok.isascii()


ASCII_NOARG = {"LOCK", "STATUS", "LOG", "CLR_ALARM"}
ASCII_CMDS = {"UNLOCK", "SETPWD", "FP_ADD", "FP_DEL"} | ASCII_NOARG


def parse_ascii(line):
    """
    解析一行 ASCII 指令（允许以 \n 或 \r\n 结尾）。
    返回 ParsedCommand；不合法则抛 AsciiProtocolError(reply="ERR:ARG")。
    空行返回 None。
    """
    if isinstance(line, (bytes, bytearray)):
        try:
            line = bytes(line).decode("ascii")
        except UnicodeDecodeError:
            raise AsciiProtocolError("ERR:ARG", "non-ascii")
    s = line.rstrip("\r\n")
    if s == "":
        return None
    parts = s.split(":")
    cmd = parts[0]
    args = parts[1:]
    if cmd not in ASCII_CMDS:
        raise AsciiProtocolError("ERR:ARG", "unknown cmd")

    if cmd in ASCII_NOARG:
        if args:
            raise AsciiProtocolError("ERR:ARG", "unexpected arg")
        return ParsedCommand(cmd, [])

    if cmd == "UNLOCK":
        if len(args) != 1 or not _is_pwd6(args[0]):
            raise AsciiProtocolError("ERR:ARG", "bad pwd")
        return ParsedCommand(cmd, args)

    if cmd == "SETPWD":
        if len(args) != 2 or not (_is_pwd6(args[0]) and _is_pwd6(args[1])):
            raise AsciiProtocolError("ERR:ARG", "bad setpwd")
        return ParsedCommand(cmd, args)

    if cmd in ("FP_ADD", "FP_DEL"):
        if len(args) != 1 or not _is_fp_id(args[0]):
            raise AsciiProtocolError("ERR:ARG", "bad fp id")
        return ParsedCommand(cmd, args)

    raise AsciiProtocolError("ERR:ARG", "unreachable")


def ascii_status_reply(lock_state, batt_x100, light_adc, fails, bt):
    """生成 STATUS 应答：ST:<...>,V=<x.xx>,L=<adc1>,F=<fails>,B=<0|1>"""
    name = {v: k for k, v in LOCK_STATE.items()}[lock_state]
    volts = "%d.%02d" % (batt_x100 // 100, batt_x100 % 100)
    return "ST:%s,V=%s,L=%d,F=%d,B=%d" % (name, volts, light_adc, fails, 1 if bt else 0)


# ---------------------------------------------------------------------------
# 二进制帧
# ---------------------------------------------------------------------------
class FrameError(Exception):
    """二进制帧错误，code 取 RSP_ERR_* 之一。"""

    def __init__(self, code, msg=""):
        self.code = code
        super().__init__(msg or ("ERR_0x%02X" % code))


def build_frame(cmd, payload=b""):
    """构造一帧：[AA][55][LEN][CMD][PAYLOAD][CRC8]。"""
    payload = bytes(payload)
    # 允许请求命令字（0x01..0x08）与应答命令字（CMD|0x80）
    if (cmd & 0x7F) not in VALID_CMDS:
        raise FrameError(RSP_ERR_ARG, "bad cmd")
    if len(payload) > MAX_PAYLOAD:
        raise FrameError(RSP_ERR_ARG, "payload>16")
    body = bytes([1 + len(payload), cmd]) + payload
    return bytes([SYNC0, SYNC1]) + body + bytes([crc8(body)])


def parse_frame(frame):
    """
    解析一帧，返回 (cmd, payload)。失败抛 FrameError：
      同步错 / 长度错 / 越界 -> ERR_ARG(0x04)
      CRC 不符            -> ERR_CRC(0x05)
    """
    frame = bytes(frame)
    if len(frame) < 5:
        raise FrameError(RSP_ERR_ARG, "too short")
    if frame[0] != SYNC0 or frame[1] != SYNC1:
        raise FrameError(RSP_ERR_ARG, "bad sync")
    length = frame[2]
    if length < 1:
        raise FrameError(RSP_ERR_ARG, "len<1")
    if length - 1 > MAX_PAYLOAD:
        raise FrameError(RSP_ERR_ARG, "payload>16")
    if len(frame) != length + 4:
        raise FrameError(RSP_ERR_ARG, "frame size mismatch")
    cmd = frame[3]
    payload = frame[4:4 + (length - 1)]
    recv_crc = frame[-1]
    calc_crc = crc8(frame[2:2 + 1 + length])  # [LEN,CMD,PAYLOAD]
    if recv_crc != calc_crc:
        raise FrameError(RSP_ERR_CRC, "crc mismatch")
    return cmd, payload


def build_response(cmd, status, data=b""):
    """应答命令字 CMD|0x80，Payload 首字节 status。"""
    return build_frame(cmd | 0x80, bytes([status]) + bytes(data))


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------
class TestCRC8(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(crc8(b""), 0x00)

    def test_zero_byte(self):
        self.assertEqual(crc8(b"\x00"), 0x00)

    def test_one_byte(self):
        self.assertEqual(crc8(b"\x01"), 0x07)

    def test_standard_check_value(self):
        # CRC-8/SMBus 标准校验值："123456789" -> 0xF4
        self.assertEqual(crc8(b"123456789"), 0xF4)

    def test_accepts_bytearray_and_list(self):
        self.assertEqual(crc8(bytearray([1, 2, 3])), crc8([1, 2, 3]))


class TestAsciiAsciiValid(unittest.TestCase):
    def test_unlock(self):
        self.assertEqual(parse_ascii("UNLOCK:123456"),
                         ParsedCommand("UNLOCK", ["123456"]))

    def test_unlock_crlf(self):
        self.assertEqual(parse_ascii("UNLOCK:123456\r\n"),
                         ParsedCommand("UNLOCK", ["123456"]))

    def test_lock(self):
        self.assertEqual(parse_ascii("LOCK"), ParsedCommand("LOCK", []))

    def test_status(self):
        self.assertEqual(parse_ascii("STATUS\n"), ParsedCommand("STATUS", []))

    def test_setpwd(self):
        self.assertEqual(parse_ascii("SETPWD:123456:654321"),
                         ParsedCommand("SETPWD", ["123456", "654321"]))

    def test_fp_add(self):
        self.assertEqual(parse_ascii("FP_ADD:9"),
                         ParsedCommand("FP_ADD", ["9"]))

    def test_fp_del(self):
        self.assertEqual(parse_ascii("FP_DEL:0"),
                         ParsedCommand("FP_DEL", ["0"]))

    def test_log(self):
        self.assertEqual(parse_ascii("LOG"), ParsedCommand("LOG", []))

    def test_clr_alarm(self):
        self.assertEqual(parse_ascii("CLR_ALARM"), ParsedCommand("CLR_ALARM", []))

    def test_empty_line(self):
        self.assertIsNone(parse_ascii("\r\n"))


class TestAsciiBoundaries(unittest.TestCase):
    def _bad(self, s):
        with self.assertRaises(AsciiProtocolError) as cm:
            parse_ascii(s)
        self.assertEqual(cm.exception.reply, "ERR:ARG")

    def test_pwd_too_short(self):
        self._bad("UNLOCK:12345")

    def test_pwd_too_long(self):
        self._bad("UNLOCK:1234567")

    def test_pwd_non_digit(self):
        self._bad("UNLOCK:12345a")

    def test_pwd_empty(self):
        self._bad("UNLOCK:")

    def test_unlock_missing_arg(self):
        self._bad("UNLOCK")

    def test_unlock_extra_arg(self):
        self._bad("UNLOCK:123456:789012")

    def test_setpwd_one_arg(self):
        self._bad("SETPWD:123456")

    def test_setpwd_bad_new(self):
        self._bad("SETPWD:123456:65432")

    def test_fp_id_two_digits(self):
        self._bad("FP_ADD:10")

    def test_fp_id_negative(self):
        self._bad("FP_ADD:-1")

    def test_fp_id_non_digit(self):
        self._bad("FP_DEL:a")

    def test_noarg_with_arg(self):
        self._bad("LOCK:1")

    def test_unknown_cmd(self):
        self._bad("FOO")

    def test_lowercase_rejected(self):
        self._bad("unlock:123456")

    def test_non_ascii_bytes(self):
        self._bad(b"\xff\xfe")


class TestAsciiReply(unittest.TestCase):
    def test_status_reply_format(self):
        r = ascii_status_reply(LOCK_STATE["OPEN"], 503, 12, 1, True)
        self.assertEqual(r, "ST:OPEN,V=5.03,L=12,F=1,B=1")

    def test_status_reply_leading_zero(self):
        r = ascii_status_reply(LOCK_STATE["LOCKED"], 429, 3, 0, False)
        self.assertEqual(r, "ST:LOCKED,V=4.29,L=3,F=0,B=0")


class TestBinaryFrame(unittest.TestCase):
    def test_roundtrip_no_payload(self):
        f = build_frame(CMD_LOCK)
        cmd, payload = parse_frame(f)
        self.assertEqual(cmd, CMD_LOCK)
        self.assertEqual(payload, b"")

    def test_structure(self):
        f = build_frame(CMD_UNLOCK, b"123456")
        self.assertEqual(f[0], SYNC0)
        self.assertEqual(f[1], SYNC1)
        self.assertEqual(f[2], 1 + 6)          # LEN = 1 + payload
        self.assertEqual(f[3], CMD_UNLOCK)
        self.assertEqual(f[4:10], b"123456")
        self.assertEqual(f[-1], crc8(f[2:10]))  # CRC 覆盖 [LEN,CMD,PAYLOAD]

    def test_max_payload_ok(self):
        f = build_frame(CMD_SET_PWD, bytes(range(12)))  # 12B → OK
        cmd, payload = parse_frame(f)
        self.assertEqual(len(payload), 12)

    def test_payload_too_long(self):
        with self.assertRaises(FrameError) as cm:
            build_frame(CMD_SET_PWD, bytes(17))
        self.assertEqual(cm.exception.code, RSP_ERR_ARG)

    def test_bad_sync(self):
        f = bytearray(build_frame(CMD_LOCK))
        f[0] = 0x00
        with self.assertRaises(FrameError) as cm:
            parse_frame(f)
        self.assertEqual(cm.exception.code, RSP_ERR_ARG)

    def test_crc_mismatch(self):
        f = bytearray(build_frame(CMD_LOCK))
        f[-1] ^= 0xFF
        with self.assertRaises(FrameError) as cm:
            parse_frame(f)
        self.assertEqual(cm.exception.code, RSP_ERR_CRC)

    def test_size_mismatch(self):
        f = build_frame(CMD_LOCK) + b"\x00"
        with self.assertRaises(FrameError) as cm:
            parse_frame(f)
        self.assertEqual(cm.exception.code, RSP_ERR_ARG)

    def test_bad_cmd(self):
        with self.assertRaises(FrameError) as cm:
            build_frame(0x7F)
        self.assertEqual(cm.exception.code, RSP_ERR_ARG)

    def test_0xAA_not_printable(self):
        # 首字节 0xAA 必须与 ASCII 可打印字符（0x20..0x7E）互斥
        self.assertFalse(0x20 <= SYNC0 <= 0x7E)

    def test_payload_roundtrip_all_fixed(self):
        for cmd in (CMD_GET_STATUS, CMD_UNLOCK, CMD_LOCK, CMD_SET_PWD,
                    CMD_GET_LOG, CMD_FP_ENROLL, CMD_FP_DELETE, CMD_CLR_ALARM):
            c, p = parse_frame(build_frame(cmd, b"\x01\x02\x03"))
            self.assertEqual(c, cmd)
            self.assertEqual(p, b"\x01\x02\x03")


class TestBinaryResponse(unittest.TestCase):
    def test_response_cmd_bit(self):
        resp = build_response(CMD_LOCK, RSP_OK, b"\x00")
        cmd, payload = parse_frame(resp)
        self.assertEqual(cmd, CMD_LOCK | 0x80)
        self.assertEqual(payload[0], RSP_OK)

    def test_get_status_payload_len(self):
        # status + lock_state + fail_cnt + lockout_sec + batt_H + batt_L
        # + light_adc + flags + log_count = 9 B
        data = bytes([LOCK_STATE["OPEN"], 1, 5, 0x01, 0xF7, 0x0C, 0x05, 3])
        resp = build_response(CMD_GET_STATUS, RSP_OK, data)
        cmd, payload = parse_frame(resp)
        self.assertEqual(cmd, CMD_GET_STATUS | 0x80)
        self.assertEqual(len(payload), 9)
        self.assertEqual(payload[0], RSP_OK)

    def test_err_code_values(self):
        self.assertEqual(RSP_ERR_PWD, 0x01)
        self.assertEqual(RSP_ERR_LOCKOUT, 0x02)
        self.assertEqual(RSP_ERR_FP, 0x03)
        self.assertEqual(RSP_ERR_ARG, 0x04)
        self.assertEqual(RSP_ERR_CRC, 0x05)

    def test_get_log_payload(self):
        # status, seq, event, method, param_id, v_x10, flags = 7 B
        data = bytes([1, 3, 1, 0, 50, 0])
        resp = build_response(CMD_GET_LOG, RSP_OK, data)
        _, payload = parse_frame(resp)
        self.assertEqual(len(payload), 7)


class TestFirmwareMockParity(unittest.TestCase):
    """集成校验上位机 MockSmartLock 安全状态机与协议边界。"""

    def setUp(self):
        import sys
        from pathlib import Path
        host_dir = Path(__file__).resolve().parents[2] / "host"
        if str(host_dir) not in sys.path:
            sys.path.insert(0, str(host_dir))
        from mock_lock import MockSmartLock
        self.now = [10.0]
        self.lock = MockSmartLock(clock=lambda: self.now[0])

    def test_fp_enroll_delete_requires_open(self):
        self.assertEqual(self.lock.handle_bytes(b"FP_ADD:2\n"), b"ERR:PWD\r\n")
        self.assertEqual(self.lock.handle_bytes(b"UNLOCK:123456\n"), b"OK:UNLOCK\r\n")
        self.assertEqual(self.lock.handle_bytes(b"FP_ADD:2\n"), b"OK:FP_ADD\r\n")
        self.assertEqual(self.lock.handle_bytes(b"FP_DEL:2\n"), b"OK:FP_DEL\r\n")

    def test_lockout_blocks_all_privileged_cmds(self):
        for _ in range(3):
            self.lock.handle_bytes(b"UNLOCK:000000\n")
        self.assertEqual(self.lock.handle_bytes(b"FP_ADD:1\n"), b"ERR:LOCKOUT\r\n")
        self.assertEqual(self.lock.handle_bytes(b"FP_DEL:1\n"), b"ERR:LOCKOUT\r\n")
        self.assertEqual(self.lock.handle_bytes(b"SETPWD:123456:654321\n"), b"ERR:LOCKOUT\r\n")
        self.assertEqual(self.lock.handle_bytes(b"CLR_ALARM\n"), b"ERR:LOCKOUT\r\n")
        self.assertEqual(self.lock.handle_bytes(b"LOCK\n"), b"ERR:LOCKOUT\r\n")

    def test_door_reed_open_still_relocks_after_5s(self):
        self.lock.set_sensors(door_reed=True)
        self.assertEqual(self.lock.handle_bytes(b"UNLOCK:123456\n"), b"OK:UNLOCK\r\n")
        self.now[0] += 5.5
        self.lock.step()
        self.assertEqual(self.lock.lock_state, 0)

    def test_v_clamp_999(self):
        self.lock.set_sensors(adc0=255)
        st = self.lock.handle_bytes(b"STATUS\n").decode("ascii")
        self.assertIn("V=9.99", st)


if __name__ == "__main__":
    unittest.main(verbosity=2)
