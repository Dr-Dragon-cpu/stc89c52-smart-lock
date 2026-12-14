# 引脚分配与接线表

> 唯一真源：[design-spec.md](design-spec.md) §2、§3.1。本表与规格书 **32 引脚硬分配（零冲突）**、`74HC4052` 通道映射、双 `74HC595` 级联**逐项 100% 一致**，是固件 `config.h`、原理图与 Proteus 仿真的共同依据。
> 芯片：`STC89C52RC`（DIP-40，11.0592 MHz，8,192 B Flash，256 B IRAM + 256 B XRAM）。

---

## 1. STC89C52RC 32 引脚硬分配表

| 引脚 | 网络名 | 外设/功能 | 硬件约束与上/下拉要求 |
|---|---|---|---|
| `P0.0–P0.3` | `LCD_D4–D7` | LCD1602 高 4 位数据 | `P0` 整体接 `RN1` 10 kΩ×8 排阻上拉至 `+5V` |
| `P0.4` | `LCD_RS` | LCD1602 寄存器选择 | `LCD_RW`（Pin 5）硬件直接接 `GND` |
| `P0.5` | `LCD_E` | LCD1602 使能脉冲 | 空闲保持低电平，高脉冲 ≥ 1 µs |
| `P0.6` | `I2C_SCL` | AT24C02 时钟线 | 另并 `4.7 kΩ` 上拉电阻至 `+5V` |
| `P0.7` | `I2C_SDA` | AT24C02 数据线 | 另并 `4.7 kΩ` 上拉电阻至 `+5V` |
| `P1.0–P1.3` | `KEY_R0–R3` | 4×4 矩阵键盘行线 | 内部弱上拉，逐行拉低扫描 |
| `P1.4–P1.7` | `KEY_C0–C3` | 4×4 矩阵键盘列线 | 列线读回，20 ms 消抖 |
| `P2.0` | `SR_DS` | 74HC595 串行数据 | `P2.0 → U_SR1(SEG).DS`，`U_SR1.Q7S → U_SR2(CTRL).DS` |
| `P2.1` | `SR_SHCP` | 74HC595 移位时钟 | 共接 `U_SR1` 与 `U_SR2` Pin 11，上升沿移位 |
| `P2.2` | `SR_STCP` | 74HC595 锁存时钟 | 共接 `U_SR1` 与 `U_SR2` Pin 12，上升沿锁存 |
| `P2.3` | `ADC_CS` | ADC0832 片选 | 低电平有效 |
| `P2.4` | `ADC_CLK` | ADC0832 时钟 | 上/下降沿同步收发 |
| `P2.5` | `ADC_DIO` | ADC0832 数据复用 | `DI` 直连 `P2.5`，`DO` 经 `1 kΩ` 保护电阻并入 `P2.5` |
| `P2.6` | `UART_S0` | 74HC4052 选择 LSB | Pin 10；接 `10 kΩ` 上拉至 `+5V`（复位默认 `1`） |
| `P2.7` | `UART_S1` | 74HC4052 选择 MSB | Pin 9；接 `10 kΩ` 上拉至 `+5V`（复位默认 `1`） |
| `P3.0` | `UART_RXD` | 硬件串口接收 | 接 `74HC4052` `Y` COM（Pin 3）+ `10 kΩ` 上拉至 `+5V` |
| `P3.1` | `UART_TXD` | 硬件串口发送 | 接 `74HC4052` `X` COM（Pin 13） |
| `P3.2` | `FP_WAK` | AS608 手指感应 | 高电平有效，接 `4.7 kΩ` 下拉至 `GND` |
| `P3.3` | `BTN_INDOOR` | 室内应急开锁键 | 按键接 `GND`，`10 kΩ` 上拉，下降沿触发 `INT1` |
| `P3.4` | `SERVO_PWM` | SG90 舵机 PWM | 串 `1 kΩ` 限流；`main()` 首行置 `0` |
| `P3.5` | `BUZZER_CTL` | 有源蜂鸣器控制 | 串 `1 kΩ` 接 `S8550` PNP 基极（`0`=响，`1`=静），BE 间 `10 kΩ` 上拉 |
| `P3.6` | `HC05_STATE` | HC-05D 连接状态 | 高=蓝牙已连接；接 `4.7 kΩ` 下拉至 `GND` |
| `P3.7` | `DOOR_REED` | 门磁传感器 | 干簧管/开关接 `GND`（`0`=门关，`1`=门开），带内部上拉 |

