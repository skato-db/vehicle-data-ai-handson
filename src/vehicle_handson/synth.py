"""合成の走行サマリー（1日1ファイルの CSV）と試験台帳を作る。

列と走行IDの決まりは docs/data-contract.md に従う。後で MDF4 の Gold
（mdf4-lakeflow の gold_file_summary）から同じ列を出せるようにしてある。

乱数は seed で固定する。同じ seed なら同じ CSV になる（setup.sh の冪等性のため）。
"""

from __future__ import annotations

import csv
import io
import random
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))

VEHICLES = ("EVX01", "EVX02", "EVX03")

# シナリオのコードと、台帳に書く日本語の評価シナリオ名
SCENARIOS = {
    "city": "市街地モード走行",
    "highway": "高速周回",
    "hill_climb": "登坂連続（勾配10%）",
    "accel_decel": "急加減速の繰り返し",
    "regen": "回生ブレーキ評価",
    "low_mu": "低μ路（散水路）発進・旋回",
}

# 評価項目（台帳）
EVALUATION_ITEMS = {
    "city": "電費（市街地）",
    "highway": "電費（高速）・高速域の温度",
    "hill_climb": "モーター温度とトルク制限",
    "accel_decel": "応答性・相電流",
    "regen": "回生の割合",
    "low_mu": "スリップ制御（TCS）",
}

# ECU のソフトの版。2026-11-24 に EVX01/EVX02 を 2.4.0 へ上げる（EVX-C-101 rev3 を反映）。
SW_OLD = "EAX-SW 2.3.0"
SW_NEW = "EAX-SW 2.4.0"
SW_UPDATE_DATE = date(2026, 11, 24)
SW_UPDATED_VEHICLES = ("EVX01", "EVX02")

# 試験日（平日。11/23 は祝日なので走らない）
SEED_DAYS = (
    date(2026, 11, 16),
    date(2026, 11, 17),
    date(2026, 11, 18),
    date(2026, 11, 19),
    date(2026, 11, 20),
    date(2026, 11, 24),
    date(2026, 11, 25),
    date(2026, 11, 26),
    date(2026, 11, 27),
    date(2026, 11, 30),
    date(2026, 12, 1),
)
# 受講者が「翌日分」として置く日（02章で1日、04章で1日、予備1日）
FUTURE_DAYS = (date(2026, 12, 2), date(2026, 12, 3), date(2026, 12, 4))
ALL_DAYS = SEED_DAYS + FUTURE_DAYS

# 寒い朝（回生の割合が低い走行の仕込み）
COLD_DAY = date(2026, 11, 19)

# 故障フラグの仕込み（走行IDで固定する。仕様書・不具合報告から参照する）
FAULT_TRIP_ID = "EVX03-20261125-02"

