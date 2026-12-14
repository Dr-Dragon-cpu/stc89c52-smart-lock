"""lock_analysis.py - Engineering analysis figures for STC89C52RC Smart Lock (SSOT v1.0).

Generates 300 dpi figures under 04_仿真/figures/:
1. servo_pwm_timing.png   - SG90 50 Hz PWM waveforms & Timer0 quantization @ 11.0592 MHz
2. adc_sensor_curves.png  - ADC0832 CH0 battery integer conversion & CH1 GL5528 tamper curve
3. power_budget.png       - Rail current breakdown & battery runtime budget
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def configure_fonts() -> None:
    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["figure.dpi"] = 150
    plt.rcParams["savefig.dpi"] = 300


def plot_servo_pwm(out_dir: Path) -> None:
    f_osc = 11_059_200.0
    t_tick_us = 12.0 / f_osc * 1e6  # 1.085069 us
    period_ticks = 18432            # 20.000 ms

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9.2, 6.4), gridspec_kw={"height_ratios": [1.15, 1.0]})
    fig.patch.set_facecolor("white")

    # Top: 50 Hz PWM waveforms for 0 deg (461 ticks) and 90 deg (1382 ticks)
    t_ms = np.linspace(0.0, 22.0, 4400)
    def pwm_wave(pulse_ms: float) -> np.ndarray:
        phase = np.mod(t_ms, 20.0)
        return np.where(phase < pulse_ms, 1.0, 0.0)

    y_lock = pwm_wave(461 * t_tick_us / 1000.0)
    y_open = pwm_wave(1382 * t_tick_us / 1000.0)
    y_180 = pwm_wave(2304 * t_tick_us / 1000.0)

    ax1.plot(t_ms, y_lock + 2.4, lw=2.0, color="#1D4ED8", label="0° 上锁 (0.500 ms = 461 ticks)")
    ax1.plot(t_ms, y_open + 1.2, lw=2.0, color="#16A34A", label="90° 开锁 (1.500 ms = 1382 ticks)")
    ax1.plot(t_ms, y_180 + 0.0, lw=2.0, color="#EA580C", label="180° 极限 (2.500 ms = 2304 ticks)")
    ax1.axvline(20.0, color="#64748B", ls="--", lw=1.2)
    ax1.annotate("周期 T = 18432 ticks = 20.000 ms (50.00 Hz)", xy=(20.0, 2.05), xytext=(5.5, 2.02),
                 arrowprops=dict(arrowstyle="->", color="#475569"), fontsize=9,
                 bbox=dict(boxstyle="round,pad=0.25", fc="#F1F5F9", ec="#CBD5E1"))
    ax1.set_xlim(0, 22.0)
    ax1.set_ylim(-0.2, 3.85)
    ax1.set_yticks([0.5, 1.7, 2.9])
    ax1.set_yticklabels(["180°", "90° 开锁", "0° 上锁"])
    ax1.set_xlabel("时间 t (ms)")
    ax1.set_title("SG90 舵机 50 Hz PWM 时序与 Timer0 高优先级波形 (11.0592 MHz)", fontweight="bold")
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc="upper right", fontsize=8.5, framealpha=0.95)

    # Bottom: Angle vs ticks & quantization error
    angles = np.linspace(0, 180, 181)
    ideal_us = 500.0 + (angles / 180.0) * 2000.0
    ticks = np.round(ideal_us / t_tick_us).astype(int)
    actual_us = ticks * t_tick_us
    err_deg = (actual_us - ideal_us) / 2000.0 * 180.0

    ax2_r = ax2.twinx()
    l1 = ax2.plot(angles, ticks, color="#0284C7", lw=2.0, label="Timer0 装载计数 (ticks)")
    l2 = ax2_r.plot(angles, err_deg, color="#DC2626", lw=1.1, alpha=0.65, label="离散量化角度误差 (°)")
    ax2.scatter([0, 90, 180], [461, 1382, 2304], color="#0F172A", zorder=5, s=36)
    ax2.annotate("(0°, 461)", xy=(0, 461), xytext=(8, 600), fontsize=8.5)
    ax2.annotate("(90°, 1382)", xy=(90, 1382), xytext=(62, 1580), fontsize=8.5,
                 arrowprops=dict(arrowstyle="->", color="#0F172A", lw=0.8))
    ax2.annotate("(180°, 2304)", xy=(180, 2304), xytext=(136, 2120), fontsize=8.5)

    model_txt = (
        "计算模型 (11.0592 MHz, 12T):\n"
        "• 机器周期 T_m = 12 / 11.0592 MHz = 1.085069 μs\n"
        "• N_ticks = round((500 + 2000·θ/180) / T_m)\n"
        "• 最大时间量化误差 ≤ 0.54 μs (≤ 0.049°)\n"
        "• ISR 占用率 ≈ 2×12 μs / 20 ms ≈ 0.12% (< 1%)"
    )
    ax2.text(0.02, 0.95, model_txt, transform=ax2.transAxes, va="top", fontsize=8.2,
             bbox=dict(boxstyle="round,pad=0.35", fc="#F8FAFC", ec="#94A3B8", alpha=0.95))

    ax2.set_xlabel("舵机目标角度 θ (°)")
    ax2.set_ylabel("Timer0 高电平计数值 (ticks)", color="#0284C7")
    ax2_r.set_ylabel("角度量化误差 (°)", color="#DC2626")
    ax2_r.set_ylim(-0.08, 0.14)
    ax2.set_xlim(-5, 185)
    ax2.grid(True, alpha=0.3)
    lines = l1 + l2
    ax2.legend(lines, [l.get_label() for l in lines], loc="lower right", fontsize=8.5)

    plt.tight_layout()
    fig.savefig(out_dir / "servo_pwm_timing.png", dpi=300)
    plt.close(fig)


def plot_adc_curves(out_dir: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.8))
    fig.patch.set_facecolor("white")

    # Left: CH0 Battery Voltage Integer Formula vs Continuous
    adc0 = np.arange(0, 256)
    v_ideal = (adc0 / 255.0) * 10.0
    v_int = ((adc0 * 200 + 25) // 51) / 100.0
    err_mv = (v_int - v_ideal) * 1000.0

    ax1.plot(adc0, v_ideal, "--", color="#64748B", lw=1.4, label="理论连续电压 V = 10·ADC0 / 255")
    ax1.plot(adc0, v_int, color="#0284C7", lw=2.0, label="固件整型公式 ((adc0·200+25)/51)/100")
    ax1.axvline(110, color="#DC2626", ls=":", lw=1.6)
    ax1.axvspan(0, 110, color="#FEE2E2", alpha=0.45, label="低电报警区 (ADC0 < 110, V < 4.30 V)")
    ax1.scatter([110, 128], [((110 * 200 + 25) // 51) / 100, ((128 * 200 + 25) // 51) / 100],
                color="#0F172A", s=32, zorder=5)
    ax1.annotate("阈值 ADC0=110\n(4.31 V)", xy=(110, 4.31), xytext=(126, 2.7),
                 arrowprops=dict(arrowstyle="->", color="#DC2626"), fontsize=8.5)
    ax1.annotate("典型 5V 点\nADC0=128 → 5.02 V", xy=(128, 5.02), xytext=(152, 4.2),
                 arrowprops=dict(arrowstyle="->", color="#0284C7"), fontsize=8.5)

    model1 = (
        "CH0 1:1 分压模型 (10kΩ+10kΩ):\n"
        f"• 整型公式最大偏差: {np.max(np.abs(err_mv)):.1f} mV\n"
        "• 全程 16 位无符号运算，无溢出/浮点"
    )
    ax1.text(0.03, 0.96, model1, transform=ax1.transAxes, va="top", fontsize=8.0,
             bbox=dict(boxstyle="round,pad=0.3", fc="#F8FAFC", ec="#94A3B8"))
    ax1.set_xlabel("ADC0832 CH0 采样码 (0–255)")
    ax1.set_ylabel("反演输入电压 V_RAW (V)")
    ax1.set_title("CH0 电池分压监测与整型换算曲线", fontweight="bold")
    ax1.set_xlim(0, 255)
    ax1.set_ylim(0, 10.5)
    ax1.grid(True, alpha=0.3)
    ax1.legend(loc="lower right", fontsize=7.8)

    # Right: CH1 GL5528 LDR divider curve
    r_ldr_k = np.logspace(0, 3, 400)  # 1 kOhm to 1000 kOhm
    r_pull_k = 10.0
    adc1 = 255.0 * (r_pull_k / (r_ldr_k + r_pull_k))

    ax2.semilogx(r_ldr_k, adc1, color="#EA580C", lw=2.2, label="ADC1 = 255 × 10k / (R_LDR + 10k)")
    ax2.axhline(120, color="#DC2626", ls="--", lw=1.4, label="防撬报警阈值 ADC1 ≥ 120 (R_LDR ≤ 11.25 kΩ)")
    ax2.axhline(90, color="#F59E0B", ls=":", lw=1.3, label="滞回恢复阈值 ADC1 < 90 (R_LDR > 18.3 kΩ)")
    ax2.axvspan(1.0, 10.0, color="#FFEDD5", alpha=0.5, label="开盖见光区 (R_LDR ≤ 10 kΩ, ADC1 ≥ 128)")
    ax2.axvspan(500.0, 1000.0, color="#DCFCE7", alpha=0.55, label="关盖黑暗区 (R_LDR ≥ 500 kΩ, ADC1 ≤ 5)")

    model2 = (
        "CH1 防撬分压模型:\n"
        "• +5V — GL5528 — CH1 — 10kΩ — GND\n"
        "• 关盖暗阻 ≥ 500 kΩ → ADC1 ≤ 5\n"
        "• 开盖亮阻 ≤ 10 kΩ → ADC1 ≥ 128"
    )
    ax2.text(0.40, 0.96, model2, transform=ax2.transAxes, va="top", fontsize=8.0,
             bbox=dict(boxstyle="round,pad=0.3", fc="#F8FAFC", ec="#94A3B8"))
    ax2.set_xlabel("GL5528 光敏电阻阻值 R_LDR (kΩ, 对数坐标)")
    ax2.set_ylabel("ADC0832 CH1 采样码 (0–255)")
    ax2.set_title("CH1 GL5528 光敏防撬分压特性曲线", fontweight="bold")
    ax2.set_xlim(1, 1000)
    ax2.set_ylim(-5, 265)
    ax2.grid(True, which="both", alpha=0.3)
    ax2.legend(loc="lower left", fontsize=7.6)

    plt.tight_layout()
    fig.savefig(out_dir / "adc_sensor_curves.png", dpi=300)
    plt.close(fig)


def plot_power_budget(out_dir: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.8))
    fig.patch.set_facecolor("white")

    # Left: Mode current breakdown (stacked bar)
    modes = ["待机监控", "指纹识别\n(AS608)", "声光报警\n(蜂鸣器)", "舵机开锁\n(SG90动作)", "舵机峰值\n(堵转边界)"]
    i_mcu = np.array([18.0, 18.0, 18.0, 18.0, 18.0])      # STC89C52 + 74HC595/4052 + AT24C02 + ADC
    i_disp = np.array([22.0, 22.0, 28.0, 24.0, 24.0])     # LCD1602 backlight + 7-seg + LEDs
    i_comm = np.array([8.0, 68.0, 8.0, 8.0, 8.0])         # HC-05D idle (8 mA) + AS608 active (60 mA)
    i_act = np.array([0.0, 0.0, 25.0, 260.0, 440.0])      # Buzzer (25 mA) / SG90 run (260 mA) / stall (440 mA)

    x = np.arange(len(modes))
    w = 0.56
    ax1.bar(x, i_mcu, w, label="MCU+逻辑 (18 mA)", color="#334155")
    ax1.bar(x, i_disp, w, bottom=i_mcu, label="LCD背光+数码管+LED (22-28 mA)", color="#0284C7")
    ax1.bar(x, i_comm, w, bottom=i_mcu + i_disp, label="蓝牙/AS608指纹 (8-68 mA)", color="#16A34A")
    ax1.bar(x, i_act, w, bottom=i_mcu + i_disp + i_comm, label="蜂鸣器/SG90执行器 (0-440 mA)", color="#EA580C")

    totals = i_mcu + i_disp + i_comm + i_act
    for xi, tot in zip(x, totals):
        ax1.text(xi, tot + 10, f"{tot:.0f} mA", ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    ax1.axhline(500, color="#DC2626", ls="--", lw=1.4, label="500 mA 自恢复保险丝保护上限")
    ax1.set_xticks(x)
    ax1.set_xticklabels(modes, fontsize=8.5)
    ax1.set_ylabel("系统总电流 I_total (mA)")
    ax1.set_ylim(0, 580)
    ax1.set_title("各工况功耗分解与 500 mA 保险丝裕量", fontweight="bold")
    ax1.grid(True, axis="y", alpha=0.3)
    ax1.legend(loc="upper left", fontsize=7.6)

    # Right: Average current & 2000 mAh battery endurance vs daily unlocks
    unlocks_per_day = np.linspace(5, 100, 96)
    # Per unlock: 0.5s FP (60 mA extra) + 0.8s SG90 (260 mA extra) + 5s green LED (2 mA extra)
    daily_active_mah = unlocks_per_day * ((0.5 * 60 + 0.8 * 260 + 5.0 * 2) / 3600.0)
    # Standby with LCD backlight always on (48 mA) vs LCD backlight sleep/dimmed (18 mA)
    i_avg_always_on = 48.0 + daily_active_mah / 24.0
    i_avg_eco = 18.0 + daily_active_mah / 24.0

    cap_mah = 2000.0
    hours_on = cap_mah / i_avg_always_on
    hours_eco = cap_mah / i_avg_eco

    ax2.plot(unlocks_per_day, hours_on, color="#0284C7", lw=2.0, label="常亮模式 (待机 48 mA)")
    ax2.plot(unlocks_per_day, hours_eco, color="#16A34A", lw=2.0, label="背光节能估算 (待机 18 mA)")

    model_pwr = (
        "续航计算模型 (2000 mAh 电池):\n"
        "• 单次开锁脉冲能量:\n"
        "  ΔQ = (0.5s·60mA + 0.8s·260mA)/3600 = 0.066 mAh/次\n"
        "• I_avg = I_standby + N·ΔQ / 24h\n"
        "• 续航 T = 2000 mAh / I_avg\n"
        "• 注: SG90 配 470μF+100nF 退耦防掉电复位"
    )
    ax2.text(0.28, 0.68, model_pwr, transform=ax2.transAxes, va="top", fontsize=7.9,
             bbox=dict(boxstyle="round,pad=0.3", fc="#F8FAFC", ec="#94A3B8"))

    ax2.set_xlabel("每日开锁次数 N (次/天)")
    ax2.set_ylabel("连续续航时间 (小时)")
    ax2.set_title("2000 mAh 供电续航与日开锁频次关系", fontweight="bold")
    ax2.set_xlim(5, 100)
    ax2.set_ylim(0, 125)
    ax2.grid(True, alpha=0.3)
    ax2.legend(loc="upper right", fontsize=8.2)

    plt.tight_layout()
    fig.savefig(out_dir / "power_budget.png", dpi=300)
    plt.close(fig)


def main() -> None:
    configure_fonts()
    out_dir = Path(__file__).resolve().parent.parent / "figures"
    out_dir.mkdir(parents=True, exist_ok=True)
    plot_servo_pwm(out_dir)
    plot_adc_curves(out_dir)
    plot_power_budget(out_dir)
    print(f"FIGURES_GENERATED_IN={out_dir}")


if __name__ == "__main__":
    main()
