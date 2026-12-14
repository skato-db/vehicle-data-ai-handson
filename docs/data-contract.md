# データの約束（data contract）

この教材の CSV（走行サマリー、試験台帳）の列と、走行IDの決まり。

- いまは `src/vehicle_handson/synth.py` が合成で直接作る（`source = 'synthetic_v1'`）。
- 後で、MDF4 から作る Gold（OSS の `mdf4-lakeflow` の `gold_file_summary`。設計は同リポジトリの PR #1 `docs/design.md` の 3.5 節）から**同じ列**を出し、CSV をそちらに置き換える（`source = 'mdf4_gold'`）。
- 02章以降のノートブック、Genie Agent、ダッシュボードは、この列名だけに依存する。列を変えるときは、ここを先に直す。

## 1. 走行ID（`trip_id`）

```
<vehicle_id>-<YYYYMMDD>-<nn>      例：EVX02-20261116-02
```

| 部分 | 決まり |
|---|---|
| `vehicle_id` | 試験車の ID。`EVX01`〜`EVX03`（架空） |
| `YYYYMMDD` | 走行を始めた日（日本時間） |
| `nn` | その車両のその日の通し番号（01 から、2桁） |

- **MDF4 のファイル名を `<trip_id>.mf4` にする**（例：`EVX02-20261116-02.mf4`）。mdf4-lakeflow の設定（`vehicle_id` をパスから取る正規表現）で、`trip_id` と `vehicle_id` をファイル名から取る：
  - `trip_id`：`([A-Z0-9]+-\d{8}-\d{2})\.mf4$`
  - `vehicle_id`：`([A-Z0-9]+)-\d{8}-\d{2}\.mf4$`
- mdf4-lakeflow の `file_id`（`sha2(path || mtime)` の先頭16桁）は「ファイルの版」の ID で、`trip_id` とは別物。Gold では両方を持つ。同じ `trip_id` のファイルが置き直されたら、新しい `file_id` の行を採る（02章の Silver と同じく `trip_id` で重複を除く）。
- 「1ファイル＝1トリップ」（mdf4-lakeflow の既定、設計 6章の決定 4）を前提にする。

## 2. 走行サマリー（1日1ファイル）

- ファイル名：`trip_summary_YYYYMMDD.csv`（UTF-8、ヘッダーあり、区切りはカンマ、改行 LF）
- 置き場所：`<landing_root>/shared/trip_summary/`（共有のジョブ）、`<landing_root>/<カタログ>/<スキーマ名>/trip_summary/`（受講者）
- 1行＝1走行。同じ日の走行を1ファイルにまとめる。

| 列 | 型 | 単位 | 意味 | mdf4-lakeflow の `gold_file_summary` との対応 |
|---|---|---|---|---|
| `trip_date` | DATE | | 走行を始めた日（JST） | 開始時刻の日付（JST） |
| `trip_id` | STRING | | 走行ID（1章） | ファイル名から |
| `vehicle_id` | STRING | | 車両ID | `vehicle_id` |
| `test_id` | STRING | | 試験台帳の試験ID | 台帳と結合して付ける（MDF4 の HD コメントに書けるなら、そこから） |
| `scenario` | STRING | | `city` `highway` `hill_climb` `accel_decel` `regen` `low_mu` | 台帳から |
| `start_time` / `end_time` | TIMESTAMP | | 開始・終了（ISO 8601、+09:00） | 開始、終了 |
| `duration_s` | INT | s | 走行時間 | 時間 |
| `distance_km` | DOUBLE | km | 距離 | 距離 |
| `avg_speed_kmh` / `max_speed_kmh` | DOUBLE | km/h | 平均・最高の車速 | 平均・最高の速度 |
| `energy_consumed_kwh` | DOUBLE | kWh | 駆動に使った電力量（電池から出た分） | 消費の電力量 |
| `energy_regen_kwh` | DOUBLE | kWh | 回生で戻した電力量 | 回生の電力量 |
| `energy_net_kwh` | DOUBLE | kWh | 正味＝消費−回生 | 消費−回生 |
| `efficiency_wh_per_km` | DOUBLE | Wh/km | 電費＝正味×1000÷距離 | 正味×1000÷距離 |
| `regen_ratio` | DOUBLE | 0〜1 | 回生の割合＝回生÷消費 | **回生の割合** |
| `max_motor_temp_c` / `max_inverter_temp_c` / `max_coolant_temp_c` | DOUBLE | °C | 最高の温度 | 最高の温度（モーター、インバーター、冷却水） |
| `torque_limit_events` | INT | 回 | トルク制限に入った回数（TqLim が 100% 未満になった回数） | **追加が必要**（設計はトルク制限の「時間」だけ。回数も出力してもらう） |
| `torque_limit_s` | DOUBLE | s | トルク制限の時間の合計 | トルクの制限の時間（指令−実際 > しきい値） |
| `slip_events` | INT | 件 | スリップの件数（λ > 0.12 が 100 ms 続いた回数） | スリップの件数 |
| `fault_flag_count` | INT | 件 | 故障フラグが 0 から 0 以外に変わった回数 | 故障フラグの件数 |
| `soc_start_pct` / `soc_end_pct` | DOUBLE | % | 開始・終了の SOC | **追加が要る**（1 Hz の SOC の最初と最後） |
| `ambient_temp_c` | DOUBLE | °C | 外気温（走行の平均） | **追加が要る**（1 Hz の外気温の平均） |
| `ecu_sw_version` | STRING | | ECU のソフトの版（例 `EAX-SW 2.4.0`） | 台帳から（MDF4 の HD のコメントに書けるなら、そこから） |
| `source` | STRING | | `synthetic_v1`（合成）／`mdf4_gold`（MDF4 から） | 固定値 |

