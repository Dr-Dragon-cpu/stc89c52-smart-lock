# -*- coding: utf-8 -*-
"""
test_as608.py — AS608 光学指纹模块指令帧构建 / 应答解析参考实现与单元测试

严格对齐《00_总体设计规格书》§5.3（SSOT）：
  帧格式： EF 01 FF FF FF FF [PID] [LEN_H] [LEN_L] [DATA...] [SUM_H] [SUM_L]
  16 位校验和 = PID + LEN_H + LEN_L + sum(DATA)      ← 注意 SSOT 含 PID
  LEN = len(DATA) + 2（DATA 为“指令码 + 参数”，+2 为校验和自身）
  使用指令： GenImg(0x01) / Img2Tz(0x02, bufId=1|2) / Search(0x04, bufId=1,
            start=0, pageNum=10) / RegModel(0x05) / Store(0x06, bufId=1,
            pageId=0..9) / DeleteChar(0x0C, pageId, count=1)
  确认码： 0x00 = 成功；任意步骤 400 ms 超时立即中止并恢复原串口通道

说明：按真实 AS608 通信协议手册与 SSOT，16 位校验和均包含 PID（PID+LEN_H+LEN_L+ΣDATA），
      本参考模型与固件 as608.c 实现完全一致。

运行： python -m unittest discover -s firmware/tests -v
"""
import sys
from pathlib import Path
import unittest

_SIM_DIR = Path(__file__).resolve().parents[2] / "simulation" / "scripts"
if str(_SIM_DIR) not in sys.path:
    sys.path.insert(0, str(_SIM_DIR))
from as608_sim import As608Simulator  # noqa: E402

HEADER = bytes([0xEF, 0x01, 0xFF, 0xFF, 0xFF, 0xFF])

# 指令码
CMD_GEN_IMG = 0x01
CMD_IMG2TZ = 0x02
CMD_SEARCH = 0x04
CMD_REG_MODEL = 0x05
CMD_STORE = 0x06
CMD_DELETE_CHAR = 0x0C

CONFIRM_OK = 0x00
CONFIRM_NO_FINGER = 0x02
CONFIRM_NO_MATCH = 0x09


class As608Error(Exception):
    def __init__(self, msg):
        super().__init__(msg)


def checksum16(pid, len_h, len_l, data):
    """16 位校验和 = PID + LEN_H + LEN_L + sum(DATA)，取低 16 位。"""
    total = pid + len_h + len_l + sum(data)
    return total & 0xFFFF


def build_frame(pid, data):
    """
    构建指令/数据帧。data = [指令码, *参数]。
    返回完整 bytes，含帧头、PID、LEN、DATA、SUM。
    """
    data = bytes(data)
    length = len(data) + 2                       # +2 校验和
    if length > 0xFFFF:
        raise As608Error("data too long")
    len_h = (length >> 8) & 0xFF
    len_l = length & 0xFF
    csum = checksum16(pid, len_h, len_l, data)
    return (HEADER + bytes([pid & 0xFF, len_h, len_l])
            + data + bytes([(csum >> 8) & 0xFF, csum & 0xFF]))


def parse_response(frame):
    """
    解析模块应答帧，返回 (pid, confirm, params)。
    params 为 DATA 去掉首个确认码后的字节串。
    校验规则：帧头、LEN、含 PID 的 16 位校验和。
    """
    frame = bytes(frame)
    if len(frame) < 12:
        raise As608Error("too short")
    if frame[:6] != HEADER:
        raise As608Error("bad header")
    pid = frame[6]
    len_h = frame[7]
    len_l = frame[8]
    length = (len_h << 8) | len_l
    if length < 2:
        raise As608Error("bad len")
    # 帧头6 + PID1 + LEN2 + DATA(length-2) + SUM2 = length + 9
    if len(frame) != length + 9:
        raise As608Error("size mismatch")
    data = frame[9:9 + (length - 2)]
    sum_h = frame[9 + (length - 2)]
    sum_l = frame[10 + (length - 2)]
    recv = (sum_h << 8) | sum_l
    calc = checksum16(pid, len_h, len_l, data)
    if recv != calc:
        raise As608Error("checksum mismatch")
    if len(data) < 1:
        raise As608Error("empty data")
    confirm = data[0]
    return pid, confirm, data[1:]


