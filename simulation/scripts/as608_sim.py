"""AS608 hardware responder simulator for Proteus 9 COMPIM (57600 bps) and unit tests."""
from __future__ import annotations

import argparse
import sys
import time
from typing import List

HEADER = bytes([0xEF, 0x01, 0xFF, 0xFF, 0xFF, 0xFF])
PID_CMD = 0x01
PID_ACK = 0x07

CMD_GEN_IMG = 0x01
CMD_IMG2TZ = 0x02
CMD_SEARCH = 0x04
CMD_REG_MODEL = 0x05
CMD_STORE = 0x06
CMD_DELETE_CHAR = 0x0C


def checksum16(pid: int, len_h: int, len_l: int, data: bytes) -> int:
    return (pid + len_h + len_l + sum(data)) & 0xFFFF


def build_ack(confirm: int, params: bytes = b"") -> bytes:
    data = bytes([confirm]) + params
    pkt_len = len(data) + 2
    len_h = (pkt_len >> 8) & 0xFF
    len_l = pkt_len & 0xFF
    csum = checksum16(PID_ACK, len_h, len_l, data)
    return HEADER + bytes([PID_ACK, len_h, len_l]) + data + bytes([(csum >> 8) & 0xFF, csum & 0xFF])


class As608Simulator:
    """Streaming AS608 packet parser and automatic ACK responder."""

    def __init__(self, mode: str = "ok", page_id: int = 3, score: int = 100) -> None:
        if mode not in ("ok", "no-finger", "no-match"):
            raise ValueError(f"Unsupported mode: {mode}")
        self.mode = mode
        self.page_id = max(0, min(299, int(page_id)))
        self.score = max(0, min(65535, int(score)))
        self._buf = bytearray()
        self.handled_cmds: List[int] = []

    def feed(self, chunk: bytes) -> List[bytes]:
        responses: List[bytes] = []
        self._buf.extend(chunk)
        while True:
            idx = self._buf.find(HEADER)
            if idx < 0:
                if len(self._buf) > 5:
                    del self._buf[:-5]
                break
            if idx > 0:
                del self._buf[:idx]
            if len(self._buf) < 9:
                break
            pid = self._buf[6]
            len_h = self._buf[7]
            len_l = self._buf[8]
            pkt_len = (len_h << 8) | len_l
            if pkt_len < 3 or pkt_len > 64:
                del self._buf[:2]
                continue
            total_len = 9 + pkt_len
            if len(self._buf) < total_len:
                break
            frame = bytes(self._buf[:total_len])
            del self._buf[:total_len]

            data = frame[9 : 9 + (pkt_len - 2)]
            recv_sum = (frame[-2] << 8) | frame[-1]
            if pid != PID_CMD or recv_sum != checksum16(pid, len_h, len_l, data):
                continue

            cmd = data[0]
            self.handled_cmds.append(cmd)
            responses.append(self._respond_cmd(cmd))
        return responses

    def _respond_cmd(self, cmd: int) -> bytes:
        if cmd == CMD_GEN_IMG:
            return build_ack(0x02 if self.mode == "no-finger" else 0x00)
        if cmd in (CMD_IMG2TZ, CMD_REG_MODEL, CMD_STORE, CMD_DELETE_CHAR):
            return build_ack(0x00)
        if cmd == CMD_SEARCH:
            if self.mode == "no-match":
                return build_ack(0x09, bytes([0x00, 0x00, 0x00, 0x00]))
            params = bytes([
                (self.page_id >> 8) & 0xFF,
                self.page_id & 0xFF,
                (self.score >> 8) & 0xFF,
                self.score & 0xFF,
            ])
            return build_ack(0x00, params)
        return build_ack(0x01)


def _make_cmd(data: bytes) -> bytes:
    pkt_len = len(data) + 2
    len_h = (pkt_len >> 8) & 0xFF
    len_l = pkt_len & 0xFF
    csum = checksum16(PID_CMD, len_h, len_l, data)
    return HEADER + bytes([PID_CMD, len_h, len_l]) + data + bytes([(csum >> 8) & 0xFF, csum & 0xFF])


def run_selftest() -> int:
    sim = As608Simulator(mode="ok", page_id=3, score=100)
    gen_img = _make_cmd(bytes([CMD_GEN_IMG]))
    img2tz = _make_cmd(bytes([CMD_IMG2TZ, 0x01]))
    search = _make_cmd(bytes([CMD_SEARCH, 0x01, 0x00, 0x00, 0x00, 0x0A]))
    reg_m = _make_cmd(bytes([CMD_REG_MODEL]))
    store = _make_cmd(bytes([CMD_STORE, 0x01, 0x00, 0x03]))
    delete = _make_cmd(bytes([CMD_DELETE_CHAR, 0x00, 0x03, 0x00, 0x01]))

    assert sim.feed(gen_img)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 03 00 00 0A")
    assert sim.feed(img2tz)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 03 00 00 0A")
    assert sim.feed(search)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 07 00 00 03 00 64 00 75")
    assert sim.feed(reg_m)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 03 00 00 0A")
    assert sim.feed(store)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 03 00 00 0A")
    assert sim.feed(delete)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 03 00 00 0A")

    sim_nf = As608Simulator(mode="no-finger")
    assert sim_nf.feed(b"\x00\x55" + gen_img)[0] == bytes.fromhex("EF 01 FF FF FF FF 07 00 03 02 00 0C")
    sim_nm = As608Simulator(mode="no-match")
    rsp_nm = sim_nm.feed(search)[0]
    assert len(rsp_nm) == 16 and rsp_nm[6] == PID_ACK and rsp_nm[9] == 0x09

    print("AS608_SIM SELFTEST PASS")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="AS608 automatic serial responder for Proteus COMPIM.")
    parser.add_argument("--port", help="Virtual COM port (e.g., COM8)")
    parser.add_argument("--baud", type=int, default=57600)
    parser.add_argument("--page-id", type=int, default=3)
    parser.add_argument("--score", type=int, default=100)
    parser.add_argument("--mode", choices=("ok", "no-finger", "no-match"), default="ok")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        return run_selftest()
    if not args.port:
        parser.error("--port is required unless --selftest is given")

    import serial  # type: ignore

    sim = As608Simulator(mode=args.mode, page_id=args.page_id, score=args.score)
    print(f"AS608 simulator listening on {args.port} @ {args.baud} bps (mode={args.mode}, page={args.page_id})")
    with serial.Serial(args.port, args.baud, timeout=0.004) as ser:
        while True:
            waiting = ser.in_waiting
            data = ser.read(waiting if waiting > 0 else 1)
            if data:
                for rsp in sim.feed(data):
                    ser.write(rsp)
                    ser.flush()
                    print(f"CMD=0x{sim.handled_cmds[-1]:02X} -> ACK {rsp.hex(' ').upper()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
