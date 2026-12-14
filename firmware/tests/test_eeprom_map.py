# -*- coding: utf-8 -*-
"""
test_eeprom_map.py — AT24C02 256 B 布局 / 头校验 / 16 条环形审计日志 参考实现与单元测试

严格对齐《00_总体设计规格书》§5.1（SSOT，设备 7 位地址 0x50）：
  0x00-0x01  2 B  魔数 0xA5,0x5A
  0x02       1 B  结构体版本 0x01
  0x03       1 B  fail_cnt (0..3)
  0x04-0x09  6 B  用户密码（ASCII，默认 "123456"）
  0x0A-0x0F  6 B  管理员密码（ASCII，默认 "888888"）
  0x10       1 B  log_head  (0..15)
  0x11       1 B  log_count (0..16)
  0x12       1 B  tamper_en (0/1，默认 1)
  0x13       1 B  header_crc8（对 0x00..0x12 共 19 B 计算 CRC-8/SMBus）
  0x20-0x33 20 B  主头热备份区（与 0x00..0x13 结构完全一致，掉电保护）
  0x40-0xBF 16×8 B 审计日志，槽 i @ 0x40 + i*8：
             [seq, event, method, param_id, v_x10, flags, rsv, crc8]
  0x14-0x1F 与 0x34-0x3F 为保留空洞（不得被任何字段占用）

运行： python -m unittest discover -s firmware/tests -v
"""
import unittest

# ---------------------------------------------------------------------------
# CRC-8 / SMBus（与 protocol.c / test_protocol.py 同一定义）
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
# 布局常量
# ---------------------------------------------------------------------------
EE_SIZE = 256
EE_MAGIC0 = 0xA5
EE_MAGIC1 = 0x5A
EE_VERSION = 0x01
DEFAULT_USER_PWD = b"123456"
DEFAULT_ADMIN_PWD = b"888888"

ADDR_MAGIC = 0x00
ADDR_VERSION = 0x02
ADDR_FAIL = 0x03
ADDR_USER_PWD = 0x04
ADDR_ADMIN_PWD = 0x0A
ADDR_LOG_HEAD = 0x10
ADDR_LOG_COUNT = 0x11
ADDR_TAMPER_EN = 0x12
ADDR_HDR_CRC = 0x13
HDR_SIZE = 0x14            # 0x00..0x13 共 20 B
HDR_CRC_INPUT_LEN = 19     # 0x00..0x12 共 19 B
HDR_BAK_ADDR = 0x20        # 0x20..0x33 主头热备份 20 B
HDR_BAK_END = HDR_BAK_ADDR + HDR_SIZE - 1

LOG_BASE = 0x40
LOG_SLOTS = 16
LOG_SIZE = 8
LOG_END = LOG_BASE + LOG_SLOTS * LOG_SIZE - 1   # 0xBF

# 事件 / 方式编码
EVT = {"UNLOCK": 1, "LOCK": 2, "FAIL": 3, "LOCKOUT": 4, "TAMPER": 5,
       "LOWBAT": 6, "PWD_CHG": 7, "FP_ADD": 8, "FP_DEL": 9}
METHOD = {"KEYPAD": 1, "FP": 2, "BT": 3, "PC": 4, "INDOOR": 5, "SYS": 6}

# 字段表：(name, start, size, end_inclusive)
HEADER_FIELDS = [
    ("magic", ADDR_MAGIC, 2, ADDR_MAGIC + 1),
    ("version", ADDR_VERSION, 1, ADDR_VERSION),
    ("fail_cnt", ADDR_FAIL, 1, ADDR_FAIL),
    ("user_pwd", ADDR_USER_PWD, 6, ADDR_USER_PWD + 5),
    ("admin_pwd", ADDR_ADMIN_PWD, 6, ADDR_ADMIN_PWD + 5),
    ("log_head", ADDR_LOG_HEAD, 1, ADDR_LOG_HEAD),
    ("log_count", ADDR_LOG_COUNT, 1, ADDR_LOG_COUNT),
    ("tamper_en", ADDR_TAMPER_EN, 1, ADDR_TAMPER_EN),
    ("header_crc8", ADDR_HDR_CRC, 1, ADDR_HDR_CRC),
]


def slot_addr(i):
    if not (0 <= i < LOG_SLOTS):
        raise ValueError("slot index out of range")
    return LOG_BASE + i * LOG_SIZE