# ---- 指令构造助手（SSOT 子集） -------------------------------------------
def cmd_gen_img(pid=0x01):
    return build_frame(pid, [CMD_GEN_IMG])


def cmd_img2tz(pid=0x01, buf_id=1):
    return build_frame(pid, [CMD_IMG2TZ, buf_id & 0xFF])


def cmd_search(pid=0x01, buf_id=1, start=0, page_num=10):
    return build_frame(pid, [CMD_SEARCH, buf_id & 0xFF,
                             (start >> 8) & 0xFF, start & 0xFF,
                             (page_num >> 8) & 0xFF, page_num & 0xFF])


def cmd_reg_model(pid=0x01):
    return build_frame(pid, [CMD_REG_MODEL])


def cmd_store(pid=0x01, buf_id=1, page_id=0):
    return build_frame(pid, [CMD_STORE, buf_id & 0xFF,
                             (page_id >> 8) & 0xFF, page_id & 0xFF])


def cmd_delete_char(pid=0x01, page_id=0, count=1):
    return build_frame(pid, [CMD_DELETE_CHAR, (page_id >> 8) & 0xFF,
                             page_id & 0xFF, (count >> 8) & 0xFF, count & 0xFF])


def make_response(pid, confirm, params=b""):
    return build_frame(pid, bytes([confirm]) + bytes(params))


# ---------------------------------------------------------------------------
# 测试
# ---------------------------------------------------------------------------
class TestChecksum(unittest.TestCase):
    def test_gen_img_checksum(self):
        # PID=1, LEN=3, DATA=[0x01] -> 1+0+3+1 = 5
        self.assertEqual(checksum16(1, 0x00, 0x03, [0x01]), 0x0005)

    def test_16bit_no_overflow(self):
        # 16*0xFF = 0xFF0; +PID 1 + LEN_L 0x12 -> 0x1003
        total = checksum16(0x01, 0x00, 0x12, [0xFF] * 16)
        self.assertEqual(total, 0x1003)
        self.assertEqual(total >> 8, 0x10)
        self.assertEqual(total & 0xFF, 0x03)

    def test_high_byte(self):
        total = checksum16(0x01, 0x00, 0x14, [0xFF] * 18)
        self.assertGreater(total >> 8, 0)


class TestBuildFrame(unittest.TestCase):
    def test_gen_img_exact_bytes(self):
        f = cmd_gen_img()
        self.assertEqual(f, bytes([0xEF, 0x01, 0xFF, 0xFF, 0xFF, 0xFF,
                                   0x01, 0x00, 0x03, 0x01, 0x00, 0x05]))

    def test_header_and_pid(self):
        f = cmd_gen_img(pid=0x02)
        self.assertEqual(f[:6], HEADER)
        self.assertEqual(f[6], 0x02)

    def test_len_field(self):
        f = cmd_store(buf_id=1, page_id=5)
        length = (f[7] << 8) | f[8]
        # DATA = [0x06, 0x01, 0x00, 0x05] -> 4 bytes; LEN = 4 + 2 = 6 (与 as608.c 一致)
        self.assertEqual(length, 6)

    def test_store_checksum(self):
        # PID 1 + LEN 0x0006 + (0x06+0x01+0x00+0x05)=0x0C -> 0x13
        f = cmd_store(buf_id=1, page_id=5)
        self.assertEqual(f[-2:], bytes([0x00, 0x13]))

    def test_search_len(self):
        f = cmd_search()
        length = (f[7] << 8) | f[8]
        self.assertEqual(length, 6 + 2)

    def test_img2tz_buf2(self):
        f = cmd_img2tz(buf_id=2)
        self.assertEqual(f[9], CMD_IMG2TZ)
        self.assertEqual(f[10], 2)

    def test_delete_char(self):
        f = cmd_delete_char(page_id=3, count=1)
        self.assertEqual(f[9], CMD_DELETE_CHAR)
        self.assertEqual((f[7] << 8) | f[8], 5 + 2)

    def test_frame_total_length_rule(self):
        f = cmd_gen_img()
        length = (f[7] << 8) | f[8]
        # 帧头6 + PID1 + LEN2 + DATA(length-2) + SUM2
        self.assertEqual(len(f), 6 + 1 + 2 + (length - 2) + 2)


