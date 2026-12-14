# STC89C52 Smart Door Lock / 基于 STC89C52 的智能门锁

> A complete, reproducible, teaching-oriented smart lock reference: firmware, schematics, PCB manufacturing files, Proteus simulation and a Python host GUI — all open source.
> 一套完整、可复现、面向教学的智能门锁开源参考：固件、原理图、PCB 制造文件、Proteus 仿真与 Python 上位机全部公开。

![Proteus simulation](docs/images/simulation/fig5-1.png)

## Why this project / 为什么做这个

The 8051 smart lock is one of the most common embedded course-design topics for engineering students in China, yet most material online is fragmented code snippets or paywalled bundles that don't run as a whole. This repository provides the complete system — source code, pinout/wiring tables, schematics, Gerber files and build instructions — so students can run it, modify it and learn from its structure.

8051 智能门锁是国内单片机课程设计的高频题目，但网上资料大多是碎片代码或付费打包，拼起来跑不通。本仓库把整套系统开源：源码、引脚接线表、原理图、Gerber 打板文件、编译说明齐全，学生可直接跑通、改功能、学结构。

## Features / 功能

- **Password unlock** — 4×4 matrix keypad, 6-digit user/admin passwords, changeable; 3 wrong attempts → 30 s lockout with audible/visual alarm
  **密码开锁** — 4×4 矩阵键盘，6 位用户/管理员密码可改；连错 3 次锁定 30 秒并声光报警
- **Fingerprint unlock** — AS608 optical module (57600 bps), enroll/delete up to 10 fingerprints, touch wake-up
  **指纹开锁** — AS608 光学指纹模块（57600 bps），支持录入/删除（ID 0–9），触摸唤醒
- **Bluetooth / PC unlock** — HC-05D Bluetooth (SPP+BLE) and CH340 USB-TTL, ASCII commands plus a CRC8 binary audit-frame protocol
  **蓝牙 / PC 开锁** — HC-05D 双模蓝牙与 CH340 USB-TTL，支持 ASCII 指令与 CRC8 二进制审计帧双协议
- **Indoor emergency unlock + door-reed auto-relock** — INT1 button; auto-relock on door close or after 5 s
  **室内应急开锁 + 门磁自动回锁** — INT1 按键立即开锁；关门或 5 秒超时自动回锁
- **Actuator** — SG90 servo, 50 Hz PWM (0.5 ms locked / 1.5 ms open)
  **执行机构** — SG90 舵机，50 Hz PWM（0.5 ms 上锁 / 1.5 ms 开锁）
- **Display** — LCD1602 (4-bit, scrolling welcome) + 4-digit 7-segment display and 3 status LEDs via dual cascaded 74HC595
  **显示** — LCD1602（4 位模式、滚动欢迎语）+ 双 74HC595 级联驱动 4 位数码管与 3 颗状态 LED
- **Sensing** — ADC0832: supply/battery voltage monitoring (low-battery alarm) + GL5528 light sensor tamper detection
  **传感** — ADC0832 双通道：供电电压监测（低电报警）+ GL5528 光敏防撬检测
- **Storage & audit** — AT24C02 I2C EEPROM stores passwords, fail count and a 16-entry ring audit log (with backup header + CRC)
  **存储与审计** — AT24C02 保存密码、错误次数与 16 条环形审计日志（主头热备份 + CRC 校验）
- **Single UART, three devices** — 74HC4052 analog mux time-shares the one hardware UART between Bluetooth, fingerprint and PC, with 3.3 V level clamping
  **单串口三设备复用** — 74HC4052 模拟开关分时复用唯一硬件串口（蓝牙/指纹/PC），带 3.3 V 电平钳位保护
- **Python host GUI** — Tkinter control panel with mock-lock mode, telemetry and log viewer
  **Python 上位机** — Tkinter 控制面板，含模拟锁模式、状态遥测与日志查看
- **Tests** — 104 Python unit tests covering protocol, EEPROM map and AS608 flow
  **自动化测试** — 104 项 Python 单元测试覆盖协议、EEPROM 映射与指纹流程

## Hardware / 硬件