def build_header(fail_cnt=0, user_pwd=DEFAULT_USER_PWD, admin_pwd=DEFAULT_ADMIN_PWD,
                 log_head=0, log_count=0, tamper_en=1):
    """构造 20 B 头（0x00..0x13），0x13 为对前 19 B 的 CRC-8。"""
    hdr = bytearray(HDR_SIZE)
    hdr[ADDR_MAGIC:ADDR_MAGIC + 2] = bytes([EE_MAGIC0, EE_MAGIC1])
    hdr[ADDR_VERSION] = EE_VERSION
    hdr[ADDR_FAIL] = fail_cnt & 0x03
    assert len(user_pwd) == 6 and len(admin_pwd) == 6
    hdr[ADDR_USER_PWD:ADDR_USER_PWD + 6] = user_pwd
    hdr[ADDR_ADMIN_PWD:ADDR_ADMIN_PWD + 6] = admin_pwd
    hdr[ADDR_LOG_HEAD] = log_head & 0x0F
    hdr[ADDR_LOG_COUNT] = log_count & 0x1F
    hdr[ADDR_TAMPER_EN] = tamper_en & 0x01
    hdr[ADDR_HDR_CRC] = crc8(hdr[:HDR_CRC_INPUT_LEN])
    return bytes(hdr)


def validate_header(hdr):
    if len(hdr) < HDR_SIZE:
        return False
    if hdr[ADDR_MAGIC] != EE_MAGIC0 or hdr[ADDR_MAGIC + 1] != EE_MAGIC1:
        return False
    if hdr[ADDR_VERSION] != EE_VERSION:
        return False
    return hdr[ADDR_HDR_CRC] == crc8(hdr[:HDR_CRC_INPUT_LEN])


def pack_log(seq, event, method, param_id, v_x10, flags, rsv=0):
    """打包 1 条 8 B 日志，末字节为对前 7 B 的 CRC-8。"""
    rec = bytearray(LOG_SIZE)
    rec[0] = seq & 0xFF
    rec[1] = event & 0xFF
    rec[2] = method & 0xFF
    rec[3] = param_id & 0xFF
    rec[4] = v_x10 & 0xFF
    rec[5] = flags & 0xFF
    rec[6] = rsv & 0xFF
    rec[7] = crc8(rec[:7])
    return bytes(rec)


def unpack_log(rec):
    if len(rec) != LOG_SIZE:
        raise ValueError("log size != 8")
    if rec[7] != crc8(rec[:7]):
        raise ValueError("log crc mismatch")
    return dict(seq=rec[0], event=rec[1], method=rec[2],
                param_id=rec[3], v_x10=rec[4], flags=rec[5], rsv=rec[6])


class RingLog:
    """16 槽环形日志指针模型。"""

    def __init__(self, head=0, count=0):
        self.head = head & 0x0F
        self.count = min(count, LOG_SLOTS)

    def append(self):
        """写入一条：head 前进并回绕；count 封顶 16。返回被写入的槽号。"""
        slot = self.head
        self.head = (self.head + 1) % LOG_SLOTS
        if self.count < LOG_SLOTS:
            self.count += 1
        return slot

    def newest_index(self):
        """最新一条的相对索引（0 = 最新）。"""
        if self.count == 0:
            raise ValueError("empty")
        return (self.head - 1) % LOG_SLOTS

    def slot_of_newest(self):
        return self.newest_index()


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------
class TestLayoutNoOverlap(unittest.TestCase):
    def test_header_fields_disjoint(self):
        occupied = {}
        for name, start, size, end in HEADER_FIELDS:
            self.assertEqual(end, start + size - 1, name)
            for a in range(start, end + 1):
                self.assertNotIn(a, occupied, "overlap at 0x%02X" % a)
                occupied[a] = name
        self.assertEqual(len(occupied), HDR_SIZE)  # 0x00..0x13 全占用

    def test_header_and_logs_disjoint(self):
        occupied = set(range(0x00, HDR_SIZE))                        # 0x00..0x13
        occupied |= set(range(HDR_BAK_ADDR, HDR_BAK_END + 1))        # 0x20..0x33
        occupied |= set(range(LOG_BASE, LOG_END + 1))                # 0x40..0xBF
        self.assertEqual(len(occupied), 2 * HDR_SIZE + LOG_SLOTS * LOG_SIZE)

    def test_backup_header_disjoint(self):
        hdr_set = set(range(0x00, HDR_SIZE))
        bak_set = set(range(HDR_BAK_ADDR, HDR_BAK_END + 1))
        log_set = set(range(LOG_BASE, LOG_END + 1))
        self.assertTrue(hdr_set.isdisjoint(bak_set))
        self.assertTrue(bak_set.isdisjoint(log_set))

    def test_hole_unused(self):
        # 0x14..0x1F 与 0x34..0x3F 为保留空洞
        for a in list(range(0x14, 0x20)) + list(range(0x34, 0x40)):
            self.assertFalse(0x00 <= a < HDR_SIZE)
            self.assertFalse(HDR_BAK_ADDR <= a <= HDR_BAK_END)
            self.assertFalse(LOG_BASE <= a <= LOG_END)

    def test_all_within_256(self):
        self.assertLess(LOG_END, EE_SIZE)
        self.assertEqual(LOG_END, 0xBF)

    def test_log_slot_addressing(self):
        self.assertEqual(slot_addr(0), 0x40)
        self.assertEqual(slot_addr(1), 0x48)
        self.assertEqual(slot_addr(15), 0xB8)
        # 最后一个槽恰好写满到 0xBF
        self.assertEqual(slot_addr(15) + LOG_SIZE - 1, 0xBF)

    def test_slot_out_of_range(self):
        with self.assertRaises(ValueError):
            slot_addr(16)
        with self.assertRaises(ValueError):
            slot_addr(-1)

    def test_each_slot_8_bytes_non_overlapping(self):
        spans = [(slot_addr(i), slot_addr(i) + LOG_SIZE - 1)
                 for i in range(LOG_SLOTS)]
        for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
            self.assertEqual(e1 + 1, s2)


