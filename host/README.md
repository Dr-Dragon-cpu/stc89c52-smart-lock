# 智能门锁蓝牙/串口上位机（`05_上位机/`）

对应总体设计规格书（SSOT v1.0），支持与 `STC89C52RC` 固件通过 **USB-TTL（CH340, Ch3）** 或 **HC-05D 蓝牙串口（Ch1）** 在 `9600 bps` 下通信，同时内置 `mock_lock.py` 仿真器实现无硬件脱机全功能联调。

## 文件说明
- `mock_lock.py`：门锁固件全状态机与双模协议仿真器（ASCII 文本 + `0xAA 0x55` 二进制帧 + CRC-8/SMBus + AS608 指纹库 + 16 条环形日志）。
- `lock_gui.py`：Tkinter 图形上位机（COM/Mock 切换、开锁/上锁/改密/消警、电量与光敏防撬遥测、指纹录删、日志拉取与 CSV 导出、原始帧监视）。

## 运行命令
```powershell
pip install -r requirements.txt
python lock_gui.py             # 启动 GUI
python lock_gui.py --selftest  # 自动化双模协议与状态机自检
python lock_gui.py --demo      # 启动真窗口并截取无遮挡演示图至 figures/lock_gui_demo.png
```