# 日ごとの試験計画：車両 -> その日の2つの評価シナリオ
# 仕込みが確実に出るよう、登坂・低μ・回生は決め打ちで入れる。
_PLAN: dict[date, dict[str, tuple[str, str]]] = {
    date(2026, 11, 16): {
        "EVX01": ("city", "highway"),
        "EVX02": ("hill_climb", "city"),
        "EVX03": ("regen", "accel_decel"),
    },
    date(2026, 11, 17): {
        "EVX01": ("low_mu", "city"),
        "EVX02": ("hill_climb", "highway"),
        "EVX03": ("city", "regen"),
    },
    date(2026, 11, 18): {
        "EVX01": ("highway", "accel_decel"),
        "EVX02": ("hill_climb", "regen"),
        "EVX03": ("low_mu", "city"),
    },
    date(2026, 11, 19): {
        "EVX01": ("regen", "city"),
        "EVX02": ("city", "hill_climb"),
        "EVX03": ("regen", "highway"),
    },
    date(2026, 11, 20): {
        "EVX01": ("low_mu", "highway"),
        "EVX02": ("accel_decel", "hill_climb"),
        "EVX03": ("city", "regen"),
    },
    date(2026, 11, 24): {
        "EVX01": ("city", "regen"),
        "EVX02": ("hill_climb", "city"),
        "EVX03": ("hill_climb", "highway"),
    },
    date(2026, 11, 25): {
        "EVX01": ("low_mu", "accel_decel"),
        "EVX02": ("hill_climb", "highway"),
        "EVX03": ("city", "highway"),
    },
    date(2026, 11, 26): {
        "EVX01": ("highway", "city"),
        "EVX02": ("regen", "hill_climb"),
        "EVX03": ("hill_climb", "low_mu"),
    },
    date(2026, 11, 27): {
        "EVX01": ("accel_decel", "regen"),
        "EVX02": ("hill_climb", "city"),
        "EVX03": ("regen", "city"),
    },
    date(2026, 11, 30): {
        "EVX01": ("low_mu", "city"),
        "EVX02": ("highway", "hill_climb"),
        "EVX03": ("hill_climb", "regen"),
    },
    date(2026, 12, 1): {
        "EVX01": ("hill_climb", "highway"),
        "EVX02": ("city", "regen"),
        "EVX03": ("accel_decel", "hill_climb"),
    },
    date(2026, 12, 2): {
        "EVX01": ("city", "regen"),
        "EVX02": ("hill_climb", "low_mu"),
        "EVX03": ("hill_climb", "city"),
    },
    date(2026, 12, 3): {
        "EVX01": ("hill_climb", "city"),
        "EVX02": ("highway", "regen"),
        "EVX03": ("low_mu", "hill_climb"),
    },
    date(2026, 12, 4): {
        "EVX01": ("regen", "highway"),
        "EVX02": ("hill_climb", "accel_decel"),
        "EVX03": ("city", "highway"),
    },
}

# シナリオごとの基準値：(距離km, 平均車速km/h, 最高車速km/h, 電費Wh/km, 回生の割合)
_BASE = {
    "city": ((8, 18), (24, 34), (55, 65), (120, 145), (0.20, 0.28)),
    "highway": ((40, 75), (82, 96), (115, 125), (160, 185), (0.04, 0.09)),
    "hill_climb": ((10, 16), (38, 48), (70, 82), (205, 250), (0.12, 0.20)),
    "accel_decel": ((5, 9), (30, 42), (95, 110), (180, 225), (0.24, 0.33)),
    "regen": ((8, 14), (35, 45), (70, 85), (130, 150), (0.30, 0.38)),
    "low_mu": ((3, 7), (18, 28), (45, 55), (150, 175), (0.10, 0.16)),
}


@dataclass(frozen=True)
class TripSummary:
    """走行サマリーの1行（＝1走行）。列の順番がそのまま CSV の列になる。"""

    trip_date: str
    trip_id: str
    vehicle_id: str
    test_id: str
    scenario: str
    start_time: str
    end_time: str
    duration_s: int
    distance_km: float
    avg_speed_kmh: float
    max_speed_kmh: float
    energy_consumed_kwh: float
    energy_regen_kwh: float
    energy_net_kwh: float
    efficiency_wh_per_km: float
    regen_ratio: float
    max_motor_temp_c: float
    max_inverter_temp_c: float
    max_coolant_temp_c: float
    torque_limit_events: int
    torque_limit_s: float
    slip_events: int
    fault_flag_count: int
    soc_start_pct: float
    soc_end_pct: float
    ambient_temp_c: float
    ecu_sw_version: str
    source: str


@dataclass(frozen=True)
class LedgerRow:
    """試験台帳の1行（＝1試験）。"""

    test_id: str
    test_date: str
    vehicle_id: str
    scenario: str
    evaluation_item: str
    ecu_sw_version: str


TRIP_COLUMNS = [f.name for f in fields(TripSummary)]
LEDGER_COLUMNS = [f.name for f in fields(LedgerRow)]


