"""05章で使う MDF4（物理値）の合成。

走行サマリーの CSV（synth.py）と同じ走行について、10 Hz の時系列を作り、MDF4 のファイルにする。
時系列から計算した指標（距離、電力量、最高温度、トルク制限の回数・時間、スリップの件数、
故障フラグの件数、SOC、外気温）が、CSV の値とほぼ同じになるように作る。

- ファイル名は `<trip_id>.mf4`（docs/data-contract.md の 1章）
- 1ファイル＝1走行、1つのチャネルグループ（全信号が同じ時刻の列を持つ）
- 信号は物理値（DBC での変換が済んだ値）。バスロギング（CAN の生のフレーム）ではない
"""

from __future__ import annotations

import math
import pathlib
import random
from datetime import datetime

import numpy as np

from vehicle_handson import synth

RATE_HZ = 10
DT = 1.0 / RATE_HZ
BATTERY_V = 355.0  # 電池の電圧の中心（V）
WHEEL_R = 0.318  # タイヤの動半径（m）
GEAR = 9.0  # 減速比

#: 信号の名前、単位、説明（MDF4 の CN の名前とコメントになる）
CHANNELS = {
    "VehSpd": ("km/h", "車速"),
    "MotSpd": ("rpm", "モーターの回転数"),
    "MotTqCmd": ("Nm", "モーターのトルクの指令"),
    "MotTqAct": ("Nm", "モーターのトルク（実際）"),
    "TqLimPct": ("%", "トルクの上限（100% で制限なし）"),
    "MotTemp": ("degC", "モーターの巻線の温度"),
    "InvTemp": ("degC", "インバーターの温度"),
    "CoolTemp": ("degC", "冷却水の温度"),
    "BattVolt": ("V", "電池の電圧"),
    "BattCurr": ("A", "電池の電流（放電が正、回生が負）"),
    "SOC": ("%", "電池の残量"),
    "WhlSlip": ("-", "駆動輪のスリップ率 λ"),
    "FaultFlags": ("-", "故障フラグ（ビット。0 は正常）"),
    "AmbTemp": ("degC", "外気温"),
}


def selected_trips(trips: list[synth.TripSummary]) -> list[synth.TripSummary]:
    """MDF4 を作る走行を選ぶ：仕込みのある走行と、比べるための普通の走行（計8本）。"""
    by_id = {t.trip_id: t for t in trips}

    def first(pred):
        return next(t for t in trips if pred(t))

    picks = [
        by_id["EVX02-20261116-02"],  # 登坂・旧ソフト：トルク制限（DR-2026-031）
        first(
            lambda t: (
                t.scenario == "hill_climb" and t.ecu_sw_version == synth.SW_NEW and t.vehicle_id == "EVX02"
            )
        ),
        by_id["EVX01-20261117-01"],  # 低μ路：スリップが多い（DR-2026-033）
        by_id[synth.FAULT_TRIP_ID],  # 故障フラグ（DR-2026-034）
        first(lambda t: t.scenario == "regen" and t.regen_ratio < 0.10),  # 回生の割合が低い
        first(lambda t: t.scenario == "regen" and t.regen_ratio >= 0.25),  # 普通の回生
        first(lambda t: t.scenario == "city" and t.trip_date == "2026-11-16"),
        first(lambda t: t.scenario == "highway" and t.trip_date == "2026-11-16"),
    ]
    seen, out = set(), []
    for t in picks:
        if t.trip_id not in seen:
            seen.add(t.trip_id)
            out.append(t)
    return out


def _smooth(rng: random.Random, n: int, n_waves: int) -> np.ndarray:
    """0〜1 のなめらかな波（いくつかの sin の和）。"""
    x = np.linspace(0, 1, n)
    y = np.zeros(n)
    for k in range(1, n_waves + 1):
        y += rng.uniform(0.3, 1.0) / k * np.sin(2 * math.pi * (k * x + rng.random()))
    y = (y - y.min()) / (y.max() - y.min() + 1e-12)
    return y


def _speed(rng: random.Random, trip: synth.TripSummary, n: int) -> np.ndarray:
    """平均と最高が CSV の値になる車速（始めと終わりは 0）。"""
    waves = {"city": 25, "accel_decel": 40, "low_mu": 20}.get(trip.scenario, 8)
    s = 0.35 + 0.65 * _smooth(rng, n, waves)
    ramp = np.minimum(1.0, np.minimum(np.arange(n), np.arange(n)[::-1]) / (30 * RATE_HZ))
    s = s * ramp
    s = s / s.max()
    target = trip.max_speed_kmh / trip.avg_speed_kmh
    lo, hi = 0.05, 8.0
    for _ in range(60):  # s**g の (最高 / 平均) が目標になる g を二分探索
        g = (lo + hi) / 2
        r = 1.0 / np.mean(s**g)
        lo, hi = (g, hi) if r < target else (lo, g)
    v = s**g
    return v / v.mean() * trip.avg_speed_kmh


