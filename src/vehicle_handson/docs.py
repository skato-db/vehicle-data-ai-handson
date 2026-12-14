"""架空の機種 EVX の仕様書群（HTML → PDF）を作る。

すべて教材用の架空の文書。走行ID・数値は synth.py の合成データと合わせてある
（tests/test_docs.py で確かめる）。
"""

from __future__ import annotations

import html
import json
import pathlib
from dataclasses import dataclass, field

from vehicle_handson import synth

MODEL = "EVX（架空の試験車。eAxle 1基、前輪駆動、電池 78 kWh）"
NOTICE = "本書は教材用に作成した架空の文書であり、実在の製品・組織とは関係ありません。"

Table = list[list[str]]


@dataclass
class Doc:
    doc_no: str
    rev: int
    doc_type: str  # control_spec / requirement / test_procedure / test_report / defect / drbfm / tech_memo
    slug: str
    title: str
    issued: str
    dept: str
    status: str
    sections: list[tuple[str, list]] = field(default_factory=list)
    trip_ids: list[str] = field(default_factory=list)

    @property
    def file_stem(self) -> str:
        return f"{self.doc_no}_{self.slug}_rev{self.rev}"

    @property
    def folder(self) -> str:
        return self.doc_type


TYPE_LABEL = {
    "control_spec": "制御仕様書",
    "requirement": "要求仕様書",
    "test_procedure": "試験手順書",
    "test_report": "試験報告書",
    "defect": "不具合報告書",
    "drbfm": "DRBFM",
    "tech_memo": "技術動向メモ",
}


def _ipo(inputs: Table, process: list[str], outputs: Table) -> list[tuple[str, list]]:
    """制御仕様書の「入力→処理→出力」の3節。"""
    return [
        ("入力", [[["信号名", "単位", "周期", "出どころ"], *inputs]]),
        ("処理", process),
        ("出力", [[["信号名", "単位", "周期", "行き先"], *outputs]]),
    ]


def _trips(*ids: str) -> list[str]:
    return list(ids)