def make_trip_id(vehicle_id: str, d: date, seq: int) -> str:
    """走行ID：<車両ID>-<YYYYMMDD>-<その車両のその日の連番2桁>。MDF4 のファイル名にも使う。"""
    return f"{vehicle_id}-{d:%Y%m%d}-{seq:02d}"


def make_test_id(vehicle_id: str, d: date, slot: int) -> str:
    """試験ID：T-<YYYYMMDD>-<車両ID>-<その日の試験の番号>。"""
    return f"T-{d:%Y%m%d}-{vehicle_id}-{slot}"


def sw_version(vehicle_id: str, d: date) -> str:
    if vehicle_id in SW_UPDATED_VEHICLES and d >= SW_UPDATE_DATE:
        return SW_NEW
    return SW_OLD


def _u(rng: random.Random, lo_hi: tuple[float, float]) -> float:
    return rng.uniform(*lo_hi)


def _trip(
    rng: random.Random, vehicle_id: str, d: date, seq: int, test_id: str, scenario: str, start: datetime
) -> TripSummary:
    dist_r, avg_r, max_r, eff_r, regen_r = _BASE[scenario]
    sw = sw_version(vehicle_id, d)
    trip_id = make_trip_id(vehicle_id, d, seq)

    # 気温：朝は低い。寒い日は氷点下。
    ambient = rng.uniform(6, 14) + (start.hour - 9) * 0.8
    if d == COLD_DAY and start.hour < 11:
        ambient = rng.uniform(-3.0, -0.5)

    soc_start = rng.uniform(70, 92)
    distance = _u(rng, dist_r)
    avg_speed = _u(rng, avg_r)
    max_speed = max(_u(rng, max_r), avg_speed * 1.3)
    eff = _u(rng, eff_r)
    regen_ratio = _u(rng, regen_r)

    # 寒さで電費が悪くなる
    if ambient < 5:
        eff *= 1.0 + (5 - ambient) * 0.015

    # 仕込み3：回生の割合が低い走行（寒い朝、または満充電に近いとき回生を絞る）
    if scenario == "regen" and (ambient < 0 or (d == date(2026, 11, 27) and vehicle_id == "EVX03")):
        if d == date(2026, 11, 27):
            soc_start = rng.uniform(96, 98.5)
        regen_ratio = rng.uniform(0.03, 0.07)
        eff *= 1.12

    # 温度
    motor_t = rng.uniform(70, 95)
    inv_t = rng.uniform(50, 65)
    cool_t = rng.uniform(40, 55)
    if scenario in ("highway", "accel_decel"):
        motor_t += rng.uniform(10, 20)
        inv_t += rng.uniform(5, 12)
    torque_events, torque_s = 0, 0.0

    # 仕込み1：登坂でモーター温度が上がりトルク制限（旧ソフトで顕著）
    if scenario == "hill_climb":
        if sw == SW_OLD:
            motor_t = rng.uniform(152, 163)
            torque_events = rng.randint(3, 9)
            torque_s = round(rng.uniform(45, 190), 1)
            avg_speed *= 0.92
        else:
            motor_t = rng.uniform(128, 141)
            torque_events = rng.choice((0, 0, 0, 1))
            torque_s = round(torque_events * rng.uniform(3, 8), 1)
        inv_t = rng.uniform(72, 84)
        cool_t = rng.uniform(58, 66)

    # 仕込み2：低μ路でスリップ（TCS が作動）。EVX01 の旧ソフトは件数が多い。
    slip = 0
    if scenario == "low_mu":
        slip = rng.randint(4, 9)
        if vehicle_id == "EVX01" and sw == SW_OLD:
            slip = rng.randint(18, 31)
    elif scenario == "accel_decel" and rng.random() < 0.3:
        slip = 1

    # 仕込み4：故障フラグ（インバーター過熱 → LIMP）
    fault = 0
    if trip_id == FAULT_TRIP_ID:
        fault = 3
        inv_t = rng.uniform(96, 99)
        max_speed = min(max_speed, 62.0)
        avg_speed = min(avg_speed, 48.0)

    duration_s = int(distance / avg_speed * 3600)
    end = start + timedelta(seconds=duration_s)
    net_kwh = distance * eff / 1000
    consumed = net_kwh / (1 - regen_ratio)
    regen_kwh = consumed - net_kwh
    battery_kwh = 78.0
    soc_end = max(soc_start - net_kwh / battery_kwh * 100, 5.0)

    return TripSummary(
        trip_date=d.isoformat(),
        trip_id=trip_id,
        vehicle_id=vehicle_id,
        test_id=test_id,
        scenario=scenario,
        start_time=start.isoformat(timespec="seconds"),
        end_time=end.isoformat(timespec="seconds"),
        duration_s=duration_s,
        distance_km=round(distance, 2),
        avg_speed_kmh=round(avg_speed, 1),
        max_speed_kmh=round(max_speed, 1),
        energy_consumed_kwh=round(consumed, 3),
        energy_regen_kwh=round(regen_kwh, 3),
        energy_net_kwh=round(net_kwh, 3),
        efficiency_wh_per_km=round(eff, 1),
        regen_ratio=round(regen_ratio, 3),
        max_motor_temp_c=round(motor_t, 1),
        max_inverter_temp_c=round(inv_t, 1),
        max_coolant_temp_c=round(cool_t, 1),
        torque_limit_events=torque_events,
        torque_limit_s=torque_s,
        slip_events=slip,
        fault_flag_count=fault,
        soc_start_pct=round(soc_start, 1),
        soc_end_pct=round(soc_end, 1),
        ambient_temp_c=round(ambient, 1),
        ecu_sw_version=sw,
        source="synthetic_v1",
    )