mdf4-lakeflow に頼むこと（後で揃えるとき）：

1. `gold_file_summary` に `torque_limit_events`、`soc_start_pct`、`soc_end_pct`、`ambient_temp_c` を足す。
2. 列名をこの表に合わせる（または、変換の VIEW を mdf4-lakeflow 側に置く）。
3. 「トルク制限」「スリップ」「故障フラグの件数」の数え方（上の「意味」の列）を、制御仕様書 EVX-C-101／103／104 と揃える。
4. 仕込み（`labels.csv`）の event 名との対応：`hill_derate`＝トルク制限、`low_mu_slip`＝スリップ、`low_regen_trip`＝回生の割合が低い、`fault_flag`＝故障フラグ。

## 3. 試験台帳

- ファイル：`test_ledger.csv`（1ファイル。UTF-8、ヘッダーあり）
- 1行＝1試験。1つの試験に1〜2走行。

| 列 | 型 | 意味 |
|---|---|---|
| `test_id` | STRING | `T-<YYYYMMDD>-<vehicle_id>-<その日の試験の番号>`（例 `T-20261116-EVX02-1`） |
| `test_date` | DATE | 試験日 |
| `vehicle_id` | STRING | 車両ID |
| `scenario` | STRING | 評価シナリオ（走行サマリーの `scenario` と同じコード） |
| `evaluation_item` | STRING | 評価項目（例：モーター温度とトルク制限） |
| `ecu_sw_version` | STRING | その日の ECU のソフトの版 |

## 4. 仕込み（答えのあるデータ）

| 仕込み | データでの見え方 | 文書 |
|---|---|---|
| 登坂でモーター温度が上がりトルク制限 | `hill_climb` かつ `EAX-SW 2.3.0`：`max_motor_temp_c` 150〜163、`torque_limit_events` 3〜9。2.4.0（11/24〜、EVX01/02）は 0〜1 回 | EVX-C-101 rev2/rev3、EVX-TR-2026-1120、EVX-TR-2026-1201、DR-2026-031、DRBFM-EVX-C-101-r3 |
| 低μ路のスリップ | `low_mu`：通常 4〜9 件。EVX01 の 11/24 より前は 18〜29 件 | EVX-C-103、EVX-TR-2026-1125-LM、DR-2026-033 |
| 回生の割合が低い走行 | `regen`：11/19 朝（外気温が氷点下）と 11/27 の EVX03（開始 SOC 96% 以上）で 3〜7% | EVX-C-102、EVX-R-002、EVX-TR-2026-1127-RG、DR-2026-036 |
| 故障フラグ | `EVX03-20261125-02` だけ `fault_flag_count = 3`、インバーター温度 98 °C 台 | EVX-C-104、EVX-C-105、DR-2026-034 |

## 5. 日付

- 初期データ（00_setup が置く）：2026-11-16〜12-01 の平日（11/23 は祝日で走らない）11日分
- 02章で受講者が置く「翌日分」：2026-12-02
- 04章でジョブを動かすために置く：2026-12-03（予備 2026-12-04）

## 6. MDF4（05章）

- 置き場所：リポジトリの `data/seed/mdf4/`。00_setup が受講者の `landing/mdf4/` にコピーする
- 作り方：`python -m vehicle_handson.cli mdf4 --out data/seed/mdf4`（`src/vehicle_handson/mdf4.py`。asammdf で書く）
- 走行：仕込みのある走行と、比べるための普通の走行の計8本（`mdf4.selected_trips`）。ファイル名は `<trip_id>.mf4`
- 形式：MDF 4.10、圧縮なし、1つのチャネルグループ、10 Hz、物理値（float32。`FaultFlags` だけ uint8）。HD の開始時刻は走行サマリーの `start_time`
- 時系列から計算した指標は、走行サマリーの CSV とほぼ同じになる（`tests/test_mdf4.py`）

| 信号 | 単位 | 意味 | 使う指標 |
|---|---|---|---|
| `VehSpd` | km/h | 車速 | 距離、最高車速 |
| `MotSpd` | rpm | モーターの回転数 | |
| `MotTqCmd` / `MotTqAct` | Nm | モーターのトルクの指令／実際 | |
| `TqLimPct` | % | トルクの上限（100 で制限なし） | トルク制限の回数（100 → 100 未満）と時間 |
| `MotTemp` / `InvTemp` / `CoolTemp` | degC | モーター・インバーター・冷却水の温度 | 最高温度 |
| `BattVolt` / `BattCurr` | V / A | 電池の電圧と電流（放電が正） | 電力量（電圧×電流の正の部分が消費、負の部分が回生） |
| `SOC` | % | 電池の残量 | 開始・終了の SOC |
| `WhlSlip` | - | 駆動輪のスリップ率 λ | スリップの件数（0.12 を超えた回数） |
| `FaultFlags` | - | 故障フラグ（bit0：インバーターの過熱） | 故障フラグの件数（0 → 0 以外） |
| `AmbTemp` | degC | 外気温 | 外気温の平均 |