class TestHeader(unittest.TestCase):
    def test_build_size(self):
        hdr = build_header()
        self.assertEqual(len(hdr), HDR_SIZE)

    def test_default_magic_version(self):
        hdr = build_header()
        self.assertEqual((hdr[0], hdr[1]), (EE_MAGIC0, EE_MAGIC1))
        self.assertEqual(hdr[ADDR_VERSION], EE_VERSION)

    def test_crc_computed_over_19_bytes(self):
        hdr = build_header()
        self.assertEqual(hdr[ADDR_HDR_CRC], crc8(hdr[:19]))

    def test_validate_ok(self):
        self.assertTrue(validate_header(build_header()))

    def test_validate_bad_magic(self):
        hdr = bytearray(build_header())
        hdr[0] = 0x00
        self.assertFalse(validate_header(hdr))

    def test_validate_corrupt_field(self):
        hdr = bytearray(build_header())
        hdr[ADDR_FAIL] ^= 0xFF          # 破坏字段但未更新 CRC
        self.assertFalse(validate_header(hdr))

    def test_validate_too_short(self):
        self.assertFalse(validate_header(b"\xA5\x5A"))

    def test_user_pwd_default(self):
        hdr = build_header()
        self.assertEqual(hdr[ADDR_USER_PWD:ADDR_USER_PWD + 6], b"123456")

    def test_admin_pwd_default(self):
        hdr = build_header()
        self.assertEqual(hdr[ADDR_ADMIN_PWD:ADDR_ADMIN_PWD + 6], b"888888")

    def test_tamper_default_on(self):
        self.assertEqual(build_header()[ADDR_TAMPER_EN], 1)


class TestLogRecord(unittest.TestCase):
    def test_size(self):
        self.assertEqual(len(pack_log(1, 1, 1, 0, 0, 0)), 8)

    def test_crc_over_first_7(self):
        rec = pack_log(5, EVT["UNLOCK"], METHOD["KEYPAD"], 0, 0, 0)
        self.assertEqual(rec[7], crc8(rec[:7]))

    def test_roundtrip(self):
        rec = pack_log(42, EVT["TAMPER"], METHOD["SYS"], 3, 250, 0x05)
        d = unpack_log(rec)
        self.assertEqual(d["seq"], 42)
        self.assertEqual(d["event"], EVT["TAMPER"])
        self.assertEqual(d["method"], METHOD["SYS"])
        self.assertEqual(d["param_id"], 3)
        self.assertEqual(d["v_x10"], 250)
        self.assertEqual(d["flags"], 0x05)

    def test_corrupt_detected(self):
        rec = bytearray(pack_log(1, 2, 3, 4, 5, 6))
        rec[0] ^= 0xFF
        with self.assertRaises(ValueError):
            unpack_log(rec)

    def test_wrong_size(self):
        with self.assertRaises(ValueError):
            unpack_log(b"\x00" * 7)


class TestRingLog(unittest.TestCase):
    def test_initial(self):
        r = RingLog()
        self.assertEqual((r.head, r.count), (0, 0))

    def test_append_advances(self):
        r = RingLog()
        self.assertEqual(r.append(), 0)
        self.assertEqual(r.append(), 1)
        self.assertEqual((r.head, r.count), (2, 2))

    def test_head_wraps_at_16(self):
        r = RingLog(head=15, count=15)
        slot = r.append()          # 写入槽15
        self.assertEqual(slot, 15)
        self.assertEqual(r.head, 0)  # 16 -> 0

    def test_count_caps_at_16(self):
        r = RingLog()
        for _ in range(20):
            r.append()
        self.assertEqual(r.count, 16)

    def test_newest_index(self):
        r = RingLog()
        for _ in range(3):
            r.append()             # head=3
        self.assertEqual(r.newest_index(), 2)
        self.assertEqual(r.slot_of_newest(), 2)

    def test_newest_wraps(self):
        r = RingLog(head=0, count=16)
        # 最新一条在槽 15
        self.assertEqual(r.newest_index(), 15)

    def test_empty_newest_raises(self):
        with self.assertRaises(ValueError):
            RingLog().newest_index()

    def test_full_then_wrap_order(self):
        # 写 17 条，验证 head 与 count 边界
        r = RingLog()
        for _ in range(17):
            r.append()
        self.assertEqual(r.head, 1)
        self.assertEqual(r.count, 16)


if __name__ == "__main__":
    unittest.main(verbosity=2)