def generate(seed: int = 20261116) -> tuple[list[TripSummary], list[LedgerRow]]:
    """全日の走行サマリーと試験台帳を作る。"""
    rng = random.Random(seed)
    trips: list[TripSummary] = []
    ledger: list[LedgerRow] = []
    for d in ALL_DAYS:
        for vehicle_id in VEHICLES:
            seq = 0
            clock = datetime(d.year, d.month, d.day, 9, 0, tzinfo=JST) + timedelta(
                minutes=VEHICLES.index(vehicle_id) * 10
            )
            for slot, scenario in enumerate(_PLAN[d][vehicle_id], start=1):
                test_id = make_test_id(vehicle_id, d, slot)
                ledger.append(
                    LedgerRow(
                        test_id=test_id,
                        test_date=d.isoformat(),
                        vehicle_id=vehicle_id,
                        scenario=scenario,
                        evaluation_item=EVALUATION_ITEMS[scenario],
                        ecu_sw_version=sw_version(vehicle_id, d),
                    )
                )
                n_trips = 2 if scenario in ("hill_climb", "low_mu", "regen") else 1
                for _ in range(n_trips):
                    seq += 1
                    t = _trip(rng, vehicle_id, d, seq, test_id, scenario, clock)
                    trips.append(t)
                    clock = datetime.fromisoformat(t.end_time) + timedelta(minutes=rng.randint(20, 45))
                # 午前と午後で試験を分ける
                clock = max(clock, datetime(d.year, d.month, d.day, 13, 0, tzinfo=JST))
    return trips, ledger


def to_csv(rows, columns: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=columns, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow(asdict(r))
    return buf.getvalue()


def trip_file_name(d: date) -> str:
    """1日1ファイルの名前：trip_summary_YYYYMMDD.csv"""
    return f"trip_summary_{d:%Y%m%d}.csv"


def by_day(trips: list[TripSummary]) -> dict[str, list[TripSummary]]:
    out: dict[str, list[TripSummary]] = {}
    for t in trips:
        out.setdefault(t.trip_date, []).append(t)
    return out