def build_docs(seed: int = 20261116) -> list[Doc]:
    trips, _ = synth.generate(seed)
    t = {x.trip_id: x for x in trips}

    def row(trip_id: str, *cols: str) -> list[str]:
        x = t[trip_id]
        vals = {
            "trip": x.trip_id,
            "sw": x.ecu_sw_version,
            "motor": f"{x.max_motor_temp_c:.1f}",
            "inv": f"{x.max_inverter_temp_c:.1f}",
            "tl_n": str(x.torque_limit_events),
            "tl_s": f"{x.torque_limit_s:.1f}",
            "avg": f"{x.avg_speed_kmh:.1f}",
            "slip": str(x.slip_events),
            "regen": f"{x.regen_ratio * 100:.1f}%",
            "amb": f"{x.ambient_temp_c:.1f}",
            "soc": f"{x.soc_start_pct:.1f}",
            "eff": f"{x.efficiency_wh_per_km:.1f}",
            "fault": str(x.fault_flag_count),
        }
        return [vals[c] for c in cols]

    docs: list[Doc] = []

    # ---------------- 制御仕様書 ----------------
    c101_in = [
        ["MotTemp（モーター巻線温度）", "°C", "10 Hz", "モーター温度センサ"],
        ["InvTemp（インバーター温度）", "°C", "10 Hz", "インバーター"],
        ["CoolTemp（冷却水温度）", "°C", "10 Hz", "熱管理 ECU（EVX-C-105）"],
        ["TqCmd（トルク指令）", "Nm", "100 Hz", "車両統合制御"],
    ]
    c101_out = [
        ["TqLim（トルク上限）", "Nm", "100 Hz", "モーター制御"],
        ["TqLimActive（制限中フラグ）", "-", "10 Hz", "車両統合制御、計測"],
    ]
    docs.append(
        Doc(
            "EVX-C-101",
            2,
            "control_spec",
            "torque-derate",
            "トルク制限（モーター温度ディレーティング）制御仕様書",
            "2026-06-10",
            "eAxle 制御開発",
            "旧版（EAX-SW 2.3.0 に実装）",
            [
                (
                    "目的",
                    [
                        "モーター巻線の温度が上がりすぎないよう、温度に応じてトルクの上限を下げる。"
                        "本機能は 1 文書 1 機能の原則により、トルク上限の算出だけを扱う。"
                    ],
                ),
                *_ipo(
                    c101_in,
                    [
                        "1. MotTemp を 10 Hz で読み、1 秒の移動平均 Tm を求める。",
                        "2. Tm が 150 °C 以上になったら、トルク上限を定格の 100 % から 60 % に段階的（ステップ）に下げる。",
                        "3. Tm が 165 °C 以上になったら、トルク上限を 30 % に下げる。",
                        "4. 解除は Tm が 140 °C 以下になったとき（ヒステリシス 10 K）。",
                        "5. TqLim が 100 % 未満に入った回数を「トルク制限の回数」、その時間の合計を「トルク制限の時間」として計測に出す。",
                        "既知の課題：ステップで下げるため、長い登坂ではトルクの落ち込みで車速が下がる。",
                    ],
                    c101_out,
                ),
                (
                    "パラメータ",
                    [
                        [
                            ["名前", "値", "単位"],
                            ["DRT_T_START", "150", "°C"],
                            ["DRT_T_STEP2", "165", "°C"],
                            ["DRT_HYS", "10", "K"],
                            ["DRT_LIM1", "60", "%"],
                            ["DRT_LIM2", "30", "%"],
                        ]
                    ],
                ),
                ("関連文書", ["EVX-R-001（REQ-EAX-005）、EVX-C-105（熱管理）、EVX-C-101 rev3（改訂版）"]),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-C-101",
            3,
            "control_spec",
            "torque-derate",
            "トルク制限（モーター温度ディレーティング）制御仕様書",
            "2026-11-21",
            "eAxle 制御開発",
            "最新版（EAX-SW 2.4.0 に実装。2026-11-24 に EVX01/EVX02 へ適用）",
            [
                (
                    "目的",
                    [
                        "モーター巻線の温度上昇を抑えつつ、長い登坂でも車速を保てるようにトルクの上限を滑らかに下げる。"
                    ],
                ),
                (
                    "rev2 からの変更点",
                    [
                        [
                            ["項目", "rev2", "rev3", "理由"],
                            ["制限の開始温度", "150 °C", "155 °C", "DR-2026-031：登坂で早く制限に入る"],
                            [
                                "下げ方",
                                "ステップ（100→60→30 %）",
                                "線形（155 °C で 100 %、170 °C で 50 %）",
                                "車速の落ち込みを防ぐ",
                            ],
                            [
                                "予冷",
                                "なし",
                                "勾配推定 6 % 以上かつ Tm 120 °C 以上で冷却水ポンプ 100 %・ファン強制",
                                "温度上昇を遅らせる",
                            ],
                            ["ヒステリシス", "10 K", "8 K", "解除を早める"],
                        ]
                    ],
                ),
                *_ipo(
                    c101_in + [["GradeEst（勾配推定）", "%", "10 Hz", "車両統合制御"]],
                    [
                        "1. Tm（MotTemp の 1 秒移動平均）を求める。",
                        "2. GradeEst ≥ 6 % かつ Tm ≥ 120 °C なら、熱管理 ECU に予冷要求（PreCoolReq=1）を出す。",
                        "3. トルク上限 = 100 % − (Tm − 155) × 50 / 15 %（155〜170 °C の間で線形。170 °C 以上は 50 %）。",
                        "4. 解除は Tm ≤ 147 °C。",
                        "5. 「トルク制限の回数」「トルク制限の時間」の定義は rev2 と同じ。",
                    ],
                    c101_out + [["PreCoolReq（予冷要求）", "-", "10 Hz", "熱管理 ECU（EVX-C-105）"]],
                ),
                (
                    "検証",
                    ["EVX-TR-2026-1201（登坂の再評価）で、EVX02 の登坂のトルク制限は 0〜1 回に減った。"],
                ),
                ("関連文書", ["DR-2026-031、DRBFM-EVX-C-101-r3、EVX-R-001（REQ-EAX-005）"]),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-C-102",
            1,
            "control_spec",
            "regen-coordination",
            "回生協調ブレーキ 制御仕様書",
            "2026-05-20",
            "車両統合制御",
            "最新版（EAX-SW 2.3.0 / 2.4.0）",
            [
                ("目的", ["ドライバーの減速要求を、モーターの回生と摩擦ブレーキに配分する。"]),
                *_ipo(
                    [
                        ["DecelReq（減速要求）", "m/s²", "100 Hz", "ブレーキペダル、車両統合制御"],
                        ["SOC", "%", "1 Hz", "電池 ECU"],
                        ["CellTempMin（セル最低温度）", "°C", "1 Hz", "電池 ECU"],
                        ["MotSpd（モーター回転数）", "rpm", "100 Hz", "モーター制御"],
                    ],
                    [
                        "1. 電池の受け入れ電力 Pchg_lim を電池 ECU から受け取る。",
                        "2. SOC ≥ 95 % のとき、Pchg_lim を 0 まで絞る（満充電の保護）。",
                        "3. CellTempMin < 0 °C のとき、Pchg_lim を常温の 30 % に絞る（低温の保護）。",
                        "4. 回生トルク上限 = min(モーター回生能力, Pchg_lim / ω)。",
                        "5. 不足分を摩擦ブレーキに配分する。",
                        "注意：手順 3 の 30 % は EVX-R-002 の REQ-REG-004（低温でも常温の 50 % 以上）を満たさない。DR-2026-036 で扱う。",
                    ],
                    [
                        ["RegenTqCmd（回生トルク指令）", "Nm", "100 Hz", "モーター制御"],
                        ["FricBrkReq（摩擦ブレーキ要求）", "bar", "100 Hz", "ブレーキ ECU"],
                    ],
                ),
                (
                    "回生の割合の定義",
                    [
                        "回生の割合 = 回生で戻した電力量 ÷ 駆動に使った電力量。走行サマリーの regen_ratio に当たる。"
                    ],
                ),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-C-103",
            2,
            "control_spec",
            "traction-control",
            "トラクション制御（スリップ制御、TCS）制御仕様書",
            "2026-07-02",
            "車両統合制御",
            "最新版",
            [
                ("目的", ["低μ路での駆動輪の空転（スリップ）を抑える。"]),
                *_ipo(
                    [
                        ["WhlSpd_FL/FR/RL/RR（車輪速）", "km/h", "100 Hz", "ブレーキ ECU"],
                        ["VehSpd（車速）", "km/h", "100 Hz", "車両統合制御"],
                        ["TqCmd（トルク指令）", "Nm", "100 Hz", "車両統合制御"],
                        ["Rdyn（タイヤ動的半径）", "m", "パラメータ", "車両ごとの設定"],
                    ],
                    [
                        "1. スリップ率 λ = (駆動輪の車輪速 − 車速) ÷ 車速。車輪速は Rdyn を使って求める。",
                        "2. 目標スリップ率は乾燥路 0.08、低μ推定時 0.05。",
                        "3. λ > 0.12 が 100 ms 続いたら「スリップ」1 件と数え、TCS を作動させる（TcsActive=1）。",
                        "4. トルクを PI 制御で下げ、λ を目標に戻す。",
                        "注意：Rdyn がタイヤと合っていないと、車輪速の算出がずれて判定が遅れ、スリップの件数が増える。",
                    ],
                    [
                        ["TqReduce（トルク低減量）", "Nm", "100 Hz", "車両統合制御"],
                        ["TcsActive（TCS 作動）", "-", "10 Hz", "計測"],
                    ],
                ),
                ("関連文書", ["EVX-TP-02（低μ路の手順）、DR-2026-033、DRBFM-EVX-C-103-Rdyn"]),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-C-104",
            1,
            "control_spec",
            "failsafe-limp",
            "フェールセーフ（LIMP モード遷移）制御仕様書",
            "2026-04-15",
            "eAxle 制御開発",
            "最新版",
            [
                ("目的", ["故障を検出したとき、安全に走れる範囲（LIMP モード）へ移る。"]),
                *_ipo(
                    [
                        ["InvTemp", "°C", "10 Hz", "インバーター"],
                        ["IsoRes（絶縁抵抗）", "kΩ", "1 Hz", "電池 ECU"],
                        ["CellVoltDev（セル電圧のばらつき）", "mV", "1 Hz", "電池 ECU"],
                        ["CanAlive（通信の生存カウンタ）", "-", "100 Hz", "各 ECU"],
                    ],
                    [
                        "故障フラグ（FaultFlags、ビットフィールド）を次のとおり立てる。",
                        "bit0 インバーター過熱：InvTemp ≥ 95 °C が 1 秒続いた。",
                        "bit1 絶縁低下：IsoRes < 500 kΩ。bit2 セル電圧異常：CellVoltDev > 80 mV。bit3 通信断：CanAlive が 200 ms 更新されない。",
                        "いずれかのビットが立ったら LIMP モードに移る：トルク上限 40 %、車速上限 60 km/h。",
                        "走行サマリーの fault_flag_count は、FaultFlags が 0 から 0 以外に変わった回数。",
                    ],
                    [
                        ["FaultFlags", "-", "1 Hz", "計測、車両統合制御"],
                        ["CtrlMode（ECO/NORMAL/SPORT/LIMP）", "-", "10 Hz", "車両統合制御"],
                    ],
                ),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-C-105",
            1,
            "control_spec",
            "thermal-management",
            "熱管理（冷却水ポンプ・ファン）制御仕様書",
            "2026-05-08",
            "熱マネジメント",
            "最新版",
            [
                ("目的", ["モーターとインバーターの冷却水の流量を、温度と要求に応じて決める。"]),
                *_ipo(
                    [
                        ["CoolTemp", "°C", "10 Hz", "冷却水温度センサ"],
                        ["MotTemp", "°C", "10 Hz", "モーター"],
                        ["PreCoolReq（予冷要求）", "-", "10 Hz", "EVX-C-101 rev3"],
                    ],
                    [
                        "1. ポンプのデューティ = マップ（CoolTemp、MotTemp）。CoolTemp 40 °C で 30 %、60 °C で 80 %。",
                        "2. PreCoolReq=1 のとき、ポンプ 100 %、ラジエータファンを強制的に回す。",
                        "3. 流量センサの値が指令の 50 % を下回ったら、ポンプ異常の診断を出す（DTC P0A2F）。",
                    ],
                    [
                        ["PumpDuty", "%", "10 Hz", "冷却水ポンプ"],
                        ["FanReq", "-", "10 Hz", "ファン"],
                    ],
                ),
                (
                    "補足",
                    [
                        "DR-2026-034（EVX03 のインバーター過熱）では、ポンプのコネクタの接触不良で流量が下がっていた。"
                    ],
                ),
            ],
        )
    )

    # ---------------- 要求仕様書 ----------------
    docs.append(
        Doc(
            "EVX-R-001",
            1,
            "requirement",
            "eaxle-system-requirements",
            "eAxle システム要求仕様書（車両メーカー提示）",
            "2026-03-01",
            "車両企画（受領）",
            "最新版",
            [
                ("適用範囲", ["試験車 EVX の eAxle（モーター、インバーター、減速機）に対する車両側の要求。"]),
                (
                    "要求一覧",
                    [
                        [
                            ["要求ID", "要求", "検証方法"],
                            ["REQ-EAX-001", "最大トルク 330 Nm、最高出力 160 kW を出せること。", "台上試験"],
                            [
                                "REQ-EAX-003",
                                "モーター巻線温度が 180 °C を超えないこと。",
                                "登坂評価（EVX-TP-01）",
                            ],
                            [
                                "REQ-EAX-005",
                                "勾配 10 % の連続登坂で、車速 60 km/h を 10 分維持できること（トルク制限で車速が 5 km/h 以上落ちないこと）。",
                                "登坂評価（EVX-TP-01）",
                            ],
                            [
                                "REQ-EAX-008",
                                "低μ路（μ≒0.2）の発進で、スリップは 1 走行あたり 10 件以下であること。",
                                "低μ路評価（EVX-TP-02）",
                            ],
                            [
                                "REQ-EAX-010",
                                "故障の検出時は LIMP モードに移り、車速 60 km/h 以下で走れること。",
                                "故障注入試験",
                            ],
                            [
                                "REQ-EAX-012",
                                "市街地モードの電費は 150 Wh/km 以下であること。",
                                "市街地モード走行",
                            ],
                        ]
                    ],
                ),
                ("変更の扱い", ["要求の変更は版を上げて通知する。本書の要求IDは版をまたいで変えない。"]),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-R-002",
            1,
            "requirement",
            "regen-requirements",
            "回生ブレーキ要求仕様書（車両メーカー提示）",
            "2026-03-01",
            "車両企画（受領）",
            "最新版",
            [
                (
                    "要求一覧",
                    [
                        [
                            ["要求ID", "要求", "検証方法"],
                            [
                                "REQ-REG-001",
                                "市街地モードで回生の割合が 20 % 以上であること。",
                                "市街地モード走行",
                            ],
                            [
                                "REQ-REG-002",
                                "回生評価モード（EVX-TP-03）で回生の割合が 30 % 以上であること。",
                                "回生評価",
                            ],
                            [
                                "REQ-REG-004",
                                "セル温度が 0 °C 未満でも、常温の回生能力の 50 % 以上を確保すること。",
                                "低温の回生評価",
                            ],
                            [
                                "REQ-REG-006",
                                "SOC 95 % 以上で回生を絞るときは、メーターに回生制限の表示を出すこと。",
                                "回生評価",
                            ],
                        ]
                    ],
                ),
                ("用語", ["回生の割合：回生で戻した電力量 ÷ 駆動に使った電力量。"]),
            ],
        )
    )

    # ---------------- 試験手順書 ----------------
    docs.append(
        Doc(
            "EVX-TP-01",
            2,
            "test_procedure",
            "hill-climb-procedure",
            "登坂評価 試験手順書",
            "2026-09-12",
            "試験評価",
            "最新版",
            [
                ("目的", ["REQ-EAX-003、REQ-EAX-005 を確かめる。"]),
                (
                    "条件",
                    [
                        "テストコースの登坂路（勾配 10 %、1 周 2.4 km）。外気温 5〜20 °C。SOC 70〜90 % で開始。"
                    ],
                ),
                (
                    "手順",
                    [
                        "1. 平坦路で 10 分の暖機。",
                        "2. 登坂路を 60 km/h 目標で 5 周する（1 走行）。",
                        "3. 冷却のため 20 分以上空けて、もう 1 走行する。",
                        "4. MDF4 で MotTemp、TqCmd、TqLim、VehSpd を記録する。走行IDはファイル名に付ける。",
                    ],
                ),
                ("判定", ["最高モーター温度 ≤ 180 °C、トルク制限の回数 0〜1 回、車速の低下 < 5 km/h。"]),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-TP-02",
            1,
            "test_procedure",
            "low-mu-procedure",
            "低μ路評価 試験手順書",
            "2026-09-12",
            "試験評価",
            "最新版",
            [
                ("目的", ["REQ-EAX-008 を確かめる。"]),
                (
                    "条件",
                    [
                        "散水した低μ路（μ≒0.2）。タイヤの動的半径 Rdyn が車両の設定と合っていることを、試験前に確かめる。"
                    ],
                ),
                (
                    "手順",
                    [
                        "1. 停止から全開発進を 10 回。",
                        "2. 半径 30 m の旋回を 5 周。",
                        "3. TcsActive と車輪速を記録する。",
                    ],
                ),
                ("判定", ["スリップ 10 件以下（1 走行あたり）。"]),
            ],
        )
    )
    docs.append(
        Doc(
            "EVX-TP-03",
            1,
            "test_procedure",
            "regen-procedure",
            "回生評価 試験手順書",
            "2026-09-12",
            "試験評価",
            "最新版",
            [
                ("目的", ["REQ-REG-002、REQ-REG-004、REQ-REG-006 を確かめる。"]),
                (
                    "条件",
                    [
                        "SOC 70〜90 % で開始する（SOC 95 % 以上では回生が絞られるため、判定から外す）。外気温を記録する。"
                    ],
                ),
                (
                    "手順",
                    ["1. 60 km/h から 0.2 G で減速を 20 回。", "2. 回生電力と摩擦ブレーキ圧を記録する。"],
                ),
                ("判定", ["回生の割合 30 % 以上。低温（0 °C 未満）では常温の 50 % 以上（目安 15 % 以上）。"]),
            ],
        )
    )

    # ---------------- 試験報告書 ----------------
    hill_old = [
        "EVX02-20261116-01",
        "EVX02-20261116-02",
        "EVX02-20261117-01",
        "EVX02-20261117-02",
        "EVX02-20261118-01",
        "EVX02-20261118-02",
        "EVX02-20261119-02",
        "EVX02-20261120-03",
    ]
    docs.append(
        Doc(
            "EVX-TR-2026-1120",
            1,
            "test_report",
            "hill-climb-report",
            "登坂評価 試験報告書（2026-11-16〜11-20）",
            "2026-11-20",
            "試験評価",
            "発行済み",
            [
                (
                    "概要",
                    [
                        "EVX02（EAX-SW 2.3.0）で登坂評価を行った。全走行でトルク制限が入り、REQ-EAX-005 を満たさなかった。"
                        "不具合として DR-2026-031 を起票した。"
                    ],
                ),
                (
                    "結果",
                    [
                        [
                            [
                                "走行ID",
                                "ソフトの版",
                                "最高モーター温度 °C",
                                "トルク制限の回数",
                                "トルク制限の時間 s",
                                "平均車速 km/h",
                            ],
                            *[row(i, "trip", "sw", "motor", "tl_n", "tl_s", "avg") for i in hill_old],
                        ]
                    ],
                ),
                (
                    "考察",
                    [
                        "モーター温度が 150 °C に達すると EVX-C-101 rev2 のステップ制限でトルク上限が 60 % に落ち、車速が 8〜10 km/h 下がった。"
                        "冷却水温度も 60 °C 台まで上がっており、冷却が追いついていない。"
                    ],
                ),
                ("判定", ["REQ-EAX-003（180 °C 以下）は合格。REQ-EAX-005 は不合格。"]),
            ],
            trip_ids=hill_old,
        )
    )
    hill_new = [
        "EVX02-20261124-01",
        "EVX02-20261124-02",
        "EVX02-20261125-01",
        "EVX02-20261125-02",
        "EVX02-20261127-01",
        "EVX02-20261127-02",
    ]
    hill_ref = ["EVX03-20261124-01", "EVX03-20261124-02", "EVX03-20261126-02"]
    docs.append(
        Doc(
            "EVX-TR-2026-1201",
            1,
            "test_report",
            "hill-climb-recheck-report",
            "登坂評価 再評価報告書（EAX-SW 2.4.0）",
            "2026-12-01",
            "試験評価",
            "発行済み",
            [
                (
                    "概要",
                    [
                        "2026-11-24 に EVX02 を EAX-SW 2.4.0（EVX-C-101 rev3）へ更新し、登坂を再評価した。"
                        "比較のため、旧ソフトのままの EVX03 でも同じ登坂を走った。"
                    ],
                ),
                (
                    "結果（新ソフト EVX02）",
                    [
                        [
                            [
                                "走行ID",
                                "ソフトの版",
                                "最高モーター温度 °C",
                                "トルク制限の回数",
                                "トルク制限の時間 s",
                            ],
                            *[row(i, "trip", "sw", "motor", "tl_n", "tl_s") for i in hill_new],
                        ]
                    ],
                ),
                (
                    "結果（旧ソフト EVX03、比較）",
                    [
                        [
                            [
                                "走行ID",
                                "ソフトの版",
                                "最高モーター温度 °C",
                                "トルク制限の回数",
                                "トルク制限の時間 s",
                            ],
                            *[row(i, "trip", "sw", "motor", "tl_n", "tl_s") for i in hill_ref],
                        ]
                    ],
                ),
                (
                    "判定",
                    [
                        "新ソフトでは予冷によりモーター温度が 130〜140 °C に下がり、トルク制限は 0〜1 回になった。REQ-EAX-005 は合格。"
                        "EVX03 は旧ソフトのため制限が続いている。EVX03 の更新は DR-2026-034 の対策が終わってから行う。"
                    ],
                ),
            ],
            trip_ids=hill_new + hill_ref,
        )
    )
    lowmu = [
        "EVX01-20261117-01",
        "EVX01-20261117-02",
        "EVX01-20261120-01",
        "EVX01-20261120-02",
        "EVX03-20261118-01",
        "EVX03-20261118-02",
        "EVX01-20261125-01",
        "EVX01-20261125-02",
    ]
    docs.append(
        Doc(
            "EVX-TR-2026-1125-LM",
            1,
            "test_report",
            "low-mu-report",
            "低μ路評価 試験報告書",
            "2026-11-26",
            "試験評価",
            "発行済み",
            [
                (
                    "概要",
                    [
                        "EVX01 の低μ路評価でスリップが多かった（REQ-EAX-008 不合格）。同じ条件の EVX03 は合格した。"
                        "EVX01 はタイヤを交換した後、Rdyn のパラメータが古いままだった（DR-2026-033）。11/24 に直し、11/25 に再評価した。"
                    ],
                ),
                (
                    "結果",
                    [
                        [
                            ["走行ID", "ソフトの版", "スリップの件数", "平均車速 km/h"],
                            *[row(i, "trip", "sw", "slip", "avg") for i in lowmu],
                        ]
                    ],
                ),
                ("判定", ["Rdyn を直した後の EVX01（11/25）は 4〜6 件で合格。"]),
            ],
            trip_ids=lowmu,
        )
    )
    regen_low = [
        "EVX01-20261119-01",
        "EVX01-20261119-02",
        "EVX03-20261119-01",
        "EVX03-20261119-02",
        "EVX03-20261127-01",
        "EVX03-20261127-02",
    ]
    regen_ok = ["EVX03-20261116-01", "EVX02-20261118-03", "EVX01-20261124-02"]
    docs.append(
        Doc(
            "EVX-TR-2026-1127-RG",
            1,
            "test_report",
            "regen-report",
            "回生評価 試験報告書",
            "2026-11-27",
            "試験評価",
            "発行済み",
            [
                (
                    "概要",
                    [
                        "回生の割合が低い走行が 2 つの条件で出た。① 11/19 朝の氷点下（−3〜−0.5 °C）。② 11/27 の EVX03 で SOC 96 % 以上から開始。"
                    ],
                ),
                (
                    "回生の割合が低い走行",
                    [
                        [
                            ["走行ID", "回生の割合", "外気温 °C", "開始 SOC %", "電費 Wh/km"],
                            *[row(i, "trip", "regen", "amb", "soc", "eff") for i in regen_low],
                        ]
                    ],
                ),
                (
                    "基準となる走行（常温、SOC 70〜90 %）",
                    [
                        [
                            ["走行ID", "回生の割合", "外気温 °C", "開始 SOC %"],
                            *[row(i, "trip", "regen", "amb", "soc") for i in regen_ok],
                        ]
                    ],
                ),
                (
                    "考察",
                    [
                        "① は EVX-C-102 の低温保護（受け入れ 30 %）による。常温の 30〜37 % に対して 3〜7 % で、REQ-REG-004（常温の 50 % 以上）を満たさない（DR-2026-036）。"
                        "② は満充電の保護（SOC ≥ 95 %）によるもので仕様どおり。ただし試験手順 EVX-TP-03 の開始 SOC の条件を外れており、判定から外す。"
                    ],
                ),
            ],
            trip_ids=regen_low + regen_ok,
        )
    )

    # ---------------- 不具合報告 ----------------
    docs.append(
        Doc(
            "DR-2026-031",
            1,
            "defect",
            "hill-climb-torque-derate",
            "不具合報告書：登坂でトルク制限が入り車速が落ちる",
            "2026-11-18",
            "試験評価 → eAxle 制御開発",
            "対策済み（EAX-SW 2.4.0）",
            [
                (
                    "現象",
                    [
                        "EVX02 の登坂評価で、モーター温度が 150 °C を超えるとトルクが 60 % に落ち、車速が約 9 km/h 下がった。"
                        f"代表の走行：{hill_old[1]}（最高 {t[hill_old[1]].max_motor_temp_c} °C、トルク制限 {t[hill_old[1]].torque_limit_events} 回）。"
                    ],
                ),
                (
                    "なぜなぜ分析",
                    [
                        "なぜ車速が落ちたか → トルク上限がステップで 60 % に下がった。",
                        "なぜステップか → EVX-C-101 rev2 の仕様。",
                        "なぜ 150 °C に早く届くか → 登坂の始めに冷却水ポンプが 50 % 程度しか回っていない（EVX-C-105 のマップ）。",
                    ],
                ),
                (
                    "対策",
                    [
                        "EVX-C-101 rev3：開始温度 155 °C、線形の制限、勾配による予冷。EAX-SW 2.4.0 で 2026-11-24 に EVX01/EVX02 へ適用。"
                    ],
                ),
                ("効果の確認", ["EVX-TR-2026-1201 で、トルク制限が 0〜1 回に減ったことを確かめた。"]),
            ],
            trip_ids=hill_old[:2],
        )
    )
    docs.append(
        Doc(
            "DR-2026-033",
            1,
            "defect",
            "low-mu-slip-evx01",
            "不具合報告書：EVX01 の低μ路評価でスリップが多い",
            "2026-11-20",
            "試験評価 → 車両統合制御",
            "対策済み",
            [
                (
                    "現象",
                    [
                        f"EVX01 の低μ路評価で、1 走行あたりのスリップが 18〜29 件（{lowmu[0]} は {t[lowmu[0]].slip_events} 件）。EVX03 は 5〜8 件。"
                    ],
                ),
                (
                    "原因",
                    [
                        "EVX01 は 11/10 にタイヤを外径の大きいものに交換したが、EVX-C-103 の Rdyn を 0.318 m のまま更新していなかった（正しくは 0.329 m）。"
                        "駆動輪の車輪速が低く算出され、λ の判定と TCS の作動が遅れた。"
                    ],
                ),
                (
                    "対策",
                    [
                        "2026-11-24 に Rdyn を 0.329 m に更新（EAX-SW 2.4.0 の更新と同時）。タイヤ交換時のパラメータ確認を EVX-TP-02 の条件に追加。"
                    ],
                ),
                ("効果の確認", ["11/25 の再評価で 4〜6 件。EVX-TR-2026-1125-LM 参照。"]),
            ],
            trip_ids=lowmu[:4],
        )
    )
    f = t[synth.FAULT_TRIP_ID]
    docs.append(
        Doc(
            "DR-2026-034",
            1,
            "defect",
            "inverter-overheat-fault",
            "不具合報告書：EVX03 で故障フラグ（インバーター過熱）が立ち LIMP モードに入った",
            "2026-11-25",
            "試験評価 → 熱マネジメント",
            "調査中（暫定対策済み）",
            [
                (
                    "現象",
                    [
                        f"走行 {synth.FAULT_TRIP_ID}（高速周回）で、インバーター温度が {f.max_inverter_temp_c} °C に達し、FaultFlags の bit0（インバーター過熱）が"
                        f" {f.fault_flag_count} 回立った。LIMP モードに入り、最高車速は {f.max_speed_kmh} km/h に制限された。"
                    ],
                ),
                (
                    "原因（調査中）",
                    [
                        "冷却水ポンプのコネクタに接触不良があり、流量が指令の約 45 % に下がっていた。DTC P0A2F（ポンプ異常）が記録されていた。"
                    ],
                ),
                (
                    "暫定対策",
                    [
                        "コネクタを交換した。EVX03 のソフトの更新（EAX-SW 2.4.0）は、本件の恒久対策が決まるまで保留する。"
                    ],
                ),
                ("関連", ["EVX-C-104（故障フラグの定義）、EVX-C-105（ポンプの診断）"]),
            ],
            trip_ids=[synth.FAULT_TRIP_ID],
        )
    )
    docs.append(
        Doc(
            "DR-2026-036",
            1,
            "defect",
            "low-regen-cold",
            "不具合報告書：低温で回生の割合が要求を下回る",
            "2026-11-27",
            "試験評価 → 車両統合制御",
            "対策検討中",
            [
                (
                    "現象",
                    [
                        "11/19 朝（外気温 −3〜−0.5 °C）の回生評価で、回生の割合が 3〜7 % だった（常温は 30〜37 %）。"
                        "REQ-REG-004（低温でも常温の 50 % 以上）を満たさない。"
                    ],
                ),
                (
                    "原因",
                    [
                        "EVX-C-102 rev1 で、セル最低温度が 0 °C 未満のとき受け入れ電力を 30 % に絞っている。さらに朝は電池が冷えたままで、受け入れが下がっていた。"
                    ],
                ),
                (
                    "対策案",
                    [
                        "EVX-C-102 rev2：受け入れ電力の上限を常温の 50 % に引き上げ、走行前の電池の暖機（プレコンディショニング）を加える。DRBFM で影響を確かめる。"
                    ],
                ),
                ("関連する走行", [", ".join(regen_low[:4])]),
                (
                    "補足",
                    [
                        "11/27 の EVX03（SOC 96 % 以上で開始）の回生の割合が低いのは満充電の保護によるもので、本件とは別。"
                    ],
                ),
            ],
            trip_ids=regen_low[:4],
        )
    )

    # ---------------- DRBFM ----------------
    docs.append(
        Doc(
            "DRBFM-EVX-C-101-r3",
            1,
            "drbfm",
            "torque-derate-rev3",
            "DRBFM：トルク制限 rev3 の変更",
            "2026-11-21",
            "eAxle 制御開発",
            "完了",
            [
                ("変更点", ["EVX-C-101 rev2 → rev3（開始温度、線形の制限、予冷）。"]),
                (
                    "心配点と対応",
                    [
                        [
                            ["変更点", "心配点（故障モード）", "影響", "対応"],
                            [
                                "開始温度 150→155 °C",
                                "巻線温度が上がりすぎる",
                                "絶縁の劣化",
                                "REQ-EAX-003（180 °C）との余裕 10 K を台上で確認",
                            ],
                            [
                                "線形の制限",
                                "上限の変化が速すぎて車両が揺れる",
                                "乗り心地",
                                "変化率を 20 %/s に制限",
                            ],
                            [
                                "予冷",
                                "冷却水ポンプの消費電力が増える",
                                "電費",
                                "登坂時だけ。電費の悪化 1 % 以下を確認",
                            ],
                            [
                                "予冷",
                                "勾配推定の誤り",
                                "予冷が不要に入る",
                                "勾配 6 % 以上が 3 秒続いたときだけ入れる",
                            ],
                        ]
                    ],
                ),
                ("結論", ["心配点に対応済み。EAX-SW 2.4.0 で適用してよい。"]),
            ],
        )
    )
    docs.append(
        Doc(
            "DRBFM-EVX-C-103-Rdyn",
            1,
            "drbfm",
            "traction-rdyn",
            "DRBFM：タイヤ交換時の動的半径の変更",
            "2026-11-22",
            "車両統合制御",
            "完了",
            [
                ("変更点", ["タイヤの外径の変更（EVX01）と、EVX-C-103 の Rdyn の更新。"]),
                (
                    "心配点と対応",
                    [
                        [
                            ["変更点", "心配点", "影響", "対応"],
                            [
                                "Rdyn 0.318→0.329 m",
                                "車速の推定がずれる",
                                "TCS の判定の遅れ・早まり",
                                "GPS の車速と比べて誤差 1 % 以下を確認",
                            ],
                            [
                                "タイヤ交換",
                                "パラメータの更新漏れ",
                                "スリップの増加（DR-2026-033）",
                                "EVX-TP-02 に試験前の確認を追加",
                            ],
                        ]
                    ],
                ),
            ],
        )
    )

    # ---------------- 技術動向メモ ----------------
    docs.append(
        Doc(
            "TM-2026-07",
            1,
            "tech_memo",
            "sic-inverter-trend",
            "技術動向メモ：SiC インバーターと eAxle の効率",
            "2026-07-30",
            "先行開発 企画",
            "参考",
            [
                (
                    "要点",
                    [
                        "SiC MOSFET のインバーターは、Si IGBT に比べてスイッチング損失が小さく、市街地の電費で 3〜6 % の改善が見込める。",
                        "800 V 系と組み合わせると、急速充電の時間も短くなる。",
                        "課題は素子のコストと、高い dv/dt によるモーター巻線の絶縁への負担。",
                    ],
                ),
                (
                    "EVX への示唆",
                    ["インバーター温度の余裕が増えるため、EVX-C-104 の過熱しきい値の見直しの余地がある。"],
                ),
            ],
        )
    )
    docs.append(
        Doc(
            "TM-2026-09",
            1,
            "tech_memo",
            "eaxle-thermal-trend",
            "技術動向メモ：eAxle の熱マネジメント（油冷と予測制御）",
            "2026-09-18",
            "先行開発 企画",
            "参考",
            [
                (
                    "要点",
                    [
                        "巻線を直接冷やす油冷のモーターが増えている。連続出力が 20〜30 % 上がる例がある。",
                        "地図や勾配の情報で先に冷やす「予測熱管理」が広がっている。EVX-C-101 rev3 の予冷もこの考え方。",
                        "ヒートポンプと電池・モーターの熱を統合して扱うと、低温時の回生の制限（DR-2026-036）も和らげられる。",
                    ],
                ),
            ],
        )
    )
    return docs


_CSS = """
@page { size: A4; margin: 18mm 16mm; }
body { font-family: 'Hiragino Kaku Gothic ProN', 'Hiragino Sans', 'Noto Sans CJK JP', sans-serif; font-size: 10.5pt; line-height: 1.6; }
h1 { font-size: 16pt; border-bottom: 2px solid #333; padding-bottom: 4px; }
h2 { font-size: 12.5pt; margin-top: 18px; border-left: 5px solid #1b5e7a; padding-left: 6px; }
table { border-collapse: collapse; width: 100%; margin: 6px 0; }
th, td { border: 1px solid #888; padding: 3px 6px; font-size: 9.5pt; vertical-align: top; }
th { background: #e8eef2; }
.meta td { border: 1px solid #bbb; }
.notice { font-size: 8.5pt; color: #666; margin-top: 24px; }
"""


def _render_block(b) -> str:
    if isinstance(b, str):
        return f"<p>{html.escape(b)}</p>"
    header, *rows = b
    th = "".join(f"<th>{html.escape(c)}</th>" for c in header)
    trs = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in rows)
    return f"<table><tr>{th}</tr>{trs}</table>"


def render_html(d: Doc) -> str:
    meta = [
        ("文書番号", d.doc_no),
        ("版", f"rev{d.rev}"),
        ("種類", TYPE_LABEL[d.doc_type]),
        ("機種", MODEL),
        ("発行日", d.issued),
        ("作成", d.dept),
        ("状態", d.status),
    ]
    meta_html = "".join(f"<tr><th>{k}</th><td>{html.escape(v)}</td></tr>" for k, v in meta)
    body = "".join(
        f"<h2>{html.escape(h)}</h2>" + "".join(_render_block(b) for b in blocks) for h, blocks in d.sections
    )
    return (
        f"<!DOCTYPE html><html lang='ja'><head><meta charset='utf-8'><title>{html.escape(d.title)}</title>"
        f"<style>{_CSS}</style></head><body><h1>{html.escape(d.title)}</h1>"
        f"<table class='meta'>{meta_html}</table>{body}<p class='notice'>{NOTICE}</p></body></html>"
    )


def manifest(docs: list[Doc]) -> list[dict]:
    return [
        {
            "file": f"{d.folder}/{d.file_stem}.pdf",
            "doc_no": d.doc_no,
            "rev": d.rev,
            "doc_type": d.doc_type,
            "title": d.title,
            "issued": d.issued,
            "trip_ids": d.trip_ids,
        }
        for d in docs
    ]


def write_docs(out: pathlib.Path, seed: int = 20261116, html_only: bool = False) -> None:
    docs = build_docs(seed)
    html_dir, pdf_dir = out / "html", out / "pdf"
    for d in docs:
        p = html_dir / d.folder / f"{d.file_stem}.html"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(render_html(d), encoding="utf-8")
    (out / "manifest.json").write_text(
        json.dumps(manifest(docs), ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"docs={len(docs)} html -> {html_dir}")
    if html_only:
        return
    import plutoprint  # docs の extra で入る

    for d in docs:
        src = html_dir / d.folder / f"{d.file_stem}.html"
        dst = pdf_dir / d.folder / f"{d.file_stem}.pdf"
        dst.parent.mkdir(parents=True, exist_ok=True)
        book = plutoprint.Book(plutoprint.PAGE_SIZE_A4)
        book.load_url(str(src.resolve()))
        book.write_to_pdf(str(dst))
    print(f"pdf -> {pdf_dir}")