| Block / 模块 | Part / 型号 | Notes / 说明 |
|---|---|---|
| MCU / 主控 | STC89C52RC (DIP-40) | 11.0592 MHz, 8 KB Flash; firmware fits in ≤8,192 B with 0 B XRAM |
| Keypad / 键盘 | 4×4 matrix | P1.0–P1.7, 20 ms debounce |
| Display / 显示 | LCD1602 + 3461AS 7-segment | LCD 4-bit on P0; 7-seg + LEDs via 2× 74HC595 |
| Fingerprint / 指纹 | AS608 | 3.3 V TTL, 57600 bps |
| Bluetooth / 蓝牙 | HC-05D (SPP+BLE) | 9600 bps |
| PC link / PC 接口 | CH340 USB-TTL | 9600 bps, default channel at power-up |
| UART mux / 串口复用 | 74HC4052N | Ch1 Bluetooth / Ch2 AS608 / Ch3 PC |
| ADC | ADC0832 | CH0 voltage, CH1 light |
| EEPROM | AT24C02 | I2C on P0.6/P0.7 |
| Actuator / 执行 | SG90 servo | P3.4 PWM |
| Alarm / 报警 | 5 V active buzzer + LEDs | S8550 PNP drive, silent at power-up |

Full pin allocation (all 32 GPIOs, zero conflicts): [docs/pinout-and-wiring.md](docs/pinout-and-wiring.md)
完整 32 引脚分配表（零冲突）：[docs/pinout-and-wiring.md](docs/pinout-and-wiring.md)

Schematics (4 pages) / 四页原理图：[hardware/schematic/](hardware/schematic/) · PCB: 160×115 mm, 2-layer, 106 parts — Gerber/BOM/CPL in [hardware/](hardware/), EasyEDA project `hardware/SmartLock_STC89C52.epro2`.
PCB 为 160×115 mm 双层板、106 颗器件，Gerber/BOM/CPL 见 [hardware/](hardware/)，嘉立创 EDA 工程为 `hardware/SmartLock_STC89C52.epro2`。

## Quick start / 快速开始

### Simulate first (no hardware needed) / 先仿真（无需硬件）
1. Open `simulation/SmartLock_Sim.pdsprj` in Proteus 9 (MCU model AT89C52, clock **11.0592 MHz**).
2. Load `firmware/release/smartlock.hex` as the program file and run.
3. Try password `123456` + `#` on the keypad. Default admin password: `888888`.
   > ⚠️ These are factory demo defaults documented for learning — change them before any real use.
   > ⚠️ 以上为教学用出厂默认密码，实际使用前务必修改。

### Build the firmware / 编译固件
- Keil C51: `powershell firmware/build_keil.ps1` (adjust the Keil path inside), or
- SDCC: `powershell firmware/build.ps1` / `make -C firmware`
- Flash `smartlock.hex` via CH340 ISP (the mux defaults to the PC channel at power-up, so cold-start flashing just works).
  通过 CH340 ISP 烧录（上电默认接通 PC 通道，冷启动烧录零冲突）。

### Host GUI / 上位机
```bash
pip install -r host/requirements.txt
python host/lock_gui.py        # add --mock for no-hardware demo / 加 --mock 可无硬件演示
```

### Run the tests / 运行测试
```bash
python -m unittest discover -s firmware/tests -v   # 104 tests
```

## ASCII protocol (Bluetooth / PC, 9600 bps) / ASCII 协议

| Command | Reply | Meaning |
|---|---|---|
| `UNLOCK:<6-digit>` | `OK:UNLOCK` / `ERR:PWD` / `ERR:LOCKOUT` | Unlock |
| `LOCK` | `OK:LOCK` | Lock |
| `STATUS` | `ST:<state>,V=<x.xx>,L=<adc>,F=<fails>,B=<0\|1>` | Status |
| `SETPWD:<old>:<new>` | `OK:PWD` | Change password |
| `FP_ADD:<0-9>` / `FP_DEL:<0-9>` | `OK:FP_ADD` / `OK:FP_DEL` | Fingerprint enroll/delete (requires unlocked state) |
| `LOG` | `LOG:...` lines + `END` | Audit log |
| `CLR_ALARM` | `OK:CLR` | Clear alarm |

Binary audit-frame protocol and full design spec: [docs/design-spec.md](docs/design-spec.md).

## Repository layout / 目录结构

```
├── firmware/     # Keil C51 / SDCC firmware + tests + prebuilt hex
├── hardware/     # Schematics (PDF/PNG), Gerber, BOM, CPL, EasyEDA project
├── simulation/   # Proteus 9 projects (full system + T1–T4 modules)
├── host/         # Python Tkinter host GUI (+ mock lock)
└── docs/         # Design spec, pinout/wiring, PCB & power notes, images
```

## Contributing / 参与

Issues and PRs welcome — bug reports, documentation fixes, new modules (RFID, Wi-Fi, …). If it doesn't run on your board, open an issue with your hardware model and what you observed.
欢迎 Issue 与 PR：报 bug、补文档、加新模块（RFID、Wi-Fi 等）。跑不通时请在 Issue 里写明硬件型号与现象。

## License / 许可证

[MIT](LICENSE) © Dr-Dragon-cpu