> 注：`P0.0–P0.7` 8 个、`P1.0–P1.7` 8 个、`P2.0–P2.7` 8 个、`P3.0–P3.7` 8 个，合计 **32 个 GPIO 全部占用、零冲突**；`XTAL1/XTAL2/EA/RST/VCC/GND` 为系统/电源脚，不占用 GPIO 分配。

---

## 2. 74HC4052N 通道映射（DIP-16）

固定脚：`INH=Pin6=GND`、`VEE=Pin7=GND`、`GND=Pin8`、`VCC=Pin16=+5V`。

| 选择 | S1(`P2.7`) | S0(`P2.6`) | 通道 | X 端（TXD 侧） | Y 端（RXD 侧） | 目标设备 / 波特率 |
|---|---|---|---|---|---|---|
| Ch0 | 0 | 0 | X0=Pin12 / Y0=Pin1 | 悬空 | 悬空 | **空闲隔离** |
| Ch1 | 0 | 1 | X1=Pin14 / Y1=Pin5 | `HC05_RXD`(经 D2) | `HC05_TXD` | **HC-05D 蓝牙，9600 bps** |
| Ch2 | 1 | 0 | X2=Pin15 / Y2=Pin2 | `AS608_RXD`(经 D3) | `AS608_TXD` | **AS608 指纹，57600 bps** |
| Ch3 | 1 | 1 | X3=Pin11 / Y3=Pin4 | `CH340_RXD` | `CH340_TXD` | **USB-TTL/CH340，9600 bps（上电默认）** |

**公共端（与规格书逐字一致）**：
- `X` COM = **Pin 13 = `UART_TXD`（`P3.1`）** —— MCU 发送方向。
- `Y` COM = **Pin 3 = `UART_RXD`（`P3.0`）** —— MCU 接收方向。

**上电默认**：`P2.6`、`P2.7` 各 `10 kΩ` 上拉 `+5V`，复位后 `S1=S0=1` → **Ch3（USB-TTL）**，冷启动 ISP 烧录零冲突，与规格书 §3.1、§4 一致。

### 74HC4052 DIP-16 引脚速查

| Pin | 名称 | 连接 | Pin | 名称 | 连接 |
|---|---|---|---|---|---|
| 1 | Y0 | 悬空 | 9 | S1 | `P2.7` |
| 2 | Y2 | `AS608_TXD` | 10 | S0 | `P2.6` |
| 3 | **Y(COM)** | **`UART_RXD`(P3.0)** | 11 | X3 | `CH340_RXD` |
| 4 | Y3 | `CH340_TXD` | 12 | X0 | 悬空 |
| 5 | Y1 | `HC05_TXD` | 13 | **X(COM)** | **`UART_TXD`(P3.1)** |
| 6 | INH | GND | 14 | X1 | `HC05_RXD`(经D2) |
| 7 | VEE | GND | 15 | X2 | `AS608_RXD`(经D3) |
| 8 | GND | GND | 16 | VCC | +5V |

---

## 3. 双 74HC595 级联（DIP-16）

### 3.1 级联与公共脚

- `P2.0(SR_DS) → U_SR1(SEG).DS(Pin14)`；`U_SR1.Q7S(Pin9) → U_SR2(CTRL).DS(Pin14)`。
- `P2.1(SR_SHCP) → U_SR1.Pin11 与 U_SR2.Pin11`；`P2.2(SR_STCP) → U_SR1.Pin12 与 U_SR2.Pin12`。
- `MR(Pin10)=+5V`、`OE(Pin13)=GND`、`VCC(Pin16)=+5V`、`GND(Pin8)=GND`（两片相同）。
- 移位：每字节 MSB 先行；**先发字节1→`U_SR2`(控制片)**，**再发字节2→`U_SR1`(段选片)**，最后 `SR_STCP` 上升沿锁存。

### 3.2 595 引脚与功能