def _events(
    rng: random.Random, n: int, count: int, total_s: float, min_s: float, lo: int = 0
) -> list[tuple[int, int]]:
    """lo〜n のサンプルの中に、重ならない count 個の区間（合計 total_s 秒）を作る。"""
    if count == 0:
        return []
    width = n - lo
    lengths = [max(min_s, total_s / count * rng.uniform(0.6, 1.4)) for _ in range(count)]
    scale = total_s / sum(lengths)
    lengths = [max(min_s, x * scale) for x in lengths]
    slot = width // (count + 1)
    out = []
    for i, length in enumerate(lengths):
        k = max(2, round(length * RATE_HZ))
        start = lo + slot * (i + 1) - k // 2 + rng.randint(-slot // 8, slot // 8)
        start = min(max(start, lo + 1), n - k - 2)
        out.append((start, start + k))
    return out


def _curve(n: int, start: float, peak: float, peak_at: int, fall: float = 0.15) -> np.ndarray:
    """start から上がって peak_at で peak になり、そのあと (peak - start) × fall だけ下がる温度の曲線。"""
    t = np.arange(n)
    up = start + (peak - start) * (1 - np.exp(-3 * t / max(peak_at, 1))) / (1 - math.exp(-3))
    down = peak - (peak - start) * fall * (t - peak_at) / max(n - peak_at, 1)
    return np.where(t <= peak_at, up, down)