class TestParseResponse(unittest.TestCase):
    def test_ok(self):
        f = make_response(0x07, CONFIRM_OK)
        pid, confirm, params = parse_response(f)
        self.assertEqual(pid, 0x07)
        self.assertEqual(confirm, CONFIRM_OK)
        self.assertEqual(params, b"")

    def test_search_success_with_params(self):
        # AS608 模块应答 PID=0x07，确认码0，参数：pageId(2B)=3 + score(2B)=100
        f = make_response(0x07, CONFIRM_OK, bytes([0x00, 0x03, 0x00, 0x64]))
        self.assertEqual(f, bytes.fromhex("EF 01 FF FF FF FF 07 00 07 00 00 03 00 64 00 75"))
        pid, confirm, params = parse_response(f)
        self.assertEqual(pid, 0x07)
        self.assertEqual(confirm, 0x00)
        self.assertEqual(params, bytes([0x00, 0x03, 0x00, 0x64]))

    def test_no_finger(self):
        f = make_response(0x07, CONFIRM_NO_FINGER)
        self.assertEqual(f, bytes.fromhex("EF 01 FF FF FF FF 07 00 03 02 00 0C"))
        _, confirm, _ = parse_response(f)
        self.assertEqual(confirm, CONFIRM_NO_FINGER)

    def test_no_match(self):
        f = make_response(0x07, CONFIRM_NO_MATCH)
        _, confirm, _ = parse_response(f)
        self.assertEqual(confirm, CONFIRM_NO_MATCH)

    def test_checksum_mismatch(self):
        f = bytearray(make_response(0x07, CONFIRM_OK))
        f[-1] ^= 0xFF
        with self.assertRaises(As608Error):
            parse_response(f)

    def test_bad_header(self):
        f = bytearray(make_response(0x07, CONFIRM_OK))
        f[0] = 0x00
        with self.assertRaises(As608Error):
            parse_response(f)

    def test_size_mismatch(self):
        f = make_response(0x07, CONFIRM_OK) + b"\x00"
        with self.assertRaises(As608Error):
            parse_response(f)

    def test_pid_echoed(self):
        f = make_response(0x07, CONFIRM_OK)
        pid, _, _ = parse_response(f)
        self.assertEqual(pid, 0x07)

    def test_roundtrip_build_then_parse(self):
        # build_frame 的帧也能被 parse_response 校验通过（同一校验规则）
        f = build_frame(0x01, [CONFIRM_OK, 0x00, 0x01])
        pid, confirm, params = parse_response(f)
        self.assertEqual((pid, confirm, params), (0x01, 0x00, b"\x00\x01"))

    def test_len_h_nonzero_edge(self):
        # AS608 固件约束 LEN_H == 0 且 len_l in [3..12]
        f = build_frame(0x07, bytes([CONFIRM_OK] + [0x00] * 260))
        self.assertNotEqual(f[7], 0x00)
        pid, confirm, _ = parse_response(f)
        self.assertEqual((pid, confirm), (0x07, CONFIRM_OK))

    def test_search_len_ge_7(self):
        # as608.c 强制要求 Search 应答 len_l >= 7 (confirm + pageId 2B + score 2B)
        sim = As608Simulator(mode="ok", page_id=3, score=100)
        ack = sim.feed(cmd_search())[0]
        self.assertEqual(ack[6], 0x07)
        self.assertGreaterEqual(ack[8], 7)
        _, confirm, params = parse_response(ack)
        self.assertEqual(confirm, CONFIRM_OK)
        self.assertEqual((params[0] << 8) | params[1], 3)

    def test_simulator_all_commands(self):
        sim = As608Simulator(mode="ok", page_id=5, score=88)
        for frame in (cmd_gen_img(), cmd_img2tz(buf_id=1), cmd_reg_model(), cmd_store(page_id=5), cmd_delete_char(page_id=5)):
            ack = sim.feed(frame)[0]
            pid, confirm, _ = parse_response(ack)
            self.assertEqual((pid, confirm), (0x07, CONFIRM_OK))
        sim_nf = As608Simulator(mode="no-finger")
        _, nf_confirm, _ = parse_response(sim_nf.feed(cmd_gen_img())[0])
        self.assertEqual(nf_confirm, CONFIRM_NO_FINGER)


if __name__ == "__main__":
    unittest.main(verbosity=2)