| Pin | 名称 | U_SR1(段选) | U_SR2(控制/位选/LED) |
|---|---|---|---|
| 15 | QA(Q0) | 段 a（330Ω） | `Q1`基极（1k，第1位） |
| 1 | QB(Q1) | 段 b | `Q2`基极（第2位） |
| 2 | QC(Q2) | 段 c | `Q3`基极（第3位） |
| 3 | QD(Q3) | 段 d | `Q4`基极（第4位） |
| 4 | QE(Q4) | 段 e | `LED_GREEN`（1k） |
| 5 | QF(Q5) | 段 f | `LED_RED`（1k） |
| 6 | QG(Q6) | 段 g | `LED_BLUE`（1k） |
| 7 | QH(Q7) | 段 dp | NC |
| 9 | Q7S(QH') | → `U_SR2.DS`(Pin14) | NC |
| 14 | DS(SER) | ← `P2.0` | ← `U_SR1.Q7S` |
| 11 | SHCP(SRCLK) | ← `P2.1` | ← `P2.1` |
| 12 | STCP(RCLK) | ← `P2.2` | ← `P2.2` |
| 10 | MR(SRCLR) | +5V | +5V |
| 13 | OE | GND | GND |
| 16 | VCC | +5V | +5V |
| 8 | GND | GND | GND |

- 数码管：4 位共阴 `3461AS` / `7SEG-MPX4-CC`，段高有效；位选由 `Q1–Q4` S8050 NPN 拉低公共阴极。
  - `3461AS` DIP-12 引脚号：`1:e, 2:d, 3:dp, 4:c, 5:g, 6:DIG4(Q4.C), 7:b, 8:DIG3(Q3.C), 9:DIG2(Q2.C), 10:f, 11:a, 12:DIG1(Q1.C)`。
- LED：`Q4=绿(开锁)`、`Q5=红(报警)`、`Q6=蓝(蓝牙在线)`，高亮。

---

## 4. 外部接口/排针接线

| 接口 | 引脚 | 连接 | 说明 |
|---|---|---|---|
| `J1` 电源 | 1(+) / 2(−) | `V_RAW` / GND | 稳压 5.0 V（4.75–5.25 V），经 F1(→`V_FUSED`)+D1 → `+5V` |
| `J2` 舵机 | 1(棕) / 2(红) / 3(橙) | GND / +5V(星型) / `SERVO_PWM`(经1k) | SG90 实物三线防反序，旁 470µF+100nF |
| `J3` HC-05D | 1:STATE / 2:RXD / 3:TXD / 4:GND / 5:VCC / 6:AT | `HC05_STATE` / `HC05_RXD` / `HC05_TXD` / GND / +5V / NC | 6P 对齐欣薇 HC-05D 底板丝印 |
| `J4` AS608 | 1:V+ / 2:TX / 3:RX / 4:GND / 5:WAK / 6:VT | +3.3V / `AS608_TXD` / `AS608_RXD` / GND / `FP_WAK` / +3.3V | 6P 标准序，Pin6 VT 供触摸感应 |
| `J5` CH340/USB-TTL | 1:5V / 2:TXD / 3:RXD / 4:GND | +5V / `CH340_TXD`(→Y3) / `CH340_RXD`(←X3) / GND | 单独下载接 4 线；**`J1` 已供电时断开 `J5.1` 防反灌** |
| `J6` 室内应急键 | 1 / 2 | `BTN_INDOOR`(P3.3) / GND | INT1 下降沿 |
| `J7` 门磁 | 1 / 2 | `DOOR_REED`(P3.7) / GND | 0=关，1=开 |
| `J_BAT_SEL` | 1 / 2(COM) / 3 | `BAT_DIV` / `ADC_CH0`(→U5.2) / `RV_BAT_W` | 3 针单刀双掷跳线选分压或电位器 |

---

## 5. 与固件 `config.h` 一致性声明

以下位地址与 `03_软件/Keil_C51/config.h` 一一对应，可用于交叉核对：

| 网络 | sbit 地址 | 网络 | sbit 地址 |
|---|---|---|---|
| `LCD_D4–D7` | 0x80–0x83 | `ADC_CS/CLK/DIO` | 0xA3/0xA4/0xA5 |
| `LCD_RS/LCD_E` | 0x84/0x85 | `UART_S0/S1` | 0xA6/0xA7 |
| `I2C_SCL/SDA` | 0x86/0x87 | `UART_RXD/TXD` | 0xB0/0xB1 |
| `KEY_R0–R3` | 0x90–0x93 | `FP_WAK` | 0xB2 |
| `KEY_C0–C3` | 0x94–0x97 | `BTN_INDOOR` | 0xB3 |
| `SR_DS/SHCP/STCP` | 0xA0/0xA1/0xA2 | `SERVO_PWM` | 0xB4 |
| — | — | `BUZZER_CTL/HC05_STATE/DOOR_REED` | 0xB5/0xB6/0xB7 |

> 结论：本表 32 引脚、4052 通道（Ch3=`P2.6=P2.7=1`，`Pin13=X/TXD`、`Pin3=Y/RXD`）、双 595 级联与 SSOT 完全一致，可供原理图绘制、PCB 布线、Proteus 搭建与固件联调四方交叉验证。
