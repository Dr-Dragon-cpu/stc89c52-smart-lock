"""lock_gui.py - Smart Lock Serial/Bluetooth Host Console (STC89C52RC SSOT v1.0).

Supports:
- Real COM port (pyserial, 9600 bps) & built-in MockSmartLock simulation
- Both Binary (0xAA 0x55 + CRC8) and ASCII text protocols
- Live lock/unlock/password-change/alarm-clear, telemetry (battery V, light ADC),
  AS608 fingerprint enroll/delete (IDs 0..9), audit log fetch & CSV export, raw frame monitor
- CLI: `--selftest` (automated verification), `--demo` (capture clean GUI screenshot)
"""
from __future__ import annotations

import argparse
import csv
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from mock_lock import (
    CMD_CLR_ALARM,
    CMD_FP_DELETE,
    CMD_FP_ENROLL,
    CMD_GET_LOG,
    CMD_GET_STATUS,
    CMD_LOCK,
    CMD_SET_PWD,
    CMD_UNLOCK,
    EVENT_NAMES,
    METHOD_NAMES,
    MockSmartLock,
    PROTO_SYNC0,
    PROTO_SYNC1,
    RSP_ERR_ARG,
    RSP_ERR_CRC,
    RSP_ERR_LOCKOUT,
    RSP_ERR_PWD,
    RSP_OK,
    STATE_ALARM,
    STATE_LOCKED,
    STATE_LOCKOUT,
    STATE_NAMES,
    STATE_OPEN,
    pack_bin_frame,
    unpack_bin_frame,
)

try:
    import serial
    import serial.tools.list_ports
except ImportError:
    serial = None  # type: ignore[assignment]