def trip_signals(trip: synth.TripSummary, seed: int = 20261116) -> dict[str, np.ndarray]:
    """1走行の時系列（10 Hz）を作る。返り値は 信号名 → 値の配列（"time" は秒）。"""
    rng = random.Random(f"{seed}-{trip.trip_id}")
    n = trip.duration_s * RATE_HZ + 1
    time = np.arange(n) * DT
    v = _speed(rng, trip, n)

    # 電力：加速と走行抵抗で放電、減速で回生。合計が CSV の電力量になるように係数を合わせる
    a = np.gradient(v / 3.6, DT)
    drive = (v / 3.6) * (120 + 1800 * np.clip(a, 0, None)) + 40
    regen = (v / 3.6) * 1800 * np.clip(-a, 0, None)
    q = drive - regen
    pos, neg = np.clip(q, 0, None), np.clip(-q, 0, None)
    if neg.sum() == 0:
        neg[n // 2] = 1.0
    # 放電の分と回生の分を、それぞれ CSV の電力量に合わせる
    pos *= trip.energy_consumed_kwh * 3.6e6 / (pos.sum() * DT)
    neg *= trip.energy_regen_kwh * 3.6e6 / (neg.sum() * DT)
    power = pos - neg  # W（放電が正）
    volt = BATTERY_V + 8 * _smooth(rng, n, 3) - power / 4000
    curr = power / volt

    # SOC：正味の電力量に合わせて、開始から終了まで下がる
    used = np.cumsum(power) * DT
    soc = trip.soc_start_pct + (trip.soc_end_pct - trip.soc_start_pct) * used / used[-1]

    # 温度：走行の後半で最高になる
    hill = trip.scenario == "hill_climb"
    peak_at = int(n * (rng.uniform(0.45, 0.55) if hill else rng.uniform(0.6, 0.8)))
    # 登坂は、最高に近い温度が長く続く（トルク制限は温度が高いあいだに起きる）
    mot_t = _curve(n, trip.ambient_temp_c + 25, trip.max_motor_temp_c, peak_at, fall=0.03 if hill else 0.15)
    inv_t = _curve(n, trip.ambient_temp_c + 15, trip.max_inverter_temp_c, peak_at)
    cool_t = _curve(n, trip.ambient_temp_c + 10, trip.max_coolant_temp_c, peak_at)

    # トルク：指令は電力から。トルク制限の区間だけ上限を下げる
    rpm = (v / 3.6) / (2 * math.pi * WHEEL_R) * 60 * GEAR
    tq_cmd = np.clip(power / np.maximum(rpm * 2 * math.pi / 60, 50), -150, 330)
    tq_lim = np.full(n, 100.0)
    # トルク制限は、モーター温度が最高の 7 °C 下を超えてから（旧ソフトなら 150 °C 前後）
    hot = int(np.argmax(mot_t >= trip.max_motor_temp_c - 7)) if trip.torque_limit_events else 0
    for s0, s1 in _events(rng, n, trip.torque_limit_events, trip.torque_limit_s, 1.0, lo=hot):
        tq_lim[s0:s1] = 60.0 if trip.ecu_sw_version == synth.SW_OLD else 85.0
    tq_act = np.where(tq_cmd > 0, np.minimum(tq_cmd, 330 * tq_lim / 100), tq_cmd)

    # スリップ：普段は 0.02 前後。件数の分だけ 0.12 を超える
    slip = 0.02 + 0.015 * _smooth(rng, n, 30)
    for s0, s1 in _events(rng, n, trip.slip_events, trip.slip_events * 0.4, 0.3):
        slip[s0:s1] = rng.uniform(0.15, 0.25)

    # 故障フラグ：件数の分だけ 0 → 1（bit0：インバーターの過熱）
    fault = np.zeros(n)
    for s0, s1 in _events(rng, n, trip.fault_flag_count, trip.fault_flag_count * 8.0, 5.0):
        fault[s0:s1] = 1

    amb = trip.ambient_temp_c + 0.3 * (_smooth(rng, n, 2) - 0.5)
    amb += trip.ambient_temp_c - amb.mean()

    return {
        "time": time,
        "VehSpd": v,
        "MotSpd": rpm,
        "MotTqCmd": tq_cmd,
        "MotTqAct": tq_act,
        "TqLimPct": tq_lim,
        "MotTemp": mot_t,
        "InvTemp": inv_t,
        "CoolTemp": cool_t,
        "BattVolt": volt,
        "BattCurr": curr,
        "SOC": soc,
        "WhlSlip": slip,
        "FaultFlags": fault,
        "AmbTemp": amb,
    }


def metrics(sig: dict[str, np.ndarray]) -> dict[str, float]:
    """時系列から、走行サマリーと同じ指標を計算する（05章の SQL と同じ計算）。"""
    dt = np.diff(sig["time"], append=sig["time"][-1])
    p = sig["BattVolt"] * sig["BattCurr"]
    lim = sig["TqLimPct"] < 100
    slip = sig["WhlSlip"] > 0.12
    fault = sig["FaultFlags"] != 0

    def rises(x):
        return int(np.sum(x[1:] & ~x[:-1]))

    return {
        "duration_s": float(sig["time"][-1] - sig["time"][0]),
        "distance_km": float(np.sum(sig["VehSpd"] * dt) / 3600),
        "energy_consumed_kwh": float(np.sum(np.clip(p, 0, None) * dt) / 3.6e6),
        "energy_regen_kwh": float(np.sum(np.clip(-p, 0, None) * dt) / 3.6e6),
        "max_speed_kmh": float(sig["VehSpd"].max()),
        "max_motor_temp_c": float(sig["MotTemp"].max()),
        "max_inverter_temp_c": float(sig["InvTemp"].max()),
        "torque_limit_events": rises(lim),
        "torque_limit_s": float(np.sum(lim * dt)),
        "slip_events": rises(slip),
        "fault_flag_count": rises(fault),
        "soc_start_pct": float(sig["SOC"][0]),
        "soc_end_pct": float(sig["SOC"][-1]),
        "ambient_temp_c": float(sig["AmbTemp"].mean()),
    }


def write_mf4(trip: synth.TripSummary, sig: dict[str, np.ndarray], path: pathlib.Path) -> None:
    """MDF4 のファイルに書く（asammdf を使う。開発のときだけ要る）。"""
    from asammdf import MDF, Signal

    mdf = MDF(version="4.10")
    mdf.header.start_time = datetime.fromisoformat(trip.start_time)
    mdf.header.comment = f"EV-X（架空） {trip.trip_id} {trip.scenario} {trip.ecu_sw_version}（合成データ）"
    signals = []
    for name, (unit, comment) in CHANNELS.items():
        dtype = np.uint8 if name == "FaultFlags" else np.float32
        signals.append(Signal(sig[name].astype(dtype), sig["time"], name=name, unit=unit, comment=comment))
    mdf.append(signals, comment="10 Hz の物理値")
    mdf.save(path, overwrite=True, compression=0)


def write_all(out: pathlib.Path, seed: int = 20261116) -> list[str]:
    trips, _ = synth.generate(seed)
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.mf4"):
        old.unlink()
    names = []
    for t in selected_trips(trips):
        p = out / f"{t.trip_id}.mf4"
        write_mf4(t, trip_signals(t, seed), p)
        names.append(p.name)
    return names