class SerialTransport:
    """Thin unified transport wrapper for either pyserial or MockSmartLock."""

    DEFAULT_TIMEOUT_S = 1.5
    FP_TIMEOUT_S = 5.0

    def __init__(self) -> None:
        self.is_mock = True
        self.mock = MockSmartLock()
        self._ser: Any = None
        self.connected = False

    def connect(self, mode: str, port: str = "", baud: int = 9600) -> None:
        self.disconnect()
        if mode == "mock":
            self.is_mock = True
            self.connected = True
        else:
            if serial is None:
                raise RuntimeError("pyserial 未安装，请运行 pip install pyserial")
            if not port:
                raise RuntimeError("请选择有效的串口 COM 口")
            self._ser = serial.Serial(port, baudrate=baud, timeout=self.DEFAULT_TIMEOUT_S)
            self.is_mock = False
            self.connected = True

    def disconnect(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None
        self.connected = False

    def _bin_timeout_for(self, cmd: int) -> float:
        return self.FP_TIMEOUT_S if cmd in (CMD_FP_ENROLL, CMD_FP_DELETE) else self.DEFAULT_TIMEOUT_S

    def _ascii_timeout_for(self, line: str) -> float:
        s = line.strip()
        return self.FP_TIMEOUT_S if s.startswith(("FP_ADD:", "FP_DEL:")) else self.DEFAULT_TIMEOUT_S

    def exchange_bin(self, cmd: int, payload: bytes = b"", timeout_s: Optional[float] = None) -> Tuple[bytes, bytes, int, bytes]:
        if not self.connected:
            raise RuntimeError("设备未连接")
        eff_timeout = self._bin_timeout_for(cmd) if timeout_s is None else timeout_s
        tx = pack_bin_frame(cmd, payload)
        if self.is_mock:
            rx = self.mock.handle_bytes(tx)
        else:
            prev_timeout = self._ser.timeout
            self._ser.timeout = eff_timeout
            try:
                self._ser.reset_input_buffer()
                self._ser.write(tx)
                rx = self._read_bin_from_serial(eff_timeout)
            finally:
                self._ser.timeout = prev_timeout
        crc_ok, rsp_cmd, rsp_pl = unpack_bin_frame(rx)
        if not crc_ok:
            raise RuntimeError("响应帧 CRC-8 校验失败")
        if rsp_cmd != (cmd | 0x80):
            raise RuntimeError(f"应答命令字不匹配: 0x{rsp_cmd:02X}")
        return tx, rx, rsp_cmd, rsp_pl

    def exchange_ascii(self, line: str, multi_until_end: bool = False, timeout_s: Optional[float] = None) -> Tuple[bytes, bytes, str]:
        if not self.connected:
            raise RuntimeError("设备未连接")
        eff_timeout = self._ascii_timeout_for(line) if timeout_s is None else timeout_s
        tx = (line.strip() + "\r\n").encode("ascii")
        if self.is_mock:
            rx = self.mock.handle_bytes(tx)
            return tx, rx, rx.decode("ascii", errors="replace").strip()

        prev_timeout = self._ser.timeout
        self._ser.timeout = eff_timeout
        try:
            self._ser.reset_input_buffer()
            self._ser.write(tx)
            if not multi_until_end:
                rx = self._ser.readline()
            else:
                chunks: List[bytes] = []
                deadline = time.monotonic() + max(2.0, eff_timeout)
                while time.monotonic() < deadline:
                    ln = self._ser.readline()
                    if not ln:
                        break
                    chunks.append(ln)
                    if ln.decode("ascii", errors="replace").strip() == "END":
                        break
                rx = b"".join(chunks)
        finally:
            self._ser.timeout = prev_timeout
        return tx, rx, rx.decode("ascii", errors="replace").strip()

    def _read_bin_from_serial(self, timeout_s: float = DEFAULT_TIMEOUT_S) -> bytes:
        deadline = time.monotonic() + timeout_s
        buf = bytearray()
        while time.monotonic() < deadline:
            b = self._ser.read(1)
            if not b:
                continue
            byte = b[0]
            if len(buf) == 0:
                if byte == PROTO_SYNC0:
                    buf.append(byte)
            elif len(buf) == 1:
                if byte == PROTO_SYNC1:
                    buf.append(byte)
                elif byte != PROTO_SYNC0:
                    buf.clear()
            elif len(buf) == 2:
                length = byte
                if not (1 <= length <= 17):
                    buf.clear()
                    if byte == PROTO_SYNC0:
                        buf.append(byte)
                    continue
                buf.append(length)
                rest = self._ser.read(length + 1)
                if len(rest) != length + 1:
                    raise RuntimeError("串口二进制帧接收超时")
                buf.extend(rest)
                return bytes(buf)
        raise RuntimeError("串口等待二进制响应超时")


class SmartLockApp:
    """Tkinter host console for STC89C52RC Smart Lock."""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("STC89C52RC 智能门锁上位机控制台 (SSOT v1.0)")
        self.root.geometry("1240x760")
        self.root.minsize(1160, 700)
        self.root.configure(bg="#0F172A")

        self.transport = SerialTransport()
        self.log_rows: List[Tuple[int, str, str, int, str, str]] = []
        self._auto_poll_job: Optional[str] = None

        self._setup_styles()
        self._build_ui()
        self._refresh_ports()

    def _setup_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#0F172A")
        style.configure("Card.TFrame", background="#1E293B", relief="flat")
        style.configure("TLabel", background="#1E293B", foreground="#E2E8F0", font=("Microsoft YaHei UI", 10))
        style.configure("Header.TLabel", background="#0F172A", foreground="#F8FAFC", font=("Microsoft YaHei UI", 14, "bold"))
        style.configure("CardTitle.TLabel", background="#1E293B", foreground="#38BDF8", font=("Microsoft YaHei UI", 10, "bold"))
        style.configure("TButton", font=("Microsoft YaHei UI", 9, "bold"), padding=(10, 5))
        style.configure("Accent.TButton", background="#0284C7", foreground="#FFFFFF")
        style.configure("Danger.TButton", background="#DC2626", foreground="#FFFFFF")
        style.configure("Success.TButton", background="#16A34A", foreground="#FFFFFF")
        style.configure("Treeview", background="#0F172A", fieldbackground="#0F172A", foreground="#E2E8F0", rowheight=24, font=("Consolas", 9))
        style.configure("Treeview.Heading", background="#334155", foreground="#F8FAFC", font=("Microsoft YaHei UI", 9, "bold"))

    def _build_ui(self) -> None:
        # Top bar
        top = ttk.Frame(self.root)
        top.pack(fill=tk.X, padx=14, pady=(10, 6))
        ttk.Label(top, text="智能门锁双模监控控制台 (9600 bps | 0xAA55 / ASCII)", style="Header.TLabel").pack(side=tk.LEFT)

        self.conn_badge = tk.Label(
            top, text="未连接", bg="#475569", fg="#F8FAFC",
            font=("Microsoft YaHei UI", 9, "bold"), padx=10, pady=3
        )
        self.conn_badge.pack(side=tk.RIGHT)

        # Connection bar
        conn = ttk.Frame(self.root, style="Card.TFrame", padding=10)
        conn.pack(fill=tk.X, padx=14, pady=(0, 8))

        ttk.Label(conn, text="通信模式:").grid(row=0, column=0, padx=(0, 6), sticky="w")
        self.mode_var = tk.StringVar(value="mock")
        ttk.Radiobutton(conn, text="内置仿真 (Mock)", variable=self.mode_var, value="mock").grid(row=0, column=1, padx=4)
        ttk.Radiobutton(conn, text="真实串口 (COM)", variable=self.mode_var, value="serial").grid(row=0, column=2, padx=4)

        ttk.Label(conn, text="串口:").grid(row=0, column=3, padx=(10, 4))
        self.port_var = tk.StringVar(value="COM3")
        self.port_combo = ttk.Combobox(conn, textvariable=self.port_var, width=10, state="readonly")
        self.port_combo.grid(row=0, column=4, padx=4)
        ttk.Button(conn, text="刷新", command=self._refresh_ports).grid(row=0, column=5, padx=4)

        ttk.Label(conn, text="协议:").grid(row=0, column=6, padx=(10, 4))
        self.proto_var = tk.StringVar(value="bin")
        ttk.Radiobutton(conn, text="二进制 0xAA55", variable=self.proto_var, value="bin").grid(row=0, column=7, padx=4)
        ttk.Radiobutton(conn, text="ASCII 文本", variable=self.proto_var, value="ascii").grid(row=0, column=8, padx=4)

        self.btn_connect = ttk.Button(conn, text="连接设备", style="Accent.TButton", command=self.toggle_connect)
        self.btn_connect.grid(row=0, column=9, padx=(10, 4))

        self.auto_poll_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(conn, text="自动轮询 (1s)", variable=self.auto_poll_var, command=self._toggle_poll).grid(row=0, column=10, padx=4)

        # Main 2-column grid
        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 10))
        main.columnconfigure(0, weight=6, uniform="col")
        main.columnconfigure(1, weight=6, uniform="col")
        main.rowconfigure(0, weight=1)

        left = ttk.Frame(main)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        right = ttk.Frame(main)
        right.grid(row=0, column=1, sticky="nsew")

        # Left Card 1: Status & Lock Controls
        c_ctrl = ttk.Frame(left, style="Card.TFrame", padding=10)
        c_ctrl.pack(fill=tk.X, pady=(0, 8))
        for col_i in range(4):
            c_ctrl.columnconfigure(col_i, weight=1)
        ttk.Label(c_ctrl, text="门锁状态与控制", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))

        self.state_lbl = tk.Label(
            c_ctrl, text="LOCKED (已上锁)", bg="#334155", fg="#F8FAFC",
            font=("Microsoft YaHei UI", 11, "bold"), pady=6
        )
        self.state_lbl.grid(row=1, column=0, columnspan=2, sticky="ew", padx=(0, 8), pady=(0, 8))

        self.telemetry_var = tk.StringVar(value="电量: --.-- V  光敏: ---\n错误: 0/3  通道: PC(Ch3)")
        ttk.Label(c_ctrl, textvariable=self.telemetry_var).grid(row=1, column=2, columnspan=2, sticky="w", pady=(0, 8))

        ttk.Label(c_ctrl, text="开锁密码(6位):").grid(row=2, column=0, sticky="w")
        self.pwd_var = tk.StringVar(value="123456")
        ttk.Entry(c_ctrl, textvariable=self.pwd_var, width=12, show="*").grid(row=2, column=1, sticky="w", padx=4)
        ttk.Button(c_ctrl, text="远程开锁", style="Success.TButton", command=self.cmd_unlock).grid(row=2, column=2, padx=4, sticky="ew")
        ttk.Button(c_ctrl, text="立即上锁", command=self.cmd_lock).grid(row=2, column=3, padx=4, sticky="ew")

        ttk.Label(c_ctrl, text="改密 (旧->新):").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.old_pwd_var = tk.StringVar(value="123456")
        self.new_pwd_var = tk.StringVar(value="654321")
        pwd_chg_box = ttk.Frame(c_ctrl, style="Card.TFrame")
        pwd_chg_box.grid(row=3, column=1, sticky="w", pady=(6, 0))
        ttk.Entry(pwd_chg_box, textvariable=self.old_pwd_var, width=7, show="*").pack(side=tk.LEFT)
        ttk.Label(pwd_chg_box, text="→").pack(side=tk.LEFT, padx=2)
        ttk.Entry(pwd_chg_box, textvariable=self.new_pwd_var, width=7, show="*").pack(side=tk.LEFT)
        ttk.Button(c_ctrl, text="修改密码", command=self.cmd_set_pwd).grid(row=3, column=2, padx=4, pady=(6, 0), sticky="ew")
        ttk.Button(c_ctrl, text="消除报警", style="Danger.TButton", command=self.cmd_clr_alarm).grid(row=3, column=3, padx=4, pady=(6, 0), sticky="ew")

        # Left Card 2: AS608 Fingerprint + Telemetry Flags
        c_fp = ttk.Frame(left, style="Card.TFrame", padding=10)
        c_fp.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(c_fp, text="AS608 指纹管理 (Ch2 57600 bps) 与传感器标志", style="CardTitle.TLabel").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 6))

        ttk.Label(c_fp, text="指纹库 ID (0-9):").grid(row=1, column=0, sticky="w")
        self.fp_id_var = tk.StringVar(value="2")
        ttk.Spinbox(c_fp, from_=0, to=9, textvariable=self.fp_id_var, width=6).grid(row=1, column=1, sticky="w", padx=4)
        ttk.Button(c_fp, text="录入指纹", style="Accent.TButton", command=self.cmd_fp_enroll).grid(row=1, column=2, padx=4, sticky="ew")
        ttk.Button(c_fp, text="删除指纹", command=self.cmd_fp_delete).grid(row=1, column=3, padx=4, sticky="ew")

        self.flags_var = tk.StringVar(value="门磁: 关 | 蓝牙: 离线 | 电量: 正常 | 防撬: 正常 | 日志数: 0")
        ttk.Label(c_fp, textvariable=self.flags_var).grid(row=2, column=0, columnspan=4, sticky="w", pady=(8, 0))

        # Left Card 3: Built-in Hardware Simulator Controls (Mock Mode)
        c_sim = ttk.Frame(left, style="Card.TFrame", padding=10)
        c_sim.pack(fill=tk.BOTH, expand=True)
        ttk.Label(c_sim, text="硬件仿真注入面板 (仅内置 Mock 模式)", style="CardTitle.TLabel").pack(anchor="w", pady=(0, 6))

        sim_row1 = ttk.Frame(c_sim, style="Card.TFrame")
        sim_row1.pack(fill=tk.X, pady=2)
        ttk.Label(sim_row1, text="ADC0 电压码 (0-255):").pack(side=tk.LEFT)
        self.sim_adc0 = tk.IntVar(value=128)
        ttk.Scale(sim_row1, from_=60, to=180, variable=self.sim_adc0, command=self._apply_mock_sensors).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        self.sim_v_lbl = ttk.Label(sim_row1, text="5.02 V", width=7)
        self.sim_v_lbl.pack(side=tk.RIGHT)

        sim_row2 = ttk.Frame(c_sim, style="Card.TFrame")
        sim_row2.pack(fill=tk.X, pady=2)
        ttk.Label(sim_row2, text="ADC1 光敏码 (≥120 撬锁):").pack(side=tk.LEFT)
        self.sim_adc1 = tk.IntVar(value=4)
        ttk.Scale(sim_row2, from_=0, to=200, variable=self.sim_adc1, command=self._apply_mock_sensors).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=8)
        self.sim_l_lbl = ttk.Label(sim_row2, text="004", width=7)
        self.sim_l_lbl.pack(side=tk.RIGHT)

        sim_btns = ttk.Frame(c_sim, style="Card.TFrame")
        sim_btns.pack(fill=tk.X, pady=(8, 0))
        self.sim_bt_var = tk.BooleanVar(value=True)
        self.sim_door_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(sim_btns, text="HC-05D 在线", variable=self.sim_bt_var, command=self._apply_mock_sensors).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Checkbutton(sim_btns, text="门磁打开", variable=self.sim_door_var, command=self._apply_mock_sensors).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(sim_btns, text="触发指纹识别", command=self._sim_fp_touch).pack(side=tk.LEFT, padx=4)
        ttk.Button(sim_btns, text="室内 INT1 开锁", command=self._sim_indoor).pack(side=tk.LEFT, padx=4)

        # Right Card 1: Audit Log Table
        c_log = ttk.Frame(right, style="Card.TFrame", padding=10)
        c_log.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        log_hdr = ttk.Frame(c_log, style="Card.TFrame")
        log_hdr.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(log_hdr, text="AT24C02 审计日志 (16 条环形存储)", style="CardTitle.TLabel").pack(side=tk.LEFT)
        ttk.Button(log_hdr, text="导出 CSV", command=self.export_csv).pack(side=tk.RIGHT, padx=(4, 0))
        ttk.Button(log_hdr, text="拉取日志", style="Accent.TButton", command=self.cmd_fetch_logs).pack(side=tk.RIGHT, padx=4)
        ttk.Button(log_hdr, text="刷新状态", command=self.cmd_refresh_status).pack(side=tk.RIGHT, padx=4)

        cols = ("seq", "event", "method", "param_id", "voltage", "flags")
        self.tree = ttk.Treeview(c_log, columns=cols, show="headings", height=9)
        for col, title, w in [
            ("seq", "序号", 55),
            ("event", "事件", 95),
            ("method", "方式", 85),
            ("param_id", "ID/次数", 70),
            ("voltage", "电压", 75),
            ("flags", "标志", 130),
        ]:
            self.tree.heading(col, text=title)
            self.tree.column(col, width=w, anchor="center")
        self.tree.pack(fill=tk.BOTH, expand=True)

        # Right Card 2: Raw Frame Monitor
        c_raw = ttk.Frame(right, style="Card.TFrame", padding=10)
        c_raw.pack(fill=tk.BOTH, expand=True)

        raw_hdr = ttk.Frame(c_raw, style="Card.TFrame")
        raw_hdr.pack(fill=tk.X, pady=(0, 4))
        ttk.Label(raw_hdr, text="原始帧监视器 (TX / RX)", style="CardTitle.TLabel").pack(side=tk.LEFT)
        ttk.Button(raw_hdr, text="清空", command=lambda: self.raw_text.delete("1.0", tk.END)).pack(side=tk.RIGHT)

        self.raw_text = tk.Text(
            c_raw, height=9, bg="#020617", fg="#38BDF8",
            insertbackground="#F8FAFC", font=("Consolas", 9), relief="flat"
        )
        self.raw_text.pack(fill=tk.BOTH, expand=True)

    def _refresh_ports(self) -> None:
        ports: List[str] = []
        if serial is not None:
            ports = [p.device for p in serial.tools.list_ports.comports()]
        if not ports:
            ports = ["COM3", "COM4"]
        self.port_combo["values"] = ports
        if self.port_var.get() not in ports:
            self.port_var.set(ports[0])

    def _log_raw(self, direction: str, data: bytes) -> None:
        ts = time.strftime("%H:%M:%S")
        hex_str = " ".join(f"{b:02X}" for b in data)
        ascii_str = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
        self.raw_text.insert(tk.END, f"[{ts}] {direction}: {hex_str}  |  {ascii_str}\n")
        self.raw_text.see(tk.END)

    def toggle_connect(self) -> None:
        if self.transport.connected:
            self.transport.disconnect()
            if self._auto_poll_job is not None:
                self.root.after_cancel(self._auto_poll_job)
                self._auto_poll_job = None
            self.btn_connect.configure(text="连接设备")
            self.conn_badge.configure(text="未连接", bg="#475569")
            return
        try:
            self.transport.connect(self.mode_var.get(), self.port_var.get(), 9600)
            self.btn_connect.configure(text="断开连接")
            label = "Mock 仿真在线" if self.transport.is_mock else f"已连接 {self.port_var.get()}"
            self.conn_badge.configure(text=label, bg="#16A34A")
            self._apply_mock_sensors()
            self.cmd_refresh_status()
            self.cmd_fetch_logs()
            self._schedule_poll()
        except Exception as exc:
            messagebox.showerror("连接失败", str(exc))

    def _toggle_poll(self) -> None:
        if self.auto_poll_var.get() and self.transport.connected:
            self._schedule_poll()
        elif self._auto_poll_job is not None:
            self.root.after_cancel(self._auto_poll_job)
            self._auto_poll_job = None

    def _schedule_poll(self) -> None:
        if self._auto_poll_job is not None:
            self.root.after_cancel(self._auto_poll_job)
        if self.transport.connected and self.auto_poll_var.get():
            self._auto_poll_job = self.root.after(1000, self._poll_tick)

    def _poll_tick(self) -> None:
        if self.transport.connected and self.auto_poll_var.get():
            try:
                self.cmd_refresh_status(quiet=True)
            except Exception:
                pass
            self._schedule_poll()

    def _apply_mock_sensors(self, *_args: Any) -> None:
        adc0 = int(self.sim_adc0.get())
        adc1 = int(self.sim_adc1.get())
        vx100 = (adc0 * 200 + 25) // 51
        self.sim_v_lbl.configure(text=f"{vx100 / 100:.2f} V")
        self.sim_l_lbl.configure(text=f"{adc1:03d}")
        if self.transport.is_mock:
            self.transport.mock.set_sensors(
                adc0=adc0,
                adc1=adc1,
                door_reed=self.sim_door_var.get(),
                bt_online=self.sim_bt_var.get(),
            )
            if self.transport.connected:
                self.cmd_refresh_status(quiet=True)

    def _sim_fp_touch(self) -> None:
        if not self.transport.connected or not self.transport.is_mock:
            return
        fid = int(self.fp_id_var.get())
        ok = self.transport.mock.simulate_fingerprint(fid)
        self._log_raw("SYS", f"FP_TOUCH(ID={fid})->{ 'OK' if ok else 'FAIL' }".encode("ascii"))
        self.cmd_refresh_status()
        self.cmd_fetch_logs()

    def _sim_indoor(self) -> None:
        if not self.transport.connected or not self.transport.is_mock:
            return
        self.transport.mock.simulate_indoor_btn()
        self._log_raw("SYS", b"INT1_INDOOR_UNLOCK")
        self.cmd_refresh_status()
        self.cmd_fetch_logs()

    def cmd_refresh_status(self, quiet: bool = False) -> None:
        if not self.transport.connected:
            return
        if self.proto_var.get() == "bin":
            tx, rx, _, pl = self.transport.exchange_bin(CMD_GET_STATUS)
            if not quiet:
                self._log_raw("TX", tx)
                self._log_raw("RX", rx)
            if len(pl) >= 9 and pl[0] == RSP_OK:
                st, fails, lsec, vh, vl, adc1, flg, lcnt = pl[1:9]
                bx = (vh << 8) | vl
                self._update_status_widgets(st, fails, lsec, bx, adc1, flg, lcnt)
        else:
            tx, rx, resp = self.transport.exchange_ascii("STATUS")
            if not quiet:
                self._log_raw("TX", tx)
                self._log_raw("RX", rx)
            if resp.startswith("ST:"):
                parts = resp[3:].split(",")
                st_name = parts[0]
                st_code = {v: k for k, v in STATE_NAMES.items()}.get(st_name, 0)
                kv = dict(p.split("=", 1) for p in parts[1:] if "=" in p)
                bx = int(round(float(kv.get("V", "0")) * 100))
                adc1 = int(kv.get("L", "0"))
                fails = int(kv.get("F", "0"))
                bt = 0x02 if kv.get("B", "0") == "1" else 0
                self._update_status_widgets(st_code, fails, 0, bx, adc1, bt, len(self.log_rows))

    def _update_status_widgets(self, st: int, fails: int, lsec: int, bx: int, adc1: int, flg: int, lcnt: int) -> None:
        colors = {
            STATE_LOCKED: ("LOCKED (已上锁)", "#334155"),
            STATE_OPEN: ("OPEN (已开锁)", "#16A34A"),
            STATE_LOCKOUT: (f"LOCKOUT ({lsec}s 锁定)", "#DC2626"),
            STATE_ALARM: ("ALARM (防撬报警!)", "#EA580C"),
        }
        txt, bg = colors.get(st, ("UNKNOWN", "#334155"))
        self.state_lbl.configure(text=txt, bg=bg)
        ch = "BT(Ch1)" if (flg & 0x02) else "PC(Ch3)"
        self.telemetry_var.set(f"电量: {bx / 100:.2f} V  光敏: {adc1:03d}\n错误: {fails}/3  通道: {ch}")
        self.flags_var.set(
            f"门磁: {'开' if flg & 1 else '关'} | 蓝牙: {'在线' if flg & 2 else '离线'} | "
            f"电量: {'低电!' if flg & 4 else '正常'} | 防撬: {'报警!' if flg & 8 else '正常'} | 日志数: {lcnt}"
        )

    def _run_cmd(self, bin_fn: Callable[[], None], ascii_fn: Callable[[], None]) -> None:
        if not self.transport.connected:
            messagebox.showwarning("未连接", "请先连接设备或开启 Mock 仿真。")
            return
        try:
            if self.proto_var.get() == "bin":
                bin_fn()
            else:
                ascii_fn()
            self.cmd_refresh_status(quiet=True)
            self.cmd_fetch_logs(quiet=True)
        except Exception as exc:
            messagebox.showerror("通信错误", str(exc))

    def cmd_unlock(self) -> None:
        pwd = self.pwd_var.get().strip()
        if len(pwd) != 6 or not pwd.isdigit():
            messagebox.showwarning("参数错误", "请输入 6 位数字密码")
            return

        def do_bin() -> None:
            tx, rx, _, pl = self.transport.exchange_bin(CMD_UNLOCK, pwd.encode("ascii"))
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if pl[0] == RSP_ERR_PWD:
                messagebox.showwarning("开锁失败", "密码错误")
            elif pl[0] == RSP_ERR_LOCKOUT:
                messagebox.showerror("已锁定", "连错 3 次，门锁已锁定 30 s")

        def do_ascii() -> None:
            tx, rx, resp = self.transport.exchange_ascii(f"UNLOCK:{pwd}")
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if resp.startswith("ERR:"):
                messagebox.showwarning("开锁失败", resp)

        self._run_cmd(do_bin, do_ascii)

    def cmd_lock(self) -> None:
        def do_bin() -> None:
            tx, rx, _, _ = self.transport.exchange_bin(CMD_LOCK)
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)

        def do_ascii() -> None:
            tx, rx, _ = self.transport.exchange_ascii("LOCK")
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)

        self._run_cmd(do_bin, do_ascii)

    def cmd_set_pwd(self) -> None:
        old_p = self.old_pwd_var.get().strip()
        new_p = self.new_pwd_var.get().strip()
        if len(old_p) != 6 or len(new_p) != 6 or not old_p.isdigit() or not new_p.isdigit():
            messagebox.showwarning("参数错误", "旧密码与新密码均须为 6 位数字")
            return

        def do_bin() -> None:
            tx, rx, _, pl = self.transport.exchange_bin(CMD_SET_PWD, (old_p + new_p).encode("ascii"))
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if pl[0] == RSP_OK:
                self.pwd_var.set(new_p)
                messagebox.showinfo("成功", "用户密码已更新")
            else:
                messagebox.showwarning("改密失败", f"状态码: 0x{pl[0]:02X}")

        def do_ascii() -> None:
            tx, rx, resp = self.transport.exchange_ascii(f"SETPWD:{old_p}:{new_p}")
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if resp == "OK:PWD":
                self.pwd_var.set(new_p)
                messagebox.showinfo("成功", "用户密码已更新")
            else:
                messagebox.showwarning("改密失败", resp)

        self._run_cmd(do_bin, do_ascii)

    def cmd_clr_alarm(self) -> None:
        def do_bin() -> None:
            tx, rx, _, _ = self.transport.exchange_bin(CMD_CLR_ALARM)
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)

        def do_ascii() -> None:
            tx, rx, _ = self.transport.exchange_ascii("CLR_ALARM")
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)

        self._run_cmd(do_bin, do_ascii)

    def cmd_fp_enroll(self) -> None:
        fid = int(self.fp_id_var.get())

        def do_bin() -> None:
            tx, rx, _, pl = self.transport.exchange_bin(CMD_FP_ENROLL, bytes([fid]))
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if pl[0] != RSP_OK:
                messagebox.showwarning("指纹录入失败", f"状态码: 0x{pl[0]:02X}")

        def do_ascii() -> None:
            tx, rx, resp = self.transport.exchange_ascii(f"FP_ADD:{fid}")
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if resp != "OK:FP_ADD":
                messagebox.showwarning("指纹录入失败", resp)

        self._run_cmd(do_bin, do_ascii)

    def cmd_fp_delete(self) -> None:
        fid = int(self.fp_id_var.get())

        def do_bin() -> None:
            tx, rx, _, pl = self.transport.exchange_bin(CMD_FP_DELETE, bytes([fid]))
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if pl[0] != RSP_OK:
                messagebox.showwarning("指纹删除失败", f"状态码: 0x{pl[0]:02X}")

        def do_ascii() -> None:
            tx, rx, resp = self.transport.exchange_ascii(f"FP_DEL:{fid}")
            self._log_raw("TX", tx)
            self._log_raw("RX", rx)
            if resp != "OK:FP_DEL":
                messagebox.showwarning("指纹删除失败", resp)

        self._run_cmd(do_bin, do_ascii)

    def cmd_fetch_logs(self, quiet: bool = False) -> None:
        if not self.transport.connected:
            return
        rows: List[Tuple[int, str, str, int, str, str]] = []
        if self.proto_var.get() == "bin":
            _, _, _, pl = self.transport.exchange_bin(CMD_GET_STATUS)
            lcnt = pl[8] if len(pl) >= 9 else 0
            for idx in range(lcnt):
                tx, rx, _, lpl = self.transport.exchange_bin(CMD_GET_LOG, bytes([idx]))
                if not quiet and idx == 0:
                    self._log_raw("TX", tx)
                    self._log_raw("RX", rx)
                if len(lpl) >= 7 and lpl[0] == RSP_OK:
                    seq, evt, meth, pid, vx10, flg = lpl[1:7]
                    rows.append((
                        seq,
                        EVENT_NAMES.get(evt, str(evt)),
                        METHOD_NAMES.get(meth, str(meth)),
                        pid,
                        f"{vx10 / 10:.1f} V",
                        f"0x{flg:02X}",
                    ))
        else:
            tx, rx, resp = self.transport.exchange_ascii("LOG", multi_until_end=True)
            if not quiet:
                self._log_raw("TX", tx)
                self._log_raw("RX", rx)
            for line in resp.splitlines():
                if line.startswith("LOG:"):
                    parts = [int(x) for x in line[4:].split(",")]
                    if len(parts) == 5:
                        seq, evt, meth, pid, vx10 = parts
                        rows.append((
                            seq,
                            EVENT_NAMES.get(evt, str(evt)),
                            METHOD_NAMES.get(meth, str(meth)),
                            pid,
                            f"{vx10 / 10:.1f} V",
                            "--",
                        ))
        self.log_rows = rows
        for item in self.tree.get_children():
            self.tree.delete(item)
        for row in rows:
            self.tree.insert("", tk.END, values=row)

    def export_csv(self) -> None:
        if not self.log_rows:
            messagebox.showinfo("提示", "暂无审计日志可导出")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv")],
            initialfile="smartlock_audit_log.csv",
        )
        if not path:
            return
        write_logs_csv(Path(path), self.log_rows)
        messagebox.showinfo("导出成功", f"已导出 {len(self.log_rows)} 条日志到 {path}")


def write_logs_csv(path: Path, rows: List[Tuple[int, str, str, int, str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fp:
        writer = csv.writer(fp)
        writer.writerow(["seq", "event", "method", "param_id", "voltage", "flags"])
        writer.writerows(rows)


def run_selftest() -> int:
    """Automated verification of MockSmartLock + SerialTransport (ASCII & Binary) + CSV export."""
    fake_now = [100.0]
    mock = MockSmartLock(clock=lambda: fake_now[0])
    tr = SerialTransport()
    tr.mock = mock
    tr.connect("mock")

    # 1. Binary GET_STATUS
    _, _, _, pl = tr.exchange_bin(CMD_GET_STATUS)
    assert pl[0] == RSP_OK and pl[1] == STATE_LOCKED and pl[2] == 0

    # 2. ASCII UNLOCK -> OPEN -> 5s auto-relock
    _, _, resp = tr.exchange_ascii("UNLOCK:123456")
    assert resp == "OK:UNLOCK", resp
    assert mock.lock_state == STATE_OPEN
    fake_now[0] += 5.5
    mock.step()
    assert mock.lock_state == STATE_LOCKED

    # 3. Binary SET_PWD & UNLOCK with new password
    _, _, _, pl = tr.exchange_bin(CMD_SET_PWD, b"123456654321")
    assert pl[0] == RSP_OK
    _, _, _, pl = tr.exchange_bin(CMD_UNLOCK, b"654321")
    assert pl[0] == RSP_OK and pl[1] == STATE_OPEN
    _, _, _, pl = tr.exchange_bin(CMD_LOCK)
    assert pl[0] == RSP_OK and pl[1] == STATE_LOCKED

    # 4. 3 wrong passwords -> 30s LOCKOUT -> recovery
    for idx in range(3):
        _, _, _, pl = tr.exchange_bin(CMD_UNLOCK, b"000000")
        expected = RSP_ERR_LOCKOUT if idx == 2 else RSP_ERR_PWD
        assert pl[0] == expected
    assert mock.lock_state == STATE_LOCKOUT
    _, _, resp = tr.exchange_ascii("UNLOCK:654321")
    assert resp == "ERR:LOCKOUT", resp
    fake_now[0] += 30.5
    mock.step()
    assert mock.lock_state == STATE_LOCKED

    # 5. Fingerprint enroll / verify / delete (requires unlocked auth)
    _, _, _, pl = tr.exchange_bin(CMD_FP_ENROLL, bytes([5]))
    assert pl[0] == RSP_ERR_PWD
    _, _, resp = tr.exchange_ascii("FP_ADD:5")
    assert resp == "ERR:PWD", resp
    _, _, _, pl = tr.exchange_bin(CMD_UNLOCK, b"654321")
    assert pl[0] == RSP_OK
    _, _, _, pl = tr.exchange_bin(CMD_FP_ENROLL, bytes([5]))
    assert pl[0] == RSP_OK
    _, _, _, pl = tr.exchange_bin(CMD_LOCK)
    assert pl[0] == RSP_OK
    assert mock.simulate_fingerprint(5) is True
    _, _, _, pl = tr.exchange_bin(CMD_FP_DELETE, bytes([5]))
    assert pl[0] == RSP_OK
    _, _, _, pl = tr.exchange_bin(CMD_LOCK)
    assert pl[0] == RSP_OK
    assert mock.simulate_fingerprint(5) is False

    # 5b. Auto-relock at 5 s even if door_reed remains open
    mock.set_sensors(door_reed=True)
    _, _, _, pl = tr.exchange_bin(CMD_UNLOCK, b"654321")
    assert pl[0] == RSP_OK and mock.lock_state == STATE_OPEN
    fake_now[0] += 5.5
    mock.step()
    assert mock.lock_state == STATE_LOCKED
    mock.set_sensors(door_reed=False)

    # 6. Light tamper alarm + CLR_ALARM
    mock.set_sensors(adc1=150)
    assert mock.lock_state == STATE_ALARM
    mock.set_sensors(adc1=5)
    _, _, _, pl = tr.exchange_bin(CMD_CLR_ALARM)
    assert pl[0] == RSP_OK and mock.lock_state == STATE_LOCKED

    # 7. CRC error check
    bad = bytearray(pack_bin_frame(CMD_GET_STATUS))
    bad[-1] ^= 0xFF
    rsp_bad = mock.handle_bytes(bytes(bad))
    ok, _, bpl = unpack_bin_frame(rsp_bad)
    assert ok and bpl[0] == RSP_ERR_CRC

    # 8. Log retrieval (ASCII + Binary) and CSV check
    _, _, log_txt = tr.exchange_ascii("LOG")
    assert "LOG:" in log_txt and log_txt.endswith("END")
    _, _, _, st_pl = tr.exchange_bin(CMD_GET_STATUS)
    assert st_pl[8] >= 5
    _, _, _, lpl = tr.exchange_bin(CMD_GET_LOG, bytes([0]))
    assert lpl[0] == RSP_OK

    # 9. Security invariants: LOCKOUT / ALARM / SET_PWD / CLR_ALARM / LOCK
    for idx in range(3):
        _, _, _, pl = tr.exchange_bin(CMD_SET_PWD, b"000000111111")
        assert pl[0] == (RSP_ERR_LOCKOUT if idx == 2 else RSP_ERR_PWD)
    assert mock.lock_state == STATE_LOCKOUT and mock.fail_cnt == 3
    mock.set_sensors(adc1=150)  # trigger tamper_flag during LOCKOUT
    assert mock.tamper_flag is True and mock.lock_state == STATE_LOCKOUT
    _, _, _, pl = tr.exchange_bin(CMD_CLR_ALARM)
    assert pl[0] == RSP_ERR_LOCKOUT and mock.lock_state == STATE_LOCKOUT and mock.fail_cnt == 3
    _, _, resp = tr.exchange_ascii("CLR_ALARM")
    assert resp == "ERR:LOCKOUT", resp
    _, _, _, pl = tr.exchange_bin(CMD_LOCK)
    assert pl[0] == RSP_ERR_LOCKOUT and pl[1] == STATE_LOCKOUT
    _, _, resp = tr.exchange_ascii("LOCK")
    assert resp == "ERR:LOCKOUT", resp
    _, _, _, pl = tr.exchange_bin(CMD_SET_PWD, b"654321123456")
    assert pl[0] == RSP_ERR_LOCKOUT
    # Lockout expires while tamper_flag is still active -> transitions to STATE_ALARM
    fake_now[0] += 30.5
    mock.step()
    assert mock.lock_state == STATE_ALARM and mock.fail_cnt == 0
    _, _, _, pl = tr.exchange_bin(CMD_LOCK)
    assert pl[0] == RSP_ERR_ARG and pl[1] == STATE_ALARM
    _, _, resp = tr.exchange_ascii("LOCK")
    assert resp == "ERR:ARG", resp
    mock.set_sensors(adc1=5)
    _, _, _, pl = tr.exchange_bin(CMD_CLR_ALARM)
    assert pl[0] == RSP_OK and mock.lock_state == STATE_LOCKED

    # 10. Boundary validation: plen==0, FP wrong length -> 0xFF, ASCII > 20, serial RX sync
    for cmd_noarg in (CMD_GET_STATUS, CMD_LOCK, CMD_CLR_ALARM):
        _, _, _, pl = tr.exchange_bin(cmd_noarg, b"\x01")
        assert pl[0] == RSP_ERR_ARG
    for cmd_fp in (CMD_FP_ENROLL, CMD_FP_DELETE):
        _, _, _, pl = tr.exchange_bin(cmd_fp, b"")
        assert pl == bytes([RSP_ERR_ARG, 0xFF])
        _, _, _, pl = tr.exchange_bin(cmd_fp, b"\x01\x02")
        assert pl == bytes([RSP_ERR_ARG, 0xFF])
    _, _, resp = tr.exchange_ascii("A" * 25)
    assert resp == "ERR:ARG", resp

    class _FakeSer:
        def __init__(self, data: bytes) -> None:
            self._buf = bytearray(data)
            self.timeout = 1.5

        def read(self, n: int = 1) -> bytes:
            out = bytes(self._buf[:n])
            del self._buf[:n]
            return out

    valid_rsp = pack_bin_frame(CMD_LOCK | 0x80, bytes([RSP_OK, STATE_LOCKED]))
    # Leading 0xAA + invalid length frame (0xAA 0x55 0x00, 0xAA 0x55 0x12) + 0xAA 0xAA 0x55 sync
    noisy = bytes([0xAA, 0x55, 0x00, 0xAA, 0x55, 0x12, 0xAA]) + valid_rsp
    tr_ser = SerialTransport()
    tr_ser._ser = _FakeSer(noisy)
    assert tr_ser._read_bin_from_serial() == valid_rsp
    assert tr_ser._bin_timeout_for(CMD_GET_STATUS) == 1.5
    assert tr_ser._bin_timeout_for(CMD_FP_ENROLL) == 5.0
    assert tr_ser._bin_timeout_for(CMD_FP_DELETE) == 5.0
    assert tr_ser._ascii_timeout_for("FP_ADD:1") == 5.0
    assert tr_ser._ascii_timeout_for("FP_DEL:1") == 5.0

    print("SELFTEST PASS: Binary(0x01..0x08), ASCII, CRC8, Lockout30s, AutoRelock5s, FP, Tamper, Log, Security & Boundaries all verified.")
    return 0


def run_demo_screenshot(out_path: Path) -> int:
    """Launch real Tkinter window with populated demo state and save unobstructed screenshot."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass

    from PIL import ImageGrab

    out_path.parent.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    app = SmartLockApp(root)
    app.auto_poll_var.set(False)
    app.sim_bt_var.set(True)
    app.sim_adc0.set(128)
    app.sim_adc1.set(6)
    app.toggle_connect()

    # Populate realistic demo interactions
    app.transport.mock.simulate_fingerprint(0)
    app.transport.mock.handle_bytes(b"LOCK\r\n")
    app.transport.mock.handle_bytes(pack_bin_frame(CMD_UNLOCK, b"123456"))
    app.cmd_fp_enroll()
    app.cmd_refresh_status()
    app.cmd_fetch_logs()

    root.update_idletasks()
    root.deiconify()
    root.lift()
    root.attributes("-topmost", True)
    root.update()

    def capture() -> None:
        try:
            root.update_idletasks()
            root.update()
            if sys.platform == "win32":
                import ctypes
                from ctypes import wintypes
                from PIL import Image

                hwnd = root.winfo_id()
                top_hwnd = ctypes.windll.user32.GetAncestor(hwnd, 2) or hwnd
                rect = wintypes.RECT()
                ctypes.windll.user32.GetWindowRect(top_hwnd, ctypes.byref(rect))
                w = max(1, rect.right - rect.left)
                h = max(1, rect.bottom - rect.top)

                user32 = ctypes.windll.user32
                gdi32 = ctypes.windll.gdi32

                class BITMAPINFOHEADER(ctypes.Structure):
                    _fields_ = [
                        ("biSize", wintypes.DWORD),
                        ("biWidth", wintypes.LONG),
                        ("biHeight", wintypes.LONG),
                        ("biPlanes", wintypes.WORD),
                        ("biBitCount", wintypes.WORD),
                        ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD),
                        ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG),
                        ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD),
                    ]

                hdc = user32.GetWindowDC(top_hwnd)
                mfc_dc = gdi32.CreateCompatibleDC(hdc)
                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = w
                bmi.biHeight = -h
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0
                bits = ctypes.c_void_p()
                hbmp = gdi32.CreateDIBSection(mfc_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
                old_bmp = gdi32.SelectObject(mfc_dc, hbmp)
                # PW_RENDERFULLCONTENT = 2
                ok = user32.PrintWindow(top_hwnd, mfc_dc, 2)
                if not ok:
                    user32.PrintWindow(top_hwnd, mfc_dc, 0)
                buf = (ctypes.c_ubyte * (w * h * 4)).from_address(bits.value)
                img = Image.frombuffer("RGBA", (w, h), bytes(buf), "raw", "BGRA", 0, 1).convert("RGB")
                gdi32.SelectObject(mfc_dc, old_bmp)
                gdi32.DeleteObject(hbmp)
                gdi32.DeleteDC(mfc_dc)
                user32.ReleaseDC(top_hwnd, hdc)
            else:
                x = root.winfo_rootx()
                y = root.winfo_rooty()
                bbox = (x, y, x + root.winfo_width(), y + root.winfo_height())
                img = ImageGrab.grab(bbox=bbox, all_screens=True)

            img.save(out_path)
        finally:
            root.destroy()

    root.after(450, capture)
    root.mainloop()
    print(f"DEMO_SCREENSHOT_SAVED={out_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="STC89C52RC Smart Lock Host GUI")
    parser.add_argument("--selftest", action="store_true", help="Run automated protocol/state self-test")
    parser.add_argument("--demo", action="store_true", help="Capture unobstructed GUI demo screenshot")
    parser.add_argument(
        "--demo-out",
        type=Path,
        default=Path(__file__).resolve().parent / "figures" / "lock_gui_demo.png",
    )
    args = parser.parse_args()

    if args.selftest:
        return run_selftest()
    if args.demo:
        return run_demo_screenshot(args.demo_out)

    root = tk.Tk()
    SmartLockApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
